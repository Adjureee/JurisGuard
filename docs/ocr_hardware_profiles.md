# Scanning on slow and fast PCs

Local scanning measures the PC once, when the scan worker starts, and picks its
own speed settings. The model files, image sizes, field rules and review steps
are the same on every PC.

## What it does

PaddleOCR works in two steps. Text **detection** finds the lines. Text
**recognition** reads them, and takes most of the time. Recognition can run on
oneDNN, a CPU speed library already inside PaddlePaddle. Detection cannot: it
fails on oneDNN in PaddlePaddle 3.3.1, so it stays on the original engine.

With `LOCAL_OCR_ENGINE=auto` (the default):

| The PC | Engine for recognition | Tier | Most threads | Worker replaced between scans above |
| --- | --- | --- | --- | --- |
| Less than 1,800 MB of memory free | Original | by the rows below | by tier | by tier |
| Fewer than 4 cores, no AVX2, or less than 4,096 MB free | oneDNN | low | 2 | 1,200 MB |
| 4 to 7 cores and at least 4,096 MB free | oneDNN | standard | 8 | 1,600 MB |
| 8 or more cores and at least 4,096 MB free | oneDNN | strong | 8 | 1,600 MB |
| Not Windows, or the `medium` / `handwriting` profile | Original | none | as configured | never |

Threads never exceed the physical cores or `PADDLEOCR_CPU_THREADS`, which is 4 in
`.env.example`. The last row is there because oneDNN was not measured on those
setups. No GPU is used on any tier.

## Settings and rollback

Set these in the root `.env`, then restart the backend.

| Setting | Values |
| --- | --- |
| `LOCAL_OCR_ENGINE` | `auto` (default), `onednn` (always try it), `paddle` (original engine) |
| `LOCAL_OCR_PROFILE` | `auto` (default), `low`, `standard`, `strong` |
| `PADDLEOCR_CPU_THREADS` | the most threads OCR may use |

**To roll back:** `LOCAL_OCR_ENGINE=paddle`. A misspelled value is ignored, `auto`
is used, and the backend console shows a warning.

## When something goes wrong

- **oneDNN reports an error:** the same scan is read again on the original engine,
  and that worker stays on it.
- **oneDNN crashes the worker, or memory runs out:** that scan fails with a "retry"
  message. Later scans use the original engine until the backend restarts.
- **Either one also shows a warning in the backend console**, without any document
  content. If it keeps coming back on a PC, set `LOCAL_OCR_ENGINE=paddle` there.
- **Both engines fail:** the sheet goes to manual entry, as before.
- **A scan reaches `DOCUMENT_EXTRACTION_TIMEOUT_SECONDS`:** it stops, as before. The
  engine is not changed, because the original one is slower and would time out too.

## Audit trail

Every paper-form scan records `diagnostics.ocr_timings`. Its `runtime` part holds the
engine, tier, threads, memory limit, any fallback reason and the measured hardware.
The engine, tier, threads, memory limit and fallback reason also change
`settings_sha256`. Readings that vary from scan to scan, such as free memory, do not.
With `LOCAL_OCR_ENGINE=paddle` there is no `runtime` part. The separate `enable_mkldnn`
value in the record is the original engine's own setting; `runtime.engine` says what
read the text.

## Measured on one PC, 31 December 2026

Windows 10, Ryzen 5 PRO 3500U (4 cores), 13.9 GB of memory. One real 1920x1080 sheet,
one run at a time.

| Setup | Engine | First scan | Later scans | Peak committed memory |
| --- | --- | --- | --- | --- |
| 2 cores, 2 threads | Original | 79.7 s | 68.1 s | 839 MB |
| 2 cores, 2 threads | oneDNN | 28.3 s | 24.7 s, 21.4 s | 1,338 MB |
| 4 cores, 4 threads | Original | 81.4 s | 75.0 s | 844 MB |
| 4 cores, 4 threads | oneDNN | 27.2 s | 22.6 s, 20.6 s | 1,370 MB |

- Text, fields and checkboxes were identical on 13 of 13 real sheets. OCR confidence
  scores can differ by about 0.000001.
- The highest oneDNN peaks were 1,596 MB in that batch, 1,625 MB for an 8-page
  synthetic PDF and 1,630 MB for a run of dense synthetic documents. The 1,800 MB rule
  above comes from these. Free memory is read only when the scan worker starts.
- Handwriting accuracy did not change. Only 3 fields have a verified answer, and both
  engines got 0 of 3 right. Accuracy on the other fields is unmeasured.
- 2 and 4 threads were about equally fast, so the tiers mostly limit memory.

Repeat it on another PC. The result file holds numbers and fingerprints only:

```powershell
.\backend\venv\Scripts\python.exe scripts\benchmark_ocr_engine.py C:\path\to\sheet.jpg --engine auto --output .local\ocr-adaptive\this-pc.json
```

Not tested: a real slow office PC, 8 or more cores, Linux, and the larger models on
oneDNN.

## A slow PC can use a stronger one on the office network

This keeps documents inside the office, but it has not been set up or tested. As
shipped, the [Caddyfile](../Caddyfile) and the API answer only on the PC they run on.
An administrator would need to:

1. Run the database, the API and Caddy on the stronger PC, and keep the API itself on
   `127.0.0.1`.
2. In the Caddyfile, replace `localhost` and the `bind 127.0.0.1` line with that PC's
   office network name and address, and build the frontend.
3. Install Caddy's local root certificate on each office PC, so the browser trusts it.
4. Allow port 8443 in Windows Firewall from the office network only. Never forward it
   from the internet router.

One API runs one scan at a time. A second PC that scans at the same moment is told to
wait and retry.

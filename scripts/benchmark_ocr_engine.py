"""Benchmark LOCAL_OCR_ENGINE through the real extraction worker, on this PC, offline.

Writes numbers and fingerprints only: no recognised text, field value or file name.
The first scan of a worker is cold (it includes loading the models).

    python scripts/benchmark_ocr_engine.py scan1.jpg scan2.jpg --engine auto --output .local/ocr-adaptive/auto.json
    python scripts/benchmark_ocr_engine.py --compare .local/ocr-adaptive/paddle.json .local/ocr-adaptive/auto.json
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from extraction_runtime import ExtractionTimeout, ExtractionWorker, ExtractionWorkerError, _worker_main


def bench_worker(connection):
    """The production worker with the network cut and, on request, a real engine fault."""
    import socket

    def refuse(*_args, **_kwargs):
        with open(os.environ["BENCH_NETWORK_LOG"], "a", encoding="utf-8") as log:
            log.write("attempt\n")
        raise OSError("network blocked by benchmark")

    socket.socket.connect = socket.socket.connect_ex = refuse
    socket.create_connection = socket.getaddrinfo = refuse
    import ai_service  # noqa: F401 - loads the .env files, which may name another engine.
    if os.environ["BENCH_ENGINE"]:
        os.environ["LOCAL_OCR_ENGINE"] = os.environ["BENCH_ENGINE"]
    fault = os.environ.get("BENCH_FAULT")
    if fault == "exception":
        # The detector really does fail on oneDNN; route it there to trigger a native error.
        # Once only: PaddleOCR loads the same defaults when the fallback engine is built.
        import paddlex.inference as inference
        original, faults = inference.load_pipeline_config, iter([True])

        def faulty(name):
            config = original(name)
            if next(faults, False):
                config["SubModules"]["TextDetection"]["engine_config"] = {"paddle_static": {"run_mode": "mkldnn", "cpu_threads": 2}}
            return config
        inference.load_pipeline_config = faulty
    elif fault == "crash":
        from local_ocr import LocalOCR
        original_page = LocalOCR._paddle_page

        def dying(self, image, page):
            lines = original_page(self, image, page)
            if self._uses_onednn():
                os._exit(-1073741819)  # 0xC0000005, a Windows access violation, in mid-scan.
            return lines
        LocalOCR._paddle_page = dying
    elif fault == "recycle":
        import ocr_hardware
        for tier, (threads, _limit) in list(ocr_hardware.TIERS.items()):
            ocr_hardware.TIERS[tier] = (threads, 500)  # Below what any oneDNN scan holds.
    _worker_main(connection)


def cap_process_memory(megabytes):
    """Windows job limit on committed memory for each process started from here on."""
    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", ctypes.c_uint32), ("min", ctypes.c_size_t),
                    ("max", ctypes.c_size_t), ("active", ctypes.c_uint32), ("affinity", ctypes.c_size_t),
                    ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process", ctypes.c_size_t), ("job", ctypes.c_size_t),
                    ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = kernel.GetCurrentProcess.restype = ctypes.c_void_p
    job, limits = kernel.CreateJobObjectW(None, None), Extended()
    limits.basic.flags, limits.process = 0x100, megabytes * 2**20
    if not (kernel.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(kernel.GetCurrentProcess()))):
        raise ctypes.WinError(ctypes.get_last_error())


def scan(worker, path, reference):
    import psutil

    watched, stop = {}, threading.Event()

    def watch():
        while not stop.wait(.2):
            try:
                process = psutil.Process(worker._process.pid)
                memory = process.memory_info()
                watched.update(peak_private_mb=memory.peak_pagefile // 2**20, peak_rss_mb=memory.peak_wset // 2**20)
                remote = [c for c in process.net_connections() if c.raddr and c.raddr.ip not in ("127.0.0.1", "::1")]
                watched["remote_connections"] = max(watched.get("remote_connections", 0), len(remote))
            except (AttributeError, ValueError, psutil.Error):
                pass  # Between workers.
    threading.Thread(target=watch, daemon=True).start()
    row = {"sample": hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12], "cold": worker._process is None}
    started = time.perf_counter()
    try:
        result = worker.extract(path, "offline", target="paper_intake")
    except (ExtractionTimeout, ExtractionWorkerError) as exc:
        return {**row, "seconds": round(time.perf_counter() - started, 2), "error": type(exc).__name__, **watched}
    finally:
        stop.set()
    diagnostics = result["diagnostics"]
    row.update(seconds=round(time.perf_counter() - started, 2), mode=result["extraction_mode"], **watched,
               worker_replaced=worker._process is None, runtime=(diagnostics.get("ocr_timings") or {}).get("runtime"))
    if "provenance" in diagnostics:
        states = list(diagnostics["field_states"].values())
        row.update(text_sha256=diagnostics["recognized_text_sha256"], output_sha256=diagnostics["provenance"]["candidate_sha256"],
                   fields_with_candidate=sum(bool(v) for fields in result["sections"].values() for v in fields.values()),
                   states={state: states.count(state) for state in sorted(set(states))},
                   known_boxes=sum(v != "unknown" for v in result["checkbox_states"].values()))
    if reference and reference["image_sha256"].startswith(row["sample"]):
        from evaluate_handwriting_pair import verified_scores
        row["verified_counts"], row["verified_accuracy"] = verified_scores(result["sections"], reference)
    return row


def compare(first, second):
    left, right = ({row["sample"]: row for row in json.loads(Path(p).read_text())["scans"] if "output_sha256" in row} for p in (first, second))
    shared = sorted(left.keys() & right.keys())
    same = {key: sum(left[s][key] == right[s][key] for s in shared) for key in ("text_sha256", "output_sha256")}
    return {"sheets_compared": len(shared), "identical_text": same["text_sha256"], "identical_fields_and_boxes": same["output_sha256"],
            "different": [s for s in shared if left[s]["output_sha256"] != right[s]["output_sha256"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="*", type=Path)
    parser.add_argument("--engine", choices=("paddle", "onednn", "auto"), help="Omit to use this PC's own setting.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--reference", type=Path, help="Reviewed answers for one of the images; only counts are reported.")
    parser.add_argument("--cores", type=int, nargs="+", help="Pin to these physical cores to imitate a smaller PC.")
    parser.add_argument("--memory-cap-mb", type=int, help="Windows only: committed memory allowed for the worker.")
    parser.add_argument("--fault", choices=("exception", "crash", "recycle"),
                        help="Make the oneDNN engine fail for real, or go over its memory limit.")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--compare", nargs=2, metavar="RESULT")
    args = parser.parse_args()
    if args.compare:
        print(json.dumps(compare(*args.compare)))
        return
    if not args.images or not args.output:
        parser.error("give at least one image and --output")
    if subprocess.run(["git", "check-ignore", "-q", str(args.output.resolve())], cwd=ROOT).returncode:
        parser.error("Output must be in Git-ignored storage.")
    import psutil
    if args.cores:
        threads_per_core = psutil.cpu_count() // psutil.cpu_count(logical=False)
        psutil.Process().cpu_affinity([core * threads_per_core for core in args.cores])
    if args.memory_cap_mb:
        cap_process_memory(args.memory_cap_mb)
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "network.log"
        os.environ.update(BENCH_ENGINE=args.engine or "", BENCH_NETWORK_LOG=str(log), BENCH_FAULT=args.fault or "")
        reference = json.loads(args.reference.read_text(encoding="utf-8-sig")) if args.reference else None
        worker = ExtractionWorker(timeout_seconds=args.timeout, target=bench_worker)
        report = {"engine": args.engine or "this PC's setting", "cores": args.cores, "memory_cap_mb": args.memory_cap_mb, "fault": args.fault,
                  "free_memory_mb_at_start": psutil.virtual_memory().available // 2**20, "scans": []}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        try:
            for image in args.images:
                row = scan(worker, str(image.resolve()), reference)
                report["scans"].append(row)
                report["network_attempts_blocked"] = len(log.read_text().splitlines()) if log.exists() else 0
                args.output.write_text(json.dumps(report, indent=1), encoding="utf-8")
                print(json.dumps(row), flush=True)
        finally:
            worker.close()
    print(json.dumps({"network_attempts_blocked": report["network_attempts_blocked"]}))


if __name__ == "__main__":
    main()

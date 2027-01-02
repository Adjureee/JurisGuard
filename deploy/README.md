# Hosting JurisGuard on a cloud server (synthetic data only)

For the IT411 final project (criterion 5, Deployment). The server runs Debian 12,
Caddy (automatic HTTPS), PostgreSQL and the API as one systemd service. Do **not**
put real PAO clients or documents on it.

## What you need

| Item | Notes |
| --- | --- |
| A cloud server (VPS) | Debian 12 image, at least 2 vCPU and 4 GB RAM, 20 GB disk. OCR runs on the CPU, so a 1 GB server will fail. You create the account and pay; nothing here does that for you. |
| A domain or subdomain | An A record pointing at the server's public IP. Caddy cannot get a certificate without it. |
| SSH access | As root, or a user with sudo. |

Debian 12 is chosen because its Python is 3.11, the version the project was tested on.

## Steps

1. **Commit and push the branch** so the server can fetch exactly what was tested.
2. **Build the web app on your PC** (Node on the server is not needed):

   ```powershell
   cd frontend
   $env:VITE_API_BASE_URL = "/api"
   npm ci
   npm run build
   ```
3. **Put the code on the server** (as root):

   ```bash
   apt-get update && apt-get install -y git
   git clone --branch it411-final-project <your repository URL> /opt/jurisguard
   ```
4. **Upload the built web app** from your PC, then run the setup script:

   ```powershell
   scp -r frontend\dist root@YOUR_SERVER:/opt/jurisguard/frontend/dist
   ```

   ```bash
   bash /opt/jurisguard/deploy/setup_debian.sh your.domain.example
   ```

   The script installs the packages, creates the database and a service user, writes
   `/etc/jurisguard/jurisguard.env` with generated secrets (never printed or committed),
   downloads the two small OCR model folders once, starts the API, configures Caddy and
   opens only ports 22, 80 and 443. It can be run again safely.
5. **Create the first administrator.** The register page has no bootstrap-key field, so call the API once from your PC:

   ```powershell
   $key = Read-Host "ADMIN_BOOTSTRAP_KEY from /etc/jurisguard/jurisguard.env"
   Invoke-RestMethod -Method Post -Uri https://your.domain.example/api/auth/register -ContentType "application/json" -Body (@{
     full_name = "Synthetic Admin"; email = "admin@your.domain.example"; password = "<choose a strong password>"
     employee_id_path = "synthetic"; bootstrap_key = $key } | ConvertTo-Json)
   ```
6. **Create the staff account**: fill in the `SMTP_*` lines in `/etc/jurisguard/jurisguard.env` and restart the API, because registration emails a 6-digit code. Then register the account on the website, then sign in as the administrator and approve it under Verification.
7. **Verify from outside the server** and record the evidence for the document:

   ```powershell
   $env:VERIFY_ADMIN_EMAIL = "admin@your.domain.example"; $env:VERIFY_ADMIN_PASSWORD = "<admin password>"
   $env:VERIFY_STAFF_EMAIL = "<staff email>";              $env:VERIFY_STAFF_PASSWORD = "<staff password>"
   .\backend\venv\Scripts\python.exe deploy\verify_deployment.py https://your.domain.example --provider "<provider name>" --out docs\it411-final-project\evidence\deployment.json
   Remove-Item Env:VERIFY_*
   ```

   The first OCR request is slow (models load). The result file keeps check names and outcomes only.
8. **Rebuild the document**: `.\backend\venv\Scripts\python.exe docs\it411-final-project\build_document.py`. Part IV, the diagrams, the integration coverage table, the test log and the summary switch to the hosted version automatically, with the live URL and provider. Then fill the hosted account rows in Appendix A, paste the URL into the LMS comments, and take screenshots of the live site if the instructor wants them.

## Operating notes

- Logs: `journalctl -u jurisguard-api`, `journalctl -u caddy`.
- Update: `git pull` in `/opt/jurisguard`, upload a new `frontend/dist`, `systemctl restart jurisguard-api`.
- Back up the database (`pg_dump jurisguard`) and keep `DOCUMENT_ENCRYPTION_KEY` separate from the backup.
- Set `REQUIRE_MFA=true` in the env file only after the grading accounts have enrolled an authenticator app.
- Keep one API worker: the OCR worker and login rate limiter are per process.

## What was and was not tested

- `setup_debian.sh` passes a bash syntax check, and the OCR model download call was run once locally.
- The scripts were **not run on a real Debian server**, and the Caddyfile was not validated with Caddy (not installed on the development PC). Expect to fix small issues on the first run and say so in the document if you do.
- `verify_deployment.py`: its signed-in checks (sign-in, role limits, upload rejection, OCR, sign-out) were run against the local API and passed; the HTTPS, redirect, header and web-app checks can only be proven on the real server.
- Note: the `psycopg2` URL prefix is required (`postgresql+psycopg2://`), which the generated env file already uses.

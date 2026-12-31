# IT414 Live Demo Runbook (Proof of Hosting)

Use this checklist during the live demo to satisfy **Section 4 (Proof of Hosting)** in exact order.

## Pre-Demo Check (Before Presenting)
1. Start VirtualBox VM **`ubuntu-server`** and log in as `lozada`.
2. Confirm all three services are running and enabled on boot:
   ```bash
   systemctl is-enabled nginx postgresql jurisguard-api
   systemctl is-active nginx postgresql jurisguard-api
   ```
3. From the host browser, verify `http://192.168.56.10` loads the JurisGuard login page.

---

## Live Demo Sequence (5 Required Proofs)

| # | Requirement | Where | Exact Command / Action |
| :--- | :--- | :--- | :--- |
| **1** | Server is running & which OS it is | VirtualBox VM (`ubuntu-server`) | `hostnamectl` |
| **2** | Server's IP address | VirtualBox VM | `ip a` (point to `192.168.56.10/24` on `enp0s8`) |
| **3** | Web server is running | VirtualBox VM | `systemctl status nginx` (also `systemctl status jurisguard-api postgresql` if asked) |
| **4** | Capstone opens in a browser | Host Browser | Open `http://192.168.56.10`, sign in, go to **Criminal Cases**, click **+ Manual Input**, save a synthetic record |
| **5** | Request really hit your server | VirtualBox VM | `sudo tail -n 20 /var/log/nginx/access.log` (shows requests from host `192.168.56.1`) |

---

## Final Check (Stop / Start Web Service)
When the instructor asks to stop and restart the web service:
1. Stop Nginx:
   ```bash
   sudo systemctl stop nginx
   ```
   Refresh `http://192.168.56.10` in the host browser → site must be unreachable.
2. Start Nginx again:
   ```bash
   sudo systemctl start nginx
   ```
   Refresh `http://192.168.56.10` in the host browser → site comes back up.

---

## If Asked for Firewall or DB User During Demo
- Firewall rules: `sudo ufw status verbose` (shows `22/tcp OpenSSH` and `80/tcp Nginx HTTP` only).
- Separate DB user: `sudo -u postgres psql -c "\du"` (shows non-superuser `jurisguard_app`).

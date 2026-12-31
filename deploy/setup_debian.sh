#!/usr/bin/env bash
# Provision JurisGuard on a fresh Debian 12 server (Python 3.11, same as the tested setup).
#
#   1. Copy the repository to /opt/jurisguard (git clone or rsync).
#   2. Build the frontend on your PC and upload it to /opt/jurisguard/frontend/dist
#        (cd frontend; $env:VITE_API_BASE_URL="/api"; npm ci; npm run build).
#   3. Point the domain's DNS A record at this server, then as root:
#        bash /opt/jurisguard/deploy/setup_debian.sh your.domain.example
#
# Safe to run again: it never overwrites an existing env file or database role.
set -euo pipefail

DOMAIN="${1:?usage: setup_debian.sh <domain>}"
APP=/opt/jurisguard
DATA=/var/lib/jurisguard
CONF=/etc/jurisguard
ENV_FILE="$CONF/jurisguard.env"

[ "$(id -u)" = 0 ] || { echo "Run as root." >&2; exit 1; }
python3 --version | grep -q "Python 3.11" || { echo "Python 3.11 is required (Debian 12)." >&2; exit 1; }
[ -f "$APP/backend/main.py" ] || { echo "Copy the repository to $APP first." >&2; exit 1; }
[ -f "$APP/frontend/dist/index.html" ] || { echo "Upload the built frontend to $APP/frontend/dist first." >&2; exit 1; }

echo "== Packages"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip postgresql caddy ufw \
    libgl1 libglib2.0-0 libgomp1

echo "== Service user and folders"
id jurisguard >/dev/null 2>&1 || useradd --system --home "$DATA" --create-home --shell /usr/sbin/nologin jurisguard
install -d -o jurisguard -g jurisguard -m 750 "$DATA" "$DATA/uploads"
install -d -o root -g jurisguard -m 750 "$CONF"

echo "== Database role and database"
runuser -u postgres -- psql -tAc "select 1 from pg_roles where rolname='jurisguard'" | grep -q 1 \
    || runuser -u postgres -- psql -c "create role jurisguard login"
runuser -u postgres -- psql -tAc "select 1 from pg_database where datname='jurisguard'" | grep -q 1 \
    || runuser -u postgres -- createdb -O jurisguard jurisguard

echo "== Python environment"
[ -d "$APP/.venv" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install --upgrade pip
"$APP/.venv/bin/pip" install -r "$APP/backend/requirements.txt"

if [ ! -f "$ENV_FILE" ]; then
    echo "== Writing $ENV_FILE with generated secrets"
    gen() { "$APP/.venv/bin/python" -c "$1"; }
    DB_PASS="$(gen 'import secrets; print(secrets.token_urlsafe(24))')"
    runuser -u postgres -- psql -c "alter role jurisguard with password '$DB_PASS'"
    umask 027
    cat > "$ENV_FILE" <<EOF
DATABASE_URL=postgresql+psycopg2://jurisguard:${DB_PASS}@127.0.0.1:5432/jurisguard
SECRET_KEY=$(gen 'import secrets; print(secrets.token_urlsafe(48))')
DOCUMENT_ENCRYPTION_KEY=$(gen 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
REQUIRE_DOCUMENT_ENCRYPTION=true
ADMIN_BOOTSTRAP_KEY=$(gen 'import secrets; print(secrets.token_urlsafe(40))')
FRONTEND_ORIGIN=https://${DOMAIN}
UPLOAD_DIR=${DATA}/uploads
PADDLEOCR_MODEL_PROFILE=mobile
REQUIRE_MFA=false
EOF
    umask 022
    chown root:jurisguard "$ENV_FILE"
    chmod 640 "$ENV_FILE"
fi

echo "== OCR models (one-time download; the running app never downloads)"
runuser -u jurisguard -- env HOME="$DATA" "$APP/.venv/bin/python" - <<'PY'
from paddleocr import PaddleOCR
PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det",
          text_recognition_model_name="en_PP-OCRv5_mobile_rec",
          use_doc_orientation_classify=False, use_doc_unwarping=False,
          use_textline_orientation=False)
print("OCR models ready")
PY

echo "== Services"
chmod -R a+rX "$APP/frontend/dist"
install -m 644 "$APP/deploy/jurisguard-api.service" /etc/systemd/system/jurisguard-api.service
sed "s/__DOMAIN__/${DOMAIN}/" "$APP/deploy/Caddyfile" > /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable --now jurisguard-api
systemctl reload caddy || systemctl restart caddy

echo "== Firewall (SSH, HTTP, HTTPS only)"
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo
echo "Done. Check: systemctl status jurisguard-api caddy"
echo "First administrator: the register page has no bootstrap-key field, so call the API once (see deploy/README.md, step 5)."
echo "Read the key with: grep ADMIN_BOOTSTRAP_KEY $ENV_FILE"

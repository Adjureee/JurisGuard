#!/usr/bin/env bash
# Run from the VM, as the lozada user, once nginx/postgresql/python3-venv/ufw are
# installed and backend/ + frontend/dist have been copied to ~/jurisguard/.
# Usage: bash ~/jurisguard/deploy_staging/setup_remaining.sh
#
# Idempotent where practical: safe to re-run after fixing a failed step.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(dirname "$SCRIPT_DIR")"
ENV_FILE="$APP_DIR/.env"

echo "== Python venv and dependencies"
[ -d "$APP_DIR/.venv" ] || python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip -q
"$APP_DIR/.venv/bin/pip" install -q -r "$SCRIPT_DIR/requirements-core.txt"

gen() { "$APP_DIR/.venv/bin/python" -c "$1"; }

echo "== PostgreSQL role and database (separate app user, not the postgres superuser)"
ROLE_EXISTS="$(sudo -u postgres psql -tAc "select 1 from pg_roles where rolname='jurisguard_app'")"
if [ -f "$ENV_FILE" ]; then
    # Reuse the password already recorded in the env file from a previous run.
    DB_PASS="$(grep '^DATABASE_URL=' "$ENV_FILE" | sed -E 's#^DATABASE_URL=postgresql\+psycopg2://jurisguard_app:([^@]+)@.*#\1#')"
else
    DB_PASS="$(gen 'import secrets; print(secrets.token_urlsafe(24))')"
fi
if [ "$ROLE_EXISTS" = "1" ]; then
    sudo -u postgres psql -c "alter role jurisguard_app with password '${DB_PASS}'" > /dev/null
else
    sudo -u postgres psql -c "create role jurisguard_app login password '${DB_PASS}'" > /dev/null
fi
sudo -u postgres psql -tAc "select 1 from pg_database where datname='jurisguard'" | grep -q 1 \
    || sudo -u postgres createdb -O jurisguard_app jurisguard

echo "== Environment file"
if [ ! -f "$ENV_FILE" ]; then
    umask 077
    cat > "$ENV_FILE" <<EOF
DATABASE_URL=postgresql+psycopg2://jurisguard_app:${DB_PASS}@127.0.0.1:5432/jurisguard
SECRET_KEY=$(gen 'import secrets; print(secrets.token_urlsafe(48))')
ADMIN_BOOTSTRAP_KEY=$(gen 'import secrets; print(secrets.token_urlsafe(40))')
FRONTEND_ORIGIN=http://192.168.56.10
UPLOAD_DIR=${APP_DIR}/uploads
EOF
    chmod 600 "$ENV_FILE"
    echo "wrote $ENV_FILE"
else
    echo "$ENV_FILE already exists; leaving its contents as is"
fi
mkdir -p "$APP_DIR/uploads"

echo "== systemd service"
sudo cp "$SCRIPT_DIR/jurisguard-api.service" /etc/systemd/system/jurisguard-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now jurisguard-api
sleep 2
sudo systemctl --no-pager --full status jurisguard-api | head -8

echo "== Nginx site"
sudo cp "$SCRIPT_DIR/nginx-jurisguard.conf" /etc/nginx/sites-available/jurisguard
sudo ln -sf /etc/nginx/sites-available/jurisguard /etc/nginx/sites-enabled/jurisguard
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx

echo "== Firewall (OpenSSH + Nginx HTTP only)"
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx HTTP'
sudo ufw --force enable
sudo ufw status verbose

echo
echo "Done. Check: curl -s http://127.0.0.1/health"
echo "First administrator: open http://192.168.56.10/register and use the ADMIN_BOOTSTRAP_KEY from $ENV_FILE"
echo "Read it with: grep ADMIN_BOOTSTRAP_KEY $ENV_FILE"

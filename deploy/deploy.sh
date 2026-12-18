#!/usr/bin/env bash
# Actualización manual de Nexo Retail en el VPS (lo mismo que hace el panel Actualizaciones del Hub).
# Uso: sudo -u deploy /opt/corexit/retail/app/deploy/deploy.sh   (solo con orden de Franco)
set -euo pipefail
APP=/opt/corexit/retail/app
PY=/opt/corexit/retail/venv/bin/python
cd "$APP"
git fetch origin main
git merge --ff-only origin/main
/opt/corexit/retail/venv/bin/pip install -q -r requirements.txt
set -a; source /opt/corexit/retail/.env; set +a
"$PY" manage.py migrate_schemas --noinput
"$PY" manage.py collectstatic --noinput
"$PY" manage.py check_production || { echo "check_production falló: no se reinicia"; exit 1; }
sudo systemctl restart corexit-retail
sleep 3
curl -fsS "http://${NEXO_BIND:-127.0.0.1:8002}/healthz/" -H 'Host: rtlapi.corexit.tech' && echo " — Nexo Retail OK"

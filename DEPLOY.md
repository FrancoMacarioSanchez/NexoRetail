# Deploy de Nexo Retail

Producción: VPS de CoreX, servicio systemd `corexit-retail`, código en `/opt/corexit/retail/app`,
entorno en `/opt/corexit/retail/venv`, variables en `/opt/corexit/retail/.env`.
API del Hub en `https://rtlapi.corexit.tech/corex/v1/`; cada corralón en `https://rtl<nombre>.corexit.tech/`.

Ningún deploy sin orden escrita de Franco.

## Archivos

| Archivo | Para qué |
|---|---|
| `deploy/env.ejemplo` | Todas las variables del `.env` (sin valores). |
| `deploy/gunicorn.conf.py` | Workers, `timeout 120` (Jarvis), logs a journald. Puerto en `NEXO_BIND` (default `127.0.0.1:8002`). |
| `deploy/systemd/corexit-retail.service` | Unidad del servicio. |
| `deploy/systemd/corexit-retail-backup.{service,timer}` | Backup diario 03:30 con `deploy/backup.sh` (14 días). |
| `deploy/systemd/corexit-retail-metricas.{service,timer}` | Push horario de métricas al Hub (complementa el pull). |
| `deploy/nginx/nexoretail.conf` | `rtlapi` + `rtl*.corexit.tech`, estáticos, `X-Real-IP` y `X-Forwarded-Proto`. |
| `deploy/deploy.sh` | Actualización manual (fetch, pip, `migrate_schemas`, `collectstatic`, `check_production`, restart, healthz). |
| `core/management/commands/check_production.py` | `python manage.py check_production [--ping]`: falla si algo no está listo. |

## Primera vez después de este cambio (VPS que ya corre)

El servicio ya existe. Antes de reiniciar con la versión nueva:

1. Comparar la unidad actual con la del repo: `systemctl cat corexit-retail`. Anotar el puerto al que apunta Nginx
   y ponerlo en `NEXO_BIND` del `.env` si no es `127.0.0.1:8002`.
2. Agregar al `.env` lo nuevo de `deploy/env.ejemplo`: `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`. Sin ellos se usan
   `.corexit.tech,localhost,127.0.0.1` y `https://*.corexit.tech`, que cubren todo lo de CoreX. Si algún corralón
   usa un dominio propio, sumarlo a las dos.
3. `SECRET_KEY` ahora es obligatoria con `DEBUG=False` (antes podía quedar vacía).
4. Nginx tiene que mandar `X-Real-IP` y `X-Forwarded-Proto` (ver `deploy/nginx/nexoretail.conf`).
5. `python manage.py check_production --ping`. Si marca usuarios con contraseña de fábrica (`admin/admin1234` del viejo
   `init_db.py`), cambiarla o borrarlos antes de seguir.
6. Instalar los timers: copiar `deploy/systemd/*.timer` y sus `.service` a `/etc/systemd/system/`,
   `systemctl daemon-reload && systemctl enable --now corexit-retail-backup.timer corexit-retail-metricas.timer`.
   Si ya hay un cron de `corex_push_metricas`, quitarlo para no duplicar.
7. Copiar los backups fuera del VPS (`/opt/corexit/backups/retail`).

## Actualizaciones

Desde el Hub (Actualizaciones, rama `main`) o con `deploy/deploy.sh`. Las dos corren `migrate_schemas` (todos los
corralones) y `collectstatic`. Salud: `https://rtlapi.corexit.tech/healthz/` (también responde en cada corralón).

## Instalación desde cero

```bash
sudo -u deploy git clone https://github.com/FrancoMacarioSanchez/NexoRetail /opt/corexit/retail/app
python3 -m venv /opt/corexit/retail/venv && /opt/corexit/retail/venv/bin/pip install -r /opt/corexit/retail/app/requirements.txt
cp /opt/corexit/retail/app/deploy/env.ejemplo /opt/corexit/retail/.env   # completar
cd /opt/corexit/retail/app && set -a && . ../.env && set +a
../venv/bin/python manage.py migrate_schemas --shared
../venv/bin/python manage.py nexo_dominio_publico rtlapi.corexit.tech
../venv/bin/python manage.py createsuperuser          # admin global (schema public), contraseña fuerte
../venv/bin/python manage.py collectstatic --noinput
../venv/bin/python manage.py check_production --ping
```

Después: unidad systemd, Nginx + certificado, timers y, en el Hub, `corex_setup nexoretail` (ver `HUB_INTEGRATION.md`).
Los corralones los crea el Hub al vender el plan; el administrador recibe un link para elegir su contraseña.

## Restaurar un backup

```bash
pg_restore -h localhost -U <usuario> -d <base> --clean --if-exists /opt/corexit/backups/retail/db-AAAAMMDD-HHMM.dump
```

## Tests

```bash
python manage.py test      # necesita PostgreSQL; corre dentro de un corralón de prueba (NexoRetail/test_runner.py)
```

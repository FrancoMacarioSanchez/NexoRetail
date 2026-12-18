# Sesión: dejar Nexo Retail listo para producción

Fecha: 2026-12-18. Rama `Claude` (sobre `main` b678396).

## Auditoría (estado real)
Ya estaba en `main`: Aidy fuera, previsualizador de obra, calculadora pública sin precios, informes, Jarvis,
API del Hub (`corex_agent`) y landing en el Hub. Faltaba lo de producción:

- `ALLOWED_HOSTS = ['*']`, sin cookies seguras, sin HSTS, `SECRET_KEY` podía quedar vacía.
- `/api/recursos-humanos/empleados/` abierta sin login (DRF sin permiso por defecto).
- `init_db.py` (lo corría el Dockerfile) creaba `admin / admin1234` y un dominio de Render.
- El límite por IP de la calculadora pública se salteaba con `X-Forwarded-For` y se contaba por worker.
- `db.sqlite3` y `__pycache__` en git, sin `.gitignore`.
- 24 de 47 tests fallaban: corrían en `public`, donde no están las tablas de los corralones.
- Sin documentación de deploy, sin backups, sin healthcheck, sin chequeo previo.

## Qué se hizo
- Settings de producción: hosts y CSRF por variable (default `*.corexit.tech`), cookies `Secure`, HSTS, `nosniff`,
  `X-Frame-Options: DENY`, `SECRET_KEY` obligatoria, DRF con `IsAuthenticated` por defecto, caché en disco compartida
  entre workers, logs a journald.
- `/healthz/` (sin login, prueba la base) en el dominio público y en cada corralón.
- IP real desde `X-Real-IP` (o el último valor de `X-Forwarded-For`).
- `check_production [--ping]`: variables, Hub, Jarvis, SMTP, estáticos, tenant público y usuarios con contraseña de fábrica.
- `deploy/`: gunicorn, systemd (servicio, backup diario, métricas horarias), Nginx, `backup.sh`, `deploy.sh`, `env.ejemplo`.
- Se borró `init_db.py`; el Dockerfile ya no crea usuarios y corre como usuario sin privilegios.
- Tests dentro de un corralón de prueba (`NexoRetail/test_runner.py`) + tests de seguridad: 54/54 OK.
- `README.md`, `DEPLOY.md`.
- Probado en modo producción con gunicorn: alta de corralón por la API del Hub, login con CSRF detrás de https y
  todas las pantallas en 200.

## Decisiones
- `SECURE_SSL_REDIRECT` queda apagado por defecto: Nginx redirige; si Nginx no manda `X-Forwarded-Proto`, Django entraría en bucle.
- Puerto por `NEXO_BIND` (default `127.0.0.1:8002`) porque no se ve el del VPS desde acá.

## Qué falta
- Franco: aprobar el merge de `Claude` a `main` y, antes de reiniciar, seguir "Primera vez" de `DEPLOY.md`
  (puerto, `SECRET_KEY`, Nginx, `check_production`, timers, revisar si existe `admin/admin1234` en el VPS).
- Hub: cobrar la carga inicial de datos como pago único y ofrecer dispositivos (decisión de Franco 2026-12, sin precio).
- Copia de los backups fuera del VPS.

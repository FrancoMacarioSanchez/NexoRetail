# Nexo Retail ⇄ CoreX Hub

Deploy y variables: [DEPLOY.md](DEPLOY.md).

Nexo Retail usa el agente del Hub (`corex_agent`, copiado de `sdk/corex_agent` del repo del Hub) y cumple el contrato `docs/API_SAAS.md`.

## Cómo funciona

| Qué | Dónde |
|---|---|
| API que llama el Hub | `https://<dominio público>/corex/v1/` (schema `public`, `NexoRetail/urls_public.py`) |
| Alta de corralón | `customers.corex.crear_tenant`: schema `rtl<nombre>`, dominio `rtl<nombre>.corexit.tech`, medios de pago básicos. Las mezclas de obra las carga la migración. |
| Administrador | `customers.corex.crear_admin`: superusuario sin contraseña + link de un solo uso `/cuenta/definir/<uid>/<token>/`. Si hay SMTP se manda por mail; si no, el link vuelve al Hub en `link_invitacion`. |
| Acceso del dueño | `customers/hub_api.py`: `POST tenants/<schema>/reenviar-invitacion/` y `.../blanquear-usuario/` (Panel dev → Tenants del Hub). Si el mail no sale, vuelven `link` y `detalle`. |
| Suspensión | `corex_agent.middleware.TenantSuspendidoMiddleware` (pantalla 402) + `Client.activo` sincronizado. |
| Métricas diarias | `customers.corex.recolectar` (ver claves abajo). Pull del Hub y/o push con `corex_push_metricas`. |
| Resto del dominio público | Redirige a la landing `NEXO_LANDING_URL` (https://corexit.tech/nexoretail/). |

Métricas: `ventas_cantidad`, `ventas_monto`, `comprobantes_arca`, `presupuestos`, `presupuestos_monto`, `solicitudes_web`, `envios_entregados` (contadores) y `productos`, `productos_obra`, `clientes`, `usuarios` (niveles). Son las mismas que define `corex_setup nexoretail` en el Hub.

Los planes son informativos: Nexo Retail no aplica límites por plan (no hay `COREX_ON_PLAN`).

## Variables (`/opt/corexit/retail/.env`)

```
COREX_AGENT_TOKEN=<token largo al azar; el mismo va en --api-token del Hub>
COREX_HUB_URL=https://corexit.tech
COREX_HUB_INGEST_TOKEN=<lo imprime corex_setup en el Hub>
# Opcionales
NEXO_TENANT_PREFIX=rtl
NEXO_TENANT_DOMAIN_BASE=corexit.tech
NEXO_LANDING_URL=https://corexit.tech/nexoretail/
# Correo: sin esto las invitaciones no salen (probar con: python manage.py probar_email tu@mail.com)
EMAIL_HOST=mail.corexit.tech  EMAIL_PORT=587  EMAIL_HOST_USER=  EMAIL_HOST_PASSWORD=  DEFAULT_FROM_EMAIL=
```

## Puesta en marcha

En Nexo Retail:

```bash
python manage.py migrate_schemas --shared          # tabla corex_agent_estadotenant
python manage.py nexo_dominio_publico rtl.corexit.tech
sudo systemctl restart corexit-retail
curl -H "Authorization: Bearer $COREX_AGENT_TOKEN" https://rtl.corexit.tech/corex/v1/health/
```

En el Hub:

```bash
python manage.py corex_setup nexoretail --api-url https://rtl.corexit.tech/corex/v1/ --api-token <COREX_AGENT_TOKEN>
python manage.py seed_planes_nexoretail             # plan «Corralón»; el precio se carga en el admin
```

Cron de Nexo Retail (opcional, complementa el pull del Hub):

```
# Preferible: deploy/systemd/corexit-retail-metricas.timer (ver DEPLOY.md)
15 * * * * cd /opt/corexit/retail/app && ../venv/bin/python manage.py corex_push_metricas --dias 2
```

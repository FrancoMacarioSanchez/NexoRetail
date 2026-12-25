# Nexo Retail

Sistema de CoreX para corralones y mayoristas de materiales de construcción. Django + django-tenants: un schema de
PostgreSQL por corralón (`rtl<nombre>.corexit.tech`), alta, cobro y suspensión desde el CoreX Hub.

Módulos: presupuestos y ventas (con factura ARCA vía FacturAR), clientes, stock, proveedores e ingreso de mercadería
(lectura de facturas con Jarvis), envíos con vehículos y choferes, previsualizador de obra que calcula materiales,
calculadora pública para clientes (sin precios), compras a proveedores (pedidos, recepción y reposición), informes de gestión y Jarvis, el asistente que arma
presupuestos y compras, calcula obras y lee facturas desde el chat.

| Doc | Qué |
|---|---|
| [DEPLOY.md](DEPLOY.md) | Producción, variables, backups, actualizaciones. |
| [HUB_INTEGRATION.md](HUB_INTEGRATION.md) | Contrato con el Hub (alta de corralones, métricas, suspensión). |
| [JARVIS.md](JARVIS.md) | Asistente e IA. |
| [construccion/README.md](construccion/README.md) | Cálculo de materiales. |
| [docs/](docs/) | Resúmenes de cada sesión de trabajo. |

## Desarrollo

```bash
docker compose up -d db            # PostgreSQL en el puerto 5433
python -m venv venv && venv/bin/pip install -r requirements.txt
cp deploy/env.ejemplo .env         # DEBUG=True, DB_PORT=5433
python manage.py migrate_schemas --shared
python manage.py nexo_dominio_publico localhost
python manage.py test
```

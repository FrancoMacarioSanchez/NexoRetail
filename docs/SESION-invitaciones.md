# Sesión: mails de invitación (2026-12-21)

Pedido de Franco: los mails de invitación de Nexo Retail no funcionan; corregir y mergear.

## Qué se encontró
- «Reenviar invitación al dueño» y «Blanquear contraseña del dueño» (Panel dev → Tenants del Hub) llaman a
  `reenviar-invitacion/` y `blanquear-usuario/`, que Nexo Retail no tenía: el Hub recibía 404.
- En el alta, sin `EMAIL_HOST` el mail no salía y la respuesta no decía por qué. Según la memoria del 2026-12-18,
  `EMAIL_HOST` faltaba en el `.env` del VPS.
- La configuración de correo no era la común de CoreX: sin SSL para el puerto 465, sin timeout, sin soporte para el
  servidor de correo local y con otro remitente (`no-reply@` en vez de `no-responder@corexit.tech`).

## Qué se hizo
- `customers/hub_api.py`: las dos rutas, con el contrato común (`{ok, enviado, usuario, link?}` + `detalle` con el motivo).
- `customers/corex.py`: `enviar_invitacion(tenant, usuario, motivo)` para alta, reenvío y blanqueo. Si el mail no sale,
  vuelve el link y el motivo (en el alta, en `advertencias`).
- `core/correo_config.py`, `core/correo_saliente.py` y `python manage.py probar_email tu@mail.com`: los mismos de
  GestionAR, EntrenAR y el Hub.
- `customers/test_invitaciones.py`. 62 tests OK y envío probado contra un SMTP local con STARTTLS y usuario.

## Qué falta
- Deploy (orden escrita de Franco). No hay migraciones.
- En `/opt/corexit/retail/.env`: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` (ver
  `deploy/env.ejemplo`), reiniciar `corexit-retail` y correr `probar_email`. Sin eso los mails siguen sin salir.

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

## Deploy (2026-12-21)
- main 7baacbb en el VPS; backup previo `db-20261221-2109.dump`. Sin migraciones.
- `.env` de Nexo Retail con `EMAIL_*` de la casilla de GestionAR; `probar_email` aceptado por el servidor.
- Había archivos de root en `app/.git` que impedían `git fetch` como `deploy` (también desde Actualizaciones): se pasaron a `deploy`.

## Qué falta
- Probar «Reenviar invitación» con un corralón cuya casilla se pueda revisar.
- `corexit-retail-metricas` ya fallaba antes del deploy (revisar variables `COREX_*` del `.env`).

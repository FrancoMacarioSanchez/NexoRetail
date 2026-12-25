# Sesión: seguridad e intentos de ingreso (2026-12-25)

Pedido de Franco: «Quiero que revises la seguridad de los sistemas, agregues limites de intento de login». Rama `Claude`.

## Límite de intentos de ingreso
`core/limite_ingreso.py` es el primer backend de `AUTHENTICATION_BACKENDS`, así que cubre el login de cada comercio y el admin.

| Se cuenta por | Fallos | Bloqueo |
|---|---|---|
| Usuario y conexión | 5 | 15 minutos |
| Conexión (cualquier usuario) | 30 | 15 minutos |
| Usuario (desde cualquier conexión) | 50 | 15 minutos |

- Entrar bien vuelve a cero la cuenta de ese usuario en esa conexión. Las sesiones ya abiertas no se cortan.
- Los contadores están en la caché `ingresos`, en la subcarpeta `ingresos` de la caché del sistema, compartida por todos los workers. Si esa carpeta no se puede escribir, cuenta en la memoria de cada proceso y lo deja en el log: nunca impide entrar.
- La IP sale de `HTTP_X_REAL_IP` solo si el pedido llega desde el nginx local.
- Para desbloquear a alguien antes de tiempo: borrar los archivos de esa carpeta.

## Otros cambios
- Un vendedor podía hacerse administrador desde la API de empleados. Ahora solo un ADMIN puede modificarla; el resto la lee.
- XSS guardado: el nombre de un producto o medio de pago podía ejecutar código en la pantalla de venta. `core/json_script.py` lo escapa.
- Librerías con fallas conocidas actualizadas (Django 6.1.4 y otras). Queda CVE-2026-137940 de pillow, sin arreglo publicado.

## Pruebas
72 tests OK.

## Falta
- Las pantallas no controlan el rol: cualquier empleado con usuario abre gerencia e informes. Franco tiene que definir qué ve cada rol.
- Merge a `main` y deploy, con orden de Franco.

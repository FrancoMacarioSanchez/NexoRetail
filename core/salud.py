"""Chequeo de salud para Nginx, el monitoreo y el panel de Actualizaciones del Hub (sin login)."""
from django.db import connection
from django.http import JsonResponse


def healthz(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        return JsonResponse({'ok': True})
    except Exception:  # noqa: BLE001 - cualquier falla de la base es "no sano"
        return JsonResponse({'ok': False}, status=503)

"""Cliente de Jarvis, el asistente común de los sistemas CoreX (servicio aparte en el VPS)."""
import json

import requests
from django.conf import settings
from django.db import connection


class JarvisError(Exception):
    pass


def interpretar(skill, usuario, mensaje="", archivo=None, contexto=None):
    """Pide a Jarvis que interprete un texto o un archivo (UploadedFile). Devuelve el JSON del resultado.

    `contexto` (dict) es lo que el modelo necesita saber para responder: acciones, charla anterior, borrador abierto.

    Cada llamada exitosa consume 1 token de Jarvis para este corralón (schema actual).
    """
    datos = {"skill": skill, "tenant": connection.schema_name, "usuario": str(usuario), "mensaje": mensaje}
    if contexto is not None:
        datos["contexto"] = json.dumps(contexto, ensure_ascii=False, default=str, separators=(",", ":"))
    try:
        r = requests.post(
            f"{settings.JARVIS_URL}/api/v1/jarvis/interpretar/",
            headers={"X-Api-Key": settings.JARVIS_API_KEY},
            data=datos,
            files={"archivo": (archivo.name, archivo.read(), archivo.content_type)} if archivo else None,
            timeout=100,
        )
        cuerpo = r.json()
    except (requests.RequestException, ValueError) as e:
        raise JarvisError("Jarvis no está disponible en este momento.") from e
    if r.status_code != 200:
        raise JarvisError(cuerpo.get("detalle") or "Jarvis no pudo procesar el pedido.")
    return cuerpo["resultado"]

"""JSON para escribir dentro de un <script> de una plantilla."""
import json

_ESCAPES = {ord('<'): '\\u003c', ord('>'): '\\u003e', ord('&'): '\\u0026'}


def json_para_script(datos):
    """json.dumps no escapa `</script>`: un nombre de producto o una descripción podía cortar el script y meter código."""
    return json.dumps(datos).translate(_ESCAPES)

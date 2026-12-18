# Imagen para desarrollo o un despliegue con contenedores. En el VPS de CoreX se usa systemd (ver DEPLOY.md).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app/
RUN useradd --create-home nexo && chown -R nexo /app
USER nexo

# Migraciones de todos los schemas, estáticos y gunicorn. El usuario administrador lo crea el Hub
# (o a mano con "python manage.py createsuperuser"): no hay contraseñas de fábrica.
CMD python manage.py migrate_schemas --noinput \
    && python manage.py collectstatic --noinput \
    && NEXO_BIND=0.0.0.0:8000 gunicorn NexoRetail.wsgi:application -c deploy/gunicorn.conf.py

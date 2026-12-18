# Gunicorn de Nexo Retail. Lo usa deploy/systemd/corexit-retail.service.
import multiprocessing
import os

bind = os.getenv('NEXO_BIND', '127.0.0.1:8002')   # el mismo puerto al que apunta Nginx
workers = int(os.getenv('NEXO_WORKERS', min(4, multiprocessing.cpu_count() * 2 + 1)))
timeout = 120          # la lectura de facturas con Jarvis puede tardar más de 30 s
graceful_timeout = 30
max_requests = 1000    # recicla workers para que no crezca la memoria
max_requests_jitter = 100
accesslog = '-'
errorlog = '-'
forwarded_allow_ips = '127.0.0.1'

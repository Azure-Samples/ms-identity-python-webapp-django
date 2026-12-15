"""Run with the reviewed sample's interpreter, not the browser driver's."""
import os
import sys
from wsgiref.simple_server import make_server

from django.core.wsgi import get_wsgi_application

sys.path.append(os.getcwd())
with make_server("127.0.0.1", 5000, get_wsgi_application()) as server:
    # Signal readiness only after this process successfully owns the port.
    print("READY", flush=True)
    server.serve_forever()

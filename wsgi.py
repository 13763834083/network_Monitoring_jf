import os
import platform

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'settings')

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()

if platform.system() == 'Windows':
    from whitenoise import WhiteNoise
    from pathlib import Path
    BASE_DIR = Path(__file__).resolve().parent
    application = WhiteNoise(application, root=BASE_DIR / 'static', prefix='/static/')

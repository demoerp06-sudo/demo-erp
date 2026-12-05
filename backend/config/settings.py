"""SIR MV ERP - Django settings (replaces the Express server). All config via env."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# Load the same root .env the Express server used (simple parser, no extra dep)
for _p in (REPO_ROOT / '.env', BASE_DIR / '.env'):
    if _p.exists():
        for _line in _p.read_text().splitlines():
            _line = _line.strip()
            if _line and not _line.startswith('#') and '=' in _line:
                _k, _v = _line.split('=', 1)
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', os.environ.get('JWT_SECRET', 'sirmv_super_secret_jwt_key_2026'))
JWT_SECRET = os.environ.get('JWT_SECRET', 'sirmv_super_secret_jwt_key_2026')  # same default as Express => existing tokens stay valid
DEBUG = os.environ.get('DJANGO_DEBUG', '0') == '1'
ALLOWED_HOSTS = ['*']
DATABASE_URL = os.environ.get('DATABASE_URL', '')

INSTALLED_APPS = ['corsheaders', 'core']
MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
]
ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {}  # raw SQL through core.db (psycopg pool); no Django ORM tables needed
USE_TZ = True
TIME_ZONE = 'UTC'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

CORS_ALLOW_ALL_ORIGINS = True      # same as express cors({origin:true})
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = ['authorization', 'content-type', 'accept', 'origin', 'x-requested-with']

# express.json({limit:'50mb'})
DATA_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 50 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 100000

UPLOAD_ROOT = Path(os.environ.get('UPLOAD_ROOT', BASE_DIR / 'uploads'))
UPLOAD_DIRS = ['', 'classroom_photos', 'pickup_photos', 'evaluated_papers', 'student_photos', 'student_documents', 'question_papers']
CLIENT_DIST = REPO_ROOT / 'client' / 'dist'
DB_POOL_MAX = int(os.environ.get('DB_POOL_MAX', '10'))

LOGGING = {'version': 1, 'disable_existing_loggers': False,
           'handlers': {'c': {'class': 'logging.StreamHandler'}},
           'root': {'handlers': ['c'], 'level': 'INFO'}}

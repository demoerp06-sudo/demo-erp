import re
from core.http import Router, HttpError
from core.db import query, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
FIELDS = {'collegeName': 80, 'tagline': 40, 'campusName': 60}
LABEL = {'collegeName': 'College name', 'tagline': 'Tagline', 'campusName': 'Campus name'}
MAX_LOGO_CHARS = 400_000
_ready = False


def _ensure():
    global _ready
    if not _ready:
        execute("CREATE TABLE IF NOT EXISTS app_settings (key VARCHAR(64) PRIMARY KEY, value TEXT NOT NULL, updated_at TIMESTAMPTZ DEFAULT NOW())")
        _ready = True


def _read_all():
    _ensure()
    return {r['key'][6:]: r['value'] for r in query("SELECT key, value FROM app_settings WHERE key LIKE 'brand.%'")}


@router.get('/')
def get_branding(req):
    return {'branding': _read_all()}


@router.put('/', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def put_branding(req):
    _ensure()
    body = req.body or {}
    updates = []
    for k, mx in FIELDS.items():
        if body.get(k) is None:
            continue
        v = str(body[k]).strip()
        if not v:
            raise HttpError(400, f'{LABEL[k]} cannot be empty.')
        if len(v) > mx:
            raise HttpError(400, f'Keep it under {mx} characters.')
        updates.append((k, v))
    if body.get('logo') is not None:
        logo = str(body['logo'])
        if logo and not re.fullmatch(r'data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+', logo):
            raise HttpError(400, 'Upload a PNG, JPG or WebP image.')
        if len(logo) > MAX_LOGO_CHARS:
            raise HttpError(400, 'That logo is too large. Use an image under 250 KB.')
        updates.append(('logo', logo))
    for k, v in updates:
        if v == '':
            execute('DELETE FROM app_settings WHERE key = $1', [f'brand.{k}'])
        else:
            execute("INSERT INTO app_settings (key, value, updated_at) VALUES ($1, $2, NOW()) ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = NOW()", [f'brand.{k}', v])
    log_audit(req, 'BRANDING_UPDATED', 'app_settings', 'brand', {'fields': [k for k, _ in updates]})
    return {'success': True, 'branding': _read_all()}

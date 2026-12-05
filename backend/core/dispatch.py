import logging
import mimetypes
from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from .http import HttpError, REGISTRY, Req, json_response

log = logging.getLogger(__name__)


def _health(req):
    return {'status': 'ok', 'institution': 'SIR MV PU COLLEGE',
            'branches': ['Davangere', 'Shivamogga', 'Ballari'],
            'timestamp': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')}


@csrf_exempt
def api_entry(request, rest=None):
    from . import routes  # noqa: F401 (registers routers on first call)
    path = rest or '/'
    if request.method == 'OPTIONS':
        return HttpResponse(status=204)
    try:
        if path.rstrip('/') == '/health' and request.method == 'GET':
            return json_response(_health(None))
        for prefix, router in REGISTRY:
            if not (path == prefix or path.startswith(prefix + '/')):
                continue
            sub = path[len(prefix):] or '/'
            for method, rx, keys, mws, fn in router.routes:
                m = rx.match(sub.rstrip('/') if sub != '/' else '')
                if method != request.method or not m:
                    continue
                req = Req(request, dict(zip(keys, m.groups())))
                for b in router.before:
                    b(req)
                for mw in mws:
                    mw(req)
                out = fn(req)
                if isinstance(out, HttpResponse):
                    return out
                if isinstance(out, tuple):          # (data, status)
                    return json_response(out[0], out[1])
                return json_response(out if out is not None else {})
        return json_response({'error': 'Not found'}, 404)
    except HttpError as e:
        return json_response({'error': e.message, **e.extra}, e.status)
    except Exception as e:  # express: res.status(500).json({error: err.message})
        log.exception('API Error')
        return json_response({'error': str(e) or 'Internal Server Error'}, 500)


def uploads_entry(request, rest):
    p = (settings.UPLOAD_ROOT / rest).resolve()
    if not str(p).startswith(str(settings.UPLOAD_ROOT.resolve())) or not p.is_file():
        raise Http404
    return FileResponse(open(p, 'rb'), content_type=mimetypes.guess_type(str(p))[0] or 'application/octet-stream')


def spa_entry(request, rest=''):
    """Serve built frontend if present (same as index.ts)."""
    dist = settings.CLIENT_DIST
    if request.method == 'GET' and dist.exists():
        p = (dist / rest).resolve()
        if rest and p.is_file() and str(p).startswith(str(dist.resolve())):
            return FileResponse(open(p, 'rb'), content_type=mimetypes.guess_type(str(p))[0] or 'application/octet-stream')
        return FileResponse(open(dist / 'index.html', 'rb'), content_type='text/html')
    raise Http404

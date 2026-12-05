"""Tiny Express-style layer so each route module ports 1:1 from TypeScript.

    router = Router()
    @router.get('/:id', authenticate, require_roles('ADMIN'))
    def handler(req): return {'ok': True}          # dict/list -> res.json
                                                   # raise HttpError(404, 'msg') -> {'error': msg}
Routes match in registration order exactly like Express."""
import datetime as dt
import decimal
import json
import re
import uuid
from django.http import HttpResponse, JsonResponse


class HttpError(Exception):
    def __init__(self, status, message=None, **extra):
        self.status, self.message, self.extra = status, message, extra


def _iso(d):
    return d.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.') + f'{d.microsecond // 1000:03d}Z'


class JsonEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, dt.datetime):
            if o.tzinfo is None:
                o = o.replace(tzinfo=dt.timezone.utc)
            return _iso(o)
        if isinstance(o, dt.date):
            return f'{o.isoformat()}T00:00:00.000Z'   # node-pg: DATE -> Date at 00:00 (UTC server)
        if isinstance(o, dt.time):
            return o.strftime('%H:%M:%S')
        if isinstance(o, (decimal.Decimal, uuid.UUID)):
            return str(o)
        if isinstance(o, (bytes, memoryview)):
            return bytes(o).decode('utf-8', 'replace')
        return super().default(o)


def json_response(data, status=200):
    return HttpResponse(json.dumps(data, cls=JsonEncoder, ensure_ascii=False, separators=(',', ':')),
                        status=status, content_type='application/json; charset=utf-8')


class Req:
    """Express-like request: .body .query .params .user .headers .files .file .method .path"""

    def __init__(self, request, params):
        self.raw = request
        self.method = request.method
        self.path = request.path
        self.params = params
        self.user = None
        self.headers = {k[5:].replace('_', '-').lower(): v for k, v in request.META.items() if k.startswith('HTTP_')}
        if 'CONTENT_TYPE' in request.META:
            self.headers['content-type'] = request.META['CONTENT_TYPE']
        self.query = {k: (v[0] if len(v) == 1 else v) for k, v in request.GET.lists()}
        self.files = {k: request.FILES.getlist(k) for k in request.FILES}
        self.file = next(iter(request.FILES.values()), None)
        self._body = None

    @property
    def body(self):
        if self._body is None:
            ct = self.raw.META.get('CONTENT_TYPE', '')
            b = {}
            if 'json' in ct:
                try:
                    b = json.loads(self.raw.body or b'{}') or {}
                except ValueError:
                    raise HttpError(400, 'Invalid JSON body')
            elif ct.startswith(('multipart/', 'application/x-www-form-urlencoded')):
                b = {k: (v[0] if len(v) == 1 else v) for k, v in self.raw.POST.lists()}
            self._body = b
        return self._body

    @property
    def ip(self):
        return self.headers.get('x-forwarded-for') or self.raw.META.get('REMOTE_ADDR', '127.0.0.1')


class Router:
    def __init__(self):
        self.routes = []   # (method, regex, keys, middlewares, handler)
        self.before = []   # router.use(fn): runs before every route of this router

    def use(self, fn):
        self.before.append(fn)
        return fn

    def _add(self, method, path, mws):
        keys = re.findall(r':(\w+)', path)
        rx = re.compile('^' + re.sub(r':\w+', r'([^/]+)', path.rstrip('/') if path != '/' else '') + '/?$')

        def deco(fn):
            self.routes.append((method, rx, keys, mws, fn))
            return fn
        return deco

    def get(self, path, *mws): return self._add('GET', path, mws)
    def post(self, path, *mws): return self._add('POST', path, mws)
    def put(self, path, *mws): return self._add('PUT', path, mws)
    def patch(self, path, *mws): return self._add('PATCH', path, mws)
    def delete(self, path, *mws): return self._add('DELETE', path, mws)


REGISTRY = []   # (prefix, Router) in mount order


def mount(prefix, router):
    REGISTRY.append((prefix.rstrip('/'), router))


def uid(prefix=''):
    return f'{prefix}{uuid.uuid4()}'


def js_num(v):
    """Number(x) for query strings."""
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return None


def today_str():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d')


def now_iso():
    return _iso(dt.datetime.now(dt.timezone.utc))


DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


def day_of_week(date_str):
    """Weekday name for 'YYYY-MM-DD' (Sunday folded to Monday, as the Express code does)."""
    d = dt.date.fromisoformat(str(date_str)[:10])
    n = DAY_NAMES[(d.weekday() + 1) % 7]
    return 'Monday' if n == 'Sunday' else n

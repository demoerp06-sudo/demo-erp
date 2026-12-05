"""Smoke test: hit every GET route (and a few writes) as ADMIN and report 5xx. Usage: DATABASE_URL=... python tests/smoke_all.py"""
import os, sys, re, django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.test import Client
from core.http import REGISTRY
from core import routes  # noqa
from core.auth import generate_token
from core.db import query_one

admin = query_one("SELECT * FROM users WHERE role = 'ADMIN' LIMIT 1")
tok = generate_token({'id': admin['id'], 'username': admin['username'], 'role': 'ADMIN', 'name': admin['name'], 'email': admin.get('email'),
                      'phone': admin.get('phone'), 'branch_id': admin.get('branch_id'), 'avatar_url': None, 'teacher_id': None, 'student_id': None})
c = Client(HTTP_AUTHORIZATION=f'Bearer {tok}')
bad, ok = [], 0
only = sys.argv[1:]
for prefix, r in REGISTRY:
    if only and prefix.strip('/') not in only:
        continue
    for method, rx, keys, mws, fn in r.routes:
        if method != 'GET':
            continue
        path = re.sub(r'\(\[\^/\]\+\)', 'x', rx.pattern.strip('^$').replace('/?', ''))
        url = f'/api{prefix}{path}'
        try:
            resp = c.get(url)
        except Exception as e:
            bad.append((url, 'EXC', str(e)[:150])); continue
        if resp.status_code >= 500:
            bad.append((url, resp.status_code, resp.content[:160].decode()))
        else:
            ok += 1
print(f'ok={ok} 5xx={len(bad)}')
for b in bad:
    print(b)

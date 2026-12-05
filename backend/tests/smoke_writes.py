"""Exercises write paths of the newest routers end-to-end on a scratch DB (creates then removes its own rows)."""
import os, sys, json, django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.test import Client
from core import routes  # noqa
from core.auth import generate_token
from core.db import query_one, query, execute

admin = query_one("SELECT * FROM users WHERE role = 'ADMIN' LIMIT 1")
tok = generate_token({'id': admin['id'], 'username': admin['username'], 'role': 'ADMIN', 'name': admin['name'], 'email': None, 'phone': None,
                      'branch_id': admin.get('branch_id'), 'avatar_url': None, 'teacher_id': None, 'student_id': None})
c = Client(HTTP_AUTHORIZATION=f'Bearer {tok}')


def call(m, url, body=None):
    r = getattr(c, m)(f'/api{url}', data=json.dumps(body) if body is not None else None, content_type='application/json')
    try:
        j = r.json()
    except Exception:
        j = r.content[:200]
    print(f'{m.upper():6} {url[:70]:70} -> {r.status_code} {str(j)[:150]}')
    return r.status_code, j


branch = admin.get('branch_id')
# paper studio store
call('put', '/paper-studio/store/papers/p1', {'title': 'T'})
call('get', '/paper-studio/store/papers')
call('get', '/paper-studio/store/papers/p1')
call('delete', '/paper-studio/store/papers/p1')
call('get', '/paper-studio/db/sources')
call('get', '/paper-studio/wizard/chapters?subject=Physics&klass=11')
call('get', '/paper-studio/tests-bank?db=phy_11&chapter=x&mode=all')
# timetable generator config lifecycle
ay = query_one('SELECT id FROM academic_years LIMIT 1')
if not ay:
    execute("INSERT INTO academic_years (id, name, is_current) VALUES ('ay-t','2026-27',1)")
    ay = {'id': 'ay-t'}
s, j = call('post', '/timetable-generator/configs', {'academic_year_id': ay['id'], 'name': 'T cfg', 'working_days': ['Monday', 'Tuesday'],
                                                     'college_start_time': '09:00', 'college_end_time': '12:00', 'period_duration_minutes': 60,
                                                     'breaks': [{'after_period': 2}]})
cid = j.get('id')
call('get', f'/timetable-generator/configs/{cid}')
call('get', f'/timetable-generator/configs/{cid}/periods-preview')
call('put', f'/timetable-generator/configs/{cid}', {'name': 'T cfg2'})
call('put', f'/timetable-generator/configs/{cid}/requirements', {'requirements': []})
call('post', f'/timetable-generator/configs/{cid}/generate', {})
call('get', f'/timetable-generator/configs/{cid}/suggested-requirements')
call('get', f'/timetable-generator/configs/{cid}/suggested-availability')
call('delete', f'/timetable-generator/configs/{cid}')
# exam management
call('get', '/exam-management/rooms')
s, j = call('post', '/exam-management/rooms', {'room_number': 'ZZ-1', 'floor': 9, 'benches': 10, 'seats_per_bench': 2})
rid = j.get('room_id')
call('put', f'/exam-management/rooms/{rid}/config', {'benches': 12})
call('get', '/exam-management/dashboard')
call('get', '/exam-management/exams')
call('get', '/exam-management/invigilator-requests')
call('get', '/exam-management/my-duties')
call('post', '/exam-management/invigilation-scan', {'token': 'nope'})
if rid:
    execute('DELETE FROM exam_room_configs WHERE room_id = $1', [rid]); execute('DELETE FROM rooms WHERE id = $1', [rid])
# reports
call('get', '/reports/exams')
call('get', '/reports/attendance-summary')
call('get', '/reports/leaderboard')
call('post', '/reports/bulk-generate', {'exam_id': 'x'})

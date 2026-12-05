"""Seeds a tiny college and runs the exam + timetable flows end to end (scratch DB only)."""
import os, sys, json, django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.test import Client
from core import routes  # noqa
from core.auth import generate_token
from core.db import query_one, query, execute

B = 'b1'
cls = query_one('SELECT id FROM classes LIMIT 1')['id']
admin = query_one("SELECT * FROM users WHERE role='ADMIN' LIMIT 1")
def tk(u, role, **kw):
    return generate_token({'id': u['id'], 'username': u['username'], 'role': role, 'name': u['name'], 'email': None, 'phone': None, 'branch_id': B,
                           'avatar_url': None, 'teacher_id': kw.get('teacher_id'), 'student_id': None})
c = Client(HTTP_AUTHORIZATION=f'Bearer {tk(admin, "ADMIN")}')
def call(m, url, body=None, cl=None, show=True):
    r = getattr(cl or c, m)(f'/api{url}', data=json.dumps(body) if body is not None else None, content_type='application/json')
    try: j = r.json()
    except Exception: j = r.content[:200]
    if show: print(f'{m.upper():6} {url[:64]:64} -> {r.status_code} {str(j)[:170]}')
    return r.status_code, j

for t in ('exam_student_allocations','exam_invigilator_assignments','exam_room_allocations','exam_sessions','exam_batches','pu_exams'):
    execute(f'DELETE FROM {t}')
execute('DELETE FROM student_profiles'); execute("DELETE FROM sections")
execute("INSERT INTO batches (id, branch_id, name, code) VALUES ('bt1', $1, 'B', 'B') ON CONFLICT DO NOTHING", [B])
execute("INSERT INTO sections (id, class_id, name) VALUES ('secA', $1, 'A'), ('secB', $1, 'B')", [cls])
execute("INSERT INTO departments (id, branch_id, name, code, hod_user_id) VALUES ('d1', $1, 'Physics', 'PHY', $2) ON CONFLICT (id) DO NOTHING", [B, admin['id']])
execute("INSERT INTO subjects (id, department_id, name, code) VALUES ('sub1','d1','Physics','PHY1') ON CONFLICT DO NOTHING")
for i in range(30):
    execute("""INSERT INTO student_profiles (id, branch_id, register_number, name, parent_name, parent_phone, class_id, section_id, batch_id, gender)
      VALUES ($1,$2,$3,$4,'P','1',$5,$6,'bt1',$7)""", [f'st{i}', B, f'R{i:03d}', f'Student {i}', cls, 'secA' if i < 18 else 'secB', 'MALE' if i % 2 else 'FEMALE'])
for n, fl in (('101', 1), ('102', 1), ('201', 2)):
    call('post', '/exam-management/rooms', {'room_number': n, 'floor': fl, 'benches': 5, 'seats_per_bench': 2}, show=False)
call('get', '/exam-management/rooms')
ay = query_one('SELECT id FROM academic_years LIMIT 1')['id']
s, j = call('post', '/exam-management/exams', {'academic_year_id': ay, 'name': 'Mid', 'pu_level': '1 PU', 'seating_layout': 'USHAPE',
            'batches': [{'class_id': cls, 'section_id': 'secA'}, {'class_id': cls, 'section_id': 'secB'}],
            'sessions': [{'subject_id': 'sub1', 'exam_date': '2026-12-10', 'start_time': '09:00', 'end_time': '12:00', 'reporting_time': '08:30'}]})
eid = j['id']
s, j = call('get', f'/exam-management/exams/{eid}')
sess = j['sessions'][0]['id']
call('get', f'/exam-management/sessions/{sess}/room-options')
call('post', f'/exam-management/sessions/{sess}/allocate-rooms-auto', {})
call('post', f'/exam-management/sessions/{sess}/allocate-seats', {})
s, j = call('get', f'/exam-management/sessions/{sess}/seating', show=False); print('seated rows', len(j['seating']), j['seating'][0]['batch_color'])
call('get', f'/exam-management/sessions/{sess}/summary')
call('post', f'/exam-management/sessions/{sess}/attendance', {'student_id': 'st1', 'status': 'ABSENT'})
call('post', f'/exam-management/sessions/{sess}/attendance/bulk', {'updates': [{'allocation_id': j['seating'][0]['id'], 'status': 'PRESENT'}]})
call('put', f'/exam-management/sessions/{sess}/seats/swap', {'student_id_a': 'st0', 'student_id_b': 'st1'})
call('get', f'/exam-management/exams/{eid}/seating-visualization', show=False)
call('get', f'/exam-management/exams/{eid}/seating-report')
call('post', f'/exam-management/exams/{eid}/mark-ready', {})
# invigilator workflow: teacher + request
execute("INSERT INTO users (id, branch_id, username, password_hash, role, name) VALUES ('tu1',$1,'t1','x','TEACHER','Teach One') ON CONFLICT DO NOTHING", [B])
execute("INSERT INTO teacher_profiles (id, user_id, employee_id, designation, department_id) VALUES ('tp1','tu1','E1','Lecturer','d1') ON CONFLICT DO NOTHING")
execute("INSERT INTO teacher_assignments (id, teacher_id, department_id, subject_id, class_id, section_id, batch_id) VALUES ('ta1','tp1','d1','sub1',$1,'secA','bt1') ON CONFLICT DO NOTHING", [cls])
s, j = call('post', '/exam-management/invigilator-requests', {'exam_session_id': sess, 'department_id': 'd1', 'required_count': 1})
rq = j['id']
call('get', f'/exam-management/invigilator-requests/{rq}/candidates')
call('put', f'/exam-management/invigilator-requests/{rq}/fulfill', {'teacher_ids': ['tp1']})
call('post', f'/exam-management/sessions/{sess}/invigilators/auto', {})
call('get', f'/exam-management/sessions/{sess}/invigilator-options', show=False)
call('get', f'/exam-management/sessions/{sess}/invigilators')
call('get', '/exam-management/dashboard')
# timetable generation
s, j = call('post', '/timetable-generator/configs', {'academic_year_id': ay, 'name': 'Gen', 'working_days': ['Monday','Tuesday','Wednesday'],
            'college_start_time': '09:00', 'college_end_time': '13:00', 'period_duration_minutes': 60, 'use_room_allocation': True})
cid = j['id']
call('put', f'/timetable-generator/configs/{cid}/requirements', {'requirements': [{'subject_id': 'sub1', 'class_id': cls, 'section_id': 'secA', 'periods_per_week': 4}]})
call('put', f'/timetable-generator/configs/{cid}/availability', {'availability': [{'teacher_id': 'tp1', 'available_days': ['Monday','Tuesday','Wednesday'], 'max_hours_per_week': 10}]})
s, j = call('post', f'/timetable-generator/configs/{cid}/generate', {})
did = j['draftId']
call('get', f'/timetable-generator/drafts/{did}/workload')
call('get', f'/timetable-generator/drafts/{did}/conflicts')
call('post', f'/timetable-generator/drafts/{did}/mark-ready', {})
call('post', f'/timetable-generator/drafts/{did}/publish', {})
call('get', '/timetable-generator/all-classes')

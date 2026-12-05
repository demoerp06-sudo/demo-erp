"""Exam Management - port of routes/examManagement.ts (rooms, exams, seating, invigilators, duties)."""
import logging
import math
from core.http import Router, HttpError, uid, today_str
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from services.notify import create_notification
from services.push import send_push_to_user
from services import exam_allocation_engine as eng
from utils.batch_color import get_batch_color, batch_key

log = logging.getLogger(__name__)
router = Router()

_campus_ready = False


@router.use
def _ensure_campus(req):
    global _campus_ready
    if not _campus_ready:
        try:
            execute('ALTER TABLE rooms ADD COLUMN IF NOT EXISTS campus VARCHAR(80)')
            _campus_ready = True
        except Exception as e:
            log.error('rooms.campus migration failed: %s', e)


EXAM = require_roles('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT')
A = (authenticate, EXAM)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool) or (isinstance(v, float) and v.is_integer())


def _num_ok(v):
    try:
        return not math.isnan(float(v))
    except (TypeError, ValueError):
        return False


# ---------------------------------------------------------------------------- rooms
@router.get('/rooms', *A)
def list_rooms(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    rooms = query("""SELECT r.id as room_id, r.room_number, r.floor, r.building, r.campus,
        COALESCE(c.benches, 15) as benches, COALESCE(c.seats_per_bench, 3) as seats_per_bench,
        COALESCE(c.is_available_for_exams, 1) as is_available_for_exams, c.assigned_class_id, c.assigned_section_id,
        ac.name as assigned_class_name, asec.name as assigned_section_name
      FROM rooms r LEFT JOIN exam_room_configs c ON c.room_id = r.id LEFT JOIN classes ac ON ac.id = c.assigned_class_id
      LEFT JOIN sections asec ON asec.id = c.assigned_section_id WHERE r.branch_id = $1 ORDER BY r.floor ASC, r.room_number ASC""", [branch])
    auto = {a['room_id']: a for a in query("""SELECT sec.room_id, sec.class_id, sec.id as section_id, c.name as class_name, sec.name as section_name
      FROM sections sec JOIN classes c ON c.id = sec.class_id WHERE sec.room_id IS NOT NULL AND c.branch_id = $1""", [branch])}
    home = {h['room_id']: h for h in query("""SELECT room_id, class_id, section_id, class_name, section_name FROM (
        SELECT te.room_id, te.class_id, te.section_id, c.name as class_name, sec.name as section_name,
               ROW_NUMBER() OVER (PARTITION BY te.room_id ORDER BY COUNT(*) DESC) as rn
        FROM timetable_entries te JOIN classes c ON c.id = te.class_id JOIN sections sec ON sec.id = te.section_id
        WHERE te.branch_id = $1 GROUP BY te.room_id, te.class_id, te.section_id, c.name, sec.name) ranked WHERE rn = 1""", [branch])}
    out = []
    for r in rooms:
        a, h = auto.get(r['room_id']) or {}, home.get(r['room_id']) or {}
        cid = r['assigned_class_id'] or a.get('class_id') or h.get('class_id') or None
        sid = r['assigned_section_id'] or a.get('section_id') or h.get('section_id') or None
        cname = r['assigned_class_name'] if r['assigned_class_id'] else (a.get('class_name') or h.get('class_name'))
        sname = r['assigned_section_name'] if r['assigned_section_id'] else (a.get('section_name') or h.get('section_name'))
        out.append({**r, 'benches': int(r['benches']), 'seats_per_bench': int(r['seats_per_bench']),
                    'is_available_for_exams': bool(int(r['is_available_for_exams'])),
                    'total_capacity': int(r['benches']) * int(r['seats_per_bench']),
                    'assigned_class_id': cid, 'assigned_section_id': sid, 'home_class_id': cid, 'home_section_id': sid,
                    'home_class_label': f'{cname} - {sname}' if cname and sname else None,
                    'is_assigned': bool(r['assigned_class_id']), 'is_auto_detected': (not r['assigned_class_id']) and bool(a)})
    for r in out:
        if r['is_auto_detected']:
            a = auto[r['room_id']]
            try:
                execute("""INSERT INTO exam_room_configs (room_id, assigned_class_id, assigned_section_id, updated_at) VALUES ($1, $2, $3, CURRENT_TIMESTAMP)
                  ON CONFLICT (room_id) DO UPDATE SET assigned_class_id = COALESCE(exam_room_configs.assigned_class_id, $2),
                  assigned_section_id = COALESCE(exam_room_configs.assigned_section_id, $3), updated_at = CURRENT_TIMESTAMP
                  WHERE exam_room_configs.assigned_class_id IS NULL""", [r['room_id'], a['class_id'], a['section_id']])
            except Exception as e:
                log.error('Auto-store exam room assignment failed: %s', e)
    return {'rooms': out}


@router.post('/rooms', *A)
def create_room(req):
    b = req.body
    rn = b.get('room_number')
    if not rn or f'{rn}'.strip() == '':
        raise HttpError(400, 'room_number is required.')
    fl = b.get('floor')
    if fl is None or not _num_ok(fl):
        raise HttpError(400, 'floor is required and must be a number (use 0 for the ground floor).')
    branch = b.get('branch_id') or req.user['branch_id']
    rn = f'{rn}'.strip()
    if query_one('SELECT id FROM rooms WHERE branch_id = $1 AND floor = $2 AND LOWER(room_number) = LOWER($3)', [branch, int(float(fl)), rn]):
        raise HttpError(409, f"Room {b.get('room_number')} already exists on that floor.")
    benches = b['benches'] if is_int(b.get('benches')) and b['benches'] > 0 else 15
    spb = b['seats_per_bench'] if is_int(b.get('seats_per_bench')) and b['seats_per_bench'] > 0 else 3
    rid = uid('room-')
    bld = b.get('building')
    camp = b.get('campus')
    with transaction() as tx:
        tx.execute('INSERT INTO rooms (id, branch_id, room_number, floor, building, capacity, campus) VALUES ($1,$2,$3,$4,$5,$6,$7)',
                   [rid, branch, rn, int(float(fl)), f'{bld}'.strip() if bld and f'{bld}'.strip() else 'Main Academic Block', int(benches) * int(spb),
                    f'{camp}'.strip()[:80] if camp and f'{camp}'.strip() else None])
        tx.execute('INSERT INTO exam_room_configs (room_id, benches, seats_per_bench, is_available_for_exams) VALUES ($1,$2,$3,$4)',
                   [rid, int(benches), int(spb), 0 if b.get('is_available_for_exams') is False else 1])
    log_audit(req, 'EXAM_ROOM_CREATED', 'rooms', rid, {'room_number': rn, 'floor': fl, 'building': bld, 'benches': benches, 'seats_per_bench': spb})
    return {'success': True, 'room_id': rid, 'message': f'Room {rn} added to floor {fl}.'}, 201


@router.put('/rooms/:roomId/config', *A)
def configure_room(req):
    rid, b = req.params['roomId'], req.body
    if not query_one('SELECT id FROM rooms WHERE id = $1', [rid]):
        raise HttpError(404, 'Room not found.')
    benches, spb, avail = b.get('benches'), b.get('seats_per_bench'), b.get('is_available_for_exams')
    if benches is not None and (not is_int(benches) or benches <= 0):
        raise HttpError(400, 'benches must be a positive integer.')
    if spb is not None and (not is_int(spb) or spb <= 0):
        raise HttpError(400, 'seats_per_bench must be a positive integer.')
    has_c, has_s = 'assigned_class_id' in b, 'assigned_section_id' in b
    cid = (b.get('assigned_class_id') or None) if has_c else None
    sid = (b.get('assigned_section_id') or None) if has_s else None
    if has_s and sid and not cid and not has_c:
        raise HttpError(400, 'A class must be selected before assigning a section.')
    if cid and not query_one('SELECT id FROM classes WHERE id = $1', [cid]):
        raise HttpError(400, 'Selected class was not found.')
    if sid:
        sec = query_one('SELECT id, class_id FROM sections WHERE id = $1', [sid])
        if not sec:
            raise HttpError(400, 'Selected section was not found.')
        if cid and sec['class_id'] != cid:
            raise HttpError(400, 'Selected section does not belong to the selected class.')
    if 'campus' in b:
        c = f"{b.get('campus') or ''}".strip()[:80]
        execute('UPDATE rooms SET campus = $1 WHERE id = $2', [c or None, rid])
    execute("""INSERT INTO exam_room_configs (room_id, benches, seats_per_bench, is_available_for_exams, assigned_class_id, assigned_section_id, updated_at)
      VALUES ($1, COALESCE($2, 15), COALESCE($3, 2), COALESCE($4, 1), $5, $6, CURRENT_TIMESTAMP)
      ON CONFLICT (room_id) DO UPDATE SET benches = COALESCE($2, exam_room_configs.benches),
        seats_per_bench = COALESCE($3, exam_room_configs.seats_per_bench),
        is_available_for_exams = COALESCE($4, exam_room_configs.is_available_for_exams),
        assigned_class_id = CASE WHEN $7 THEN $5 ELSE exam_room_configs.assigned_class_id END,
        assigned_section_id = CASE WHEN $8 THEN $6 ELSE exam_room_configs.assigned_section_id END, updated_at = CURRENT_TIMESTAMP""",
            [rid, benches, spb, None if avail is None else (1 if avail else 0), cid, sid, has_c, has_s])
    log_audit(req, 'EXAM_ROOM_CONFIGURED', 'exam_room_configs', rid,
              {'benches': benches, 'seats_per_bench': spb, 'is_available_for_exams': avail, 'assigned_class_id': cid, 'assigned_section_id': sid})
    return {'success': True, 'message': 'Room exam configuration saved.'}


@router.get('/subjects', *A)
def subjects(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    return {'subjects': query("""SELECT sub.id, sub.name, sub.code, d.name as department_name FROM subjects sub
      JOIN departments d ON d.id = sub.department_id WHERE d.branch_id = $1 ORDER BY sub.name ASC""", [branch])}


@router.get('/academic-years', *A)
def academic_years(req):
    return {'academicYears': query('SELECT * FROM academic_years ORDER BY is_current DESC, name DESC')}


# ---------------------------------------------------------------------------- shared helpers
def load_branch_rooms(branch):
    rows = query("""SELECT r.id as room_id, r.room_number, r.floor, r.campus, COALESCE(c.benches, 15) as benches,
        COALESCE(c.seats_per_bench, 3) as seats_per_bench, COALESCE(c.is_available_for_exams, 1) as is_available_for_exams
      FROM rooms r LEFT JOIN exam_room_configs c ON c.room_id = r.id WHERE r.branch_id = $1""", [branch])
    out = []
    for r in rows:
        d = {'roomId': r['room_id'], 'roomNumber': r['room_number'], 'floor': int(r['floor']), 'benches': int(r['benches']),
             'seatsPerBench': int(r['seats_per_bench']), 'isAvailableForExams': bool(int(r['is_available_for_exams']))}
        if r['campus']:
            d['campus'] = r['campus']
        out.append(d)
    return out


def load_session_batches(exam_id):
    batches = query("""SELECT b.class_id, b.section_id, c.name as class_name, s.name as section_name FROM exam_batches b
      JOIN classes c ON c.id = b.class_id JOIN sections s ON s.id = b.section_id WHERE b.exam_id = $1""", [exam_id])
    out = []
    for b in batches:
        students = query('SELECT id FROM student_profiles WHERE class_id = $1 AND section_id = $2', [b['class_id'], b['section_id']])
        out.append({'classId': b['class_id'], 'sectionId': b['section_id'], 'label': f"{b['class_name']} {b['section_name']}",
                    'studentIds': [s['id'] for s in students]})
    return out


def load_conflicting_room_ids(branch, exam_date, start, end, exclude_session):
    rows = query("""SELECT DISTINCT ra.room_id FROM exam_room_allocations ra JOIN exam_sessions s ON s.id = ra.exam_session_id
      JOIN rooms r ON r.id = ra.room_id WHERE r.branch_id = $1 AND s.exam_date = $2 AND s.id != $3 AND s.start_time < $4 AND s.end_time > $5""",
                 [branch, exam_date, exclude_session, end, start])
    return {r['room_id'] for r in rows}


def priority_room_map(branch, batches):
    m = {}
    for b in batches:
        a = query_one("""SELECT c.room_id FROM exam_room_configs c JOIN rooms r ON r.id = c.room_id
          WHERE r.branch_id = $1 AND c.assigned_class_id = $2 AND c.assigned_section_id = $3 LIMIT 1""", [branch, b['classId'], b['sectionId']])
        if a:
            m[f"{b['classId']}:{b['sectionId']}"] = a['room_id']
            continue
        row = query_one("""SELECT room_id FROM timetable_entries WHERE branch_id = $1 AND class_id = $2 AND section_id = $3
          GROUP BY room_id ORDER BY COUNT(*) DESC LIMIT 1""", [branch, b['classId'], b['sectionId']])
        if row:
            m[f"{b['classId']}:{b['sectionId']}"] = row['room_id']
    return m


# ---------------------------------------------------------------------------- dashboard
@router.get('/dashboard', *A)
def dashboard(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    today = today_str()
    status_counts = query('SELECT status, COUNT(*) as count FROM pu_exams WHERE branch_id = $1 GROUP BY status', [branch])
    upcoming = query_one('SELECT COUNT(DISTINCT e.id) as count FROM pu_exams e JOIN exam_sessions s ON s.exam_id = e.id WHERE e.branch_id = $1 AND s.exam_date > $2', [branch, today])
    active = query_one('SELECT COUNT(DISTINCT e.id) as count FROM pu_exams e JOIN exam_sessions s ON s.exam_id = e.id WHERE e.branch_id = $1 AND s.exam_date = $2', [branch, today])
    reqs = query("""SELECT r.status, COUNT(*) as count FROM exam_invigilator_requests r JOIN exam_sessions s ON s.id = r.exam_session_id
      JOIN pu_exams e ON e.id = s.exam_id WHERE e.branch_id = $1 GROUP BY r.status""", [branch])
    room = query_one("""SELECT COUNT(*) as room_count, COALESCE(SUM(COALESCE(c.benches, 15) * COALESCE(c.seats_per_bench, 3)), 0) as total_capacity
      FROM exam_room_allocations ra JOIN exam_sessions s ON s.id = ra.exam_session_id JOIN pu_exams e ON e.id = s.exam_id
      LEFT JOIN exam_room_configs c ON c.room_id = ra.room_id WHERE e.branch_id = $1""", [branch])
    inv = query_one('SELECT COUNT(*) as count FROM exam_invigilator_assignments ia JOIN exam_sessions s ON s.id = ia.exam_session_id JOIN pu_exams e ON e.id = s.exam_id WHERE e.branch_id = $1', [branch])
    seat = query_one('SELECT COUNT(*) as count FROM exam_student_allocations sa JOIN exam_sessions s ON s.id = sa.exam_session_id JOIN pu_exams e ON e.id = s.exam_id WHERE e.branch_id = $1', [branch])
    dup_seat = query_one("""SELECT COUNT(*) as count FROM (SELECT sa.exam_session_id, sa.room_id, sa.seat_number FROM exam_student_allocations sa
      JOIN exam_sessions s ON s.id = sa.exam_session_id JOIN pu_exams e ON e.id = s.exam_id WHERE e.branch_id = $1
      GROUP BY sa.exam_session_id, sa.room_id, sa.seat_number HAVING COUNT(*) > 1) dup""", [branch])
    dup_stu = query_one("""SELECT COUNT(*) as count FROM (SELECT sa.exam_session_id, sa.student_id FROM exam_student_allocations sa
      JOIN exam_sessions s ON s.id = sa.exam_session_id JOIN pu_exams e ON e.id = s.exam_id WHERE e.branch_id = $1
      GROUP BY sa.exam_session_id, sa.student_id HAVING COUNT(*) > 1) dup""", [branch])
    by_status = {r['status']: int(r['count']) for r in status_counts}
    pending = sum(int(r['count']) for r in reqs if r['status'] in ('PENDING', 'PARTIAL'))
    expected = sum(len(s) for e in query('SELECT id FROM pu_exams WHERE branch_id = $1', [branch]) for b in load_session_batches(e['id']) for s in [b['studentIds']])
    allocated = int((seat or {}).get('count') or 0)
    cap = int(float((room or {}).get('total_capacity') or 0))
    pct = math.floor(allocated / cap * 10000 + 0.5) / 100 if cap > 0 else 0
    return {'upcomingExams': int(upcoming['count'] or 0), 'activeExams': int(active['count'] or 0), 'draftExams': by_status.get('DRAFT', 0),
            'publishedExams': by_status.get('PUBLISHED', 0), 'readyToPublishExams': by_status.get('READY_TO_PUBLISH', 0),
            'pendingHodRequests': pending, 'invigilatorsRequired': int((room or {}).get('room_count') or 0),
            'invigilatorsAssigned': int((inv or {}).get('count') or 0), 'studentsExpected': expected, 'studentsAllocated': allocated,
            'roomUtilizationPercent': int(pct) if float(pct).is_integer() else pct,
            'conflicts': int((dup_seat or {}).get('count') or 0) + int((dup_stu or {}).get('count') or 0)}


# ---------------------------------------------------------------------------- exams
@router.get('/exams', *A)
def list_exams(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    return {'exams': query("""SELECT e.*, ay.name as academic_year_name,
        (SELECT COUNT(*) FROM exam_sessions s WHERE s.exam_id = e.id) as session_count,
        (SELECT COUNT(*) FROM exam_batches b WHERE b.exam_id = e.id) as batch_count
      FROM pu_exams e LEFT JOIN academic_years ay ON ay.id = e.academic_year_id WHERE e.branch_id = $1 ORDER BY e.created_at DESC""", [branch])}


@router.post('/exams', *A)
def create_exam(req):
    try:
        b = req.body
        if not b.get('academic_year_id') or not b.get('name') or not b.get('pu_level') or b['pu_level'] not in ('1 PU', '2 PU'):
            raise HttpError(400, 'academic_year_id, name and a valid pu_level (1 PU / 2 PU) are required.')
        batches, sessions = b.get('batches'), b.get('sessions')
        if not isinstance(batches, list) or not batches:
            raise HttpError(400, 'At least one batch (class + section) must be selected.')
        if not isinstance(sessions, list) or not sessions:
            raise HttpError(400, 'At least one exam session (subject/date/time) is required.')
        branch = b.get('branch_id') or req.user['branch_id']
        eid = uid('exam-')
        with transaction() as tx:
            tx.execute("""INSERT INTO pu_exams (id, branch_id, academic_year_id, name, pu_level, instructions, seating_layout, separate_same_class, status, created_by)
              VALUES ($1,$2,$3,$4,$5,$6,$7,$8,'DRAFT',$9)""",
                       [eid, branch, b['academic_year_id'], b['name'], b['pu_level'], b.get('instructions') or None,
                        'USHAPE' if b.get('seating_layout') == 'USHAPE' else 'ZIGZAG', 0 if b.get('separate_same_class') is False else 1, req.user['id']])
            for x in batches:
                tx.execute('INSERT INTO exam_batches (id, exam_id, class_id, section_id) VALUES ($1,$2,$3,$4)', [uid('exbatch-'), eid, x['class_id'], x['section_id']])
            for s in sessions:
                if not s.get('subject_id') or not s.get('exam_date') or not s.get('start_time') or not s.get('end_time'):
                    raise Exception('Each session requires subject_id, exam_date, start_time and end_time.')
                tx.execute('INSERT INTO exam_sessions (id, exam_id, subject_id, exam_date, start_time, end_time, reporting_time) VALUES ($1,$2,$3,$4,$5,$6,$7)',
                           [uid('exses-'), eid, s['subject_id'], s['exam_date'], s['start_time'], s['end_time'], s.get('reporting_time') or None])
        log_audit(req, 'EXAM_CREATED', 'exams', eid, {'name': b['name'], 'pu_level': b['pu_level'], 'batchCount': len(batches), 'sessionCount': len(sessions)})
        return {'success': True, 'id': eid, 'message': 'Exam created successfully.'}, 201
    except HttpError:
        raise
    except Exception as e:
        return {'error': str(e)}, 400


@router.get('/exams/:id', *A)
def get_exam(req):
    eid = req.params['id']
    exam = query_one('SELECT e.*, ay.name as academic_year_name FROM pu_exams e LEFT JOIN academic_years ay ON ay.id = e.academic_year_id WHERE e.id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    batches = query("""SELECT b.*, c.name as class_name, s.name as section_name,
        (SELECT COUNT(*) FROM student_profiles sp WHERE sp.class_id = b.class_id AND sp.section_id = b.section_id) as student_count,
        (SELECT COUNT(*) FROM student_profiles sp WHERE sp.class_id = b.class_id AND sp.section_id = b.section_id AND sp.gender = 'MALE') as male_count,
        (SELECT COUNT(*) FROM student_profiles sp WHERE sp.class_id = b.class_id AND sp.section_id = b.section_id AND sp.gender = 'FEMALE') as female_count
      FROM exam_batches b JOIN classes c ON c.id = b.class_id JOIN sections s ON s.id = b.section_id WHERE b.exam_id = $1 ORDER BY c.name ASC, s.name ASC""", [eid])
    sessions = query("""SELECT s.*, sub.name as subject_name,
        (SELECT COUNT(*) FROM exam_room_allocations ra WHERE ra.exam_session_id = s.id) as rooms_allocated,
        (SELECT COUNT(*) FROM exam_student_allocations sa WHERE sa.exam_session_id = s.id) as students_allocated
      FROM exam_sessions s JOIN subjects sub ON sub.id = s.subject_id WHERE s.exam_id = $1 ORDER BY s.exam_date ASC, s.start_time ASC""", [eid])
    return {'exam': exam,
            'batches': [{**b, 'student_count': int(b['student_count']), 'male_count': int(b['male_count']), 'female_count': int(b['female_count']),
                         'label': f"{exam['pu_level']} {b['class_name']} {b['section_name']}"} for b in batches],
            'sessions': [{**s, 'rooms_allocated': int(s['rooms_allocated']), 'students_allocated': int(s['students_allocated'])} for s in sessions],
            'totalStudents': sum(int(b['student_count']) for b in batches)}


@router.put('/exams/:id', *A)
def update_exam(req):
    eid, b = req.params['id'], req.body
    exam = query_one('SELECT id, status FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    if exam['status'] == 'PUBLISHED':
        raise HttpError(400, 'Cannot edit a published exam.')
    sep = b.get('separate_same_class')
    execute("""UPDATE pu_exams SET name = COALESCE($1, name), instructions = COALESCE($2, instructions),
        seating_layout = COALESCE($3, seating_layout), separate_same_class = COALESCE($4, separate_same_class) WHERE id = $5""",
            [b.get('name'), b.get('instructions'), b.get('seating_layout'), None if sep is None else (1 if sep else 0), eid])
    log_audit(req, 'EXAM_UPDATED', 'exams', eid, b)
    return {'success': True, 'message': 'Exam updated successfully.'}


@router.delete('/exams/:id', *A)
def delete_exam(req):
    eid = req.params['id']
    exam = query_one('SELECT id, status FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    if exam['status'] == 'PUBLISHED':
        raise HttpError(400, 'Cannot delete a published exam.')
    execute('DELETE FROM pu_exams WHERE id = $1', [eid])
    log_audit(req, 'EXAM_DELETED', 'exams', eid, {})
    return {'success': True, 'message': 'Exam deleted successfully.'}

# ---------------------------------------------------------------------------- room selection
def _session_with_exam(session_id):
    return query_one('SELECT s.*, e.branch_id, e.id as exam_id FROM exam_sessions s JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1', [session_id])


@router.get('/sessions/:sessionId/room-options', *A)
def room_options(req):
    sid = req.params['sessionId']
    session = _session_with_exam(sid)
    if not session:
        raise HttpError(404, 'Exam session not found.')
    batches = load_session_batches(session['exam_id'])
    all_rooms = load_branch_rooms(session['branch_id'])
    pmap = priority_room_map(session['branch_id'], batches)
    conflicting = load_conflicting_room_ids(session['branch_id'], session['exam_date'], session['start_time'], session['end_time'], sid)
    priority_ids = set(pmap.values())
    labels = {f"{b['classId']}:{b['sectionId']}": b['label'] for b in batches}
    rooms = []
    for r in all_rooms:
        keys = [k for k, rid in pmap.items() if rid == r['roomId']]
        rooms.append({**r, 'capacity': eng.room_capacity(r), 'isAvailable': r['isAvailableForExams'] and r['roomId'] not in conflicting,
                      'isPriorityFor': keys, 'priorityLabels': [labels[k] for k in keys if labels.get(k)]})
    return {'priorityRooms': [r for r in rooms if r['roomId'] in priority_ids], 'otherRooms': [r for r in rooms if r['roomId'] not in priority_ids],
            'requiredSeats': sum(len(b['studentIds']) for b in batches)}


def persist_room_allocations(session_id, entries):
    execute('DELETE FROM exam_room_allocations WHERE exam_session_id = $1', [session_id])
    execute('DELETE FROM exam_student_allocations WHERE exam_session_id = $1', [session_id])
    for e in entries:
        execute("""INSERT INTO exam_room_allocations (id, exam_session_id, room_id, is_priority_room, priority_class_id, priority_section_id)
          VALUES ($1,$2,$3,$4,$5,$6)""", [uid('exalloc-'), session_id, e['roomId'], 1 if e.get('isPriorityRoom') else 0,
                                          e.get('priorityClassId') or None, e.get('prioritySectionId') or None])


@router.post('/sessions/:sessionId/allocate-rooms-auto', *A)
def allocate_rooms_auto(req):
    sid = req.params['sessionId']
    session = _session_with_exam(sid)
    if not session:
        raise HttpError(404, 'Exam session not found.')
    batches = load_session_batches(session['exam_id'])
    want = f"{(req.body or {}).get('campus') or ''}".strip()
    all_rooms = [r for r in load_branch_rooms(session['branch_id']) if not want or r.get('campus') == want]
    pmap = priority_room_map(session['branch_id'], batches)
    if want:
        ok = {r['roomId'] for r in all_rooms}
        pmap = {k: v for k, v in pmap.items() if v in ok}
    conflicting = load_conflicting_room_ids(session['branch_id'], session['exam_date'], session['start_time'], session['end_time'], sid)
    result = eng.select_rooms_automatic(batches, pmap, all_rooms, conflicting)
    if result['unallocatedStudents'] > 0:
        return {'error': f"Not enough exam-hall capacity: {result['unallocatedStudents']} student(s) could not be placed in any available room. Add more rooms or mark more rooms available for exams.",
                'result': result}, 400
    persist_room_allocations(sid, result['plan'])
    execute("UPDATE pu_exams SET status = 'ROOMS_SELECTED' WHERE id = $1 AND status = 'DRAFT'", [session['exam_id']])
    log_audit(req, 'EXAM_ROOMS_AUTO_ALLOCATED', 'exam_sessions', sid, {'rooms': len(result['plan']), 'requiredSeats': result['requiredSeats']})
    return {'success': True, **result}


@router.put('/sessions/:sessionId/rooms', *A)
def set_session_rooms(req):
    sid = req.params['sessionId']
    room_ids = req.body.get('room_ids')
    if not isinstance(room_ids, list) or not room_ids:
        raise HttpError(400, 'room_ids must be a non-empty array.')
    session = _session_with_exam(sid)
    if not session:
        raise HttpError(404, 'Exam session not found.')
    by_id = {r['roomId']: r for r in load_branch_rooms(session['branch_id'])}
    conflicting = load_conflicting_room_ids(session['branch_id'], session['exam_date'], session['start_time'], session['end_time'], sid)
    batches = load_session_batches(session['exam_id'])
    priority_ids = set(priority_room_map(session['branch_id'], batches).values())
    for rid in room_ids:
        room = by_id.get(rid)
        if not room:
            raise HttpError(400, f'Room {rid} does not belong to this branch.')
        if not room['isAvailableForExams']:
            raise HttpError(400, f"Room {room['roomNumber']} is not marked available for exams.")
        if rid in conflicting:
            raise HttpError(400, f"Room {room['roomNumber']} is already booked for another exam at this time.")
    required = sum(len(b['studentIds']) for b in batches)
    cap = sum(eng.room_capacity(by_id[r]) for r in room_ids)
    if cap < required:
        raise HttpError(400, f'Selected rooms provide {cap} seats but {required} are required.')
    persist_room_allocations(sid, [{'roomId': r, 'isPriorityRoom': r in priority_ids} for r in room_ids])
    execute("UPDATE pu_exams SET status = 'ROOMS_SELECTED' WHERE id = $1 AND status = 'DRAFT'", [session['exam_id']])
    log_audit(req, 'EXAM_ROOMS_MANUALLY_SELECTED', 'exam_sessions', sid, {'room_ids': room_ids})
    return {'success': True, 'message': 'Rooms assigned to this session.'}


# ---------------------------------------------------------------------------- seat allocation
@router.post('/sessions/:sessionId/allocate-seats', *A)
def allocate_seats(req):
    sid = req.params['sessionId']
    session = query_one("""SELECT s.*, e.id as exam_id, e.separate_same_class, e.seating_layout FROM exam_sessions s
      JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1""", [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    ras = query("""SELECT ra.room_id, ra.priority_class_id, ra.priority_section_id, r.room_number,
        COALESCE(c.benches, 15) as benches, COALESCE(c.seats_per_bench, 3) as seats_per_bench
      FROM exam_room_allocations ra JOIN rooms r ON r.id = ra.room_id LEFT JOIN exam_room_configs c ON c.room_id = ra.room_id
      WHERE ra.exam_session_id = $1 ORDER BY r.floor ASC, r.room_number ASC""", [sid])
    if not ras:
        raise HttpError(400, 'Select exam rooms for this session before allocating seats.')
    batches = load_session_batches(session['exam_id'])
    pending = sorted(({**b, 'studentIds': list(b['studentIds'])} for b in batches), key=lambda b: -len(b['studentIds']))
    layout = 'USHAPE' if session['seating_layout'] == 'USHAPE' else 'ZIGZAG'
    separate = bool(int(session['separate_same_class']))
    all_seats = []
    for room in ras:
        benches, spb = int(room['benches']), int(room['seats_per_bench'])
        if benches * spb - sum(1 for s in all_seats if s['roomId'] == room['room_id']) <= 0:
            continue
        slots = eng.generate_room_seat_slots(benches, spb, layout)
        pk = f"{room['priority_class_id']}:{room['priority_section_id']}" if room['priority_class_id'] else None
        groups = sorted((b for b in pending if b['studentIds']), key=lambda b: 0 if pk == f"{b['classId']}:{b['sectionId']}" else 1)
        out = eng.assign_seats_in_room(slots, groups, separate)
        for s in out['seated']:
            all_seats.append({**s, 'roomId': room['room_id']})
        seated_ids = {s['studentId'] for s in out['seated']}
        for b in pending:
            b['studentIds'] = [i for i in b['studentIds'] if i not in seated_ids]
    still = sum(len(b['studentIds']) for b in pending)
    if still > 0:
        raise HttpError(400, f"{still} student(s) could not be seated — selected rooms don't have enough capacity. Re-run automatic room allocation or add rooms.")
    execute('DELETE FROM exam_student_allocations WHERE exam_session_id = $1', [sid])
    for s in all_seats:
        execute("""INSERT INTO exam_student_allocations (id, exam_session_id, student_id, room_id, class_id, section_id, bench_number, seat_number, row_number)
          VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)""", [uid('exsa-'), sid, s['studentId'], s['roomId'], s['classId'], s['sectionId'], s['bench'], s['seatNumber'], s['row']])
    execute("UPDATE pu_exams SET status = 'STUDENTS_ALLOCATED' WHERE id = $1", [session['exam_id']])
    log_audit(req, 'EXAM_SEATS_ALLOCATED', 'exam_sessions', sid, {'seated': len(all_seats)})
    return {'success': True, 'seated': len(all_seats)}


@router.get('/sessions/:sessionId/seating', authenticate)
def seating(req):
    rows = query("""SELECT sa.*, sp.name as student_name, sp.register_number, r.room_number, r.floor, c.name as class_name, s.name as section_name,
        mu.name as marked_by_name FROM exam_student_allocations sa JOIN student_profiles sp ON sp.id = sa.student_id
      JOIN rooms r ON r.id = sa.room_id JOIN classes c ON c.id = sa.class_id JOIN sections s ON s.id = sa.section_id
      LEFT JOIN teacher_profiles mtp ON mtp.id = sa.marked_by LEFT JOIN users mu ON mu.id = mtp.user_id
      WHERE sa.exam_session_id = $1 ORDER BY r.floor ASC, r.room_number ASC, sa.seat_number ASC""", [req.params['sessionId']])
    return {'seating': [{**r, 'batch_color': get_batch_color(batch_key(r['class_id'], r['section_id']))} for r in rows]}


# ---------------------------------------------------------------------------- attendance
def authorize_marker(req, session_id, room_id):
    role = req.user['role']
    if role in ('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT'):
        tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        return {'ok': True, 'markedByTeacherId': tp['id'] if tp else None}
    if role in ('TEACHER', 'HOD'):
        tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        if not tp:
            return {'ok': False, 'status': 403, 'error': 'Teacher profile not found.'}
        if not query_one('SELECT id FROM exam_invigilator_assignments WHERE exam_session_id = $1 AND room_id = $2 AND teacher_id = $3', [session_id, room_id, tp['id']]):
            return {'ok': False, 'status': 403, 'error': 'You are not the assigned invigilator for this room and session.'}
        return {'ok': True, 'markedByTeacherId': tp['id']}
    return {'ok': False, 'status': 403, 'error': 'You are not permitted to mark attendance for this exam.'}


@router.post('/sessions/:sessionId/attendance', authenticate)
def mark_attendance(req):
    sid, b = req.params['sessionId'], req.body
    status = b.get('status')
    if status not in ('PRESENT', 'ABSENT'):
        raise HttpError(400, "status must be 'PRESENT' or 'ABSENT'.")
    if not b.get('allocation_id') and not b.get('student_id'):
        raise HttpError(400, 'allocation_id or student_id is required.')
    if not query_one('SELECT id FROM exam_sessions WHERE id = $1', [sid]):
        raise HttpError(404, 'Exam session not found.')
    if b.get('allocation_id'):
        alloc = query_one('SELECT * FROM exam_student_allocations WHERE id = $1 AND exam_session_id = $2', [b['allocation_id'], sid])
    else:
        alloc = query_one('SELECT * FROM exam_student_allocations WHERE student_id = $1 AND exam_session_id = $2', [b['student_id'], sid])
    if not alloc:
        raise HttpError(404, 'Seat allocation not found for this student in this session.')
    au = authorize_marker(req, sid, alloc['room_id'])
    if not au['ok']:
        raise HttpError(au['status'], au['error'])
    execute('UPDATE exam_student_allocations SET attendance_status = $1, marked_by = $2, marked_at = CURRENT_TIMESTAMP WHERE id = $3',
            [status, au['markedByTeacherId'], alloc['id']])
    updated = query_one('SELECT * FROM exam_student_allocations WHERE id = $1', [alloc['id']])
    log_audit(req, 'EXAM_ATTENDANCE_MARKED', 'exam_student_allocations', alloc['id'], {'sessionId': sid, 'status': status})
    return {'success': True, 'allocation': updated}

@router.post('/sessions/:sessionId/attendance/bulk', authenticate)
def attendance_bulk(req):
    sid, b = req.params['sessionId'], req.body
    room_id, updates = b.get('room_id'), b.get('updates')
    if not isinstance(updates, list) or not updates:
        raise HttpError(400, 'updates must be a non-empty array of { allocation_id, status }.')
    if not query_one('SELECT id FROM exam_sessions WHERE id = $1', [sid]):
        raise HttpError(404, 'Exam session not found.')
    role = req.user['role']
    marked_by, restricted = None, None
    if role in ('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT'):
        tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        marked_by = tp['id'] if tp else None
    elif role == 'TEACHER':
        if not room_id:
            raise HttpError(400, 'room_id is required.')
        tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
        if not tp:
            raise HttpError(403, 'Teacher profile not found.')
        if not query_one('SELECT id FROM exam_invigilator_assignments WHERE exam_session_id = $1 AND room_id = $2 AND teacher_id = $3', [sid, room_id, tp['id']]):
            raise HttpError(403, 'You are not the assigned invigilator for this room and session.')
        marked_by, restricted = tp['id'], room_id
    else:
        raise HttpError(403, 'You are not permitted to mark attendance for this exam.')
    updated, skipped = 0, []
    for u in updates:
        if not u or not u.get('allocation_id') or u.get('status') not in ('PRESENT', 'ABSENT'):
            skipped.append((u or {}).get('allocation_id'))
            continue
        alloc = query_one('SELECT * FROM exam_student_allocations WHERE id = $1 AND exam_session_id = $2', [u['allocation_id'], sid])
        if not alloc or (restricted and alloc['room_id'] != restricted):
            skipped.append(u['allocation_id'])
            continue
        execute('UPDATE exam_student_allocations SET attendance_status = $1, marked_by = $2, marked_at = CURRENT_TIMESTAMP WHERE id = $3', [u['status'], marked_by, alloc['id']])
        updated += 1
    log_audit(req, 'EXAM_ATTENDANCE_BULK_MARKED', 'exam_student_allocations', sid, {'room_id': room_id, 'updated': updated, 'skipped': len(skipped)})
    return {'success': True, 'updated': updated, 'skipped': skipped}


@router.put('/sessions/:sessionId/seats/move', *A)
def seat_move(req):
    sid, b = req.params['sessionId'], req.body
    stu, room, seat, bench = b.get('student_id'), b.get('room_id'), b.get('seat_number'), b.get('bench_number')
    if not stu or not room or not seat or not bench:
        raise HttpError(400, 'student_id, room_id, bench_number and seat_number are required.')
    if query_one('SELECT id FROM exam_student_allocations WHERE exam_session_id = $1 AND room_id = $2 AND seat_number = $3 AND student_id != $4', [sid, room, seat, stu]):
        raise HttpError(400, 'That seat is already taken.')
    if not query_one('SELECT id FROM exam_room_allocations WHERE exam_session_id = $1 AND room_id = $2', [sid, room]):
        raise HttpError(400, 'That room is not allocated to this exam session.')
    execute("""UPDATE exam_student_allocations SET room_id = $1, bench_number = $2, seat_number = $3, row_number = $4, updated_at = CURRENT_TIMESTAMP
      WHERE exam_session_id = $5 AND student_id = $6""", [room, bench, seat, b.get('row_number') or None, sid, stu])
    log_audit(req, 'EXAM_SEAT_MOVED', 'exam_student_allocations', stu, {'sessionId': sid, 'room_id': room, 'seat_number': seat})
    return {'success': True, 'message': 'Seat updated.'}


@router.put('/sessions/:sessionId/seats/swap', *A)
def seat_swap(req):
    sid, b = req.params['sessionId'], req.body
    ia, ib = b.get('student_id_a'), b.get('student_id_b')
    if not ia or not ib:
        raise HttpError(400, 'student_id_a and student_id_b are required.')
    a = query_one('SELECT * FROM exam_student_allocations WHERE exam_session_id = $1 AND student_id = $2', [sid, ia])
    c = query_one('SELECT * FROM exam_student_allocations WHERE exam_session_id = $1 AND student_id = $2', [sid, ib])
    if not a or not c:
        raise HttpError(404, 'Both students must already have a seat in this session.')
    upd = 'UPDATE exam_student_allocations SET room_id = $1, bench_number = $2, seat_number = $3, row_number = $4, updated_at = CURRENT_TIMESTAMP WHERE id = $5'
    with transaction() as tx:
        # Park both rows on temporary seat numbers first: the original parked only one and then hit
        # UNIQUE(session, room, seat) when the two students shared a room.
        tx.execute('UPDATE exam_student_allocations SET seat_number = -1 WHERE id = $1', [a['id']])
        tx.execute('UPDATE exam_student_allocations SET seat_number = -2 WHERE id = $1', [c['id']])
        tx.execute(upd, [c['room_id'], c['bench_number'], c['seat_number'], c['row_number'], a['id']])
        tx.execute(upd, [a['room_id'], a['bench_number'], a['seat_number'], a['row_number'], c['id']])
    log_audit(req, 'EXAM_SEATS_SWAPPED', 'exam_student_allocations', sid, {'student_id_a': ia, 'student_id_b': ib})
    return {'success': True, 'message': 'Seats swapped.'}


def _summary_for(session_id, expected):
    allocs = query('SELECT student_id, room_id, seat_number FROM exam_student_allocations WHERE exam_session_id = $1', [session_id])
    return eng.summarize_allocation(expected, [{'studentId': a['student_id'], 'roomId': a['room_id'], 'seatNumber': int(a['seat_number'])} for a in allocs])


@router.get('/sessions/:sessionId/summary', *A)
def session_summary(req):
    sid = req.params['sessionId']
    session = query_one('SELECT s.*, e.id as exam_id FROM exam_sessions s JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1', [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    expected = [i for b in load_session_batches(session['exam_id']) for i in b['studentIds']]
    return {'summary': _summary_for(sid, expected)}


# ---------------------------------------------------------------------------- reports
@router.get('/exams/:id/invigilator-report', *A)
def invigilator_report(req):
    eid = req.params['id']
    exam = query_one('SELECT * FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    rows = query("""SELECT s.exam_date, s.start_time, s.end_time, s.reporting_time, sub.name as subject_name, r.room_number, r.floor,
        u.name as teacher_name, d.name as department_name FROM exam_invigilator_assignments ia
      JOIN exam_sessions s ON s.id = ia.exam_session_id JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = ia.room_id
      JOIN teacher_profiles tp ON tp.id = ia.teacher_id JOIN users u ON u.id = tp.user_id
      LEFT JOIN teacher_assignments ta ON ta.teacher_id = tp.id LEFT JOIN departments d ON d.id = ta.department_id
      WHERE s.exam_id = $1 GROUP BY s.exam_date, s.start_time, s.end_time, s.reporting_time, sub.name, r.room_number, r.floor, u.name, d.name
      ORDER BY s.exam_date ASC, r.floor ASC, r.room_number ASC""", [eid])
    return {'exam': exam, 'rows': rows}


@router.get('/exams/:id/seating-report', *A)
def seating_report(req):
    eid, q = req.params['id'], req.query
    exam = query_one('SELECT * FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    cond, params = ['s.exam_id = $1'], [eid]
    for k, col in (('room_id', 'sa.room_id'), ('class_id', 'sa.class_id'), ('section_id', 'sa.section_id')):
        if q.get(k):
            params.append(q[k]); cond.append(f'{col} = ${len(params)}')
    rows = query(f"""SELECT s.exam_date, s.start_time, s.end_time, sub.name as subject_name, r.room_number, r.floor, sa.bench_number, sa.seat_number,
        sp.name as student_name, sp.register_number, c.name as class_name, sec.name as section_name FROM exam_student_allocations sa
      JOIN exam_sessions s ON s.id = sa.exam_session_id JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = sa.room_id
      JOIN student_profiles sp ON sp.id = sa.student_id JOIN classes c ON c.id = sa.class_id JOIN sections sec ON sec.id = sa.section_id
      WHERE {' AND '.join(cond)} ORDER BY s.exam_date ASC, r.floor ASC, r.room_number ASC, sa.seat_number ASC""", params)
    return {'exam': exam, 'rows': rows}


@router.get('/exams/:id/seating-visualization', *A)
def seating_visualization(req):
    eid = req.params['id']
    exam = query_one('SELECT * FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    sessions = query("""SELECT s.id, s.exam_date, s.start_time, s.end_time, sub.name as subject_name FROM exam_sessions s
      JOIN subjects sub ON sub.id = s.subject_id WHERE s.exam_id = $1 ORDER BY s.exam_date ASC, s.start_time ASC""", [eid])
    result = []
    for s in sessions:
        rooms = query("""SELECT r.id as room_id, r.room_number, r.floor, COALESCE(c.benches, 15) as benches, COALESCE(c.seats_per_bench, 3) as seats_per_bench
          FROM exam_room_allocations ra JOIN rooms r ON r.id = ra.room_id LEFT JOIN exam_room_configs c ON c.room_id = r.id
          WHERE ra.exam_session_id = $1 ORDER BY r.floor ASC, r.room_number ASC""", [s['id']])
        seats = query("""SELECT sa.id as allocation_id, sa.room_id, sa.student_id, sa.class_id, sa.section_id, sa.bench_number, sa.seat_number, sa.row_number,
            sa.attendance_status, sa.marked_at, sp.name as student_name, sp.register_number, c.name as class_name, sec.name as section_name, mu.name as marked_by_name
          FROM exam_student_allocations sa JOIN student_profiles sp ON sp.id = sa.student_id JOIN classes c ON c.id = sa.class_id
          JOIN sections sec ON sec.id = sa.section_id LEFT JOIN teacher_profiles mtp ON mtp.id = sa.marked_by LEFT JOIN users mu ON mu.id = mtp.user_id
          WHERE sa.exam_session_id = $1""", [s['id']])
        by_room = {}
        for x in seats:
            by_room.setdefault(x['room_id'], []).append({**x, 'batch_color': get_batch_color(batch_key(x['class_id'], x['section_id']))})
        result.append({'session_id': s['id'], 'exam_date': s['exam_date'], 'start_time': s['start_time'], 'end_time': s['end_time'],
                       'subject_name': s['subject_name'],
                       'rooms': [{'room_id': r['room_id'], 'room_number': r['room_number'], 'floor': r['floor'], 'benches': int(r['benches']),
                                  'seats_per_bench': int(r['seats_per_bench']), 'seats': by_room.get(r['room_id'], [])} for r in rooms]})
    return {'exam': exam, 'sessions': result}


@router.post('/exams/:id/mark-ready', *A)
def mark_ready(req):
    eid = req.params['id']
    if not query_one('SELECT * FROM pu_exams WHERE id = $1', [eid]):
        raise HttpError(404, 'Exam not found.')
    sessions = query('SELECT id FROM exam_sessions WHERE exam_id = $1', [eid])
    expected = [i for b in load_session_batches(eid) for i in b['studentIds']]
    problems = []
    for s in sessions:
        summ = _summary_for(s['id'], expected)
        if summ['unallocated'] > 0:
            problems.append(f"Session {s['id']}: {summ['unallocated']} student(s) unallocated.")
        problems.extend(f"Session {s['id']}: {c}" for c in summ['conflicts'])
        rc = int((query_one('SELECT COUNT(*) as count FROM exam_room_allocations WHERE exam_session_id = $1', [s['id']]) or {}).get('count') or 0)
        ic = int((query_one('SELECT COUNT(*) as count FROM exam_invigilator_assignments WHERE exam_session_id = $1', [s['id']]) or {}).get('count') or 0)
        if rc > ic:
            problems.append(f"Session {s['id']}: {rc - ic} room(s) still need an invigilator.")
    if problems:
        return {'error': f"Cannot mark ready — {'; '.join(problems)}", 'problems': problems}, 400
    execute("UPDATE pu_exams SET status = 'READY_TO_PUBLISH' WHERE id = $1", [eid])
    log_audit(req, 'EXAM_MARKED_READY', 'exams', eid, {})
    return {'success': True, 'message': 'Exam marked ready to publish.'}

def _d(v):
    """DATE -> 'YYYY-MM-DD' for notification text."""
    return str(v)[:10] if v is not None else ''


def _notify(user_id, title, message, tab, push=None):
    create_notification(user_id, title, message, tab)
    if push:
        send_push_to_user(user_id, push)


@router.post('/exams/:id/publish', *A)
def publish_exam(req):
    eid = req.params['id']
    exam = query_one('SELECT * FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    if exam['status'] != 'READY_TO_PUBLISH':
        raise HttpError(400, 'Mark the exam ready to publish first (all sessions must be fully, validly allocated).')
    execute("UPDATE pu_exams SET status = 'PUBLISHED', published_at = CURRENT_TIMESTAMP WHERE id = $1", [eid])
    log_audit(req, 'EXAM_PUBLISHED', 'exams', eid, {})
    sessions = query('SELECT s.*, sub.name as subject_name FROM exam_sessions s JOIN subjects sub ON sub.id = s.subject_id WHERE s.exam_id = $1', [eid])
    for s in sessions:
        invs = query("""SELECT ia.teacher_id, ia.room_id, tp.user_id, r.room_number, r.floor FROM exam_invigilator_assignments ia
          JOIN teacher_profiles tp ON tp.id = ia.teacher_id JOIN rooms r ON r.id = ia.room_id WHERE ia.exam_session_id = $1""", [s['id']])
        for inv in invs:
            msg = (f"{exam['name']} — {s['subject_name']} on {_d(s['exam_date'])} at {s['start_time']}. Room {inv['room_number']}, Floor {inv['floor']}. "
                   f"Reporting time: {s['reporting_time'] or 'as per instructions'}.")
            _notify(inv['user_id'], 'Exam Duty Assigned', msg, 'my-exam-duty',
                    {'title': f"Exam Duty – Room {inv['room_number']}", 'body': msg, 'data': {'type': 'exam_duty', 'id': s['id']}})
        studs = query("""SELECT sa.student_id, sp.user_id as student_user_id, sp.parent_user_id, r.room_number, r.floor, sa.seat_number, sa.bench_number
          FROM exam_student_allocations sa JOIN student_profiles sp ON sp.id = sa.student_id JOIN rooms r ON r.id = sa.room_id
          WHERE sa.exam_session_id = $1""", [s['id']])
        for st in studs:
            msg = f"{exam['name']} — {s['subject_name']} on {_d(s['exam_date'])} at {s['start_time']}. Room {st['room_number']}, Floor {st['floor']}, Seat {st['seat_number']}."
            for uid_ in (st['student_user_id'], st['parent_user_id']):
                if uid_:
                    _notify(uid_, 'Exam Seating Published', msg, 'exam-seating',
                            {'title': 'Exam Seating Published', 'body': msg, 'data': {'type': 'exam_seating', 'id': s['id']}})
    return {'success': True, 'message': 'Exam published.'}


@router.post('/exams/:id/notify-changes', *A)
def notify_changes(req):
    eid = req.params['id']
    session_ids = req.body.get('session_ids')
    if not isinstance(session_ids, list) or not session_ids:
        raise HttpError(400, 'session_ids is required.')
    exam = query_one('SELECT * FROM pu_exams WHERE id = $1', [eid])
    if not exam:
        raise HttpError(404, 'Exam not found.')
    notified = 0
    for sid in session_ids:
        s = query_one('SELECT s.*, sub.name as subject_name FROM exam_sessions s JOIN subjects sub ON sub.id = s.subject_id WHERE s.id = $1 AND s.exam_id = $2', [sid, eid])
        if not s:
            continue
        invs = query("""SELECT tp.user_id, r.room_number, r.floor FROM exam_invigilator_assignments ia JOIN teacher_profiles tp ON tp.id = ia.teacher_id
          JOIN rooms r ON r.id = ia.room_id WHERE ia.exam_session_id = $1""", [sid])
        studs = query("""SELECT sp.user_id as student_user_id, sp.parent_user_id, r.room_number, r.floor, sa.seat_number FROM exam_student_allocations sa
          JOIN student_profiles sp ON sp.id = sa.student_id JOIN rooms r ON r.id = sa.room_id WHERE sa.exam_session_id = $1""", [sid])
        for inv in invs:
            create_notification(inv['user_id'], 'Exam Duty Changed',
                                f"Allocation changed for {exam['name']} — {s['subject_name']} on {_d(s['exam_date'])}. You are now assigned to Room {inv['room_number']}, Floor {inv['floor']}.", 'my-exam-duty')
            notified += 1
        for st in studs:
            msg = f"Allocation changed for {exam['name']} — {s['subject_name']} on {_d(s['exam_date'])}. Your new seat: Room {st['room_number']}, Floor {st['floor']}, Seat {st['seat_number']}."
            for uid_ in (st['student_user_id'], st['parent_user_id']):
                if uid_:
                    create_notification(uid_, 'Exam Seating Changed', msg, 'exam-seating')
                    notified += 1
    log_audit(req, 'EXAM_CHANGE_NOTIFIED', 'exams', eid, {'session_ids': session_ids, 'notified': notified})
    return {'success': True, 'notified': notified}


# ---------------------------------------------------------------------------- invigilators
def _weekday_name(date_str):
    """Real weekday for the exam date (Sunday stays Sunday here; timetable rows only use Monday-Saturday)."""
    import datetime as _dt
    d = _dt.date.fromisoformat(str(date_str)[:10])
    return ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][d.weekday()]


def load_teacher_availability(branch_id, session_id, department_id=None):
    session = query_one('SELECT * FROM exam_sessions WHERE id = $1', [session_id])
    weekday = _weekday_name(session['exam_date'])
    sql = """SELECT DISTINCT tp.id as teacher_id, u.name, ta.department_id, d.name as department_name FROM teacher_profiles tp
      JOIN users u ON u.id = tp.user_id JOIN teacher_assignments ta ON ta.teacher_id = tp.id JOIN departments d ON d.id = ta.department_id
      WHERE u.branch_id = $1"""
    params = [branch_id]
    if department_id:
        sql += ' AND ta.department_id = $2'; params.append(department_id)
    result, seen = [], set()
    for t in query(sql, params):
        if t['teacher_id'] in seen:
            continue
        seen.add(t['teacher_id'])
        teaching = query_one('SELECT 1 FROM timetable_entries WHERE teacher_id = $1 AND day_of_week = $2 AND start_time < $3 AND end_time > $4 LIMIT 1',
                             [t['teacher_id'], weekday, session['end_time'], session['start_time']])
        invig = query_one("""SELECT 1 FROM exam_invigilator_assignments ia JOIN exam_sessions es ON es.id = ia.exam_session_id
          WHERE ia.teacher_id = $1 AND es.exam_date = $2 AND es.start_time < $3 AND es.end_time > $4 LIMIT 1""",
                          [t['teacher_id'], session['exam_date'], session['end_time'], session['start_time']])
        cnt = query_one("""SELECT COUNT(*) as count FROM exam_invigilator_assignments ia JOIN exam_sessions es ON es.id = ia.exam_session_id
          WHERE ia.teacher_id = $1 AND es.exam_date = $2""", [t['teacher_id'], session['exam_date']])
        row = {'teacherId': t['teacher_id'], 'name': t['name'], 'departmentId': t['department_id'], 'departmentName': t['department_name'],
               'isAvailable': not teaching and not invig, 'currentInvigilationCount': int((cnt or {}).get('count') or 0)}
        if teaching:
            row['unavailableReason'] = 'Already teaching a regular class at this time'
        elif invig:
            row['unavailableReason'] = 'Already assigned as an invigilator at an overlapping time'
        result.append(row)
    return result


def approved_pool(session_id):
    return {r['teacher_id'] for r in query("""SELECT DISTINCT sel.teacher_id FROM exam_invigilator_request_selections sel
      JOIN exam_invigilator_requests r ON r.id = sel.request_id WHERE r.exam_session_id = $1""", [session_id])}


_ROOMS_NEEDING = """SELECT ra.room_id, r.room_number, r.floor FROM exam_room_allocations ra JOIN rooms r ON r.id = ra.room_id
  LEFT JOIN exam_invigilator_assignments ia ON ia.exam_session_id = ra.exam_session_id AND ia.room_id = ra.room_id
  WHERE ra.exam_session_id = $1 AND ia.id IS NULL"""


@router.get('/sessions/:sessionId/invigilator-options', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT', 'HOD'))
def invigilator_options(req):
    sid = req.params['sessionId']
    session = query_one('SELECT s.*, e.branch_id FROM exam_sessions s JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1', [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    pool = approved_pool(sid)
    teachers = [{**t, 'isInPool': t['teacherId'] in pool} for t in load_teacher_availability(session['branch_id'], sid, req.query.get('department_id'))]
    return {'teachers': teachers, 'roomsNeedingInvigilators': query(_ROOMS_NEEDING, [sid]), 'poolSize': len(pool)}


@router.post('/sessions/:sessionId/invigilators/auto', *A)
def invigilators_auto(req):
    sid = req.params['sessionId']
    session = query_one('SELECT s.*, e.branch_id, e.id as exam_id FROM exam_sessions s JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1', [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    pool = approved_pool(sid)
    if not pool:
        raise HttpError(400, 'No HOD-approved invigilators yet for this session. Send an invigilator request to a department first, and wait for the HOD to select lecturers.')
    teachers = [t for t in load_teacher_availability(session['branch_id'], sid) if t['teacherId'] in pool]
    rooms = query('SELECT ra.room_id, r.room_number FROM exam_room_allocations ra JOIN rooms r ON r.id = ra.room_id LEFT JOIN exam_invigilator_assignments ia ON ia.exam_session_id = ra.exam_session_id AND ia.room_id = ra.room_id WHERE ra.exam_session_id = $1 AND ia.id IS NULL', [sid])
    out = eng.select_invigilators_automatic([{'roomId': r['room_id'], 'roomNumber': r['room_number']} for r in rooms], teachers)
    for p in out['plan']:
        execute("INSERT INTO exam_invigilator_assignments (id, exam_session_id, room_id, teacher_id, assigned_via) VALUES ($1,$2,$3,$4,'AUTO')",
                [uid('exinvasn-'), sid, p['roomId'], p['teacherId']])
    total = int((query_one('SELECT COUNT(*) as count FROM exam_room_allocations WHERE exam_session_id = $1', [sid]) or {}).get('count') or 0)
    assigned = int((query_one('SELECT COUNT(*) as count FROM exam_invigilator_assignments WHERE exam_session_id = $1', [sid]) or {}).get('count') or 0)
    if total > 0 and total == assigned:
        execute("UPDATE pu_exams SET status = 'INVIGILATORS_ALLOCATED' WHERE id = $1 AND status != 'PUBLISHED'", [session['exam_id']])
    log_audit(req, 'EXAM_INVIGILATORS_AUTO_ASSIGNED', 'exam_sessions', sid, {'assigned': len(out['plan']), 'unfilled': len(out['unfilledRoomIds'])})
    return {'success': True, 'assigned': len(out['plan']), 'unfilledRoomIds': out['unfilledRoomIds']}


@router.put('/sessions/:sessionId/invigilators/manual', *A)
def invigilators_manual(req):
    sid, b = req.params['sessionId'], req.body
    room_id, teacher_id = b.get('room_id'), b.get('teacher_id')
    if not room_id or not teacher_id:
        raise HttpError(400, 'room_id and teacher_id are required.')
    session = query_one('SELECT * FROM exam_sessions WHERE id = $1', [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    if not query_one('SELECT id FROM exam_room_allocations WHERE exam_session_id = $1 AND room_id = $2', [sid, room_id]):
        raise HttpError(400, 'That room is not allocated to this exam session.')
    if teacher_id not in approved_pool(sid):
        raise HttpError(400, 'That lecturer has not been approved by their HOD for this session yet. Send (or wait on) an invigilator request first.')
    if query_one("""SELECT 1 FROM exam_invigilator_assignments ia JOIN exam_sessions es ON es.id = ia.exam_session_id
      WHERE ia.teacher_id = $1 AND es.exam_date = $2 AND es.start_time < $3 AND es.end_time > $4 AND NOT (ia.exam_session_id = $5 AND ia.room_id = $6)""",
                 [teacher_id, session['exam_date'], session['end_time'], session['start_time'], sid, room_id]):
        raise HttpError(400, 'This lecturer is already assigned elsewhere at an overlapping time.')
    execute('DELETE FROM exam_invigilator_assignments WHERE exam_session_id = $1 AND room_id = $2', [sid, room_id])
    execute("INSERT INTO exam_invigilator_assignments (id, exam_session_id, room_id, teacher_id, assigned_via) VALUES ($1,$2,$3,$4,'MANUAL')",
            [uid('exinvasn-'), sid, room_id, teacher_id])
    log_audit(req, 'EXAM_INVIGILATOR_MANUALLY_ASSIGNED', 'exam_sessions', sid, {'room_id': room_id, 'teacher_id': teacher_id})
    return {'success': True, 'message': 'Invigilator assigned.'}


@router.get('/sessions/:sessionId/invigilators', authenticate)
def list_invigilators(req):
    return {'assignments': query("""SELECT ia.*, u.name as teacher_name, r.room_number, r.floor FROM exam_invigilator_assignments ia
      JOIN teacher_profiles tp ON tp.id = ia.teacher_id JOIN users u ON u.id = tp.user_id JOIN rooms r ON r.id = ia.room_id
      WHERE ia.exam_session_id = $1""", [req.params['sessionId']])}


# ---------------------------------------------------------------------------- HOD request workflow
@router.post('/invigilator-requests', *A)
def create_inv_request(req):
    b = req.body
    sid, did, cnt = b.get('exam_session_id'), b.get('department_id'), b.get('required_count')
    if not sid or not did or not cnt or cnt < 1:
        raise HttpError(400, 'exam_session_id, department_id and a positive required_count are required.')
    session = query_one('SELECT s.*, e.name as exam_name FROM exam_sessions s JOIN pu_exams e ON e.id = s.exam_id WHERE s.id = $1', [sid])
    if not session:
        raise HttpError(404, 'Exam session not found.')
    dept = query_one('SELECT * FROM departments WHERE id = $1', [did])
    if not dept:
        raise HttpError(404, 'Department not found.')
    rid = uid('exinvreq-')
    execute("INSERT INTO exam_invigilator_requests (id, exam_session_id, department_id, required_count, status, requested_by) VALUES ($1,$2,$3,$4,'PENDING',$5)",
            [rid, sid, did, cnt, req.user['id']])
    if dept.get('hod_user_id'):
        msg = f"{session['exam_name']} — {cnt} invigilator(s) needed from your department for the session on {_d(session['exam_date'])} at {session['start_time']}."
        _notify(dept['hod_user_id'], 'Invigilator Request', msg, 'invigilator-requests',
                {'title': 'Invigilator Request', 'body': msg, 'data': {'type': 'invigilator_request', 'id': rid}})
    log_audit(req, 'EXAM_INVIGILATOR_REQUEST_CREATED', 'exam_invigilator_requests', rid, {'department_id': did, 'required_count': cnt})
    return {'success': True, 'id': rid, 'message': 'Invigilator request sent to the department HOD.'}, 201


@router.get('/invigilator-requests', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT', 'HOD'))
def list_inv_requests(req):
    flt, params = '', []
    if req.user['role'] == 'HOD':
        dept = query_one('SELECT id FROM departments WHERE hod_user_id = $1', [req.user['id']])
        if not dept:
            return {'requests': []}
        flt, params = 'WHERE r.department_id = $1', [dept['id']]
    rows = query(f"""SELECT r.*, d.name as department_name, s.exam_date, s.start_time, s.end_time, sub.name as subject_name, e.name as exam_name,
        (SELECT COUNT(*) FROM exam_invigilator_request_selections sel WHERE sel.request_id = r.id) as selected_count
      FROM exam_invigilator_requests r JOIN departments d ON d.id = r.department_id JOIN exam_sessions s ON s.id = r.exam_session_id
      JOIN subjects sub ON sub.id = s.subject_id JOIN pu_exams e ON e.id = s.exam_id {flt} ORDER BY r.requested_at DESC""", params)
    return {'requests': [{**r, 'selected_count': int(r['selected_count']), 'remaining': int(r['required_count']) - int(r['selected_count'])} for r in rows]}


@router.get('/invigilator-requests/:id/candidates', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT', 'HOD'))
def inv_candidates(req):
    rid = req.params['id']
    r2 = query_one("""SELECT r.*, e.branch_id, r.exam_session_id FROM exam_invigilator_requests r JOIN exam_sessions s ON s.id = r.exam_session_id
      JOIN pu_exams e ON e.id = s.exam_id WHERE r.id = $1""", [rid])
    if not r2:
        raise HttpError(404, 'Request not found.')
    cands = load_teacher_availability(r2['branch_id'], r2['exam_session_id'], r2['department_id'])
    sel = {s['teacher_id'] for s in query('SELECT teacher_id FROM exam_invigilator_request_selections WHERE request_id = $1', [rid])}
    return {'request': r2, 'candidates': [{**c, 'isSelected': c['teacherId'] in sel} for c in cands]}


@router.put('/invigilator-requests/:id/fulfill', authenticate, require_roles('HOD', 'ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT'))
def inv_fulfill(req):
    rid = req.params['id']
    tids = req.body.get('teacher_ids')
    if not isinstance(tids, list):
        raise HttpError(400, 'teacher_ids must be an array.')
    request = query_one('SELECT * FROM exam_invigilator_requests WHERE id = $1', [rid])
    if not request:
        raise HttpError(404, 'Request not found.')
    session = query_one('SELECT * FROM exam_sessions WHERE id = $1', [request['exam_session_id']])
    for t in tids:
        if query_one("""SELECT 1 FROM exam_invigilator_assignments ia JOIN exam_sessions es ON es.id = ia.exam_session_id
          WHERE ia.teacher_id = $1 AND es.exam_date = $2 AND es.start_time < $3 AND es.end_time > $4""",
                     [t, session['exam_date'], session['end_time'], session['start_time']]):
            raise HttpError(400, 'One of the selected lecturers is already unavailable at this time. Refresh candidates and try again.')
    with transaction() as tx:
        tx.execute('DELETE FROM exam_invigilator_request_selections WHERE request_id = $1', [rid])
        for t in tids:
            tx.execute('INSERT INTO exam_invigilator_request_selections (id, request_id, teacher_id, selected_by) VALUES ($1,$2,$3,$4)',
                       [uid('exinvsel-'), rid, t, req.user['id']])
        status = 'FULFILLED' if len(tids) >= request['required_count'] else ('PARTIAL' if tids else 'PENDING')
        tx.execute('UPDATE exam_invigilator_requests SET status = $1 WHERE id = $2', [status, rid])
    log_audit(req, 'EXAM_INVIGILATOR_REQUEST_FULFILLED', 'exam_invigilator_requests', rid, {'teacher_ids': tids})
    return {'success': True, 'message': 'Selection submitted to the Exam Department.'}


@router.post('/invigilator-requests/:id/assign-room', *A)
def inv_assign_room(req):
    rid, b = req.params['id'], req.body
    tid, room = b.get('teacher_id'), b.get('room_id')
    if not tid or not room:
        raise HttpError(400, 'teacher_id and room_id are required.')
    request = query_one('SELECT * FROM exam_invigilator_requests WHERE id = $1', [rid])
    if not request:
        raise HttpError(404, 'Request not found.')
    if not query_one('SELECT 1 FROM exam_invigilator_request_selections WHERE request_id = $1 AND teacher_id = $2', [rid, tid]):
        raise HttpError(400, 'That lecturer was not approved by the HOD for this request.')
    if not query_one('SELECT id FROM exam_room_allocations WHERE exam_session_id = $1 AND room_id = $2', [request['exam_session_id'], room]):
        raise HttpError(400, 'That room is not allocated to this exam session.')
    execute('DELETE FROM exam_invigilator_assignments WHERE exam_session_id = $1 AND room_id = $2', [request['exam_session_id'], room])
    execute("INSERT INTO exam_invigilator_assignments (id, exam_session_id, room_id, teacher_id, assigned_via, request_id) VALUES ($1,$2,$3,$4,'HOD',$5)",
            [uid('exinvasn-'), request['exam_session_id'], room, tid, rid])
    log_audit(req, 'EXAM_INVIGILATOR_ASSIGNED_FROM_POOL', 'exam_invigilator_requests', rid, {'teacher_id': tid, 'room_id': room})
    return {'success': True, 'message': 'Invigilator assigned from the HOD-approved pool.'}


# ---------------------------------------------------------------------------- student / parent / duty portals
_SEAT_SELECT = """e.name as exam_name, e.pu_level, e.instructions, s.exam_date, s.start_time, s.end_time, s.reporting_time,
  sub.name as subject_name, r.room_number, r.floor, sa.bench_number, sa.seat_number"""


@router.get('/my-seating', authenticate)
def my_seating(req):
    sp = query_one('SELECT id FROM student_profiles WHERE user_id = $1', [req.user['id']])
    if not sp:
        return {'seating': []}
    return {'seating': query(f"""SELECT {_SEAT_SELECT} FROM exam_student_allocations sa JOIN exam_sessions s ON s.id = sa.exam_session_id
      JOIN pu_exams e ON e.id = s.exam_id JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = sa.room_id
      WHERE sa.student_id = $1 AND e.status = 'PUBLISHED' ORDER BY s.exam_date ASC, s.start_time ASC""", [sp['id']])}


@router.get('/child-seating', authenticate)
def child_seating(req):
    kids = query('SELECT id, name FROM student_profiles WHERE parent_user_id = $1', [req.user['id']])
    if not kids:
        return {'seating': []}
    ids = [k['id'] for k in kids]
    ph = ','.join(f'${i + 1}' for i in range(len(ids)))
    return {'seating': query(f"""SELECT sa.student_id, sp.name as student_name, {_SEAT_SELECT} FROM exam_student_allocations sa
      JOIN student_profiles sp ON sp.id = sa.student_id JOIN exam_sessions s ON s.id = sa.exam_session_id JOIN pu_exams e ON e.id = s.exam_id
      JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = sa.room_id
      WHERE e.status = 'PUBLISHED' AND sa.student_id IN ({ph}) ORDER BY s.exam_date ASC, s.start_time ASC""", ids)}


@router.get('/my-duties', authenticate)
def my_duties(req):
    tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
    if not tp:
        return {'duties': []}
    return {'duties': query("""SELECT ia.id as assignment_id, ia.room_id, r.room_number, r.floor, s.exam_date, s.start_time, s.end_time, s.reporting_time,
        sub.name as subject_name, e.name as exam_name, e.pu_level, e.instructions, s.id as session_id, ia.duty_attendance_status, ia.duty_marked_at,
        COALESCE(c.benches, 15) as benches, COALESCE(c.seats_per_bench, 3) as seats_per_bench
      FROM exam_invigilator_assignments ia JOIN exam_sessions s ON s.id = ia.exam_session_id JOIN pu_exams e ON e.id = s.exam_id
      JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = ia.room_id LEFT JOIN exam_room_configs c ON c.room_id = ia.room_id
      WHERE ia.teacher_id = $1 AND e.status = 'PUBLISHED' ORDER BY s.exam_date ASC, s.start_time ASC""", [tp['id']])}


def _in_window(a):
    """QR validity: 30 min before start to end, evaluated in the college's timezone (COLLEGE_TZ, default Asia/Kolkata)."""
    import datetime as _dt
    import os
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.environ.get('COLLEGE_TZ', 'Asia/Kolkata'))
    day = _dt.date.fromisoformat(str(a['exam_date'])[:10])

    def at(t):
        h, m = (str(t).split(':') + ['0'])[:2]
        return _dt.datetime.combine(day, _dt.time(int(h), int(m)), tzinfo=tz)
    now = _dt.datetime.now(tz)
    return at(a['start_time']) - _dt.timedelta(minutes=30) <= now <= at(a['end_time'])


@router.post('/duties/:assignmentId/qr-token', authenticate)
def duty_qr_token(req):
    import secrets
    aid = req.params['assignmentId']
    tp = query_one('SELECT id FROM teacher_profiles WHERE user_id = $1', [req.user['id']])
    if not tp:
        raise HttpError(403, 'No teacher profile linked to this account.')
    a = query_one("""SELECT ia.*, s.exam_date, s.start_time, s.end_time, r.room_number, sub.name as subject_name, e.name as exam_name
      FROM exam_invigilator_assignments ia JOIN exam_sessions s ON s.id = ia.exam_session_id JOIN pu_exams e ON e.id = s.exam_id
      JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = ia.room_id WHERE ia.id = $1""", [aid])
    if not a:
        raise HttpError(404, 'Duty not found.')
    if a['teacher_id'] != tp['id']:
        raise HttpError(403, 'This duty is not assigned to you.')
    if a.get('duty_attendance_status') == 'PRESENT':
        raise HttpError(400, 'Your invigilation attendance for this duty is already marked present.')
    if not _in_window(a):
        raise HttpError(400, f"This QR code can only be generated between 30 minutes before the exam starts and when it ends ({a['start_time']}–{a['end_time']} on {_d(a['exam_date'])}).")
    token = secrets.token_hex(16)
    execute('UPDATE exam_invigilator_assignments SET qr_token = ?, qr_token_generated_at = CURRENT_TIMESTAMP WHERE id = ?', [token, aid])
    return {'token': token, 'examName': a['exam_name'], 'subjectName': a['subject_name'], 'roomNumber': a['room_number'], 'validUntil': a['end_time']}


@router.post('/invigilation-scan', authenticate, require_roles('FLOOR_ATTENDER', 'ADMIN', 'PRINCIPAL'))
def invigilation_scan(req):
    token = req.body.get('token')
    if not token:
        raise HttpError(400, 'token is required.')
    a = query_one("""SELECT ia.*, s.exam_date, s.start_time, s.end_time, r.room_number, sub.name as subject_name, e.name as exam_name, u.name as teacher_name
      FROM exam_invigilator_assignments ia JOIN exam_sessions s ON s.id = ia.exam_session_id JOIN pu_exams e ON e.id = s.exam_id
      JOIN subjects sub ON sub.id = s.subject_id JOIN rooms r ON r.id = ia.room_id JOIN teacher_profiles tp ON tp.id = ia.teacher_id
      JOIN users u ON u.id = tp.user_id WHERE ia.qr_token = ?""", [token])
    if not a:
        raise HttpError(404, 'Invalid or expired QR code.')
    info = {'teacherName': a['teacher_name'], 'roomNumber': a['room_number'], 'subjectName': a['subject_name'], 'examName': a['exam_name']}
    if a.get('duty_attendance_status') == 'PRESENT':
        return {'success': True, 'alreadyMarked': True, 'message': f"{a['teacher_name']} was already marked present for this duty.", **info}
    if not _in_window(a):
        raise HttpError(400, 'This QR code has expired — it is only valid during the exam window.')
    execute("""UPDATE exam_invigilator_assignments SET duty_attendance_status = 'PRESENT', duty_marked_by = ?, duty_marked_at = CURRENT_TIMESTAMP, qr_token = NULL
      WHERE id = ?""", [req.user['id'], a['id']])
    log_audit(req, 'EXAM_INVIGILATION_ATTENDANCE_MARKED', 'exam_invigilator_assignments', a['id'],
              {'teacher': a['teacher_name'], 'room': a['room_number'], 'exam': a['exam_name']})
    return {'success': True, 'alreadyMarked': False, 'message': f"{a['teacher_name']} marked present for invigilation duty.", **info}

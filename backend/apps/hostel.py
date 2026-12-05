from core.http import Router, HttpError, uid, today_str
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
WARDENS = ('WARDEN', 'HEAD_WARDEN', 'ADMIN', 'PRINCIPAL')


def _branch(req):
    return req.query.get('branch_id') or req.user['branch_id']


@router.get('/hierarchy', authenticate)
def hierarchy(req):
    b = _branch(req)
    return {
        'hostels': query('SELECT * FROM hostels WHERE branch_id = ?', [b]),
        'blocks': query('SELECT hb.* FROM hostel_blocks hb JOIN hostels h ON hb.hostel_id = h.id WHERE h.branch_id = ?', [b]),
        'rooms': query("""SELECT hr.*, hb.name as block_name, hb.hostel_id FROM hostel_rooms hr JOIN hostel_blocks hb ON hr.block_id = hb.id
            JOIN hostels h ON hb.hostel_id = h.id WHERE h.branch_id = ? ORDER BY hr.floor ASC, hr.room_number ASC""", [b]),
        'beds': query("""SELECT hbed.*, hr.room_number, hr.floor, hr.block_id, sp.name as student_name, sp.register_number, sp.photo_url,
               sp.phone as student_phone, c.name as class_name, sec.name as section_name, b.name as batch_name
            FROM hostel_beds hbed JOIN hostel_rooms hr ON hbed.room_id = hr.id JOIN hostel_blocks hbl ON hr.block_id = hbl.id
            JOIN hostels h ON hbl.hostel_id = h.id LEFT JOIN student_profiles sp ON hbed.student_id = sp.id
            LEFT JOIN classes c ON sp.class_id = c.id LEFT JOIN sections sec ON sp.section_id = sec.id LEFT JOIN batches b ON sp.batch_id = b.id
            WHERE h.branch_id = ?""", [b]),
    }


@router.get('/attendance', authenticate)
def attendance(req):
    q = req.query
    branch, date = _branch(req), q.get('date') or today_str()
    sql = """SELECT sp.id as student_id, sp.name as student_name, sp.register_number, sp.photo_url, hr.id as room_id, hr.room_number, hr.floor,
           hb.name as block_name, hbed.bed_number, ha.id as attendance_id, COALESCE(ha.status, 'PRESENT') as status, ha.time, ha.remarks,
           u_w.name as warden_name
        FROM hostel_beds hbed JOIN hostel_rooms hr ON hbed.room_id = hr.id JOIN hostel_blocks hb ON hr.block_id = hb.id
        JOIN hostels h ON hb.hostel_id = h.id JOIN student_profiles sp ON hbed.student_id = sp.id
        LEFT JOIN hostel_attendance ha ON ha.student_id = sp.id AND ha.date = ? LEFT JOIN users u_w ON ha.warden_id = u_w.id
        WHERE h.branch_id = ?"""
    params = [date, branch]
    if q.get('room_id'):
        sql += ' AND hr.id = ?'; params.append(q['room_id'])
    if q.get('floor'):
        try:
            fl = int(float(q['floor']))
            sql += ' AND hr.floor = ?'; params.append(fl)
        except ValueError:
            pass
    sql += ' ORDER BY hr.floor ASC, hr.room_number ASC, hbed.bed_number ASC'
    records = query(sql, params)
    active = {o['student_id'] for o in query("""SELECT student_id FROM outpasses WHERE branch_id = ? AND status IN ('OUT', 'APPROVED')
                                                 AND DATE(requested_at) = DATE(?)""", [branch, date])}
    out = [{**r, 'isOnOutpass': r['student_id'] in active,
            'status': 'OUTPASS' if r['student_id'] in active and r['status'] == 'PRESENT' else r['status']} for r in records]
    return {'date': date, 'records': out}


@router.post('/mark', authenticate, require_roles(*WARDENS))
def mark(req):
    b = req.body
    date, time, records = b.get('date'), b.get('time') or '21:30', b.get('records')
    if not date or not isinstance(records, list):
        raise HttpError(400, 'date and records array are required.')
    with transaction() as tx:
        for r in records:
            tx.execute("""INSERT INTO hostel_attendance (id, date, time, student_id, room_id, status, warden_id, remarks)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT(date, student_id) DO UPDATE SET time = EXCLUDED.time,
                room_id = EXCLUDED.room_id, status = EXCLUDED.status, warden_id = EXCLUDED.warden_id, remarks = EXCLUDED.remarks""",
                       [uid('ha-'), date, time, r.get('student_id'), r.get('room_id'), r.get('status'), req.user['id'], r.get('remarks') or ''])
    log_audit(req, 'HOSTEL_ATTENDANCE_RECORDED', 'hostel_attendance', date, {'totalRecords': len(records), 'warden': req.user['name']})
    return {'success': True, 'message': 'Hostel attendance recorded successfully.'}


@router.get('/reports', authenticate)
def reports(req):
    q = req.query
    sql = """SELECT ha.*, sp.name as student_name, sp.register_number, hr.room_number, hr.floor, hb.name as block_name, u_w.name as warden_name
        FROM hostel_attendance ha JOIN student_profiles sp ON ha.student_id = sp.id JOIN hostel_rooms hr ON ha.room_id = hr.id
        JOIN hostel_blocks hb ON hr.block_id = hb.id JOIN hostels h ON hb.hostel_id = h.id LEFT JOIN users u_w ON ha.warden_id = u_w.id
        WHERE h.branch_id = ? AND ha.date BETWEEN ? AND ?"""
    params = [_branch(req), q.get('start_date') or '2026-09-01', q.get('end_date') or '2026-09-30']
    if q.get('student_id'):
        sql += ' AND ha.student_id = ?'; params.append(q['student_id'])
    sql += ' ORDER BY ha.date DESC, hr.room_number ASC'
    rep = query(sql, params)
    c = lambda s: sum(1 for r in rep if r['status'] == s)  # noqa
    return {'summary': {'total': len(rep), 'present': c('PRESENT'), 'absent': c('ABSENT'), 'outpass': c('OUTPASS'),
                        'leave': c('LEAVE'), 'medical': c('MEDICAL'), 'lateReturn': c('LATE_RETURN')}, 'report': rep}


@router.get('/my-room', authenticate)
def my_room(req):
    sid = req.query.get('student_id') or req.user.get('student_id')
    if not sid:
        raise HttpError(400, 'No student profile linked to this account.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied: you can only view your own room.')
    bed = query_one("""SELECT hbed.id as bed_id, hbed.bed_number, hr.id as room_id, hr.room_number, hr.floor, hr.capacity,
           hbl.id as block_id, hbl.name as block_name, h.id as hostel_id, h.name as hostel_name, h.type as hostel_type
        FROM hostel_beds hbed JOIN hostel_rooms hr ON hbed.room_id = hr.id JOIN hostel_blocks hbl ON hr.block_id = hbl.id
        JOIN hostels h ON hbl.hostel_id = h.id WHERE hbed.student_id = ?""", [sid])
    if not bed:
        return {'allotted': False, 'room': None, 'roommates': []}
    mates = query("""SELECT hbed.bed_number, sp.id as student_id, sp.name, sp.register_number, sp.photo_url, sp.phone
        FROM hostel_beds hbed JOIN student_profiles sp ON hbed.student_id = sp.id
        WHERE hbed.room_id = ? AND hbed.student_id != ? ORDER BY hbed.bed_number ASC""", [bed['room_id'], sid])
    try:
        cleaning = query("""SELECT day_of_week, task, time_slot FROM hostel_cleaning_schedule WHERE block_id = ?
            ORDER BY CASE day_of_week WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3
            WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END""", [bed['block_id']])
    except Exception:
        cleaning = []
    return {'allotted': True, 'room': bed, 'roommates': mates, 'cleaningSchedule': cleaning}


@router.post('/maintenance', authenticate)
def maintenance_create(req):
    b, sid = req.body, req.user.get('student_id')
    if not sid:
        raise HttpError(403, 'Only a student account can file a room maintenance request.')
    if not b.get('description'):
        raise HttpError(400, 'description is required.')
    bed = query_one('SELECT room_id FROM hostel_beds WHERE student_id = ?', [sid])
    if not bed:
        raise HttpError(400, 'You are not currently allotted a hostel room.')
    st = query_one('SELECT branch_id FROM student_profiles WHERE id = ?', [sid])
    id_ = uid('hmr-')
    execute("""INSERT INTO hostel_maintenance_requests (id, branch_id, student_id, room_id, category, description, status)
               VALUES (?,?,?,?,?,?,'OPEN')""",
            [id_, (st or {}).get('branch_id') or req.user['branch_id'], sid, bed['room_id'], b.get('category') or 'MAINTENANCE', b['description']])
    log_audit(req, 'HOSTEL_MAINTENANCE_REQUESTED', 'hostel_maintenance_requests', id_, {'category': b.get('category'), 'room_id': bed['room_id']})
    return {'success': True, 'id': id_, 'message': 'Maintenance request submitted to the Warden.'}, 201


@router.get('/maintenance/mine', authenticate)
def maintenance_mine(req):
    sid = req.query.get('student_id') or req.user.get('student_id')
    if not sid:
        raise HttpError(400, 'No student profile linked to this account.')
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Access denied: you can only view your own requests.')
    return {'requests': query("""SELECT hmr.*, hr.room_number FROM hostel_maintenance_requests hmr
        JOIN hostel_rooms hr ON hmr.room_id = hr.id WHERE hmr.student_id = ? ORDER BY hmr.created_at DESC""", [sid])}


@router.get('/maintenance', authenticate, require_roles(*WARDENS))
def maintenance_list(req):
    sql = """SELECT hmr.*, hr.room_number, hbl.name as block_name, sp.name as student_name, sp.register_number
        FROM hostel_maintenance_requests hmr JOIN hostel_rooms hr ON hmr.room_id = hr.id JOIN hostel_blocks hbl ON hr.block_id = hbl.id
        JOIN student_profiles sp ON hmr.student_id = sp.id WHERE hmr.branch_id = ?"""
    params = [_branch(req)]
    if req.query.get('status'):
        sql += ' AND hmr.status = ?'; params.append(req.query['status'])
    sql += ' ORDER BY hmr.created_at DESC'
    return {'requests': query(sql, params)}


@router.put('/maintenance/:id', authenticate, require_roles(*WARDENS))
def maintenance_update(req):
    st = req.body.get('status')
    if st not in ('OPEN', 'IN_PROGRESS', 'RESOLVED'):
        raise HttpError(400, 'status must be OPEN, IN_PROGRESS or RESOLVED.')
    execute("UPDATE hostel_maintenance_requests SET status = ?, resolved_at = CASE WHEN ? = 'RESOLVED' THEN CURRENT_TIMESTAMP ELSE resolved_at END WHERE id = ?",
            [st, st, req.params['id']])
    log_audit(req, 'HOSTEL_MAINTENANCE_UPDATED', 'hostel_maintenance_requests', req.params['id'], {'status': st})
    return {'success': True, 'message': 'Maintenance request updated.'}


@router.post('/rooms', authenticate, require_roles(*WARDENS))
def create_room(req):
    b = req.body
    try:
        cap = int(float(b.get('capacity')))
    except (TypeError, ValueError):
        cap = None
    if not b.get('block_id') or not b.get('room_number') or b.get('floor') is None:
        raise HttpError(400, 'block_id, room_number and floor are required.')
    if cap not in (2, 3, 4):
        raise HttpError(400, 'capacity must be 2 (double), 3 (triple) or 4 (quad) sharing.')
    if not query_one('SELECT * FROM hostel_blocks WHERE id = ?', [b['block_id']]):
        raise HttpError(404, 'Hostel block not found.')
    rid = uid('hroom-')
    execute('INSERT INTO hostel_rooms (id, block_id, room_number, floor, capacity) VALUES (?,?,?,?,?)',
            [rid, b['block_id'], b['room_number'], int(float(b['floor'])), cap])
    for i in range(1, cap + 1):
        execute('INSERT INTO hostel_beds (id, room_id, bed_number, student_id) VALUES (?,?,?,NULL)', [uid('hbed-'), rid, f'Bed {i}'])
    log_audit(req, 'HOSTEL_ROOM_CREATED', 'hostel_rooms', rid, {'room_number': b['room_number'], 'floor': b['floor'], 'capacity': cap, 'block_id': b['block_id']})
    return {'success': True, 'id': rid, 'message': f"Room {b['room_number']} ({cap}-sharing) created with {cap} beds."}, 201


@router.get('/unallocated-students', authenticate, require_roles(*WARDENS))
def unallocated(req):
    sql = """SELECT sp.id, sp.name, sp.register_number, sp.phone, sp.residence_status, sp.photo_url, c.name as class_name,
           sec.name as section_name, b.name as batch_name FROM student_profiles sp JOIN classes c ON sp.class_id = c.id
        JOIN sections sec ON sp.section_id = sec.id JOIN batches b ON sp.batch_id = b.id LEFT JOIN hostel_beds hb ON hb.student_id = sp.id
        WHERE sp.branch_id = ? AND hb.id IS NULL AND sp.residence_status = 'RESIDENT'"""
    params = [_branch(req)]
    if req.query.get('search'):
        s = f"%{req.query['search']}%"
        sql += ' AND (sp.name ILIKE ? OR sp.register_number ILIKE ?)'; params += [s, s]
    sql += ' ORDER BY sp.name ASC'
    return {'students': query(sql, params)}


@router.post('/beds/:bedId/allocate', authenticate, require_roles(*WARDENS))
def allocate(req):
    bid, sid = req.params['bedId'], req.body.get('student_id')
    if not sid:
        raise HttpError(400, 'student_id is required.')
    bed = query_one('SELECT * FROM hostel_beds WHERE id = ?', [bid])
    if not bed:
        raise HttpError(404, 'Bed not found.')
    if bed['student_id'] and bed['student_id'] != sid:
        raise HttpError(400, 'This bed is already occupied. Vacate it first.')
    if not query_one('SELECT id FROM student_profiles WHERE id = ?', [sid]):
        raise HttpError(404, 'Student not found.')
    with transaction() as tx:
        tx.execute('UPDATE hostel_beds SET student_id = NULL WHERE student_id = $1 AND id != $2', [sid, bid])
        tx.execute('UPDATE hostel_beds SET student_id = $1 WHERE id = $2', [sid, bid])
        tx.execute("UPDATE student_profiles SET residence_status = 'RESIDENT', is_hostelite = 1, hostel_room_id = $1 WHERE id = $2", [bed['room_id'], sid])
    log_audit(req, 'HOSTEL_BED_ALLOCATED', 'hostel_beds', bid, {'student_id': sid, 'room_id': bed['room_id']})
    return {'success': True, 'message': 'Student allocated to the room successfully.'}


@router.post('/beds/:bedId/vacate', authenticate, require_roles(*WARDENS))
def vacate(req):
    bid = req.params['bedId']
    bed = query_one('SELECT * FROM hostel_beds WHERE id = ?', [bid])
    if not bed:
        raise HttpError(404, 'Bed not found.')
    with transaction() as tx:
        if bed['student_id']:
            tx.execute("UPDATE student_profiles SET residence_status = 'NON_RESIDENT', is_hostelite = 0, hostel_room_id = NULL WHERE id = $1", [bed['student_id']])
        tx.execute('UPDATE hostel_beds SET student_id = NULL WHERE id = $1', [bid])
    log_audit(req, 'HOSTEL_BED_VACATED', 'hostel_beds', bid, {'previous_student_id': bed['student_id']})
    return {'success': True, 'message': 'Bed vacated successfully.'}

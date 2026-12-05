import random
import time
from core.http import Router, HttpError, uid, today_str
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from core.uploads import save_upload
from services import otp as otp_service, sms

router = Router()

DETAIL_JOINS = """FROM outpasses op JOIN student_profiles sp ON op.student_id = sp.id JOIN classes c ON sp.class_id = c.id
    JOIN sections sec ON sp.section_id = sec.id JOIN batches b ON sp.batch_id = b.id"""


@router.post('/upload-photo', authenticate)
def upload_photo(req):
    f = req.files.get('photo')
    if not f:
        raise HttpError(400, 'No photo captured or uploaded.')
    _, url = save_upload(f[0], 'pickup_photos', 'pickup-')
    return {'success': True, 'photoUrl': url}


@router.post('/request', authenticate)
def request_outpass(req):
    b = req.body
    sid = b.get('student_id')
    if not all(b.get(k) for k in ('student_id', 'reason', 'pickup_person_name', 'pickup_person_phone', 'relationship')):
        raise HttpError(400, 'Please provide all required pickup person and student details.')
    st = query_one('SELECT * FROM student_profiles WHERE id = ?', [sid])
    if not st:
        raise HttpError(404, 'Student profile not found.')
    oid = uid('op-')
    number = f"OP-{today_str().replace('-', '')}-{random.randint(100, 999)}"
    parent = b.get('parent_phone') or st['parent_phone']
    branch = st['branch_id'] or req.user['branch_id']
    code = otp_service.generate_4digit_code()
    execute("""INSERT INTO outpasses (id, outpass_number, branch_id, student_id, reason, pickup_person_name, pickup_person_phone, relationship,
        id_type, id_number, pickup_photo_url, parent_phone, parent_otp_verified, verification_code, status, requested_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?,'PENDING',CURRENT_TIMESTAMP)""",
            [oid, number, branch, sid, b['reason'], b['pickup_person_name'], b['pickup_person_phone'], b['relationship'],
             b.get('id_type') if b.get('id_type') is not None else 'Aadhaar Card', b.get('id_number') or None,
             b.get('pickup_photo_url') or None, parent, code])
    log_audit(req, 'OUTPASS_REQUESTED', 'outpasses', oid, {'outpassNumber': number, 'student': st['name'],
              'pickup': b['pickup_person_name'], 'parent_phone': parent})
    return {'success': True, 'message': 'Outpass request created. Proceed to Parent OTP Verification.',
            'outpassId': oid, 'outpassNumber': number, 'parentPhone': parent}


@router.post('/:id/send-otp', authenticate)
def send_otp(req):
    id_ = req.params['id']
    op = query_one('SELECT op.*, sp.name as student_name FROM outpasses op JOIN student_profiles sp ON op.student_id = sp.id WHERE op.id = ?', [id_])
    if not op:
        raise HttpError(404, 'Outpass not found.')
    r = otp_service.send_parent_otp(id_, op['parent_phone'], op['student_name'])
    log_audit(req, 'PARENT_OTP_SENT', 'outpasses', id_, {'parent_phone': op['parent_phone'], 'student': op['student_name']})
    p = op['parent_phone']
    return {'success': r['success'], 'message': f'OTP sent to registered parent mobile ({p[:3]}****{p[-3:]})'}


@router.post('/:id/verify-otp', authenticate)
def verify_otp(req):
    id_, code = req.params['id'], req.body.get('otp')
    if not code:
        raise HttpError(400, 'OTP is required.')
    r = otp_service.verify_otp(id_, code)
    if not r['success']:
        raise HttpError(400, r['message'])
    log_audit(req, 'PARENT_OTP_VERIFIED', 'outpasses', id_, {'verified': True})
    return {'success': True, 'message': 'Parent OTP successfully verified. Outpass forwarded to Principal for approval.'}


@router.get('/pending-principal', authenticate, require_roles('PRINCIPAL', 'ADMIN', 'HOD'))
def pending(req):
    rows = query(f"""SELECT op.*, sp.name as student_name, sp.register_number, sp.photo_url as student_photo, c.name as class_name,
           sec.name as section_name, b.name as batch_name, br.name as branch_name, br.principal_name
        {DETAIL_JOINS} JOIN branches br ON op.branch_id = br.id WHERE op.branch_id = ? AND op.status = 'PENDING'
        ORDER BY op.requested_at DESC""", [req.query.get('branch_id') or req.user['branch_id']])
    return {'pendingOutpasses': rows}


@router.post('/:id/approve', authenticate, require_roles('PRINCIPAL', 'ADMIN'))
def approve(req):
    id_ = req.params['id']
    op = query_one('SELECT * FROM outpasses WHERE id = ?', [id_])
    if not op:
        raise HttpError(404, 'Outpass not found.')
    pid = req.user['id']
    sig = f"SIG_DIGITAL_PRINCIPAL_{pid[:8]}_{op['verification_code']}_{int(time.time() * 1000)}"
    execute("UPDATE outpasses SET status = 'APPROVED', approved_by = ?, approved_at = CURRENT_TIMESTAMP, digital_signature_hash = ? WHERE id = ?", [pid, sig, id_])
    log_audit(req, 'OUTPASS_APPROVED', 'outpasses', id_, {'outpassNumber': op['outpass_number'], 'approvedBy': req.user['name'],
              'verificationCode': op['verification_code']})
    if op['parent_phone']:
        s = query_one('SELECT name FROM student_profiles WHERE id = ?', [op['student_id']])
        sms.send_async(op['branch_id'], op['parent_phone'],
                       f"SIR MV PU College: Outpass {op['outpass_number']} for {(s or {}).get('name') or 'your ward'} has been APPROVED by the Principal. Gate code: {op['verification_code']}.",
                       'OUTPASS_APPROVED', recipient_name=(s or {}).get('name'), related_entity_type='outpass', related_entity_id=id_, sent_by=pid)
    return {'success': True, 'message': f"Outpass {op['outpass_number']} approved. Verification Code: {op['verification_code']}",
            'verificationCode': op['verification_code'], 'digitalSignatureHash': sig}


@router.post('/:id/reject', authenticate, require_roles('PRINCIPAL', 'ADMIN'))
def reject(req):
    id_, reason = req.params['id'], req.body.get('reason')
    pid = req.user['id']
    op = query_one('SELECT * FROM outpasses WHERE id = ?', [id_])
    execute("UPDATE outpasses SET status = 'REJECTED', approved_by = ?, approved_at = CURRENT_TIMESTAMP, rejection_reason = ? WHERE id = ?",
            [pid, reason or 'Rejected by Principal', id_])
    log_audit(req, 'OUTPASS_REJECTED', 'outpasses', id_, {'rejection_reason': reason})
    if op and op['parent_phone']:
        s = query_one('SELECT name FROM student_profiles WHERE id = ?', [op['student_id']])
        sms.send_async(op['branch_id'], op['parent_phone'],
                       f"SIR MV PU College: Outpass {op['outpass_number']} for {(s or {}).get('name') or 'your ward'} was REJECTED. Reason: {reason or 'Not specified'}.",
                       'OUTPASS_REJECTED', recipient_name=(s or {}).get('name'), related_entity_type='outpass', related_entity_id=id_, sent_by=pid)
    return {'success': True, 'message': 'Outpass has been rejected.'}


@router.get('/gate-verify/:query', authenticate, require_roles('GATE_STAFF', 'ADMIN', 'PRINCIPAL', 'WARDEN', 'HEAD_WARDEN'))
def gate_verify(req):
    sq = req.params['query'].strip()
    op = query_one(f"""SELECT op.*, sp.name as student_name, sp.register_number, sp.photo_url as student_photo, sp.gender, sp.phone as student_phone,
           c.name as class_name, sec.name as section_name, b.name as batch_name, u_appr.name as approved_by_name,
           u_exit.name as exit_gate_staff_name, u_ret.name as return_gate_staff_name, br.name as branch_name, br.city as branch_city, br.principal_name
        {DETAIL_JOINS} JOIN branches br ON op.branch_id = br.id LEFT JOIN users u_appr ON op.approved_by = u_appr.id
        LEFT JOIN users u_exit ON op.exit_gate_staff_id = u_exit.id LEFT JOIN users u_ret ON op.return_gate_staff_id = u_ret.id
        WHERE op.branch_id = ? AND (op.outpass_number = ? OR op.verification_code = ? OR op.id = ?)""",
                   [req.query.get('branch_id') or req.user['branch_id'], sq, sq, sq])
    if not op:
        raise HttpError(404, 'No matching outpass found with this code or number.')
    return {'outpass': op}


@router.post('/:id/record-exit', authenticate, require_roles('GATE_STAFF', 'ADMIN', 'PRINCIPAL'))
def record_exit(req):
    id_ = req.params['id']
    op = query_one('SELECT * FROM outpasses WHERE id = ?', [id_])
    if not op:
        raise HttpError(404, 'Outpass not found.')
    if op['status'] != 'APPROVED':
        raise HttpError(400, f"Cannot exit. Outpass status is {op['status']}")
    execute("UPDATE outpasses SET status = 'OUT', exit_time = CURRENT_TIMESTAMP, exit_gate_staff_id = ? WHERE id = ?", [req.user['id'], id_])
    log_audit(req, 'GATE_EXIT_RECORDED', 'outpasses', id_, {'outpassNumber': op['outpass_number'], 'gateStaff': req.user['name']})
    return {'success': True, 'message': 'Student exit recorded successfully.'}


@router.post('/:id/record-return', authenticate, require_roles('GATE_STAFF', 'ADMIN', 'PRINCIPAL', 'WARDEN', 'HEAD_WARDEN'))
def record_return(req):
    id_ = req.params['id']
    op = query_one('SELECT * FROM outpasses WHERE id = ?', [id_])
    if not op:
        raise HttpError(404, 'Outpass not found.')
    if op['status'] != 'OUT':
        raise HttpError(400, f"Cannot record return. Outpass status is currently {op['status']}")
    execute("UPDATE outpasses SET status = 'RETURNED', return_time = CURRENT_TIMESTAMP, return_gate_staff_id = ? WHERE id = ?", [req.user['id'], id_])
    log_audit(req, 'GATE_RETURN_RECORDED', 'outpasses', id_, {'outpassNumber': op['outpass_number'], 'gateStaff': req.user['name']})
    return {'success': True, 'message': 'Student return recorded successfully.'}


@router.get('/register', authenticate)
def register(req):
    q = req.query
    sql = f"""SELECT op.*, sp.name as student_name, sp.register_number, sp.photo_url as student_photo, c.name as class_name,
           sec.name as section_name, b.name as batch_name, u_appr.name as approved_by_name, u_exit.name as exit_gate_staff_name,
           u_ret.name as return_gate_staff_name {DETAIL_JOINS} LEFT JOIN users u_appr ON op.approved_by = u_appr.id
        LEFT JOIN users u_exit ON op.exit_gate_staff_id = u_exit.id LEFT JOIN users u_ret ON op.return_gate_staff_id = u_ret.id
        WHERE op.branch_id = ?"""
    params = [q.get('branch_id') or req.user['branch_id']]
    if q.get('status') and q['status'] != 'ALL':
        sql += ' AND op.status = ?'; params.append(q['status'])
    if q.get('date'):
        sql += ' AND DATE(op.requested_at) = DATE(?)'; params.append(q['date'])
    if q.get('class_id'):
        sql += ' AND sp.class_id = ?'; params.append(q['class_id'])
    if q.get('search'):
        s = f"%{q['search']}%"
        sql += ' AND (sp.name LIKE ? OR sp.register_number LIKE ? OR op.outpass_number LIKE ?)'; params += [s, s, s]
    sql += ' ORDER BY op.requested_at DESC LIMIT 100'
    rows = query(sql, params)
    c = lambda s: sum(1 for o in rows if o['status'] == s)  # noqa
    return {'counts': {'total': len(rows), 'pending': c('PENDING'), 'approved': c('APPROVED'), 'out': c('OUT'),
                       'returned': c('RETURNED'), 'rejected': c('REJECTED')}, 'outpasses': rows}


@router.get('/student/:studentId', authenticate)
def student_history(req):
    sid = req.params['studentId']
    if req.user['role'] == 'STUDENT' and req.user.get('student_id') != sid:
        raise HttpError(403, 'Unauthorized to view another student outpass history.')
    return {'history': query("""SELECT op.*, u_appr.name as approved_by_name, u_exit.name as exit_staff_name, u_ret.name as return_staff_name
        FROM outpasses op LEFT JOIN users u_appr ON op.approved_by = u_appr.id LEFT JOIN users u_exit ON op.exit_gate_staff_id = u_exit.id
        LEFT JOIN users u_ret ON op.return_gate_staff_id = u_ret.id WHERE op.student_id = ? ORDER BY op.requested_at DESC""", [sid])}


@router.get('/:id/print', authenticate)
def print_outpass(req):
    op = query_one(f"""SELECT op.*, sp.name as student_name, sp.register_number, sp.photo_url as student_photo, sp.gender, sp.phone as student_phone,
           c.name as class_name, sec.name as section_name, b.name as batch_name, u_appr.name as principal_name,
           u_exit.name as exit_gate_staff_name, u_ret.name as return_gate_staff_name, br.name as college_name, br.address as college_address,
           br.phone as college_phone, br.email as college_email, br.city as college_city, br.principal_name as branch_principal
        {DETAIL_JOINS} JOIN branches br ON op.branch_id = br.id LEFT JOIN users u_appr ON op.approved_by = u_appr.id
        LEFT JOIN users u_exit ON op.exit_gate_staff_id = u_exit.id LEFT JOIN users u_ret ON op.return_gate_staff_id = u_ret.id
        WHERE op.id = ?""", [req.params['id']])
    if not op:
        raise HttpError(404, 'Outpass record not found.')
    return {'outpass': op}

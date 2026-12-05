"""Parent Connect: student <-> parent WebRTC call signalling (polling based). Port of routes/parentConnect.ts."""
import json
import logging
import re
import threading
import uuid
import datetime as dt
from zoneinfo import ZoneInfo
from core.http import Router, HttpError
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from services.push import send_push_to_user

router = Router()
log = logging.getLogger(__name__)
ADMIN_ROLES = ('ADMIN', 'PRINCIPAL', 'HEAD_WARDEN', 'WARDEN')
RING_SECONDS = 45
is_admin = lambda role: role in ADMIN_ROLES  # noqa
_ready, _lock = False, threading.Lock()
TABLES = [
    """CREATE TABLE IF NOT EXISTS pc_schedule (day_of_week INTEGER PRIMARY KEY CHECK (day_of_week BETWEEN 0 AND 6),
        start_time VARCHAR(5) NOT NULL DEFAULT '06:00', end_time VARCHAR(5) NOT NULL DEFAULT '22:00',
        max_duration_minutes INTEGER NOT NULL DEFAULT 15, is_active INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS pc_calls (id VARCHAR(64) PRIMARY KEY, student_user_id VARCHAR(64) NOT NULL, parent_user_id VARCHAR(64) NOT NULL,
        caller_user_id VARCHAR(64) NOT NULL, status VARCHAR(16) NOT NULL DEFAULT 'ringing', initiated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        started_at TIMESTAMPTZ, ended_at TIMESTAMPTZ, duration_seconds INTEGER DEFAULT 0, end_reason VARCHAR(64))""",
    """CREATE TABLE IF NOT EXISTS pc_signals (id BIGSERIAL PRIMARY KEY, call_id VARCHAR(64) NOT NULL, to_user_id VARCHAR(64) NOT NULL,
        type VARCHAR(16) NOT NULL, payload TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""",
    "CREATE TABLE IF NOT EXISTS pc_blocked (student_user_id VARCHAR(64) PRIMARY KEY, reason TEXT, created_at TIMESTAMPTZ DEFAULT NOW())",
    """CREATE TABLE IF NOT EXISTS pc_contacts (id VARCHAR(64) PRIMARY KEY, student_profile_id VARCHAR(64) NOT NULL,
        relationship VARCHAR(24) NOT NULL DEFAULT 'Father', name VARCHAR(160) NOT NULL, phone VARCHAR(24), user_id VARCHAR(64),
        is_authorized INTEGER NOT NULL DEFAULT 1, created_at TIMESTAMPTZ DEFAULT NOW())""",
    "CREATE INDEX IF NOT EXISTS idx_pc_contacts_sp ON pc_contacts(student_profile_id)",
    "CREATE INDEX IF NOT EXISTS idx_pc_signals_to ON pc_signals(to_user_id, id)",
    "CREATE INDEX IF NOT EXISTS idx_pc_calls_users ON pc_calls(student_user_id, parent_user_id)",
]


@router.use
def ensure_tables(req):
    global _ready
    if _ready:
        return
    with _lock:
        if _ready:
            return
        try:
            for t in TABLES:
                execute(t)
            if int(query_one('SELECT COUNT(*) AS c FROM pc_schedule')['c']) == 0:
                for d in range(7):
                    execute('INSERT INTO pc_schedule (day_of_week) VALUES ($1) ON CONFLICT DO NOTHING', [d])
            _ready = True
        except Exception as e:
            raise HttpError(500, f'Parent Connect setup failed: {e}')


def clean(n):
    return re.sub(r'\s*\((Student|Parent)\)\s*$', '', n or '', flags=re.I).strip()


PAIR_SQL = """SELECT sp.id AS student_profile_id, sp.user_id AS student_user_id, sp.parent_user_id, sp.name AS student_name,
       COALESCE(pu.name, sp.parent_name) AS parent_name, sp.register_number, sp.gender, sp.date_of_birth, sp.is_hostelite,
       COALESCE(sp.photo_url, su.avatar_url) AS student_avatar, pu.avatar_url AS parent_avatar, c.name AS class_name, s.name AS section_name
    FROM student_profiles sp JOIN users su ON su.id = sp.user_id AND su.is_active = 1
    JOIN users pu ON pu.id = sp.parent_user_id AND pu.is_active = 1
    LEFT JOIN classes c ON c.id = sp.class_id LEFT JOIN sections s ON s.id = sp.section_id WHERE sp.is_active = 1"""


def pairs_for(user):
    if user['role'] == 'STUDENT':
        return query(PAIR_SQL + ' AND sp.user_id = $1', [user['id']])
    if user['role'] == 'PARENT':
        return query(PAIR_SQL + ' AND sp.parent_user_id = $1', [user['id']])
    if is_admin(user['role']):
        return query(PAIR_SQL + ' ORDER BY sp.name')
    return []


def availability():
    now = dt.datetime.now(ZoneInfo('Asia/Kolkata'))
    day, hhmm = (now.weekday() + 1) % 7, now.strftime('%H:%M')
    row = query_one('SELECT * FROM pc_schedule WHERE day_of_week = $1', [day])
    if not row or not row['is_active']:
        return {'isAllowed': False, 'reason': 'Calling is switched off today by the hostel.', 'schedule': row}
    if hhmm < row['start_time'] or hhmm > row['end_time']:
        return {'isAllowed': False, 'reason': f"Calls are allowed between {row['start_time']} and {row['end_time']}.", 'schedule': row}
    return {'isAllowed': True, 'reason': None, 'schedule': row}


def end_call(id_, reason):
    execute("""UPDATE pc_calls SET status = CASE WHEN status = 'connected' THEN 'ended' WHEN status = 'ringing' THEN $2 ELSE status END,
        ended_at = NOW(), end_reason = $3,
        duration_seconds = CASE WHEN started_at IS NOT NULL THEN LEAST(GREATEST(0, EXTRACT(EPOCH FROM (NOW() - started_at))::int),
          COALESCE((SELECT max_duration_minutes FROM pc_schedule WHERE day_of_week = EXTRACT(DOW FROM started_at AT TIME ZONE 'Asia/Kolkata')::int), 15) * 60) ELSE 0 END
        WHERE id = $1 AND status IN ('ringing', 'connected')""", [id_, 'rejected' if reason == 'rejected' else 'missed', reason])


def housekeeping():
    execute("""UPDATE pc_calls SET status = 'missed', ended_at = NOW(), end_reason = 'no_answer'
               WHERE status = 'ringing' AND initiated_at < NOW() - ($1 || ' seconds')::interval""", [str(RING_SECONDS)])
    over = query("""SELECT c.id FROM pc_calls c WHERE c.status = 'connected' AND c.started_at +
        (COALESCE((SELECT max_duration_minutes FROM pc_schedule WHERE day_of_week = EXTRACT(DOW FROM c.started_at AT TIME ZONE 'Asia/Kolkata')::int), 15) || ' minutes')::interval < NOW()""")
    for c in over:
        end_call(c['id'], 'max_duration_exceeded')


def shape_call(c, me):
    if not c:
        return None
    return {'id': c['id'], 'status': c['status'], 'startedAt': c['started_at'], 'initiatedAt': c['initiated_at'], 'endReason': c['end_reason'],
            'durationSeconds': c['duration_seconds'], 'isIncoming': c['caller_user_id'] != me,
            'peerUserId': c['parent_user_id'] if c['student_user_id'] == me else c['student_user_id']}


@router.get('/contacts', authenticate)
def contacts(req):
    me = req.user
    pairs = pairs_for(me)
    blocked = {b['student_user_id'] for b in query('SELECT student_user_id FROM pc_blocked')}
    revoked = {f"{r['su']}:{r['pu']}" for r in query("""SELECT sp.user_id AS su, c.user_id AS pu FROM pc_contacts c
        JOIN student_profiles sp ON sp.id = c.student_profile_id WHERE c.is_authorized = 0 AND c.user_id IS NOT NULL""")}
    out = []
    for p in pairs:
        st = me['role'] == 'STUDENT'
        out.append({'pairKey': f"{p['student_user_id']}:{p['parent_user_id']}", 'userId': p['parent_user_id'] if st else p['student_user_id'],
                    'name': clean(p['parent_name'] if st else p['student_name']), 'role': 'PARENT' if st else 'STUDENT',
                    'gender': None if st else p['gender'], 'avatarUrl': p['parent_avatar'] if st else p['student_avatar'],
                    'relationship': 'Parent' if st else 'Your ward', 'registerNumber': p['register_number'],
                    'studentName': clean(p['student_name']), 'parentName': clean(p['parent_name']),
                    'studentUserId': p['student_user_id'], 'parentUserId': p['parent_user_id'],
                    'studentAvatar': p['student_avatar'], 'parentAvatar': p['parent_avatar'], 'studentGender': p['gender'], 'dob': p['date_of_birth'],
                    'classLabel': ' · '.join(x for x in (p['class_name'], p['section_name']) if x), 'hostelite': bool(p['is_hostelite']),
                    'blocked': p['student_user_id'] in blocked or f"{p['student_user_id']}:{p['parent_user_id']}" in revoked})
    return {'contacts': out}


@router.get('/availability', authenticate)
def avail(req):
    return availability()


@router.get('/history', authenticate)
def history(req):
    me = req.user
    where = ('c.student_user_id = $1' if me['role'] == 'STUDENT' else 'c.parent_user_id = $1' if me['role'] == 'PARENT'
             else '$1 = $1' if is_admin(me['role']) else '1 = 0')
    rows = query(f"""SELECT c.*, su.name AS student_name, pu.name AS parent_name FROM pc_calls c JOIN users su ON su.id = c.student_user_id
        JOIN users pu ON pu.id = c.parent_user_id WHERE {where} ORDER BY c.initiated_at DESC LIMIT 100""", [me['id']])
    return {'history': [{**r, 'student_name': clean(r['student_name']), 'parent_name': clean(r['parent_name']),
                         'direction': 'out' if r['caller_user_id'] == me['id'] else 'in'} for r in rows]}


@router.post('/calls', authenticate, require_roles('STUDENT', 'PARENT'))
def start_call(req):
    me = req.user
    to = (req.body or {}).get('to_user_id')
    if not to:
        raise HttpError(400, 'to_user_id is required.')
    sid = me['id'] if me['role'] == 'STUDENT' else to
    pid = me['id'] if me['role'] == 'PARENT' else to
    if not query_one('SELECT 1 FROM student_profiles WHERE user_id = $1 AND parent_user_id = $2 AND is_active = 1', [sid, pid]):
        raise HttpError(400, 'Unauthorized call: this student and parent are not linked.')
    if query_one("""SELECT 1 FROM pc_contacts c JOIN student_profiles sp ON sp.id = c.student_profile_id
                    WHERE sp.user_id = $1 AND c.user_id = $2 AND c.is_authorized = 0""", [sid, pid]):
        raise HttpError(403, "The hostel office has withdrawn this parent's calling access.")
    if query_one('SELECT 1 FROM pc_blocked WHERE student_user_id = $1', [sid]):
        raise HttpError(403, 'Calling is switched off for this student by the hostel.')
    av = availability()
    if not av['isAllowed']:
        raise HttpError(403, av['reason'])
    housekeeping()
    if query_one("SELECT 1 FROM pc_calls WHERE status IN ('ringing','connected') AND (student_user_id IN ($1,$2) OR parent_user_id IN ($1,$2))", [sid, pid]):
        raise HttpError(409, 'One of you is already on a call. Try again in a moment.')
    id_ = str(uuid.uuid4())
    execute('INSERT INTO pc_calls (id, student_user_id, parent_user_id, caller_user_id) VALUES ($1,$2,$3,$4)', [id_, sid, pid, me['id']])
    send_push_to_user(to, {'title': 'Incoming call', 'body': f"{clean(me['name'])} is calling you on Parent Connect", 'data': {'type': 'system', 'id': id_}})
    return {'callId': id_, 'maxDurationMinutes': (av['schedule'] or {}).get('max_duration_minutes', 15)}


def my_call(req):
    c = query_one('SELECT * FROM pc_calls WHERE id = $1', [req.params['id']])
    me = req.user
    if not c or (c['student_user_id'] != me['id'] and c['parent_user_id'] != me['id'] and not is_admin(me['role'])):
        raise HttpError(404, 'Call not found.')
    return c


@router.post('/calls/:id/accept', authenticate)
def accept(req):
    c = my_call(req)
    if c['caller_user_id'] == req.user['id']:
        raise HttpError(400, 'You cannot answer your own call.')
    if not execute("UPDATE pc_calls SET status = 'connected', started_at = NOW() WHERE id = $1 AND status = 'ringing'", [c['id']]):
        raise HttpError(409, 'This call is no longer ringing.')
    execute("INSERT INTO pc_signals (call_id, to_user_id, type, payload) VALUES ($1,$2,'accepted',NULL)", [c['id'], c['caller_user_id']])
    return {'success': True}


@router.post('/calls/:id/reject', authenticate)
def reject(req):
    end_call(my_call(req)['id'], 'rejected')
    return {'success': True}


@router.post('/calls/:id/end', authenticate)
def end(req):
    c, me = my_call(req), req.user
    if is_admin(me['role']) and c['student_user_id'] != me['id'] and c['parent_user_id'] != me['id']:
        reason = 'ended_by_admin'
    else:
        reason = 'cancelled' if c['status'] == 'ringing' and c['caller_user_id'] == me['id'] else 'hangup'
    end_call(c['id'], reason)
    if reason == 'ended_by_admin':
        log_audit(req, 'PARENT_CONNECT_CALL_ENDED', 'pc_calls', c['id'], {})
    return {'success': True}


@router.post('/calls/:id/signal', authenticate)
def signal(req):
    c, me = my_call(req), req.user
    if c['student_user_id'] != me['id'] and c['parent_user_id'] != me['id']:
        raise HttpError(403, 'Not your call.')
    b = req.body or {}
    if b.get('type') not in ('offer', 'answer', 'ice'):
        raise HttpError(400, 'Bad signal type.')
    if c['status'] not in ('ringing', 'connected'):
        raise HttpError(409, 'Call is over.')
    to = c['parent_user_id'] if c['student_user_id'] == me['id'] else c['student_user_id']
    execute('INSERT INTO pc_signals (call_id, to_user_id, type, payload) VALUES ($1,$2,$3,$4)', [c['id'], to, b['type'], json.dumps(b.get('payload'))])
    return {'success': True}


@router.get('/poll', authenticate)
def poll(req):
    me = req.user
    if me['role'] not in ('STUDENT', 'PARENT'):
        return {'call': None, 'signals': [], 'known': None}
    housekeeping()
    try:
        after = int(float(req.query.get('after') or 0))
    except ValueError:
        after = 0
    live = query_one("""SELECT * FROM pc_calls WHERE status IN ('ringing','connected') AND (student_user_id = $1 OR parent_user_id = $1)
                        ORDER BY initiated_at DESC LIMIT 1""", [me['id']])
    known = None
    if req.query.get('call_id'):
        known = query_one('SELECT * FROM pc_calls WHERE id = $1 AND (student_user_id = $2 OR parent_user_id = $2)', [str(req.query['call_id']), me['id']])
    sigs = query('SELECT id, call_id, type, payload FROM pc_signals WHERE to_user_id = $1 AND id > $2 ORDER BY id LIMIT 200', [me['id'], after])
    import random
    if random.random() < 0.05:
        execute("DELETE FROM pc_signals WHERE created_at < NOW() - INTERVAL '1 hour'")
    return {'call': shape_call(live, me['id']), 'known': shape_call(known, me['id']),
            'signals': [{'id': int(s['id']), 'callId': s['call_id'], 'type': s['type'], 'payload': json.loads(s['payload']) if s['payload'] else None} for s in sigs]}


@router.get('/schedule', authenticate)
def get_schedule(req):
    return {'schedule': query('SELECT * FROM pc_schedule ORDER BY day_of_week')}


@router.put('/schedule', authenticate, require_roles(*ADMIN_ROLES))
def put_schedule(req):
    rows = req.body.get('schedule') if isinstance((req.body or {}).get('schedule'), list) else []
    ok = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')
    for r in rows:
        st, en = r.get('start_time') or '', r.get('end_time') or ''
        if not ok.match(st) or not ok.match(en) or en <= st:
            raise HttpError(400, 'Each day needs a valid start time before its end time.')
        try:
            mx = float(r.get('max_duration_minutes'))
        except (TypeError, ValueError):
            mx = -1
        if not (1 <= mx <= 120):
            raise HttpError(400, 'Maximum call length must be 1 to 120 minutes.')
        execute('UPDATE pc_schedule SET start_time=$1, end_time=$2, max_duration_minutes=$3, is_active=$4 WHERE day_of_week=$5',
                [st, en, mx, 1 if r.get('is_active') else 0, int(float(r.get('day_of_week')))])
    log_audit(req, 'PARENT_CONNECT_SCHEDULE_UPDATED', 'pc_schedule', 'all', {'days': len(rows)})
    return {'success': True}


@router.get('/live', authenticate, require_roles(*ADMIN_ROLES))
def live(req):
    housekeeping()
    rows = query("""SELECT c.*, su.name AS student_name, pu.name AS parent_name FROM pc_calls c JOIN users su ON su.id = c.student_user_id
        JOIN users pu ON pu.id = c.parent_user_id WHERE c.status IN ('ringing','connected') ORDER BY c.initiated_at DESC""")
    st = query_one("""SELECT COUNT(*) FILTER (WHERE initiated_at > NOW() - INTERVAL '24 hours') AS calls_24h,
        COUNT(*) FILTER (WHERE initiated_at > NOW() - INTERVAL '24 hours' AND status = 'ended') AS completed_24h,
        COUNT(*) FILTER (WHERE initiated_at > NOW() - INTERVAL '24 hours' AND status IN ('missed','rejected')) AS missed_24h,
        COALESCE(SUM(duration_seconds) FILTER (WHERE initiated_at > NOW() - INTERVAL '24 hours'), 0) AS seconds_24h FROM pc_calls""")
    n = lambda k: int(st[k] or 0)  # noqa
    return {'live': [{**r, 'student_name': clean(r['student_name']), 'parent_name': clean(r['parent_name'])} for r in rows],
            'stats': {'calls24h': n('calls_24h'), 'completed24h': n('completed_24h'), 'missed24h': n('missed_24h'), 'seconds24h': n('seconds_24h')}}


@router.post('/students/:studentUserId/block', authenticate, require_roles(*ADMIN_ROLES))
def block(req):
    b = req.body or {}
    blocked, sid = bool(b.get('blocked')), req.params['studentUserId']
    if blocked:
        execute('INSERT INTO pc_blocked (student_user_id, reason) VALUES ($1,$2) ON CONFLICT (student_user_id) DO UPDATE SET reason = EXCLUDED.reason', [sid, b.get('reason') or None])
    else:
        execute('DELETE FROM pc_blocked WHERE student_user_id = $1', [sid])
    log_audit(req, 'PARENT_CONNECT_BLOCKED' if blocked else 'PARENT_CONNECT_UNBLOCKED', 'pc_blocked', sid, {})
    return {'success': True}


def puc_level(cls):
    n = (cls or '').lower()
    if re.search(r'(^|[^a-z0-9])(2|ii|12|2nd|second)(\s|nd|th|$|[^a-z0-9])|12th|2 ?puc|ii ?pu', n):
        return 'II PU'
    if re.search(r'(^|[^a-z0-9])(1|i|11|1st|first)(\s|st|th|$|[^a-z0-9])|11th|1 ?puc|i ?pu', n):
        return 'I PU'
    return ''


def relation_for(name):
    return 'Mother' if re.match(r'^\s*(mrs|ms|smt|miss|shrimati)\b', name, re.I) else 'Father'


def seed_contacts():
    for m in query("""SELECT sp.id, sp.parent_name, sp.parent_phone, sp.parent_user_id, pu.name AS pu_name, pu.phone AS pu_phone
        FROM student_profiles sp LEFT JOIN users pu ON pu.id = sp.parent_user_id
        WHERE sp.is_active = 1 AND NOT EXISTS (SELECT 1 FROM pc_contacts c WHERE c.student_profile_id = sp.id)"""):
        name = clean(m['parent_name'] or m['pu_name'])
        if not name:
            continue
        execute('INSERT INTO pc_contacts (id, student_profile_id, relationship, name, phone, user_id) VALUES ($1,$2,$3,$4,$5,$6)',
                [str(uuid.uuid4()), m['id'], relation_for(name), name, m['parent_phone'] or m['pu_phone'] or None, m['parent_user_id'] or None])


@router.get('/register', authenticate, require_roles(*ADMIN_ROLES))
def register(req):
    seed_contacts()
    rows = query("""SELECT sp.id, sp.user_id, sp.name, sp.register_number, sp.gender, sp.date_of_birth, COALESCE(sp.photo_url, su.avatar_url) AS photo,
          c.name AS class_name, s.name AS section_name, ROW_NUMBER() OVER (ORDER BY sp.register_number, sp.id) AS tab_no,
          COALESCE((SELECT SUM(duration_seconds) FROM pc_calls k WHERE k.student_user_id = sp.user_id), 0) AS talk_seconds,
          (SELECT COUNT(*) FROM pc_calls k WHERE k.student_user_id = sp.user_id AND k.status <> 'ringing') AS call_count,
          EXISTS (SELECT 1 FROM pc_blocked b WHERE b.student_user_id = sp.user_id) AS blocked,
          (SELECT COUNT(*) FROM pc_contacts pc WHERE pc.student_profile_id = sp.id AND pc.is_authorized = 1) AS allowed_contacts
        FROM student_profiles sp LEFT JOIN users su ON su.id = sp.user_id LEFT JOIN classes c ON c.id = sp.class_id LEFT JOIN sections s ON s.id = sp.section_id
        WHERE sp.is_active = 1 ORDER BY sp.register_number, sp.id""")
    return {'students': [{'id': r['id'], 'userId': r['user_id'], 'name': clean(r['name']), 'registerNumber': r['register_number'], 'gender': r['gender'],
                          'dob': r['date_of_birth'], 'photo': r['photo'], 'classLabel': ' · '.join(x for x in (r['class_name'], r['section_name']) if x),
                          'level': puc_level(r['class_name']), 'tab': f"TAB-{int(r['tab_no']):03d}", 'talkSeconds': int(r['talk_seconds']),
                          'callCount': int(r['call_count']), 'enabled': not r['blocked'], 'allowedContacts': int(r['allowed_contacts'])} for r in rows]}


@router.get('/register/:id', authenticate, require_roles(*ADMIN_ROLES))
def register_detail(req):
    seed_contacts()
    sp = query_one('SELECT id, user_id FROM student_profiles WHERE id = $1', [req.params['id']])
    if not sp:
        raise HttpError(404, 'Student not found.')
    cs = query("SELECT id, relationship, name, phone, is_authorized FROM pc_contacts WHERE student_profile_id = $1 ORDER BY CASE relationship WHEN 'Father' THEN 0 WHEN 'Mother' THEN 1 ELSE 2 END, created_at", [sp['id']])
    calls = query("""SELECT k.id, k.status, k.initiated_at, k.duration_seconds, k.end_reason, k.caller_user_id, k.parent_user_id,
          COALESCE(pc.name, pu.name) AS who, COALESCE(pc.relationship, 'Parent') AS relationship, COALESCE(pc.phone, pu.phone) AS phone
        FROM pc_calls k LEFT JOIN users pu ON pu.id = k.parent_user_id LEFT JOIN pc_contacts pc ON pc.student_profile_id = $2 AND pc.user_id = k.parent_user_id
        WHERE k.student_user_id = $1 ORDER BY k.initiated_at DESC LIMIT 60""", [sp['user_id'], sp['id']])
    return {'contacts': [{'id': c['id'], 'relationship': c['relationship'], 'name': clean(c['name']), 'phone': c['phone'] or '', 'authorized': c['is_authorized'] == 1} for c in cs],
            'calls': [{'id': k['id'], 'status': k['status'], 'at': k['initiated_at'], 'seconds': k['duration_seconds'] or 0,
                       'direction': 'outgoing' if k['caller_user_id'] == sp['user_id'] else 'incoming', 'name': clean(k['who']),
                       'relationship': k['relationship'], 'phone': k['phone'] or ''} for k in calls]}


PHONE_OK = re.compile(r'^[+0-9][0-9 \-]{6,18}$')


@router.post('/register/:id/contacts', authenticate, require_roles(*ADMIN_ROLES))
def add_contact(req):
    b = req.body or {}
    if b.get('relationship') not in ('Father', 'Mother', 'Guardian') or not str(b.get('name') or '').strip():
        raise HttpError(400, 'Choose Father, Mother or Guardian and enter a name.')
    if b.get('phone') and not PHONE_OK.match(str(b['phone']).strip()):
        raise HttpError(400, 'Enter a valid phone number.')
    id_ = str(uuid.uuid4())
    execute('INSERT INTO pc_contacts (id, student_profile_id, relationship, name, phone) VALUES ($1,$2,$3,$4,$5)',
            [id_, req.params['id'], b['relationship'], str(b['name']).strip(), str(b['phone']).strip() if b.get('phone') else None])
    log_audit(req, 'PARENT_CONNECT_CONTACT_ADDED', 'pc_contacts', id_, {'student': req.params['id']})
    return {'success': True, 'id': id_}


@router.put('/contacts/:id', authenticate, require_roles(*ADMIN_ROLES))
def edit_contact(req):
    b = req.body or {}
    if b.get('phone') and not PHONE_OK.match(str(b['phone']).strip()):
        raise HttpError(400, 'Enter a valid phone number.')
    n = execute("UPDATE pc_contacts SET name = COALESCE(NULLIF($1,''), name), phone = $2 WHERE id = $3",
                [str(b['name']).strip() if b.get('name') else '', str(b['phone']).strip() if b.get('phone') else None, req.params['id']])
    if not n:
        raise HttpError(404, 'Contact not found.')
    log_audit(req, 'PARENT_CONNECT_CONTACT_EDITED', 'pc_contacts', req.params['id'], {})
    return {'success': True}


@router.post('/contacts/:id/authorize', authenticate, require_roles(*ADMIN_ROLES))
def authorize(req):
    on = bool((req.body or {}).get('authorized'))
    if not execute('UPDATE pc_contacts SET is_authorized = $1 WHERE id = $2', [1 if on else 0, req.params['id']]):
        raise HttpError(404, 'Contact not found.')
    log_audit(req, 'PARENT_CONNECT_ACCESS_RESTORED' if on else 'PARENT_CONNECT_ACCESS_REVOKED', 'pc_contacts', req.params['id'], {})
    return {'success': True}

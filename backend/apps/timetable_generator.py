"""Timetable Generator - port of routes/timetableGenerator.ts (rules live in services/timetable_engine.py)."""
import json
from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit
from services.notify import create_notification
from services.push import send_push_to_user
from services import timetable_engine as eng

router = Router()
ADMIN = require_roles('ADMIN', 'PRINCIPAL')
router.use(authenticate)


def parse_days(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [s.strip() for s in v.split(',') if s.strip()]
    return []


def _j(v, default):
    if v is None or v == '':
        return default
    return json.loads(v) if isinstance(v, str) else v


def to_config_input(row):
    return {'working_days': parse_days(row['working_days']), 'college_start_time': row['college_start_time'],
            'college_end_time': row['college_end_time'], 'period_duration_minutes': row['period_duration_minutes'],
            'breaks': _j(row.get('breaks_json'), []), 'use_room_allocation': bool(row.get('use_room_allocation'))}


ENTRY_INSERT = """INSERT INTO timetable_draft_entries
  (id, draft_id, day_of_week, period_number, start_time, end_time, subject_id, class_id, section_id, batch_id, room_id, teacher_id)
  VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)"""


def _entry_params(eid, draft_id, e):
    return [eid, draft_id, e['day_of_week'], e['period_number'], e['start_time'], e['end_time'], e['subject_id'],
            e['class_id'], e['section_id'], e['batch_id'], e.get('room_id'), e['teacher_id']]


@router.get('/academic-years', ADMIN)
def academic_years(req):
    return {'academicYears': query('SELECT * FROM academic_years ORDER BY is_current DESC, name DESC')}


@router.get('/configs', ADMIN)
def configs(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    return {'configs': query("""SELECT c.*, ay.name as academic_year_name FROM timetable_configs c
      LEFT JOIN academic_years ay ON c.academic_year_id = ay.id WHERE c.branch_id = $1 ORDER BY c.created_at DESC""", [branch])}


@router.post('/configs', ADMIN)
def create_config(req):
    b = req.body
    if not all(b.get(k) for k in ('academic_year_id', 'name', 'working_days', 'college_start_time', 'college_end_time', 'period_duration_minutes')):
        raise HttpError(400, 'academic_year_id, name, working_days, college_start_time, college_end_time and period_duration_minutes are required.')
    cid = uid('ttcfg-')
    execute("""INSERT INTO timetable_configs (id, branch_id, academic_year_id, name, working_days, college_start_time, college_end_time,
        period_duration_minutes, breaks_json, use_room_allocation, status, created_by) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'DRAFT',$11)""",
            [cid, b.get('branch_id') or req.user['branch_id'], b['academic_year_id'], b['name'], ','.join(parse_days(b['working_days'])),
             b['college_start_time'], b['college_end_time'], b['period_duration_minutes'], json.dumps(b.get('breaks') or []),
             0 if b.get('use_room_allocation') is False else 1, req.user['id']])
    log_audit(req, 'TIMETABLE_CONFIG_CREATED', 'timetable_configs', cid, {'name': b['name']})
    return {'success': True, 'id': cid}, 201


@router.get('/configs/:id', ADMIN)
def get_config(req):
    cid = req.params['id']
    config = query_one('SELECT * FROM timetable_configs WHERE id = $1', [cid])
    if not config:
        raise HttpError(404, 'Config not found.')
    return {'config': config,
            'requirements': query("""SELECT r.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name
              FROM subject_requirements r JOIN subjects s ON r.subject_id = s.id JOIN classes c ON r.class_id = c.id
              JOIN sections sec ON r.section_id = sec.id WHERE r.config_id = $1""", [cid]),
            'availability': query("""SELECT a.*, u.name as teacher_name, tp.employee_id FROM teacher_availability a
              JOIN teacher_profiles tp ON a.teacher_id = tp.id JOIN users u ON tp.user_id = u.id WHERE a.config_id = $1""", [cid]),
            'unavailablePeriods': query('SELECT * FROM teacher_unavailable_periods WHERE config_id = $1', [cid]),
            'drafts': query('SELECT * FROM timetable_drafts WHERE config_id = $1 ORDER BY created_at DESC', [cid])}


@router.put('/configs/:id', ADMIN)
def update_config(req):
    cid, b = req.params['id'], req.body
    ura = b.get('use_room_allocation')
    execute("""UPDATE timetable_configs SET name = COALESCE($1, name), working_days = COALESCE($2, working_days),
        college_start_time = COALESCE($3, college_start_time), college_end_time = COALESCE($4, college_end_time),
        period_duration_minutes = COALESCE($5, period_duration_minutes), breaks_json = COALESCE($6, breaks_json),
        use_room_allocation = COALESCE($7, use_room_allocation), academic_year_id = COALESCE($8, academic_year_id) WHERE id = $9""",
            [b.get('name') or None, ','.join(parse_days(b['working_days'])) if b.get('working_days') else None,
             b.get('college_start_time') or None, b.get('college_end_time') or None, b.get('period_duration_minutes') or None,
             json.dumps(b['breaks']) if b.get('breaks') else None, None if ura is None else (1 if ura else 0),
             b.get('academic_year_id') or None, cid])
    log_audit(req, 'TIMETABLE_CONFIG_UPDATED', 'timetable_configs', cid, b)
    return {'success': True}


@router.delete('/configs/:id', ADMIN)
def delete_config(req):
    cid = req.params['id']
    execute('DELETE FROM timetable_configs WHERE id = $1', [cid])
    log_audit(req, 'TIMETABLE_CONFIG_DELETED', 'timetable_configs', cid, {})
    return {'success': True}


@router.put('/configs/:id/requirements', ADMIN)
def put_requirements(req):
    cid, reqs = req.params['id'], req.body.get('requirements')
    if not isinstance(reqs, list):
        raise HttpError(400, 'requirements[] is required.')
    with transaction() as tx:
        tx.execute('DELETE FROM subject_requirements WHERE config_id = $1', [cid])
        for r in reqs:
            tx.execute("""INSERT INTO subject_requirements (id, config_id, subject_id, class_id, section_id, periods_per_week, avoid_repeat_same_day)
              VALUES ($1,$2,$3,$4,$5,$6,$7)""", [uid('ttreq-'), cid, r['subject_id'], r['class_id'], r['section_id'], r['periods_per_week'],
                                                  0 if r.get('avoid_repeat_same_day') is False else 1])
    return {'success': True, 'count': len(reqs)}


@router.get('/configs/:id/suggested-requirements', ADMIN)
def suggested_requirements(req):
    c = query_one('SELECT branch_id FROM timetable_configs WHERE id = $1', [req.params['id']])
    if not c:
        raise HttpError(404, 'Config not found.')
    rows = query("""SELECT DISTINCT ta.subject_id, ta.class_id, ta.section_id, s.name as subject_name, s.code as subject_code,
        c.name as class_name, sec.name as section_name FROM teacher_assignments ta JOIN subjects s ON ta.subject_id = s.id
        JOIN classes c ON ta.class_id = c.id JOIN sections sec ON ta.section_id = sec.id WHERE c.branch_id = $1""", [c['branch_id']])
    return {'suggestions': [{**r, 'periods_per_week': 4, 'avoid_repeat_same_day': True} for r in rows]}


@router.put('/configs/:id/availability', ADMIN)
def put_availability(req):
    cid, b = req.params['id'], req.body
    avail = b.get('availability')
    if not isinstance(avail, list):
        raise HttpError(400, 'availability[] is required.')
    with transaction() as tx:
        tx.execute('DELETE FROM teacher_availability WHERE config_id = $1', [cid])
        for a in avail:
            tx.execute('INSERT INTO teacher_availability (id, config_id, teacher_id, available_days, max_hours_per_week) VALUES ($1,$2,$3,$4,$5)',
                       [uid('ttavail-'), cid, a['teacher_id'], ','.join(parse_days(a.get('available_days'))), a.get('max_hours_per_week')])
        if isinstance(b.get('unavailable_periods'), list):
            tx.execute('DELETE FROM teacher_unavailable_periods WHERE config_id = $1', [cid])
            for u in b['unavailable_periods']:
                tx.execute('INSERT INTO teacher_unavailable_periods (id, config_id, teacher_id, day_of_week, period_number) VALUES ($1,$2,$3,$4,$5)',
                           [uid('ttunavail-'), cid, u['teacher_id'], u['day_of_week'], u['period_number']])
    return {'success': True}


@router.get('/configs/:id/suggested-availability', ADMIN)
def suggested_availability(req):
    c = query_one('SELECT branch_id FROM timetable_configs WHERE id = $1', [req.params['id']])
    if not c:
        raise HttpError(404, 'Config not found.')
    rows = query("""SELECT DISTINCT tp.id as teacher_id, u.name as teacher_name, tp.employee_id FROM teacher_profiles tp
      JOIN users u ON tp.user_id = u.id JOIN departments d ON tp.department_id = d.id WHERE d.branch_id = $1 ORDER BY u.name ASC""", [c['branch_id']])
    return {'suggestions': [{**t, 'available_days': [], 'max_hours_per_week': 20} for t in rows]}


@router.get('/configs/:id/periods-preview', ADMIN)
def periods_preview(req):
    c = query_one('SELECT * FROM timetable_configs WHERE id = $1', [req.params['id']])
    if not c:
        raise HttpError(404, 'Config not found.')
    return {'periods': eng.build_periods(to_config_input(c))}


def load_inputs(config_id):
    config = query_one('SELECT * FROM timetable_configs WHERE id = $1', [config_id])
    if not config:
        return None
    reqs = [{'id': r['id'], 'subject_id': r['subject_id'], 'class_id': r['class_id'], 'section_id': r['section_id'],
             'periods_per_week': r['periods_per_week'], 'avoid_repeat_same_day': bool(r['avoid_repeat_same_day'])}
            for r in query('SELECT * FROM subject_requirements WHERE config_id = $1', [config_id])]
    asg = query("""SELECT ta.subject_id, ta.class_id, ta.section_id, ta.batch_id, ta.teacher_id FROM teacher_assignments ta
      JOIN classes c ON ta.class_id = c.id WHERE c.branch_id = $1""", [config['branch_id']])
    avail = [{'teacher_id': a['teacher_id'], 'available_days': parse_days(a['available_days']), 'max_hours_per_week': a['max_hours_per_week']}
             for a in query('SELECT teacher_id, available_days, max_hours_per_week FROM teacher_availability WHERE config_id = $1', [config_id])]
    unav = query('SELECT teacher_id, day_of_week, period_number FROM teacher_unavailable_periods WHERE config_id = $1', [config_id])
    rooms = [r['id'] for r in query('SELECT id FROM rooms WHERE branch_id = $1', [config['branch_id']])]
    return {'config': config, 'requirements': reqs, 'assignments': asg, 'availability': avail, 'unavailablePeriods': unav, 'roomIds': rooms}


@router.post('/configs/:id/generate', ADMIN)
def generate(req):
    cid = req.params['id']
    inp = load_inputs(cid)
    if not inp:
        raise HttpError(404, 'Config not found.')
    if not inp['requirements']:
        raise HttpError(400, 'Add at least one subject requirement before generating.')
    res = eng.generate_draft_entries(to_config_input(inp['config']), inp['requirements'], inp['assignments'], inp['availability'],
                                     inp['unavailablePeriods'], inp['roomIds'])
    entries, issues = res['entries'], res['issues']
    did = uid('ttdraft-')
    status = 'CONFLICTS_FOUND' if issues else 'GENERATED'
    with transaction() as tx:
        tx.execute('INSERT INTO timetable_drafts (id, config_id, status, issues_json, generated_at) VALUES ($1,$2,$3,$4,CURRENT_TIMESTAMP)',
                   [did, cid, status, json.dumps(issues)])
        for e in entries:
            tx.execute(ENTRY_INSERT, _entry_params(uid('ttentry-'), did, e))
    log_audit(req, 'TIMETABLE_GENERATED', 'timetable_drafts', did, {'config_id': cid, 'entries': len(entries), 'issues': len(issues)})
    return {'success': True, 'draftId': did, 'status': status, 'entriesCreated': len(entries), 'issues': issues}, 201


@router.post('/drafts/:id/regenerate-conflicts', ADMIN)
def regenerate_conflicts(req):
    did = req.params['id']
    draft = query_one('SELECT * FROM timetable_drafts WHERE id = $1', [did])
    if not draft:
        raise HttpError(404, 'Draft not found.')
    inp = load_inputs(draft['config_id'])
    if not inp:
        raise HttpError(404, 'Config not found.')
    all_entries = query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did])
    conflicting = {e['id'] for c in eng.compute_conflicts(all_entries) for e in c['entries']}
    if not conflicting:
        return {'success': True, 'message': 'No conflicts to regenerate.', 'regenerated': 0}
    keep = [e for e in all_entries if e['id'] not in conflicting]
    to_regen = [e for e in all_entries if e['id'] in conflicting]
    reqs = [r for r in inp['requirements'] if any(e['class_id'] == r['class_id'] and e['section_id'] == r['section_id'] and e['subject_id'] == r['subject_id'] for e in to_regen)]
    with transaction() as tx:
        tx.execute('DELETE FROM timetable_draft_entries WHERE id = ANY($1::text[])', [list(conflicting)])
        adjusted = []
        for r in reqs:
            kept = sum(1 for e in keep if e['class_id'] == r['class_id'] and e['section_id'] == r['section_id'] and e['subject_id'] == r['subject_id'])
            left = max(0, r['periods_per_week'] - kept)
            if left > 0:
                adjusted.append({**r, 'periods_per_week': left})
        gen = eng.generate_draft_entries(to_config_input(inp['config']), adjusted, inp['assignments'], inp['availability'],
                                         inp['unavailablePeriods'], inp['roomIds'])
        for e in gen['entries']:
            tx.execute(ENTRY_INSERT, _entry_params(uid('ttentry-'), did, e))
        new_entries, new_issues = gen['entries'], gen['issues']
        remaining = tx.query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did])
        status = 'CONFLICTS_FOUND' if (eng.compute_conflicts(remaining) or new_issues) else 'GENERATED'
        tx.execute('UPDATE timetable_drafts SET status = $1, issues_json = $2 WHERE id = $3', [status, json.dumps(new_issues), did])
    log_audit(req, 'TIMETABLE_REGENERATED_CONFLICTS', 'timetable_drafts', did, {'regenerated': len(conflicting)})
    return {'success': True, 'regenerated': len(conflicting), 'newEntries': len(new_entries), 'issues': new_issues}


@router.get('/drafts/:id', ADMIN)
def get_draft(req):
    did = req.params['id']
    draft = query_one('SELECT * FROM timetable_drafts WHERE id = $1', [did])
    if not draft:
        raise HttpError(404, 'Draft not found.')
    entries = query("""SELECT de.*, s.name as subject_name, s.code as subject_code, c.name as class_name, sec.name as section_name,
        b.name as batch_name, r.room_number, u.name as teacher_name, tp.employee_id FROM timetable_draft_entries de
      JOIN subjects s ON de.subject_id = s.id JOIN classes c ON de.class_id = c.id JOIN sections sec ON de.section_id = sec.id
      JOIN batches b ON de.batch_id = b.id LEFT JOIN rooms r ON de.room_id = r.id JOIN teacher_profiles tp ON de.teacher_id = tp.id
      JOIN users u ON tp.user_id = u.id WHERE de.draft_id = $1
      ORDER BY CASE de.day_of_week WHEN 'MONDAY' THEN 1 WHEN 'TUESDAY' THEN 2 WHEN 'WEDNESDAY' THEN 3
        WHEN 'THURSDAY' THEN 4 WHEN 'FRIDAY' THEN 5 WHEN 'SATURDAY' THEN 6 ELSE 7 END, de.period_number ASC""", [did])
    return {'draft': draft, 'entries': entries, 'issues': _j(draft.get('issues_json'), [])}


@router.get('/drafts/:id/conflicts', ADMIN)
def draft_conflicts(req):
    did = req.params['id']
    out = []
    for c in eng.compute_conflicts(query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did])):
        details = [query_one("""SELECT de.*, s.name as subject_name, c.name as class_name, sec.name as section_name, u.name as teacher_name
          FROM timetable_draft_entries de JOIN subjects s ON de.subject_id = s.id JOIN classes c ON de.class_id = c.id
          JOIN sections sec ON de.section_id = sec.id JOIN teacher_profiles tp ON de.teacher_id = tp.id JOIN users u ON tp.user_id = u.id
          WHERE de.id = $1""", [e['id']]) for e in c['entries']]
        out.append({**c, 'entries': details})
    d = query_one('SELECT issues_json FROM timetable_drafts WHERE id = $1', [did])
    return {'conflicts': out, 'issues': _j(d and d.get('issues_json'), [])}


@router.get('/drafts/:id/workload', ADMIN)
def draft_workload(req):
    did = req.params['id']
    draft = query_one('SELECT * FROM timetable_drafts WHERE id = $1', [did])
    if not draft:
        raise HttpError(404, 'Draft not found.')
    inp = load_inputs(draft['config_id'])
    if not inp:
        raise HttpError(404, 'Config not found.')
    wl = eng.compute_workload(inp['requirements'], inp['assignments'], query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did]))
    ids = [w['teacher_id'] for w in wl]
    names = {t['id']: t['name'] for t in query('SELECT tp.id, u.name FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id WHERE tp.id = ANY($1::text[])', [ids])} if ids else {}
    return {'workload': [{**w, 'teacher_name': names.get(w['teacher_id']) or 'Unknown'} for w in wl]}


def _status_after_edit(draft_id):
    allr = query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [draft_id])
    d = query_one('SELECT issues_json FROM timetable_drafts WHERE id = $1', [draft_id])
    issues = _j(d and d.get('issues_json'), [])
    execute('UPDATE timetable_drafts SET status = $1 WHERE id = $2',
            ['CONFLICTS_FOUND' if (eng.compute_conflicts(allr) or issues) else 'GENERATED', draft_id])


@router.put('/drafts/:draftId/entries/:entryId', ADMIN)
def edit_entry(req):
    did, eid = req.params['draftId'], req.params['entryId']
    existing = query_one('SELECT * FROM timetable_draft_entries WHERE id = $1 AND draft_id = $2', [eid, did])
    if not existing:
        raise HttpError(404, 'Entry not found.')
    upd = {**existing, **req.body}
    others = query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1 AND id != $2', [did, eid])
    would = [c for c in eng.compute_conflicts([*others, upd]) if any(e['id'] == eid for e in c['entries'])]
    if would:
        raise HttpError(409, 'This change conflicts with an existing hard constraint (teacher, class, or room already booked at that time).', conflicts=would)
    execute("""UPDATE timetable_draft_entries SET day_of_week = $1, period_number = $2, start_time = $3, end_time = $4, subject_id = $5,
        class_id = $6, section_id = $7, batch_id = $8, room_id = $9, teacher_id = $10 WHERE id = $11""",
            [upd['day_of_week'], upd['period_number'], upd['start_time'], upd['end_time'], upd['subject_id'], upd['class_id'],
             upd['section_id'], upd['batch_id'], upd.get('room_id') or None, upd['teacher_id'], eid])
    _status_after_edit(did)
    log_audit(req, 'TIMETABLE_ENTRY_EDITED', 'timetable_draft_entries', eid, req.body)
    return {'success': True}


@router.post('/drafts/:draftId/entries', ADMIN)
def add_entry(req):
    did, b = req.params['draftId'], req.body
    others = query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did])
    would = [c for c in eng.compute_conflicts([*others, {'id': 'candidate', **b}]) if any(e['id'] == 'candidate' for e in c['entries'])]
    if would:
        raise HttpError(409, 'This slot conflicts with an existing hard constraint.', conflicts=would)
    eid = uid('ttentry-')
    execute(ENTRY_INSERT, _entry_params(eid, did, {**b, 'room_id': b.get('room_id') or None}))
    log_audit(req, 'TIMETABLE_ENTRY_ADDED', 'timetable_draft_entries', eid, b)
    return {'success': True, 'id': eid}, 201


@router.delete('/drafts/:draftId/entries/:entryId', ADMIN)
def delete_entry(req):
    eid = req.params['entryId']
    execute('DELETE FROM timetable_draft_entries WHERE id = $1', [eid])
    log_audit(req, 'TIMETABLE_ENTRY_REMOVED', 'timetable_draft_entries', eid, {})
    return {'success': True}


@router.post('/drafts/:id/mark-ready', ADMIN)
def mark_ready(req):
    did = req.params['id']
    conflicts = eng.compute_conflicts(query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did]))
    d = query_one('SELECT issues_json FROM timetable_drafts WHERE id = $1', [did])
    issues = _j(d and d.get('issues_json'), [])
    if conflicts or issues:
        raise HttpError(400, 'Cannot mark ready — unresolved conflicts or unfulfilled subject hours remain.', conflicts=conflicts, issues=issues)
    execute("UPDATE timetable_drafts SET status = 'READY_FOR_APPROVAL' WHERE id = $1", [did])
    return {'success': True}


@router.post('/drafts/:id/publish', ADMIN)
def publish(req):
    did = req.params['id']
    draft = query_one('SELECT * FROM timetable_drafts WHERE id = $1', [did])
    if not draft:
        raise HttpError(404, 'Draft not found.')
    config = query_one('SELECT * FROM timetable_configs WHERE id = $1', [draft['config_id']])
    if not config:
        raise HttpError(404, 'Config not found.')
    entries = query('SELECT * FROM timetable_draft_entries WHERE draft_id = $1', [did])
    if not entries:
        raise HttpError(400, 'This draft has no entries to publish.')
    conflicts = eng.compute_conflicts(entries)
    if conflicts:
        raise HttpError(400, 'Cannot publish while conflicts remain unresolved.', conflicts=conflicts)
    pairs = list(dict.fromkeys((e['class_id'], e['section_id']) for e in entries))
    cond = ' OR '.join(f'(class_id = ${i * 2 + 2} AND section_id = ${i * 2 + 3})' for i in range(len(pairs)))
    prev = query(f'SELECT DISTINCT teacher_id FROM timetable_entries WHERE branch_id = $1 AND ({cond})',
                 [config['branch_id'], *[x for p in pairs for x in p]])
    with transaction() as tx:
        for cls, sec in pairs:
            tx.execute('DELETE FROM timetable_entries WHERE branch_id = $1 AND class_id = $2 AND section_id = $3', [config['branch_id'], cls, sec])
        for e in entries:
            tx.execute("""INSERT INTO timetable_entries (id, branch_id, day_of_week, period_number, start_time, end_time, subject_id, class_id,
              section_id, batch_id, room_id, teacher_id) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)""",
                       [uid('tte-'), config['branch_id'], e['day_of_week'], e['period_number'], e['start_time'], e['end_time'], e['subject_id'],
                        e['class_id'], e['section_id'], e['batch_id'], e['room_id'], e['teacher_id']])
        tx.execute("UPDATE timetable_drafts SET status = 'PUBLISHED', published_at = CURRENT_TIMESTAMP, published_by = $1 WHERE id = $2", [req.user['id'], did])
    affected = list(dict.fromkeys([*(e['teacher_id'] for e in entries), *(t['teacher_id'] for t in prev)]))
    for tid in affected:
        tu = query_one('SELECT u.id as user_id FROM teacher_profiles tp JOIN users u ON tp.user_id = u.id WHERE tp.id = $1', [tid])
        if not tu:
            continue
        sample = next((e for e in entries if e['teacher_id'] == tid), None)
        msg = 'Your timetable has been updated.'
        if sample:
            subj = query_one('SELECT name FROM subjects WHERE id = $1', [sample['subject_id']])
            cls = query_one('SELECT name FROM classes WHERE id = $1', [sample['class_id']])
            sec = query_one('SELECT name FROM sections WHERE id = $1', [sample['section_id']])
            d = sample['day_of_week']
            msg = f"Your timetable has been updated. {d[:1] + d[1:].lower()} {sample['start_time']}: {(subj or {}).get('name', '')} — {(cls or {}).get('name', '')}{(sec or {}).get('name', '')}."
        create_notification(tu['user_id'], 'Timetable Updated', msg, 'timetable')
        send_push_to_user(tu['user_id'], {'title': 'Timetable Updated', 'body': msg, 'data': {'type': 'timetable', 'id': did}})
    log_audit(req, 'TIMETABLE_PUBLISHED', 'timetable_drafts', did, {'config_id': draft['config_id'], 'entries': len(entries), 'notified': len(affected)})
    return {'success': True, 'entriesPublished': len(entries), 'teachersNotified': len(affected)}


_DAY_ORDER = """CASE te.day_of_week WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3
  WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END"""


@router.get('/mine')
def mine(req):
    u = req.user
    sid = u.get('student_id')
    if u['role'] == 'STUDENT' and not sid:
        raise HttpError(400, 'No student profile linked to this account.')
    st = query_one('SELECT class_id, section_id, batch_id, branch_id FROM student_profiles WHERE id = $1', [sid]) if sid else None
    q = req.query
    cls = (st and st['class_id']) or q.get('class_id')
    sec = (st and st['section_id']) or q.get('section_id')
    bat = (st and st['batch_id']) or q.get('batch_id')
    if not cls or not sec or not bat:
        raise HttpError(400, 'class_id, section_id and batch_id are required (or a linked student profile).')
    return {'entries': query(f"""SELECT te.*, s.name as subject_name, r.room_number, u.name as teacher_name FROM timetable_entries te
      JOIN subjects s ON te.subject_id = s.id JOIN rooms r ON te.room_id = r.id JOIN teacher_profiles tp ON te.teacher_id = tp.id
      JOIN users u ON tp.user_id = u.id WHERE te.class_id = $1 AND te.section_id = $2 AND te.batch_id = $3
      ORDER BY {_DAY_ORDER}, te.period_number ASC""", [cls, sec, bat])}


@router.get('/all-classes', require_roles('ADMIN', 'PRINCIPAL'))
def all_classes(req):
    branch = req.query.get('branch_id') or req.user['branch_id']
    rows = query(f"""SELECT te.*, s.name as subject_name, s.code as subject_code, r.room_number, u.name as teacher_name,
        c.name as class_name, sec.name as section_name, b.name as batch_name FROM timetable_entries te
      JOIN subjects s ON te.subject_id = s.id JOIN rooms r ON te.room_id = r.id JOIN teacher_profiles tp ON te.teacher_id = tp.id
      JOIN users u ON tp.user_id = u.id JOIN classes c ON te.class_id = c.id JOIN sections sec ON te.section_id = sec.id
      JOIN batches b ON te.batch_id = b.id WHERE te.branch_id = ?
      ORDER BY c.name ASC, sec.name ASC, b.name ASC, {_DAY_ORDER}, te.period_number ASC""", [branch])
    groups = {}
    for e in rows:
        k = f"{e['class_id']}|{e['section_id']}|{e['batch_id']}"
        g = groups.setdefault(k, {'class_id': e['class_id'], 'section_id': e['section_id'], 'batch_id': e['batch_id'], 'class_name': e['class_name'],
                                  'section_name': e['section_name'], 'batch_name': e['batch_name'], 'entries': []})
        g['entries'].append(e)
    return {'groups': list(groups.values())}

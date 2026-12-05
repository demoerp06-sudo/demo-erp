"""Pure constraint-solving logic for the Timetable Generator (port of services/timetableGeneratorEngine.ts). No DB access."""
import math


def _key(*parts):
    return '|'.join(str(p) for p in parts)


def _t2m(t):
    parts = [int(x) for x in str(t).split(':')]
    return parts[0] * 60 + (parts[1] if len(parts) > 1 else 0)


def _m2t(mins):
    return f'{(mins // 60) % 24:02d}:{mins % 60:02d}'


def build_periods(config):
    start, end = _t2m(config['college_start_time']), _t2m(config['college_end_time'])
    dur = config['period_duration_minutes']
    total = max(0, math.floor((end - start) / dur))
    break_after = {b['after_period'] for b in (config.get('breaks') or [])}
    periods, teaching = [], 0
    for slot in range(total):
        s = start + slot * dur
        if teaching in break_after:
            break_after.discard(teaching)
            continue
        teaching += 1
        periods.append({'period_number': teaching, 'start_time': _m2t(s), 'end_time': _m2t(s + dur)})
    return periods


def generate_draft_entries(config, requirements, assignments, availability, unavailable_periods, room_ids):
    periods = build_periods(config)
    working_days = config['working_days']
    entries, issues = [], []
    avail = {a['teacher_id']: a for a in availability}
    unavailable = {_key(u['teacher_id'], u['day_of_week'], u['period_number']) for u in unavailable_periods}
    units = []
    for r in requirements:
        matches = [a for a in assignments if a['subject_id'] == r['subject_id'] and a['class_id'] == r['class_id'] and a['section_id'] == r['section_id']]
        if not matches:
            issues.append({'type': 'MISSING_TEACHER', 'requirement_id': r['id'], 'subject_id': r['subject_id'], 'class_id': r['class_id'],
                           'section_id': r['section_id'], 'message': 'No teacher is assigned to this subject for this class/section yet.'})
            continue
        for m in matches:
            units.append({'requirement_id': r['id'], 'subject_id': r['subject_id'], 'class_id': r['class_id'], 'section_id': r['section_id'],
                          'batch_id': m['batch_id'], 'teacher_id': m['teacher_id'], 'periods_needed': r['periods_per_week'],
                          'avoid_repeat_same_day': r['avoid_repeat_same_day']})

    def days_for(tid):
        a = avail.get(tid)
        allowed = [d for d in a['available_days'] if d in working_days] if a else working_days
        return allowed if allowed else working_days

    units_sorted = sorted(units, key=lambda u: (len(days_for(u['teacher_id'])), -u['periods_needed']))
    hours, t_used, c_used, r_used, sc_day, t_day_periods = {}, set(), set(), set(), set(), {}

    def try_place(u):
        days = days_for(u['teacher_id'])
        sck = lambda d: _key(u['subject_id'], u['class_id'], u['section_id'], u['batch_id'], d)
        day_order = sorted(days, key=lambda d: 1 if sck(d) in sc_day else 0)
        a = avail.get(u['teacher_id'])
        max_hours = a['max_hours_per_week'] if a and a.get('max_hours_per_week') is not None else 40
        for day in day_order:
            repeats = sck(day) in sc_day
            has_unused = any(sck(d) not in sc_day for d in day_order)
            if u['avoid_repeat_same_day'] and repeats and has_unused:
                continue
            used_today = t_day_periods.get(_key(u['teacher_id'], day), [])

            def dist(p):
                return 0 if not used_today else min(abs(x - p['period_number']) for x in used_today)
            for p in sorted(periods, key=dist):
                if hours.get(u['teacher_id'], 0) + 1 > max_hours:
                    break
                pn = p['period_number']
                if _key(u['teacher_id'], day, pn) in unavailable or _key(u['teacher_id'], day, pn) in t_used:
                    continue
                ck = _key(u['class_id'], u['section_id'], u['batch_id'], day, pn)
                if ck in c_used:
                    continue
                room = None
                if config.get('use_room_allocation') and room_ids:
                    room = next((r for r in room_ids if _key(r, day, pn) not in r_used), None)
                    if room is None:
                        continue
                entries.append({'day_of_week': day, 'period_number': pn, 'start_time': p['start_time'], 'end_time': p['end_time'],
                                'subject_id': u['subject_id'], 'class_id': u['class_id'], 'section_id': u['section_id'],
                                'batch_id': u['batch_id'], 'room_id': room, 'teacher_id': u['teacher_id'], 'requirement_id': u['requirement_id']})
                hours[u['teacher_id']] = hours.get(u['teacher_id'], 0) + 1
                t_used.add(_key(u['teacher_id'], day, pn))
                c_used.add(ck)
                if room:
                    r_used.add(_key(room, day, pn))
                sc_day.add(sck(day))
                t_day_periods.setdefault(_key(u['teacher_id'], day), []).append(pn)
                return True
        return False

    for u in units_sorted:
        placed = sum(1 for _ in range(u['periods_needed']) if try_place(u))
        if placed < u['periods_needed']:
            issues.append({'type': 'UNFULFILLED_SUBJECT_HOURS', 'requirement_id': u['requirement_id'], 'subject_id': u['subject_id'],
                           'class_id': u['class_id'], 'section_id': u['section_id'], 'batch_id': u['batch_id'], 'teacher_id': u['teacher_id'],
                           'periods_short': u['periods_needed'] - placed,
                           'message': f"Could only place {placed} of {u['periods_needed']} required periods/week — teacher availability, hour cap, or free slots ran out."})
    return {'entries': entries, 'issues': issues}


def compute_conflicts(entries):
    by_t, by_c, by_r = {}, {}, {}
    for e in entries:
        by_t.setdefault(_key(e['teacher_id'], e['day_of_week'], e['period_number']), []).append(e)
        by_c.setdefault(_key(e['class_id'], e['section_id'], e['batch_id'], e['day_of_week'], e['period_number']), []).append(e)
        if e.get('room_id'):
            by_r.setdefault(_key(e['room_id'], e['day_of_week'], e['period_number']), []).append(e)
    out = []
    for k, g in by_t.items():
        if len(g) > 1:
            tid, day, pn = k.split('|')
            out.append({'type': 'TEACHER_CONFLICT', 'day_of_week': day, 'period_number': int(pn), 'key_id': tid, 'entries': g})
    for g in by_c.values():
        if len(g) > 1:
            e0 = g[0]
            out.append({'type': 'CLASS_CONFLICT', 'day_of_week': e0['day_of_week'], 'period_number': e0['period_number'],
                        'key_id': _key(e0['class_id'], e0['section_id'], e0['batch_id']), 'entries': g})
    for g in by_r.values():
        if len(g) > 1:
            e0 = g[0]
            out.append({'type': 'ROOM_CONFLICT', 'day_of_week': e0['day_of_week'], 'period_number': e0['period_number'], 'key_id': e0['room_id'], 'entries': g})
    return out


def compute_workload(requirements, assignments, entries):
    req_by, asg_by = {}, {}
    for r in requirements:
        for m in assignments:
            if m['subject_id'] == r['subject_id'] and m['class_id'] == r['class_id'] and m['section_id'] == r['section_id']:
                req_by[m['teacher_id']] = req_by.get(m['teacher_id'], 0) + r['periods_per_week']
    for e in entries:
        asg_by[e['teacher_id']] = asg_by.get(e['teacher_id'], 0) + 1
    rows = []
    for tid in list(dict.fromkeys([*req_by, *asg_by])):
        req, asg = req_by.get(tid, 0), asg_by.get(tid, 0)
        rows.append({'teacher_id': tid, 'required_hours': req, 'assigned_hours': asg, 'remaining_hours': max(0, req - asg),
                     'status': 'Complete' if asg >= req else 'Pending'})
    return rows

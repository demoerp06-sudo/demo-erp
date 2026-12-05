"""Exam allocation engine - port of services/examAllocationEngine.ts. Pure logic (dict-based, camelCase keys kept)."""
import math

BENCH_COLUMNS = 5


def room_capacity(room):
    return room['benches'] * room['seatsPerBench']


def select_rooms_automatic(batches, priority_room_by_batch, available_rooms, already_used_room_ids):
    """batches: [{classId, sectionId, label, studentIds}]; priority_room_by_batch: {'classId:sectionId': roomId}."""
    rooms_by_id = {r['roomId']: r for r in available_rooms}
    used = {}
    plan = []
    unallocated = 0

    def remaining_cap(rid):
        r = rooms_by_id.get(rid)
        return 0 if not r else room_capacity(r) - used.get(rid, 0)

    def commit(rid, count, is_priority, batch):
        used[rid] = used.get(rid, 0) + count
        entry = next((p for p in plan if p['roomId'] == rid), None)
        if entry is None:
            entry = {'roomId': rid, 'capacity': room_capacity(rooms_by_id[rid]), 'isPriorityRoom': is_priority, 'studentsAssigned': 0}
            if is_priority:
                entry['priorityClassId'] = batch['classId']
                entry['prioritySectionId'] = batch['sectionId']
            plan.append(entry)
        elif is_priority and not entry['isPriorityRoom']:
            entry['isPriorityRoom'] = True
            entry['priorityClassId'] = batch['classId']
            entry['prioritySectionId'] = batch['sectionId']
        entry['studentsAssigned'] += count

    exam_batch_room_ids = set(priority_room_by_batch.values())

    def generic_pool():
        pool = [r for r in available_rooms if r['isAvailableForExams'] and r['roomId'] not in already_used_room_ids]
        return sorted(pool, key=lambda r: (0 if r['roomId'] in exam_batch_room_ids else 1, room_capacity(r)))

    remaining_by_batch = [len(b['studentIds']) for b in batches]
    for i, batch in enumerate(batches):
        remaining = remaining_by_batch[i]
        if remaining == 0:
            continue
        prid = priority_room_by_batch.get(f"{batch['classId']}:{batch['sectionId']}")
        if prid and prid in rooms_by_id and prid not in already_used_room_ids:
            if rooms_by_id[prid]['isAvailableForExams']:
                free = remaining_cap(prid)
                if free > 0:
                    take = min(free, remaining)
                    commit(prid, take, True, batch)
                    remaining_by_batch[i] = remaining - take

    for i, batch in enumerate(batches):
        remaining = remaining_by_batch[i]
        if remaining == 0:
            continue
        while remaining > 0:
            open_rooms = sorted((p for p in plan if p['capacity'] - p['studentsAssigned'] > 0), key=lambda p: p['capacity'] - p['studentsAssigned'])
            if open_rooms:
                o = open_rooms[0]
                take = min(o['capacity'] - o['studentsAssigned'], remaining)
                used[o['roomId']] = used.get(o['roomId'], 0) + take
                o['studentsAssigned'] += take
                remaining -= take
                continue
            cand = next((r for r in generic_pool() if remaining_cap(r['roomId']) == room_capacity(r) and not any(p['roomId'] == r['roomId'] for p in plan)), None)
            if not cand:
                unallocated += remaining
                break
            take = min(remaining_cap(cand['roomId']), remaining)
            commit(cand['roomId'], take, False, batch)
            remaining -= take

    required = sum(len(b['studentIds']) for b in batches)
    selected = sum(p['capacity'] for p in plan)
    return {'plan': plan, 'requiredSeats': required, 'selectedCapacity': selected,
            'unusedSeats': max(0, selected - required + unallocated), 'unallocatedStudents': unallocated}


def generate_room_seat_slots(benches, seats_per_bench, layout):
    rows = math.ceil(benches / BENCH_COLUMNS)
    grid, counter = [], 1
    for _ in range(rows):
        row = []
        for _ in range(BENCH_COLUMNS):
            if counter <= benches:
                row.append(counter); counter += 1
            else:
                row.append(0)
        grid.append(row)
    cells = []
    if layout == 'ZIGZAG':
        for r in range(rows):
            cols = list(range(BENCH_COLUMNS)) if r % 2 == 0 else list(reversed(range(BENCH_COLUMNS)))
            for c in cols:
                if grid[r][c]:
                    cells.append({'bench': grid[r][c], 'row': r + 1})
    else:
        visited = set()
        last_row, last_col = rows - 1, BENCH_COLUMNS - 1

        def add(r, c):
            if r < 0 or r >= rows or c < 0 or c > last_col or (r, c) in visited or not grid[r][c]:
                return
            visited.add((r, c))
            cells.append({'bench': grid[r][c], 'row': r + 1})
        for r in range(last_row + 1):
            add(r, 0)
        for c in range(1, last_col + 1):
            add(last_row, c)
        for r in range(last_row - 1, -1, -1):
            add(r, last_col)
        for r in range(rows):
            for c in range(BENCH_COLUMNS):
                add(r, c)
    slots, n = [], 1
    for cell in cells:
        for s in range(1, seats_per_bench + 1):
            slots.append({'bench': cell['bench'], 'seatInBench': s, 'seatNumber': n, 'row': cell['row']})
            n += 1
    return slots


def assign_seats_in_room(slots, groups, separate_same_class):
    seated = []
    queues = [{**g, 'remaining': list(g['studentIds'])} for g in groups if g['studentIds']]

    def pick(last):
        if not queues:
            return None
        if separate_same_class and len(queues) > 1:
            c = next((q for q in queues if f"{q['classId']}:{q['sectionId']}" != last and q['remaining']), None)
            if c:
                return c
        return next((q for q in queues if q['remaining']), None)

    last = None
    for slot in slots:
        g = pick(last)
        if not g:
            break
        sid = g['remaining'].pop(0)
        seated.append({'studentId': sid, 'classId': g['classId'], 'sectionId': g['sectionId'], 'bench': slot['bench'],
                       'seatNumber': slot['seatNumber'], 'row': slot['row']})
        last = f"{g['classId']}:{g['sectionId']}"
        queues[:] = [q for q in queues if q['remaining']]
    return {'seated': seated, 'overflow': [s for q in queues for s in q['remaining']]}


def select_invigilators_automatic(rooms, available_teachers):
    pool = sorted((dict(t) for t in available_teachers if t['isAvailable']), key=lambda t: t['currentInvigilationCount'])
    plan, unfilled, used = [], [], set()
    for room in rooms:
        nxt = next((t for t in pool if t['teacherId'] not in used), None)
        if not nxt:
            unfilled.append(room['roomId'])
            continue
        plan.append({'roomId': room['roomId'], 'teacherId': nxt['teacherId']})
        used.add(nxt['teacherId'])
        nxt['currentInvigilationCount'] += 1
        pool.sort(key=lambda t: t['currentInvigilationCount'])
    return {'plan': plan, 'unfilledRoomIds': unfilled}


def time_ranges_overlap(start_a, end_a, start_b, end_b):
    return start_a < end_b and end_a > start_b


def summarize_allocation(expected_student_ids, allocations):
    conflicts, seat_seen, stu_seen = [], set(), set()
    for a in allocations:
        sk = f"{a['roomId']}:{a['seatNumber']}"
        if sk in seat_seen:
            conflicts.append(f"Duplicate seat {a['seatNumber']} in room {a['roomId']}")
        seat_seen.add(sk)
        if a['studentId'] in stu_seen:
            conflicts.append(f"Student {a['studentId']} allocated more than one seat")
        stu_seen.add(a['studentId'])
    allocated = {a['studentId'] for a in allocations}
    unalloc = [i for i in expected_student_ids if i not in allocated]
    return {'totalStudents': len(expected_student_ids), 'allocated': len(allocated), 'unallocated': len(unalloc),
            'roomsUsed': len({a['roomId'] for a in allocations}), 'seatsUsed': len(allocations), 'conflicts': conflicts}

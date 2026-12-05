"""Question paper engine - port of services/questionPaperEngine.ts (4-set P/Q/R/S exam suite generation)."""
import datetime as dt
import random
import string
import time
from core.question_pools import query_question_pool
from core.http import now_iso


def _b36(n):
    chars, out = string.digits + string.ascii_lowercase, ''
    while n:
        n, r = divmod(n, 36)
        out = chars[r] + out
    return out or '0'


def _int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def get_subject_meta(subject, klass):
    sql = """SELECT chapter, count(*) as total_questions,
          count(*) FILTER (WHERE q_type = 'mcq' OR q_type = 'MCQ' OR q_type IS NULL) as mcq_count,
          count(*) FILTER (WHERE q_type ILIKE '%numeric%' OR q_type ILIKE '%integer%') as numeric_count,
          count(*) FILTER (WHERE q_type ILIKE '%match%') as match_count,
          count(*) FILTER (WHERE q_type ILIKE '%assertion%') as assertion_count,
          ARRAY_AGG(DISTINCT topic) FILTER (WHERE topic IS NOT NULL AND topic <> '') as topics
        FROM questions WHERE chapter IS NOT NULL AND chapter <> '' GROUP BY chapter ORDER BY chapter ASC"""
    r = query_question_pool(subject, klass, sql)
    return {'poolKey': r['poolKey'], 'subject': subject, 'klass': klass,
            'chapters': [{'chapter': x['chapter'], 'totalQuestions': _int(x['total_questions']), 'mcqCount': _int(x['mcq_count']),
                          'numericCount': _int(x['numeric_count']), 'matchCount': _int(x['match_count']),
                          'assertionCount': _int(x['assertion_count']), 'topics': (x['topics'] or [])[:15]} for x in r['rows']]}


def search_questions(subject, klass, chapter=None, topic=None, qType=None, keyword=None, examTag=None, limit=None, offset=None):
    params, cond = [], ['1=1']

    def add(sql, *vals):
        base = len(params)
        for v in vals:
            params.append(v)
        cond.append(sql.format(*[f'${base + i + 1}' for i in range(len(vals))]))
    if chapter: add('chapter = {}', chapter)
    if topic: add('topic ILIKE {}', f'%{topic}%')
    if qType: add('q_type ILIKE {}', f'%{qType}%')
    if keyword: add('(question ILIKE {} OR chapter ILIKE {})', f'%{keyword}%', f'%{keyword}%')
    if examTag: add('{} = ANY(exams)', examTag)
    limit, offset = int(limit or 50), int(offset or 0)
    where = ' AND '.join(cond)
    total = _int(query_question_pool(subject, klass, f'SELECT count(*) as total FROM questions WHERE {where}', params)['rows'][0]['total'])
    r = query_question_pool(subject, klass, f'SELECT * FROM questions WHERE {where} ORDER BY created_at DESC NULLS LAST, id ASC LIMIT {limit} OFFSET {offset}', params)
    return {'total': total, 'limit': limit, 'offset': offset, 'poolKey': r['poolKey'], 'questions': r['rows']}


def _permute(questions, set_code):
    qs = list(questions)
    n = len(qs)
    if set_code == 'P' or n <= 1:
        return qs
    if set_code == 'Q':
        odds, evens = qs[1::2], qs[0::2]
        return odds + evens[::-1]
    if set_code == 'R':
        out = []
        for i in range(0, n, 4):
            out.extend(qs[i:i + 4][::-1])
        return out[::-1]
    mid = n // 2
    return qs[mid:] + qs[:mid]


def _shuffle_options(q):
    opts = [{'key': k, 'text': q.get(f'opt_{k.lower()}') or ''} for k in 'ABCD']
    opts = [o for o in opts if o['text'].strip()]
    orig = str(q.get('correct_option') or 'A').upper().strip()
    if len(opts) < 4:
        return {'optA': q.get('opt_a') or '', 'optB': q.get('opt_b') or '', 'optC': q.get('opt_c') or '', 'optD': q.get('opt_d') or '', 'correctOption': orig}
    correct = next((o for o in opts if o['key'] == orig), opts[0])
    sh = opts[:]
    random.shuffle(sh)
    out, new_correct = {}, 'A'
    for i, it in enumerate(sh):
        if it is correct:
            new_correct = 'ABCD'[i]
        out['opt' + 'ABCD'[i]] = it['text']
    return {**out, 'correctOption': new_correct}


def generate_exam_suite(bp):
    inst_name = bp.get('institutionName') or 'SIR MV PU COLLEGE - SHIVAMOGGA CAMPUS'
    year = bp.get('academicYear') or '2026-2027'
    exam_id = f"EXAM-{_b36(int(time.time() * 1000)).upper()}-{''.join(random.choices(string.ascii_uppercase + string.digits, k=4))}"
    subjects = bp['subjects']
    neg0 = (subjects[0].get('negativeMarks') if subjects else 0) or 0
    default_inst = [
        'Write your Roll Number clearly in the box provided and darken the corresponding bubbles on the OMR sheet.',
        f'Each correct answer carries marks specified in the section header. Negative marking will be applied as configured ({neg0} marks deducted per wrong response).',
        'Darken only ONE bubble per question on the OMR Answer Sheet using Blue / Black Ball Point Pen.',
        'No rough work is permitted on the OMR Answer Sheet. Use the blank pages at the end of this booklet.',
        'Use of calculators, log tables, smart watches, or mobile devices is strictly prohibited.']
    instructions = bp.get('instructions') or default_inst
    base = []
    for cfg in subjects:
        pool_key = f"{str(cfg['subject']).upper()}_{cfg['klass']}"
        ids = (bp.get('selectedQuestionIds') or {}).get(pool_key)
        if ids:
            ph = ','.join(f'${i + 1}' for i in range(len(ids)))
            sel = query_question_pool(cfg['subject'], cfg['klass'], f'SELECT * FROM questions WHERE id IN ({ph})', ids)['rows']
        else:
            chapters = cfg.get('chapters') or []
            need = int(cfg.get('questionCount') or 15)
            where, params = '1=1', []
            if chapters:
                where += ' AND chapter = ANY($1)'; params.append(chapters)
            sel = query_question_pool(cfg['subject'], cfg['klass'], f'SELECT * FROM questions WHERE {where} ORDER BY RANDOM() LIMIT {need}', params)['rows']
        base.append((cfg, sel))
    total_q = sum(len(s) for _, s in base)
    total_m = sum(len(s) * c['marksPerQuestion'] for c, s in base)
    sets = {}
    for code in 'PQRS':
        gq, sections, key, sols = 1, [], {}, []
        for cfg, qs in base:
            lst = []
            for raw in _permute(qs, code):
                n = gq; gq += 1
                a, b, c, d = (raw.get(f'opt_{x}') or '' for x in 'abcd')
                correct = str(raw.get('correct_option') or 'A').upper().strip()
                if bp.get('shuffleOptions') and code != 'P':
                    s = _shuffle_options(raw)
                    a, b, c, d, correct = s['optA'], s['optB'], s['optC'], s['optD'], s['correctOption']
                cq = {'id': f"{code}-{n}-{raw['id']}", 'originalId': raw['id'], 'qNumber': n,
                      'subject': raw.get('subject') or cfg['subject'], 'klass': raw.get('klass') or cfg['klass'],
                      'chapter': raw.get('chapter') or 'General', 'topic': raw.get('topic'), 'qType': raw.get('q_type') or 'MCQ',
                      'question': raw.get('question') or '', 'optA': a, 'optB': b, 'optC': c, 'optD': d, 'correctOption': correct,
                      'solutionText': raw.get('solution_text') or f'The correct option is ({correct}).',
                      'marks': cfg['marksPerQuestion'], 'negativeMarks': cfg['negativeMarks'], 'assertion': raw.get('assertion'),
                      'reason': raw.get('reason'), 'columnA': raw.get('column_a'), 'columnB': raw.get('column_b'),
                      'matchOptions': raw.get('match_options'), 'numAnswer': raw.get('num_answer')}
                lst.append(cq)
                key[n] = correct
                sols.append({'qNumber': n, 'subject': cq['subject'], 'chapter': cq['chapter'], 'correctOption': correct,
                             'solutionText': cq['solutionText'] or f'Correct Answer: Option ({correct})'})
            sections.append({'name': f"SECTION - {str(cfg['subject']).upper()} (Class {cfg['klass']})", 'subject': cfg['subject'],
                             'instructions': f"Questions {lst[0]['qNumber'] if lst else 1} to {lst[-1]['qNumber'] if lst else 1}. Each question carries {cfg['marksPerQuestion']} mark(s).",
                             'questions': lst})
        sets[code] = {'setCode': code, 'title': bp['title'], 'institutionName': inst_name, 'academicYear': year,
                      'durationMinutes': bp.get('durationMinutes') or 180, 'totalMarks': total_m, 'totalQuestions': total_q,
                      'instructions': instructions, 'sections': sections, 'answerKey': key, 'solutions': sols}
    flat = {c: [q for s in sets[c]['sections'] for q in s['questions']] for c in 'PQRS'}
    matrix = []
    for qp in flat['P']:
        def find(c):
            return next((q for q in flat[c] if q['originalId'] == qp['originalId']), qp)
        qq, qr, qs = find('Q'), find('R'), find('S')
        matrix.append({'baseNumber': qp['qNumber'], 'subject': qp['subject'], 'chapter': qp['chapter'], 'setKeys': {
            'P': {'qNumber': qp['qNumber'], 'correct': qp['correctOption']}, 'Q': {'qNumber': qq['qNumber'], 'correct': qq['correctOption']},
            'R': {'qNumber': qr['qNumber'], 'correct': qr['correctOption']}, 'S': {'qNumber': qs['qNumber'], 'correct': qs['correctOption']}}})
    return {'examId': exam_id, 'title': bp['title'], 'pattern': bp.get('pattern'), 'institutionName': inst_name, 'academicYear': year,
            'durationMinutes': bp.get('durationMinutes'), 'totalMarks': total_m, 'totalQuestions': total_q, 'instructions': instructions,
            'createdAt': now_iso(), 'sets': sets, 'masterAnswerKeyMatrix': matrix}

"""Paper Studio - port of routes/paperStudio.ts (read-only on the 8 question DBs; ps_docs shared store)."""
import json
import math
import random
import re
import threading
import time
from functools import wraps
from core.http import Router, HttpError
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.question_pools import query_question_pool

router = Router()
router.use(authenticate)
router.use(require_roles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL'))

_memo, _memo_lock = {}, threading.Lock()


def _studio(cache=False):
    """Paper Studio error shape ({detail}) + optional 5-minute GET memo (same as the Express middleware)."""
    def deco(fn):
        @wraps(fn)
        def w(req):
            key = req.raw.get_full_path()
            if cache:
                with _memo_lock:
                    hit = _memo.get(key)
                if hit and time.time() - hit[0] < 300:
                    return hit[1]
            try:
                out = fn(req)
            except HttpError as e:
                if e.status in (400, 404) and 'detail' in e.extra:
                    return {'detail': e.extra['detail']}, e.status
                raise
            except Exception as e:
                st = getattr(e, 'status', 502)
                return {'detail': 'Unknown database.' if st == 404 else f'Database error: {e}'}, st
            if cache and not isinstance(out, tuple):
                with _memo_lock:
                    if len(_memo) > 400:
                        _memo.pop(next(iter(_memo)))
                    _memo[key] = (time.time(), out)
            return out
        return w
    return deco


_ready = False


def _ensure():
    global _ready
    if not _ready:
        execute("""CREATE TABLE IF NOT EXISTS ps_docs (
          kind TEXT NOT NULL, id TEXT NOT NULL, data JSONB NOT NULL, updated_at TIMESTAMPTZ DEFAULT NOW(), updated_by TEXT,
          PRIMARY KEY (kind, id))""")
        _ready = True


KINDS = ['questions', 'papers', 'documents']


def _kind(req):
    if req.params['kind'] not in KINDS:
        raise HttpError(404, 'Not Found')


@router.get('/store/:kind')
def store_list(req):
    _kind(req); _ensure()
    return [r['data'] for r in query('SELECT data FROM ps_docs WHERE kind = $1 ORDER BY updated_at DESC', [req.params['kind']])]


@router.get('/store/:kind/:id')
def store_get(req):
    _kind(req); _ensure()
    r = query_one('SELECT data FROM ps_docs WHERE kind = $1 AND id = $2', [req.params['kind'], req.params['id']])
    return r['data'] if r else None


@router.put('/store/:kind/:id')
def store_put(req):
    b = req.body
    if req.params['kind'] not in KINDS or not isinstance(b, dict) or not b:
        raise HttpError(400, 'Bad Request')
    _ensure()
    execute("""INSERT INTO ps_docs (kind, id, data, updated_by) VALUES ($1,$2,$3,$4)
      ON CONFLICT (kind, id) DO UPDATE SET data = EXCLUDED.data, updated_at = NOW(), updated_by = EXCLUDED.updated_by""",
            [req.params['kind'], req.params['id'], json.dumps({**b, 'id': req.params['id']}), (req.user or {}).get('id')])
    return {'success': True}


@router.delete('/store/:kind/:id')
def store_delete(req):
    _kind(req); _ensure()
    execute('DELETE FROM ps_docs WHERE kind = $1 AND id = $2', [req.params['kind'], req.params['id']])
    return {'success': True}


SOURCES = [
    {'key': 'math_11', 'subject': 'Mathematics', 'klass': '11', 'pool': 'MATH'}, {'key': 'math_12', 'subject': 'Mathematics', 'klass': '12', 'pool': 'MATH'},
    {'key': 'bio_12', 'subject': 'Biology', 'klass': '12', 'pool': 'BIOLOGY'}, {'key': 'bio_11', 'subject': 'Biology', 'klass': '11', 'pool': 'BIOLOGY'},
    {'key': 'phy_11', 'subject': 'Physics', 'klass': '11', 'pool': 'PHYSICS'}, {'key': 'phy_12', 'subject': 'Physics', 'klass': '12', 'pool': 'PHYSICS'},
    {'key': 'chem_11', 'subject': 'Chemistry', 'klass': '11', 'pool': 'CHEMISTRY'}, {'key': 'chem_12', 'subject': 'Chemistry', 'klass': '12', 'pool': 'CHEMISTRY'},
]
BY_KEY = {s['key']: s for s in SOURCES}
NOT_TF = "(q_type IS NULL OR (q_type NOT ILIKE '%true%' AND q_type NOT ILIKE '%false%'))"


class _NotFound(Exception):
    status = 404


def dbq(key, sql, params=None):
    s = BY_KEY.get(key)
    if not s:
        raise _NotFound('Unknown database.')
    return query_question_pool(s['pool'], s['klass'], sql, params or [])['rows']


def _num(v, d=0):
    try:
        f = float(v)
        return d if math.isnan(f) or f == 0 else f
    except (TypeError, ValueError):
        return d


@router.get('/db/sources')
def sources(req):
    return [{'key': s['key'], 'subject': s['subject'], 'klass': s['klass'], 'label': f"{s['subject']} · Class {s['klass']}", 'configured': True} for s in SOURCES]


def chapters(key):
    rows = dbq(key, f'SELECT chapter, count(*) AS n FROM public.questions WHERE {NOT_TF} GROUP BY chapter ORDER BY chapter')
    return [{'chapter': r['chapter'] or '', 'count': int(r['n'])} for r in rows]


@router.get('/db/:key/chapters')
@_studio(cache=True)
def db_chapters(req):
    return chapters(req.params['key'])


@router.get('/db/:key/questions')
@_studio(cache=True)
def db_questions(req):
    q = req.query
    limit = int(max(1, min(200, _num(q.get('limit')) or 50)))
    offset = int(max(0, _num(q.get('offset'))))
    where, p = [NOT_TF], []
    if q.get('chapter'):
        p.append(q['chapter']); where.append(f'lower(chapter) = lower(${len(p)})')
    if q.get('search'):
        p.append(f"%{q['search']}%"); where.append(f'question ILIKE ${len(p)}')
    w = ' AND '.join(where)
    key = req.params['key']
    total = int(dbq(key, f'SELECT count(*) AS n FROM public.questions WHERE {w}', p)[0]['n'])
    rows = dbq(key, f'SELECT * FROM public.questions WHERE {w} ORDER BY chapter, id LIMIT {limit} OFFSET {offset}', p)
    src = BY_KEY[key]
    return {'total': total, 'questions': [to_question(r, src) for r in rows]}


def keys_for(subject, klass):
    s = (subject or '').lower()
    stem = 'math' if 'math' in s else 'phy' if 'phys' in s else 'chem' if 'chem' in s else 'bio' if s[:3] in ('bio', 'bot', 'zoo') else ''
    if not stem:
        return []
    return [k for k in (f'{stem}_{c}' for c in ([klass] if klass in ('11', '12') else ['11', '12'])) if k in BY_KEY]


@router.get('/wizard/chapters')
@_studio(cache=True)
def wizard_chapters(req):
    out, last, ok = [], None, 0
    for key in keys_for(str(req.query.get('subject') or ''), str(req.query.get('klass') or 'Both')):
        try:
            for c in chapters(key):
                out.append({**c, 'db': key, 'klass': BY_KEY[key]['klass']})
            ok += 1
        except Exception as e:
            last = e
    if not ok and last:
        raise last
    return out


@router.post('/wizard/topics')
@_studio()
def wizard_topics(req):
    by_db = {}
    for p in (req.body.get('picks') or []):
        by_db.setdefault(p['db'], []).append(str(p['chapter']).lower())
    out = []
    for key, chs in by_db.items():
        rows = dbq(key, f'SELECT chapter, topic, count(*) AS n FROM public.questions WHERE {NOT_TF} AND lower(chapter) = ANY($1::text[]) GROUP BY chapter, topic ORDER BY chapter, topic', [chs])
        out.extend({'db': key, 'chapter': r['chapter'] or '', 'topic': r['topic'] or '', 'count': int(r['n'])} for r in rows)
    return out


def fetch_qs(key, chapter, topics, limit, rnd, search=''):
    where, p = [NOT_TF, 'lower(chapter) = lower($1)'], [chapter]
    if topics:
        p.append(topics); where.append(f'topic = ANY(${len(p)}::text[])')
    if search:
        p.append(f'%{search}%'); where.append(f'question ILIKE ${len(p)}')
    rows = dbq(key, f"SELECT * FROM public.questions WHERE {' AND '.join(where)} ORDER BY {'random()' if rnd else 'id'} LIMIT {max(1, int(limit))}", p)
    return [to_question(r, BY_KEY[key]) for r in rows]


@router.post('/wizard/browse')
@_studio()
def wizard_browse(req):
    out = []
    for p in (req.body.get('picks') or []):
        out.extend(fetch_qs(p['db'], p['chapter'], req.body.get('topics') or [], 150, False, req.body.get('search') or ''))
    return out


@router.get('/tests-bank')
@_studio(cache=True)
def tests_bank(req):
    q = req.query
    db, chapter, mode, value = q.get('db'), q.get('chapter'), q.get('mode') or 'all', q.get('value') or ''
    if mode not in ('all', 'topic', 'type', 'difficulty', 'random'):
        return {'detail': 'bad mode'}, 400
    limit = int(max(1, min(200, _num(q.get('limit')) or 50)))
    offset = int(max(0, _num(q.get('offset'))))
    if db not in BY_KEY:
        return {'detail': 'Unknown database.'}, 404
    if mode == 'random':
        qs = fetch_qs(db, chapter, [], limit, True)
        return {'total': len(qs), 'questions': qs}
    qs = fetch_qs(db, chapter, [value] if value else [], 1000, False) if mode == 'topic' else fetch_qs(db, chapter, [], 1000, False)
    if mode == 'type' and value:
        qs = [x for x in qs if x['category'] == value]
    elif mode == 'difficulty' and value:
        qs = [x for x in qs if (x['difficulty'] or 'medium') == value]
    return {'total': len(qs), 'questions': qs[offset:offset + limit]}


def split_n(n, weights):
    tot = sum(weights.values()) or 1
    raw = {k: n * w / tot for k, w in weights.items()}
    out = {k: math.floor(v) for k, v in raw.items()}
    left = n - sum(out.values())
    for k in sorted(raw, key=lambda k: -(raw[k] - out[k]))[:left]:
        out[k] += 1
    return out


def positive(o):
    r = {}
    for k, v in (o or {}).items():
        n = _num(v)
        if n > 0:
            r[k] = n
    return r


@router.post('/wizard/autofetch')
@_studio()
def wizard_autofetch(req):
    b = req.body
    quotas, topics = b.get('picks') or [], b.get('topics') or []
    type_w, diff_w = positive(b.get('types')), positive(b.get('difficulty'))
    picked, short = [], []
    for qu in quotas:
        n = int(_num(qu.get('count')))
        if n <= 0:
            continue
        cand = fetch_qs(qu['db'], qu['chapter'], topics, max(40, n * 8), True)
        if type_w:
            f = [q for q in cand if q['category'] in type_w]
            if f:
                cand = f
        tq = split_n(n, type_w) if type_w else {}
        dq = split_n(n, diff_w) if diff_w else {}
        chosen, tc, dc = [], {}, {}
        for strict in (True, False):
            for q in cand:
                if len(chosen) >= n or any(q is c for c in chosen):
                    continue
                t, d = q['category'], q['difficulty'] or 'medium'
                if strict and ((tq and tc.get(t, 0) >= tq.get(t, 0)) or (dq and d in dq and dc.get(d, 0) >= dq[d])):
                    continue
                chosen.append(q); tc[t] = tc.get(t, 0) + 1; dc[d] = dc.get(d, 0) + 1
        random.shuffle(chosen)
        picked.extend(chosen)
        if len(chosen) < n:
            short.append({'chapter': qu['chapter'], 'wanted': n, 'got': len(chosen)})
    return {'questions': picked, 'short': short}


MARKERS = re.compile(r'\[(?:QPV|QBP)_[A-Za-z0-9_]+:[^\]]*\]|\[(?:QPV_|QBP_)?DIFFICULTY:\s*[^\]]+\]', re.I)
LEAD_NUM = re.compile(r'^\s*(?:Q\.?\s*)?\d{1,3}\s*[.)]\s+(?=\S)')
DIFF_TAG = re.compile(r'\s*\((?:easy|medium|hard)\)\s*$', re.I)
IMG_SRC = re.compile(r'\{\{IMG::\s*([^}\s]+)\s*\}\}|\[DIAGRAM:\s*(https?://[^\]\s]+)\s*\]|!\[[^\]]*\]\((https?://[^)\s]+)\)|<img[^>]*?src=["\']([^"\']+)["\'][^>]*>', re.I)


def _s(v):
    return '' if v is None else str(v)


def clean(s):
    return DIFF_TAG.sub('', MARKERS.sub('', _s(s))).strip()


def has_img(t):
    return bool(IMG_SRC.search(_s(t)))


def ok_url(u):
    return bool(re.match(r'^(https?://|data:)', u))


def fig(url):
    u = _s(url).strip()
    return [{'src': u, 'width': 70, 'labels': []}] if ok_url(u) else []


def split_imgs(text, width=70):
    figs = []

    def rep(m):
        url = next((g for g in m.groups() if g), None)
        if url and ok_url(url):
            figs.append({'src': url, 'width': width, 'labels': []})
        return ' '
    out = IMG_SRC.sub(rep, _s(text))
    return re.sub(r'[ \t]{2,}', ' ', out).strip(), figs


def options(r):
    for keys in (['opt_a', 'opt_b', 'opt_c', 'opt_d'], ['option_a', 'option_b', 'option_c', 'option_d']):
        vals = [r.get(k) for k in keys]
        if any(vals):
            return [clean(v) for v in vals if v is not None and v != '']
    for k in ('options', 'options_json'):
        v = r.get(k)
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                v = None
        if isinstance(v, list) and v:
            return [clean(x.get('text') if isinstance(x, dict) else x) for x in v]
    return []


def answer_idx(raw, n):
    out = []
    for tok in re.findall(r'[A-Da-d]|[1-4]', re.sub('option', '', _s(raw), flags=re.I)):
        i = 'abcd'.index(tok.lower()) if tok.isalpha() else int(tok) - 1
        if 0 <= i < n and i not in out:
            out.append(i)
    return sorted(out)


def difficulty(r):
    for k in ('difficulty', 'level'):
        v = _s(r.get(k)).strip().lower()[:3]
        if v == 'eas': return 'easy'
        if v == 'med': return 'medium'
        if v == 'har': return 'hard'
    for k in ('solution_text', 'question'):
        m = re.search(r'\[(?:QBP_|QPV_)?DIFFICULTY:\s*(easy|medium|hard)\s*\]|\((easy|medium|hard)\)\s*$', _s(r.get(k)), re.I)
        if m:
            return (m.group(1) or m.group(2)).lower()
    return ''


def category(r, numerical):
    t, txt = _s(r.get('q_type')).lower(), _s(r.get('question'))
    mk = re.search(r'\[QBP_TYPE:(statement_based|match|true_false)\]', _s(r.get('solution_text')), re.I)
    marker = mk.group(1).lower() if mk else ''
    if numerical: return 'numerical'
    if 'assert' in t or r.get('assertion') or re.search(r'Assertion\s*(?:\(A\))?\s*[:\-]', txt, re.I): return 'ar'
    if 'match' in t or marker == 'match' or r.get('column_a') or re.search(r'Column\s*(?:I|1|A)\b|Match the following', txt, re.I): return 'match'
    if 'statement' in t or marker == 'statement_based' or re.search(r'Statement\s*(?:I|1)\b', txt, re.I): return 'stmt'
    if _s(r.get('image_url')).strip() or 'diagram' in t or has_img(txt): return 'diag'
    if any(has_img(r.get(k)) for k in ('opt_a', 'opt_b', 'opt_c', 'opt_d', 'option_a', 'option_b', 'option_c', 'option_d')): return 'diag'
    return 'mcq'


def to_question(r, src):
    opts = options(r)
    qtype = _s(r.get('q_type')).lower()
    numerical = 'numer' in qtype or 'integer' in qtype or not opts
    text, text_figs = split_imgs(LEAD_NUM.sub('', clean(r.get('question')), count=1))
    sol, sol_figs = split_imgs(clean(r.get('solution_text')))
    opt_objs = []
    for t in ([] if numerical else opts[:4]):
        ot, of = split_imgs(t, 90)
        opt_objs.append({'text': ot, 'images': of})
    main = _s(r.get('image_url')).strip()
    return {
        'category': category(r, numerical), 'difficulty': difficulty(r), 'klass': src['klass'], 'id': f"db_{src['key']}_{r['id']}",
        'source': {'db': src['key'], 'id': str(r['id'])}, 'subject': r.get('subject') or src['subject'], 'chapter': r.get('chapter') or '',
        'topic': r.get('topic') or '', 'type': 'NUMERICAL' if numerical else 'MCQ', 'text': text,
        'images': fig(main) + [f for f in text_figs if f['src'] != main], 'options': opt_objs,
        'answer': [] if numerical else answer_idx(r.get('correct_option') or r.get('answer'), len(opt_objs)),
        'numAnswer': _s(r.get('num_answer') or r.get('correct_option')) if numerical else '', 'solution': sol,
        'solutionImages': fig(r.get('solution_image_url')) + sol_figs, 'lockOptions': False, 'createdAt': 0,
    }

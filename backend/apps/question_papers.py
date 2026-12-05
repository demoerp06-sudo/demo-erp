import json
import logging
from django.conf import settings
from core.http import Router, HttpError
from core.question_pools import get_all_pool_health
from services import question_paper_engine as eng
from services.omr import evaluate_omr_submission

router = Router()
log = logging.getLogger(__name__)


def _dir():
    d = settings.UPLOAD_ROOT / 'generated_papers'
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.get('/pools-health')
def pools_health(req):
    return {'success': True, 'pools': get_all_pool_health()}


@router.get('/meta')
def meta(req):
    return {'success': True, 'meta': eng.get_subject_meta(req.query.get('subject') or 'PHYSICS', req.query.get('klass') or '11')}


@router.post('/search')
def search(req):
    b = req.body
    r = eng.search_questions(b.get('subject') or 'PHYSICS', b.get('klass') or '11', chapter=b.get('chapter'), topic=b.get('topic'),
                             qType=b.get('qType'), keyword=b.get('keyword'), examTag=b.get('examTag'),
                             limit=b.get('limit') if b.get('limit') is not None else 50, offset=b.get('offset') or 0)
    return {'success': True, **r}


@router.post('/generate')
def generate(req):
    bp = req.body
    if not bp.get('title') or not bp.get('subjects'):
        raise HttpError(400, 'Exam title and at least one subject configuration are required.')
    suite = eng.generate_exam_suite(bp)
    (_dir() / f"{suite['examId']}.json").write_text(json.dumps(suite, indent=2, ensure_ascii=False), encoding='utf-8')
    return {'success': True, 'examSuite': suite}


@router.post('/evaluate-omr')
def evaluate_omr(req):
    return {'success': True, 'result': evaluate_omr_submission(req.body)}


@router.get('/saved')
def saved(req):
    papers = []
    for f in sorted(p for p in _dir().iterdir() if p.suffix == '.json')[:30]:
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
            papers.append({k: d.get(k) for k in ('examId', 'title', 'pattern', 'academicYear', 'totalQuestions', 'totalMarks', 'durationMinutes', 'createdAt')})
        except Exception:
            pass
    papers.sort(key=lambda p: p.get('createdAt') or '', reverse=True)
    return {'success': True, 'papers': papers}


@router.get('/saved/:examId')
def saved_one(req):
    f = _dir() / f"{req.params['examId']}.json"
    if f.parent != _dir() or not f.exists():
        raise HttpError(404, 'Exam paper not found.')
    return {'success': True, 'examSuite': json.loads(f.read_text(encoding='utf-8'))}

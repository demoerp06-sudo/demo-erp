"""The 8 external question-bank databases (DB_<SUBJECT>_<CLASS>_URL). Port of database/questionPools.ts."""
import os
import threading
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

CONFIGS = {
    'MATH_11': ('DB_MATH_11_URL', 'Mathematics Class 11'), 'MATH_12': ('DB_MATH_12_URL', 'Mathematics Class 12'),
    'CHEM_11': ('DB_CHEM_11_URL', 'Chemistry Class 11'), 'CHEM_12': ('DB_CHEM_12_URL', 'Chemistry Class 12'),
    'BIO_11': ('DB_BIO_11_URL', 'Biology Class 11'), 'BIO_12': ('DB_BIO_12_URL', 'Biology Class 12'),
    'PHY_11': ('DB_PHY_11_URL', 'Physics Class 11'), 'PHY_12': ('DB_PHY_12_URL', 'Physics Class 12'),
}
_pools, _lock = {}, threading.Lock()


def get_pool_key(subject, klass):
    s, k = str(subject).upper(), str(klass)
    c = '12' if ('12' in k or 'II' in k or '2' in k) else '11'
    for needle, key in (('MATH', 'MATH'), ('CHEM', 'CHEM'), ('BIO', 'BIO'), ('PHY', 'PHY')):
        if needle in s:
            return f'{key}_{c}'
    return f'PHY_{c}'


def _init(url):
    from .db import _configure
    return ConnectionPool(url, min_size=0, max_size=10, kwargs={'row_factory': dict_row, 'sslmode': 'require'},
                          configure=_configure, timeout=10, max_idle=30, open=True)


def get_question_pool(subject, klass):
    key = get_pool_key(subject, klass)
    env, name = CONFIGS[key]
    url = os.environ.get(env)
    if not url:
        raise Exception(f'Database connection string for {key} is not configured.')
    with _lock:
        if key not in _pools:
            _pools[key] = _init(url)
    return _pools[key], key, name


def query_question_pool(subject, klass, sql, params=None):
    """sql uses $1.. or ?; returns {'rows': [...], 'rowCount': n, 'poolKey': key}."""
    from .db import convert_sql
    pool, key, _ = get_question_pool(subject, klass)
    s, p = convert_sql(sql, params or [])
    with pool.connection() as conn:
        cur = conn.execute(s, p)
        rows = cur.fetchall() if cur.description else []
        return {'rows': rows, 'rowCount': cur.rowcount or 0, 'poolKey': key}


def get_all_pool_health():
    out = {}
    for key, (env, _) in CONFIGS.items():
        try:
            url = os.environ.get(env)
            if not url:
                raise Exception('connection string is not configured')
            with _lock:
                if key not in _pools:
                    _pools[key] = _init(url)
            with _pools[key].connection() as conn:
                n = conn.execute('SELECT count(*) as total FROM questions').fetchone()
            out[key] = {'status': 'CONNECTED', 'count': int(n['total'] or 0)}
        except Exception as e:
            out[key] = {'status': 'ERROR', 'error': str(e)}
    return out

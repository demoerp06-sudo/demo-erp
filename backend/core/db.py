"""PostgreSQL access via a psycopg connection pool. Mirrors server/src/database/pgDb.ts:
query / query_one / execute / transaction, accepting '?' or '$1' placeholders.
Row values are shaped like node-pg so the JSON the frontend receives is unchanged:
BIGINT/NUMERIC -> str, DATE/TIMESTAMPTZ -> JS-style ISO strings (see core.http.JsonEncoder)."""
import re
import threading
from contextlib import contextmanager
from django.conf import settings
import psycopg
from psycopg.rows import dict_row
from psycopg.pq import Format
from psycopg_pool import ConnectionPool

_pool = None
_lock = threading.Lock()


def _configure(conn):
    # node-pg returns int8 and numeric as strings; keep that contract
    from psycopg.adapt import Loader

    class StrLoader(Loader):
        def load(self, data):
            return bytes(data).decode()

    for oid in (20, 1700):  # int8, numeric
        conn.adapters.register_loader(oid, StrLoader)
    conn.autocommit = True


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                url = settings.DATABASE_URL
                if not url:
                    raise RuntimeError('DATABASE_URL is not defined in environment variables.')
                local = bool(re.search(r'localhost|127\.0\.0\.1|sslmode=disable', url, re.I))
                kwargs = {'row_factory': dict_row, 'prepare_threshold': None}  # None: safe behind Supabase/PgBouncer pooler
                if not local and 'sslmode' not in url:
                    kwargs['sslmode'] = 'require'
                _pool = ConnectionPool(
                    url, min_size=1, max_size=settings.DB_POOL_MAX, kwargs=kwargs,
                    configure=_configure, timeout=10, max_idle=30, open=True, check=ConnectionPool.check_connection)
    return _pool


_PH = re.compile(r"\$(\d+)|\?")


def convert_sql(sql: str, params):
    """'?' / '$n' placeholders -> psycopg %(pN)s; literal % escaped."""
    sql = sql.replace('%', '%%')
    counter = [0]
    out = {}

    def sub(m):
        if m.group(1):
            n = int(m.group(1))
        else:
            counter[0] += 1
            n = counter[0]
        out[f'p{n}'] = params[n - 1]
        return f'%(p{n})s'

    return _PH.sub(sub, sql), out


def _adapt(v):
    if isinstance(v, dict):
        import json
        return json.dumps(v)
    return v


def _run(conn, sql, params):
    s, p = convert_sql(sql, [_adapt(x) for x in (params or [])])
    cur = conn.execute(s, p)
    return cur


def query(sql, params=None):
    with get_pool().connection() as conn:
        cur = _run(conn, sql, params)
        return cur.fetchall() if cur.description else []


def query_one(sql, params=None):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql, params=None) -> int:
    with get_pool().connection() as conn:
        return _run(conn, sql, params).rowcount or 0


class Tx:
    def __init__(self, conn):
        self.conn = conn

    def query(self, sql, params=None):
        cur = _run(self.conn, sql, params)
        return cur.fetchall() if cur.description else []

    def query_one(self, sql, params=None):
        r = self.query(sql, params)
        return r[0] if r else None

    def execute(self, sql, params=None) -> int:
        return _run(self.conn, sql, params).rowcount or 0


@contextmanager
def transaction():
    """with transaction() as tx: tx.query(...) ; commits on success, rolls back on error."""
    with get_pool().connection() as conn:
        conn.autocommit = False
        try:
            yield Tx(conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.autocommit = True


def test_connection():
    try:
        r = query_one('SELECT NOW() as current_time, version() as server_version')
        return {'success': True, 'serverVersion': ' '.join(r['server_version'].split(' ')[:2])}
    except Exception as e:  # noqa
        return {'success': False, 'error': str(e)}

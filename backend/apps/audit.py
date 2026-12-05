from core.http import Router
from core.db import query
from core.auth import authenticate, require_roles

router = Router()


@router.get('/logs', authenticate, require_roles('ADMIN', 'PRINCIPAL'))
def logs(req):
    q = req.query
    sql, params = 'SELECT * FROM audit_logs WHERE 1=1', []
    if q.get('action'):
        sql += ' AND action = ?'; params.append(q['action'])
    if q.get('entity_type'):
        sql += ' AND entity_type = ?'; params.append(q['entity_type'])
    if q.get('user_id'):
        sql += ' AND user_id = ?'; params.append(q['user_id'])
    if q.get('search'):
        s = f"%{q['search']}%"
        sql += ' AND (action LIKE ? OR entity_type LIKE ? OR user_name LIKE ? OR details_json LIKE ?)'
        params += [s, s, s, s]
    sql += ' ORDER BY created_at DESC LIMIT 100'
    return {'logs': query(sql, params)}

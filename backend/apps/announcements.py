from core.http import Router, HttpError, uid
from core.db import query, query_one, execute, transaction
from core.auth import authenticate, require_roles
from core.audit import log_audit

router = Router()
POSTERS = ('ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'HEAD_WARDEN', 'FLOOR_ATTENDER', 'NON_TEACHING_STAFF', 'GATE_STAFF')


@router.get('/', authenticate)
def list_announcements(req):
    role = req.user['role']
    params = [req.query.get('branch_id') or req.user['branch_id']]
    sql = 'SELECT * FROM announcements WHERE branch_id = $1'
    if role not in ('ADMIN', 'PRINCIPAL'):
        params.append(f'%{role}%')
        sql += f" AND (target_roles IS NULL OR target_roles = '' OR target_roles LIKE ${len(params)})"
    if req.query.get('category'):
        params.append(req.query['category']); sql += f' AND category = ${len(params)}'
    sql += ' ORDER BY is_pinned DESC, created_at DESC'
    return {'announcements': query(sql, params)}


@router.post('/', authenticate, require_roles(*POSTERS))
def create(req):
    b = req.body
    if not b.get('title') or not b.get('content'):
        raise HttpError(400, 'title and content are required.')
    branch = b.get('branch_id') or req.user['branch_id']
    id_ = uid('ann-')
    tr = b.get('target_roles')
    tr_str = ','.join(tr) if isinstance(tr, list) else (tr or None)
    execute("""INSERT INTO announcements (id, branch_id, title, content, category, target_roles, is_pinned, attachment_url, posted_by, posted_by_name)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
            [id_, branch, b['title'], b['content'], b.get('category') or 'GENERAL', tr_str,
             1 if b.get('is_pinned') else 0, b.get('attachment_url') or None, req.user['id'], req.user['name']])
    role_list = tr if isinstance(tr, list) else (str(tr).split(',') if tr else None)
    if role_list:
        recipients = query('SELECT id FROM users WHERE branch_id = $1 AND role = ANY($2) AND is_active = 1', [branch, role_list])
    else:
        recipients = query('SELECT id FROM users WHERE branch_id = $1 AND is_active = 1', [branch])
    if recipients:
        with transaction() as tx:
            for r in recipients:
                tx.execute("INSERT INTO notifications (id, user_id, title, message, link_tab) VALUES ($1,$2,$3,$4,'noticeboard')",
                           [uid('notif-'), r['id'], f"New notice: {b['title']}", b['content'][:140]])
    log_audit(req, 'ANNOUNCEMENT_POSTED', 'announcements', id_, {'title': b['title'], 'category': b.get('category'), 'target_roles': tr_str})
    return {'success': True, 'id': id_, 'message': 'Announcement posted successfully.'}, 201


@router.delete('/:id', authenticate, require_roles(*POSTERS))
def delete(req):
    id_ = req.params['id']
    a = query_one('SELECT posted_by FROM announcements WHERE id = $1', [id_])
    if not a:
        raise HttpError(404, 'Announcement not found.')
    if a['posted_by'] != req.user['id'] and req.user['role'] not in ('ADMIN', 'PRINCIPAL'):
        raise HttpError(403, 'You can only delete your own announcements.')
    execute('DELETE FROM announcements WHERE id = $1', [id_])
    log_audit(req, 'ANNOUNCEMENT_DELETED', 'announcements', id_, {})
    return {'success': True, 'message': 'Announcement deleted successfully.'}

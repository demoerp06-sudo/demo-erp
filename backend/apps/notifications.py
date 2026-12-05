from core.http import Router, HttpError, uid
from core.db import query, query_one, execute
from core.auth import authenticate, require_roles
from core.audit import log_audit
from services.push import get_vapid_public_key

router = Router()


@router.get('/me', authenticate)
def mine(req):
    uid_ = req.user['id']
    n = query('SELECT * FROM notifications WHERE user_id = $1 ORDER BY created_at DESC LIMIT 50', [uid_])
    c = query_one('SELECT COUNT(*) as count FROM notifications WHERE user_id = $1 AND is_read = 0', [uid_])
    return {'notifications': n, 'unreadCount': int((c or {}).get('count') or 0)}


@router.post('/read-all', authenticate)
def read_all(req):
    execute('UPDATE notifications SET is_read = 1 WHERE user_id = $1 AND is_read = 0', [req.user['id']])
    return {'success': True}


@router.post('/', authenticate, require_roles('ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'WARDEN', 'HEAD_WARDEN', 'FLOOR_ATTENDER'))
def create(req):
    b = req.body
    if not b.get('user_id') or not b.get('title'):
        raise HttpError(400, 'user_id and title are required.')
    id_ = uid('notif-')
    execute('INSERT INTO notifications (id, user_id, title, message, link_tab) VALUES ($1,$2,$3,$4,$5)',
            [id_, b['user_id'], b['title'], b.get('message') or None, b.get('link_tab') or None])
    log_audit(req, 'NOTIFICATION_SENT', 'notifications', id_, {'user_id': b['user_id'], 'title': b['title']})
    return {'success': True, 'id': id_, 'message': 'Notification sent successfully.'}, 201


@router.get('/vapid-public-key', authenticate)
def vapid(req):
    k = get_vapid_public_key()
    if not k:
        raise HttpError(503, 'Push notifications are not configured on this server yet.')
    return {'publicKey': k}


@router.get('/status', authenticate)
def status(req):
    n = int((query_one('SELECT COUNT(*) as count FROM push_subscriptions WHERE user_id = $1', [req.user['id']]) or {}).get('count') or 0)
    return {'subscribed': n > 0, 'deviceCount': n}


@router.post('/subscribe', authenticate)
def subscribe(req):
    b = req.body or {}
    keys = b.get('keys') or {}
    if not b.get('endpoint') or not keys.get('p256dh') or not keys.get('auth'):
        raise HttpError(400, 'A valid PushSubscription (endpoint, keys.p256dh, keys.auth) is required.')
    ua = req.headers.get('user-agent')
    ex = query_one('SELECT id, user_id FROM push_subscriptions WHERE endpoint = $1', [b['endpoint']])
    if ex:
        execute('UPDATE push_subscriptions SET user_id = $1, p256dh = $2, auth = $3, user_agent = $4, platform = $5, updated_at = CURRENT_TIMESTAMP WHERE endpoint = $6',
                [req.user['id'], keys['p256dh'], keys['auth'], ua, b.get('platform') or None, b['endpoint']])
        return {'success': True, 'id': ex['id']}
    id_ = uid('push-')
    execute('INSERT INTO push_subscriptions (id, user_id, endpoint, p256dh, auth, user_agent, platform) VALUES ($1,$2,$3,$4,$5,$6,$7)',
            [id_, req.user['id'], b['endpoint'], keys['p256dh'], keys['auth'], ua, b.get('platform') or None])
    log_audit(req, 'PUSH_SUBSCRIBED', 'push_subscriptions', id_, {'platform': b.get('platform')})
    return {'success': True, 'id': id_}, 201


@router.post('/unsubscribe', authenticate)
def unsubscribe(req):
    ep = (req.body or {}).get('endpoint')
    if not ep:
        raise HttpError(400, 'endpoint is required.')
    n = execute('DELETE FROM push_subscriptions WHERE endpoint = $1 AND user_id = $2', [ep, req.user['id']])
    log_audit(req, 'PUSH_UNSUBSCRIBED', 'push_subscriptions', ep, {})
    return {'success': True, 'removed': n}


@router.post('/:id/read', authenticate)
def read_one(req):
    execute('UPDATE notifications SET is_read = 1 WHERE id = $1 AND user_id = $2', [req.params['id'], req.user['id']])
    return {'success': True}

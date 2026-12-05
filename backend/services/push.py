"""Web Push (VAPID) - port of services/pushService.ts. Sends run on a small thread pool so requests never block."""
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from core.db import query, execute

log = logging.getLogger(__name__)
VAPID_PUBLIC_KEY = os.environ.get('VAPID_PUBLIC_KEY', '')
VAPID_PRIVATE_KEY = os.environ.get('VAPID_PRIVATE_KEY', '')
VAPID_SUBJECT = os.environ.get('VAPID_SUBJECT', 'mailto:admin@sirmv.edu.in')
_pool = ThreadPoolExecutor(max_workers=4)


def get_vapid_public_key() -> str:
    return VAPID_PUBLIC_KEY


def _send(sub, payload):
    if not VAPID_PUBLIC_KEY or not VAPID_PRIVATE_KEY:
        log.error('[push] VAPID keys not set - push notifications are disabled.')
        return
    from pywebpush import webpush, WebPushException
    try:
        webpush(subscription_info={'endpoint': sub['endpoint'], 'keys': {'p256dh': sub['p256dh'], 'auth': sub['auth']}},
                data=json.dumps({'title': payload['title'], 'body': payload['body'],
                                 'icon': payload.get('icon') or '/icons/icon-192.png',
                                 'badge': payload.get('badge') or '/icons/badge-72.png',
                                 'data': payload.get('data') or {}}),
                vapid_private_key=VAPID_PRIVATE_KEY, vapid_claims={'sub': VAPID_SUBJECT})
    except WebPushException as e:
        code = getattr(e.response, 'status_code', None)
        if code in (404, 410):
            try:
                execute('DELETE FROM push_subscriptions WHERE id = $1', [sub['id']])
            except Exception:
                pass
        else:
            log.error('[push] failed for %s: %s', sub['id'], e)
    except Exception as e:
        log.error('[push] failed for %s: %s', sub['id'], e)


def send_push_to_user(user_id, payload):
    for s in query('SELECT * FROM push_subscriptions WHERE user_id = $1', [user_id]):
        _pool.submit(_send, s, payload)


def send_push_to_users(user_ids, payload):
    if not user_ids:
        return
    for s in query('SELECT * FROM push_subscriptions WHERE user_id = ANY($1::text[])', [list(user_ids)]):
        _pool.submit(_send, s, payload)

from core.db import execute
from core.http import uid


def create_notification(user_id, title, message=None, link_tab=None):
    id_ = uid('notif-')
    execute('INSERT INTO notifications (id, user_id, title, message, link_tab) VALUES ($1,$2,$3,$4,$5)',
            [id_, user_id, title, message or None, link_tab or None])
    return id_

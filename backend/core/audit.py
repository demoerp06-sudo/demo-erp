import json
import logging
import uuid
from .db import execute

log = logging.getLogger(__name__)


def log_audit(req, action, entity_type, entity_id=None, details=None):
    try:
        u = req.user
        execute("""INSERT INTO audit_logs (id, user_id, user_name, role, action, entity_type, entity_id, details_json, ip_address)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                [f'audit-{uuid.uuid4()}', u.get('id') if u else None, u.get('name') if u else 'SYSTEM',
                 u.get('role') if u else 'SYSTEM', action, entity_type, entity_id,
                 json.dumps(details) if details else None, req.ip])
    except Exception as e:  # never break the request
        log.error('Failed to write audit log: %s', e)

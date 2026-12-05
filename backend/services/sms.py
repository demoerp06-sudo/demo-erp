"""Simulated SMS provider + workflow engine - port of services/smsService.ts (swap _send for a real gateway later)."""
import logging
from concurrent.futures import ThreadPoolExecutor
from core.db import query, query_one, execute
from core.http import uid

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=4)

SMS_TRIGGER_LABELS = {
    'ATTENDANCE_ABSENT': 'Student Marked Absent',
    'OUTPASS_APPROVED': 'Outpass Approved',
    'OUTPASS_REJECTED': 'Outpass Rejected',
    'OUTPASS_STUDENT_EXIT': 'Student Exited Campus (Outpass)',
    'OUTPASS_STUDENT_RETURN': 'Student Returned to Campus (Outpass)',
    'GRIEVANCE_RESPONDED': 'Hostel Grievance Responded',
    'TEST_SCHEDULED': 'New Test/Exam Scheduled',
}


def _provider_send(phone, message):
    log.info('[SMS SIMULATION] To: %s | "%s"', phone, message)
    return True


def _is_enabled(branch_id, key):
    row = query_one('SELECT is_enabled FROM sms_workflow_settings WHERE branch_id = ? AND trigger_key = ?', [branch_id, key])
    return row['is_enabled'] == 1 if row else True


def send(branch_id, phone, message, trigger, recipient_name=None, related_entity_type=None,
         related_entity_id=None, sent_by=None, skip_workflow_check=False):
    if not phone:
        return {'sent': False, 'reason': 'No phone number on file.'}
    if not skip_workflow_check and trigger != 'MANUAL' and not _is_enabled(branch_id, trigger):
        return {'sent': False, 'reason': 'Workflow disabled for this trigger.'}
    try:
        ok = _provider_send(phone, message)
    except Exception:
        ok = False
    execute("""INSERT INTO sms_logs (id, branch_id, recipient_phone, recipient_name, trigger_type, message, status,
               related_entity_type, related_entity_id, sent_by, sent_at) VALUES (?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
            [uid('sms-'), branch_id, phone, recipient_name or None, trigger, message, 'SENT' if ok else 'FAILED',
             related_entity_type or None, related_entity_id or None, sent_by or None])
    return {'sent': ok}


def send_async(*a, **kw):
    """Fire-and-forget (the TS code did `.send(...).catch(() => {})`)."""
    def run():
        try:
            send(*a, **kw)
        except Exception as e:
            log.error('sms failed: %s', e)
    _pool.submit(run)


def list_workflows(branch_id):
    rows = query('SELECT trigger_key, is_enabled FROM sms_workflow_settings WHERE branch_id = ? ORDER BY trigger_key', [branch_id])
    by = {r['trigger_key']: r['is_enabled'] == 1 for r in rows}
    return [{'trigger_key': k, 'label': v, 'is_enabled': by.get(k, True)} for k, v in SMS_TRIGGER_LABELS.items()]


def set_workflow_enabled(branch_id, key, enabled):
    execute("""INSERT INTO sms_workflow_settings (id, branch_id, trigger_key, is_enabled) VALUES (?,?,?,?)
               ON CONFLICT (branch_id, trigger_key) DO UPDATE SET is_enabled = EXCLUDED.is_enabled""",
            [f'{branch_id}-{key}', branch_id, key, 1 if enabled else 0])

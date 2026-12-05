import datetime as dt
import logging
import secrets
from core.db import query_one, execute
from core.http import uid

log = logging.getLogger(__name__)


def generate_otp(outpass_id):
    otp = str(100000 + secrets.randbelow(900000))
    exp = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=15)).isoformat()
    execute('INSERT INTO outpass_otps (id, outpass_id, otp_code, expires_at) VALUES (?,?,?,?)', [uid('otp-'), outpass_id, otp, exp])
    return otp


def send_parent_otp(outpass_id, parent_phone, student_name):
    otp = generate_otp(outpass_id)
    log.info('[SMS PROVIDER SIMULATION] To: %s | Content: "SIR MV PU College: Security Outpass OTP for %s is %s. Valid for 15 minutes. Do not share with unknown persons."',
             parent_phone, student_name, otp)
    return {'success': True}


def verify_otp(outpass_id, entered):
    rec = query_one('SELECT * FROM outpass_otps WHERE outpass_id = ? AND verified_at IS NULL ORDER BY expires_at DESC LIMIT 1', [outpass_id])
    if not rec:
        return {'success': False, 'message': 'No active OTP found. Please request a new OTP.'}
    exp = rec['expires_at']
    if isinstance(exp, str):
        exp = dt.datetime.fromisoformat(exp.replace('Z', '+00:00'))
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=dt.timezone.utc)
    if exp < dt.datetime.now(dt.timezone.utc):
        return {'success': False, 'message': 'OTP has expired. Please request a new one.'}
    if rec['otp_code'] != str(entered).strip():
        return {'success': False, 'message': 'Invalid OTP code entered.'}
    execute('UPDATE outpass_otps SET verified_at = CURRENT_TIMESTAMP WHERE id = ?', [rec['id']])
    execute('UPDATE outpasses SET parent_otp_verified = 1, parent_verified_at = CURRENT_TIMESTAMP WHERE id = ?', [outpass_id])
    return {'success': True, 'message': 'Parent verification successful.'}


def generate_4digit_code():
    return str(1000 + secrets.randbelow(9000))

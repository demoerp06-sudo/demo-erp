"""Minimal seed so you can sign in: 3 branches + one demo account per main role (password Demo@12345).
Run from backend/:  python seed_basic.py   (uses DATABASE_URL). Safe to re-run."""
import os, sys, bcrypt, django
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from core.db import execute

BRANCHES = [
    ('branch-dvg', 'SIR MV PU College - Davangere', 'SIRMV-DVG', 'Davangere', 'MCC B Block, Kuvempu Road, Davangere, Karnataka 577004', '08192-234567', 'info.dvg@sirmv.edu.in', 'Dr. B. N. Vishwanath'),
    ('branch-smg', 'SIR MV PU College - Shivamogga', 'SIRMV-SMG', 'Shivamogga', 'Jail Road, Tilak Nagar, Shivamogga, Karnataka 577201', '08182-278901', 'info.smg@sirmv.edu.in', 'Prof. K. R. Suresh'),
    ('branch-bly', 'SIR MV PU College - Ballari', 'SIRMV-BLY', 'Ballari', 'Cantonment Area, Infotech Campus, Ballari, Karnataka 583104', '08392-256789', 'info.bly@sirmv.edu.in', 'Dr. H. M. Manjunath'),
]
USERS = [  # id, branch, username, role, name, email, phone
    ('usr-admin', 'branch-dvg', 'admin.demo@college.test', 'ADMIN', 'Aarav Kulkarni (System Admin)', 'admin.demo@college.test', '9880011223'),
    ('usr-admin-smg', 'branch-smg', 'admin', 'ADMIN', 'Campus Administrator', 'admin@sirmv.edu.in', '9900011111'),
    ('usr-prin-dvg', 'branch-dvg', 'principal.demo@college.test', 'PRINCIPAL', 'Dr. B. N. Vishwanath (Principal)', 'principal.demo@college.test', '9845011222'),
    ('usr-prin-smg', 'branch-smg', 'principal_smg', 'PRINCIPAL', 'Prof. K. R. Suresh (Principal)', 'principal.smg@sirmv.edu.in', '9845022333'),
    ('usr-prin-bly', 'branch-bly', 'principal_bly', 'PRINCIPAL', 'Dr. H. M. Manjunath (Principal)', 'principal.bly@sirmv.edu.in', '9845033444'),
    ('usr-hod-phy', 'branch-dvg', 'hod.demo@college.test', 'HOD', 'Dr. A. S. Patil (HOD Physics)', 'hod.demo@college.test', '9845044555'),
    ('usr-staff-smg', 'branch-smg', 'staff', 'NON_TEACHING_STAFF', 'Ganesh Bhat (Administrative Staff)', 'staff@sirmv.edu.in', '9900055555'),
    ('usr-examdept-smg', 'branch-smg', 'examdept', 'EXAM_DEPARTMENT', 'Mrs. Anitha Rao (Exam Department)', 'examdept@sirmv.edu.in', '9900010101'),
]
pw = bcrypt.hashpw(b'Demo@12345', bcrypt.gensalt(10)).decode()
for b in BRANCHES:
    execute("""INSERT INTO branches (id, name, code, city, address, phone, email, principal_name) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
      ON CONFLICT (id) DO NOTHING""", list(b))
for i, br, un, role, name, em, ph in USERS:
    try:
      execute("""INSERT INTO users (id, branch_id, username, password_hash, role, name, email, phone, is_active) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,1)
      ON CONFLICT (id) DO UPDATE SET password_hash = EXCLUDED.password_hash, is_active = 1""", [i, br, un, pw, role, name, em, ph])
    except Exception as e:  # e.g. the username already exists under another id
      print('skipped', un, '-', str(e).splitlines()[0])
print(f'Seeded {len(BRANCHES)} branches and {len(USERS)} users. Sign in with admin / Demo@12345')

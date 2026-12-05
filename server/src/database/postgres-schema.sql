-- SIR MV PU College PostgreSQL Database Schema (Consolidated)
-- Multi-branch support: Davangere, Shivamogga, Ballari
-- Compatible with PostgreSQL 14+ / Supabase / Neon Postgres

-- 1. Branches
CREATE TABLE IF NOT EXISTS branches (
  id VARCHAR(64) PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  code VARCHAR(64) NOT NULL UNIQUE,
  city VARCHAR(128) NOT NULL,
  address TEXT NOT NULL,
  phone VARCHAR(64) NOT NULL,
  email VARCHAR(128) NOT NULL,
  logo_url TEXT,
  principal_name VARCHAR(128) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 2. Users & Authentication
CREATE TABLE IF NOT EXISTS users (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  username VARCHAR(128) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role VARCHAR(32) NOT NULL CHECK(role IN ('ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'FLOOR_ATTENDER', 'NON_TEACHING_STAFF', 'GATE_STAFF', 'WARDEN', 'HEAD_WARDEN', 'STUDENT', 'PARENT', 'EXAM_DEPARTMENT')),
  name VARCHAR(128) NOT NULL,
  email VARCHAR(128),
  phone VARCHAR(64),
  avatar_url TEXT,
  is_active INTEGER DEFAULT 1,
  staff_category VARCHAR(64), -- Non-teaching staff job category: Floor In Charge / Cleaning / Bus / Warden / Mess
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 3. Academic Structure
CREATE TABLE IF NOT EXISTS academic_years (
  id VARCHAR(64) PRIMARY KEY,
  name VARCHAR(64) NOT NULL,
  is_current INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS departments (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL,
  code VARCHAR(64) NOT NULL,
  hod_user_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS classes (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL -- e.g. '1 PUC', '2 PUC'
);

CREATE TABLE IF NOT EXISTS sections (
  id VARCHAR(64) PRIMARY KEY,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  name VARCHAR(64) NOT NULL -- e.g. 'A', 'B', 'C'
);

CREATE TABLE IF NOT EXISTS batches (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL, -- e.g. 'NEET', 'JEE', 'KCET', 'Regular PU'
  code VARCHAR(64) NOT NULL
);

-- Which class/section combinations a batch covers (e.g. NEET Batch covers
-- 1 PUC Section A and 2 PUC Section A). This is now DERIVED automatically
-- from actual student registrations (see GET /batches/:id) rather than set
-- manually, so this table is kept only for backward compatibility and is
-- no longer written to by the app.
CREATE TABLE IF NOT EXISTS batch_coverage (
  id VARCHAR(64) PRIMARY KEY,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  UNIQUE (batch_id, section_id)
);

-- Optional default/typical batch for a SECTION (e.g. "1 PUC Section A"
-- defaults to "NEET Batch"), set from the Classes admin page as a
-- safety-net default that can still be overridden per-student at
-- registration time. Added here, after `batches`, since `sections` is
-- declared earlier in this file and can't forward-reference it in its
-- own CREATE TABLE.
ALTER TABLE sections ADD COLUMN IF NOT EXISTS default_batch_id VARCHAR(64) REFERENCES batches(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS subjects (
  id VARCHAR(64) PRIMARY KEY,
  department_id VARCHAR(64) NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL, -- Physics, Chemistry, Mathematics, Biology, Computer Science, English, Kannada, Hindi
  code VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS rooms (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  room_number VARCHAR(64) NOT NULL,
  floor INTEGER NOT NULL,
  building VARCHAR(128) DEFAULT 'Main Academic Block',
  campus VARCHAR(80),
  capacity INTEGER DEFAULT 60
);
ALTER TABLE rooms ADD COLUMN IF NOT EXISTS campus VARCHAR(80);

-- Assigned classroom for a section (added here, after `rooms`, since
-- `sections` is declared earlier in this file and can't forward-reference it
-- in its own CREATE TABLE).
ALTER TABLE sections ADD COLUMN IF NOT EXISTS room_id VARCHAR(64) REFERENCES rooms(id) ON DELETE SET NULL;

-- 4. Teacher Profiles & Academic Assignments
CREATE TABLE IF NOT EXISTS teacher_profiles (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
  employee_id VARCHAR(64) NOT NULL UNIQUE,
  photo_url TEXT,
  date_of_birth VARCHAR(64),
  phone VARCHAR(64),
  email VARCHAR(128),
  address TEXT,
  department_id VARCHAR(64) REFERENCES departments(id) ON DELETE SET NULL,
  designation VARCHAR(128) NOT NULL,
  joining_date VARCHAR(64),
  qualification VARCHAR(255),
  specialization VARCHAR(255),
  experience_years INTEGER DEFAULT 0,
  is_hod INTEGER DEFAULT 0,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS teacher_assignments (
  id VARCHAR(64) PRIMARY KEY,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  department_id VARCHAR(64) NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  academic_year_id VARCHAR(64) REFERENCES academic_years(id) ON DELETE SET NULL,
  is_class_teacher INTEGER DEFAULT 0
);

-- 5. Hostels Hierarchy (Defined before student_profiles / hostel_beds)
CREATE TABLE IF NOT EXISTS hostels (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL,
  type VARCHAR(32) NOT NULL CHECK(type IN ('BOYS', 'GIRLS'))
);

CREATE TABLE IF NOT EXISTS hostel_blocks (
  id VARCHAR(64) PRIMARY KEY,
  hostel_id VARCHAR(64) NOT NULL REFERENCES hostels(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL
);

CREATE TABLE IF NOT EXISTS hostel_rooms (
  id VARCHAR(64) PRIMARY KEY,
  block_id VARCHAR(64) NOT NULL REFERENCES hostel_blocks(id) ON DELETE CASCADE,
  room_number VARCHAR(64) NOT NULL,
  floor INTEGER NOT NULL,
  capacity INTEGER DEFAULT 4
);

-- 6. Student Profiles
CREATE TABLE IF NOT EXISTS student_profiles (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) UNIQUE REFERENCES users(id) ON DELETE CASCADE,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  register_number VARCHAR(64) NOT NULL UNIQUE,
  name VARCHAR(128) NOT NULL,
  photo_url TEXT,
  date_of_birth VARCHAR(64),
  gender VARCHAR(32),
  phone VARCHAR(64),
  email VARCHAR(128),
  address TEXT,
  parent_user_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  parent_name VARCHAR(128) NOT NULL,
  parent_phone VARCHAR(64) NOT NULL,
  parent_email VARCHAR(128),
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE RESTRICT,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE RESTRICT,
  is_hostelite INTEGER DEFAULT 0,
  hostel_room_id VARCHAR(64) REFERENCES hostel_rooms(id) ON DELETE SET NULL,
  category VARCHAR(64), -- caste category shown on the student's own profile (General/OBC/SC/ST/EWS etc.)
  sslc_result VARCHAR(64),
  residence_status VARCHAR(32) DEFAULT 'NON_RESIDENT' CHECK (residence_status IN ('RESIDENT', 'NON_RESIDENT')),
  admission_type VARCHAR(32) DEFAULT '1ST_PU' CHECK (admission_type IN ('1ST_PU', '2ND_PU', 'LONG_TERM')),
  is_active INTEGER DEFAULT 1,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hostel_beds (
  id VARCHAR(64) PRIMARY KEY,
  room_id VARCHAR(64) NOT NULL REFERENCES hostel_rooms(id) ON DELETE CASCADE,
  bed_number VARCHAR(64) NOT NULL,
  student_id VARCHAR(64) UNIQUE REFERENCES student_profiles(id) ON DELETE SET NULL
);

-- 7. Timetable, Absences & Substitution System
CREATE TABLE IF NOT EXISTS timetable_entries (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  day_of_week VARCHAR(32) NOT NULL, -- Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday
  period_number INTEGER NOT NULL,
  start_time VARCHAR(16) NOT NULL, -- e.g. '08:45'
  end_time VARCHAR(16) NOT NULL,   -- e.g. '09:30'
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS teacher_absences (
  id VARCHAR(64) PRIMARY KEY,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  date VARCHAR(32) NOT NULL,
  reason TEXT,
  status VARCHAR(32) DEFAULT 'RECORDED', -- RECORDED, CANCELLED
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (teacher_id, date)
);

-- Generic present/absent attendance marking for any staff member (teaching
-- or non-teaching), one row per person per day.
CREATE TABLE IF NOT EXISTS staff_attendance (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date VARCHAR(32) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'PRESENT' CHECK (status IN ('PRESENT', 'ABSENT')),
  marked_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (user_id, date)
);

CREATE TABLE IF NOT EXISTS substitution_assignments (
  id VARCHAR(64) PRIMARY KEY,
  timetable_entry_id VARCHAR(64) NOT NULL REFERENCES timetable_entries(id) ON DELETE CASCADE,
  date VARCHAR(32) NOT NULL,
  original_teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  substitute_teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  assigned_by VARCHAR(64) NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  status VARCHAR(32) DEFAULT 'ASSIGNED' CHECK(status IN ('ASSIGNED', 'ACKNOWLEDGED', 'REJECTED')),
  acknowledged_at TIMESTAMPTZ,
  remarks TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 8. Floor Attender & Lecture Sessions
CREATE TABLE IF NOT EXISTS lecture_sessions (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  timetable_entry_id VARCHAR(64) REFERENCES timetable_entries(id) ON DELETE SET NULL,
  date VARCHAR(32) NOT NULL,
  academic_year VARCHAR(64) NOT NULL,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE RESTRICT,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE RESTRICT,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE RESTRICT,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE RESTRICT,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE RESTRICT,
  substitute_teacher_id VARCHAR(64) REFERENCES teacher_profiles(id) ON DELETE SET NULL,
  room_id VARCHAR(64) NOT NULL REFERENCES rooms(id) ON DELETE RESTRICT,
  floor INTEGER NOT NULL,
  scheduled_start VARCHAR(16) NOT NULL,
  scheduled_end VARCHAR(16) NOT NULL,
  teacher_time_in VARCHAR(16),
  lecture_start_time VARCHAR(16),
  lecture_end_time VARCHAR(16),
  teacher_time_out VARCHAR(16),
  teacher_status VARCHAR(32) DEFAULT 'PRESENT' CHECK(teacher_status IN ('PRESENT', 'ABSENT', 'LATE', 'SUBSTITUTE')),
  classroom_photo_url TEXT,
  recording_url TEXT,
  floor_attender_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  remarks TEXT,
  finalization_status VARCHAR(32) DEFAULT 'PENDING' CHECK(finalization_status IN ('PENDING', 'COMPLETED')),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS lecture_concepts (
  id VARCHAR(64) PRIMARY KEY,
  lecture_session_id VARCHAR(64) NOT NULL UNIQUE REFERENCES lecture_sessions(id) ON DELETE CASCADE,
  chapter VARCHAR(255) NOT NULL,
  concept VARCHAR(255) NOT NULL,
  topic_taught TEXT NOT NULL,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 9. Student Class Attendance
CREATE TABLE IF NOT EXISTS attendance_records (
  id VARCHAR(64) PRIMARY KEY,
  lecture_session_id VARCHAR(64) NOT NULL REFERENCES lecture_sessions(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  status VARCHAR(32) NOT NULL CHECK(status IN ('PRESENT', 'ABSENT', 'LATE', 'EXCUSED', 'MEDICAL', 'ON_LEAVE')),
  detection_confidence DOUBLE PRECISION,
  match_status VARCHAR(32), -- 'CONFIRMED', 'UNCERTAIN', 'NOT_DETECTED', 'MANUAL'
  marked_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  verified_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(lecture_session_id, student_id)
);

CREATE TABLE IF NOT EXISTS attendance_photos (
  id VARCHAR(64) PRIMARY KEY,
  lecture_session_id VARCHAR(64) NOT NULL REFERENCES lecture_sessions(id) ON DELETE CASCADE,
  photo_url TEXT NOT NULL,
  detections_json TEXT,
  uploaded_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 10. Evening Study Attendance
CREATE TABLE IF NOT EXISTS evening_study_sessions (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  date VARCHAR(32) NOT NULL,
  study_hall VARCHAR(128) NOT NULL,
  floor INTEGER NOT NULL,
  start_time VARCHAR(16) NOT NULL,
  end_time VARCHAR(16) NOT NULL,
  supervisor_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  remarks TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS evening_study_attendance (
  id VARCHAR(64) PRIMARY KEY,
  session_id VARCHAR(64) NOT NULL REFERENCES evening_study_sessions(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  entry_time VARCHAR(16),
  exit_time VARCHAR(16),
  duration_minutes INTEGER,
  status VARCHAR(32) NOT NULL CHECK(status IN ('PRESENT', 'ABSENT', 'LATE', 'LEFT_EARLY', 'ON_LEAVE')),
  remarks TEXT,
  UNIQUE(session_id, student_id)
);

-- 11. Hostel Attendance
CREATE TABLE IF NOT EXISTS hostel_attendance (
  id VARCHAR(64) PRIMARY KEY,
  date VARCHAR(32) NOT NULL,
  time VARCHAR(16) NOT NULL,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES hostel_rooms(id) ON DELETE CASCADE,
  status VARCHAR(32) NOT NULL CHECK(status IN ('PRESENT', 'ABSENT', 'OUTPASS', 'LEAVE', 'MEDICAL', 'LATE_RETURN')),
  warden_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  remarks TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(date, student_id)
);

-- 12. Outpass / Gate Pass System
CREATE TABLE IF NOT EXISTS outpasses (
  id VARCHAR(64) PRIMARY KEY,
  outpass_number VARCHAR(64) NOT NULL UNIQUE,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  reason TEXT NOT NULL,
  pickup_person_name VARCHAR(128) NOT NULL,
  pickup_person_phone VARCHAR(64) NOT NULL,
  relationship VARCHAR(64) NOT NULL,
  id_type VARCHAR(64),
  id_number VARCHAR(64),
  pickup_photo_url TEXT,
  parent_phone VARCHAR(64) NOT NULL,
  parent_otp_verified INTEGER DEFAULT 0,
  parent_verified_at TIMESTAMPTZ,
  verification_code VARCHAR(16), -- 4 digit non-predictable code
  status VARCHAR(32) DEFAULT 'PENDING' CHECK(status IN ('PENDING', 'APPROVED', 'REJECTED', 'OUT', 'RETURNED', 'EXPIRED')),
  requested_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  approved_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  approved_at TIMESTAMPTZ,
  rejection_reason TEXT,
  exit_time TIMESTAMPTZ,
  exit_gate_staff_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  return_time TIMESTAMPTZ,
  return_gate_staff_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  digital_signature_hash TEXT,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS outpass_otps (
  id VARCHAR(64) PRIMARY KEY,
  outpass_id VARCHAR(64) NOT NULL REFERENCES outpasses(id) ON DELETE CASCADE,
  otp_code VARCHAR(16) NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  verified_at TIMESTAMPTZ
);

-- 13. Exams, Marks & Report Cards
CREATE TABLE IF NOT EXISTS exams (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  name VARCHAR(128) NOT NULL, -- 'Unit Test 1', 'Mid Term Examination', 'NEET Mock 1', 'JEE Main Practice'
  exam_type VARCHAR(64) NOT NULL, -- 'Unit Test', 'Cycle Test', 'Mid Term', 'Pre-Final', 'Board Exam', 'NEET Test', 'JEE Test', 'KCET Test'
  academic_year VARCHAR(64) NOT NULL,
  start_date VARCHAR(32) NOT NULL,
  end_date VARCHAR(32) NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_subjects (
  id VARCHAR(64) PRIMARY KEY,
  exam_id VARCHAR(64) NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  max_marks DOUBLE PRECISION NOT NULL DEFAULT 100,
  passing_marks DOUBLE PRECISION NOT NULL DEFAULT 35,
  exam_date VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS student_marks (
  id VARCHAR(64) PRIMARY KEY,
  exam_subject_id VARCHAR(64) NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  marks_obtained DOUBLE PRECISION NOT NULL,
  grade VARCHAR(16),
  rank_in_class INTEGER,
  rank_in_batch INTEGER,
  teacher_remarks TEXT,
  UNIQUE(exam_subject_id, student_id)
);

CREATE TABLE IF NOT EXISTS evaluated_papers (
  id VARCHAR(64) PRIMARY KEY,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  exam_subject_id VARCHAR(64) NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE,
  file_url TEXT NOT NULL,
  uploaded_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  uploaded_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(student_id, exam_subject_id)
);

CREATE TABLE IF NOT EXISTS exam_remarks (
  id VARCHAR(64) PRIMARY KEY,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  exam_id VARCHAR(64) NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  class_teacher_remarks TEXT,
  subject_teacher_remarks TEXT,
  hod_remarks TEXT,
  principal_remarks TEXT,
  UNIQUE(student_id, exam_id)
);

-- 14. Audit Logging
CREATE TABLE IF NOT EXISTS audit_logs (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  user_name VARCHAR(128),
  role VARCHAR(64),
  action VARCHAR(128) NOT NULL,
  entity_type VARCHAR(128) NOT NULL,
  entity_id VARCHAR(64),
  details_json TEXT,
  ip_address VARCHAR(64),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 15. Performance Indexes
CREATE INDEX IF NOT EXISTS idx_timetable_lookup ON timetable_entries(branch_id, day_of_week, period_number);
CREATE INDEX IF NOT EXISTS idx_timetable_teacher ON timetable_entries(teacher_id);
CREATE INDEX IF NOT EXISTS idx_lecture_lookup ON lecture_sessions(branch_id, date, floor, room_id);
CREATE INDEX IF NOT EXISTS idx_attendance_lecture ON attendance_records(lecture_session_id);
CREATE INDEX IF NOT EXISTS idx_student_branch ON student_profiles(branch_id, class_id, section_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_outpass_lookup ON outpasses(branch_id, status, requested_at);
CREATE INDEX IF NOT EXISTS idx_outpass_student ON outpasses(student_id);
CREATE INDEX IF NOT EXISTS idx_marks_student ON student_marks(student_id);
CREATE INDEX IF NOT EXISTS idx_marks_subject ON student_marks(exam_subject_id);
-- 16. Online / Offline Tests
CREATE TABLE IF NOT EXISTS tests (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  mode VARCHAR(32) NOT NULL CHECK(mode IN ('ONLINE', 'OFFLINE')),
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  subject_id VARCHAR(64) REFERENCES subjects(id) ON DELETE SET NULL,
  scheduled_date VARCHAR(32) NOT NULL,
  start_time VARCHAR(16),
  duration_minutes INTEGER DEFAULT 60,
  total_marks DOUBLE PRECISION DEFAULT 100,
  question_paper_url TEXT, -- for OFFLINE tests
  status VARCHAR(32) DEFAULT 'SCHEDULED' CHECK(status IN ('SCHEDULED', 'LIVE', 'COMPLETED', 'CANCELLED')),
  created_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS test_questions (
  id VARCHAR(64) PRIMARY KEY,
  test_id VARCHAR(64) NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  question_text TEXT NOT NULL,
  option_a VARCHAR(255) NOT NULL,
  option_b VARCHAR(255) NOT NULL,
  option_c VARCHAR(255) NOT NULL,
  option_d VARCHAR(255) NOT NULL,
  correct_option VARCHAR(8) NOT NULL CHECK(correct_option IN ('A', 'B', 'C', 'D')),
  marks DOUBLE PRECISION DEFAULT 1,
  sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS test_submissions (
  id VARCHAR(64) PRIMARY KEY,
  test_id VARCHAR(64) NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  marks_obtained DOUBLE PRECISION,
  answers_json TEXT, -- { question_id: 'A' } for ONLINE tests
  submitted_at TIMESTAMPTZ,
  UNIQUE(test_id, student_id)
);

-- 17. Student Documents (Aadhar, Study Certificate, SSLC Marks Card, TC, Caste & Income Certificate, EWS, PWD)
CREATE TABLE IF NOT EXISTS student_documents (
  id VARCHAR(64) PRIMARY KEY,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  doc_type VARCHAR(64) NOT NULL CHECK(doc_type IN ('AADHAR', 'STUDY_CERTIFICATE', 'SSLC_MARKS_CARD', 'TC', 'CASTE_INCOME_CERTIFICATE', 'EWS', 'PWD')),
  file_url TEXT NOT NULL,
  category VARCHAR(64), -- caste category value shown on profile (General/OBC/SC/ST/EWS etc.)
  uploaded_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  uploaded_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(student_id, doc_type)
);

-- Additional indexes for the new tables
CREATE INDEX IF NOT EXISTS idx_tests_lookup ON tests(branch_id, class_id, batch_id, scheduled_date);
CREATE INDEX IF NOT EXISTS idx_test_questions_test ON test_questions(test_id);
CREATE INDEX IF NOT EXISTS idx_test_submissions_test ON test_submissions(test_id);
CREATE INDEX IF NOT EXISTS idx_student_documents_student ON student_documents(student_id);

-- 18. Announcements — the Noticeboard's underlying storage (server/src/routes/announcements.ts
-- already reads/writes this; it was missing from the schema file, which is why Announcements/
-- Notifications silently failed for every role, not just the ones flagged in this audit).
CREATE TABLE IF NOT EXISTS announcements (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  content TEXT NOT NULL,
  category VARCHAR(64) DEFAULT 'GENERAL',
  target_roles VARCHAR(255), -- comma-separated role list, NULL/empty = everyone in the branch
  is_pinned INTEGER DEFAULT 0,
  attachment_url TEXT,
  posted_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  posted_by_name VARCHAR(128),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- 19. Notifications — the Navbar bell's per-user inbox (server/src/routes/notifications.ts).
CREATE TABLE IF NOT EXISTS notifications (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  message TEXT,
  link_tab VARCHAR(64),
  is_read INTEGER DEFAULT 0,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read);

-- 20. Web Push (VAPID) device subscriptions, one row per browser/device.
CREATE TABLE IF NOT EXISTS push_subscriptions (
  id VARCHAR(64) PRIMARY KEY,
  user_id VARCHAR(64) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint TEXT NOT NULL UNIQUE,
  p256dh VARCHAR(255) NOT NULL,
  auth VARCHAR(255) NOT NULL,
  user_agent TEXT,
  platform VARCHAR(64),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_push_subscriptions_user ON push_subscriptions(user_id);

-- 21. College Calendar — holidays, exams, events, meetings visible to staff/students.
CREATE TABLE IF NOT EXISTS calendar_events (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  title VARCHAR(255) NOT NULL,
  description TEXT,
  event_date VARCHAR(32) NOT NULL, -- YYYY-MM-DD
  end_date VARCHAR(32), -- optional, for multi-day events/holidays
  event_type VARCHAR(32) DEFAULT 'EVENT' CHECK(event_type IN ('HOLIDAY', 'EXAM', 'EVENT', 'MEETING')),
  created_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_calendar_events_branch_date ON calendar_events(branch_id, event_date);

-- 22. Student Counselling — a class teacher's counselling session log for a student.
CREATE TABLE IF NOT EXISTS counselling_records (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  counsellor_id VARCHAR(64) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_date VARCHAR(32) NOT NULL,
  reason VARCHAR(255),
  notes TEXT,
  follow_up_date VARCHAR(32),
  status VARCHAR(32) DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'FOLLOW_UP', 'RESOLVED')),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_counselling_student ON counselling_records(student_id);

-- 23. Student Discipline — a hostel warden's (or staff) incident log for a student.
CREATE TABLE IF NOT EXISTS discipline_records (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  incident_date VARCHAR(32) NOT NULL,
  category VARCHAR(64), -- e.g. Late Return, Ragging, Property Damage, Curfew Violation
  description TEXT NOT NULL,
  action_taken TEXT,
  reported_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  status VARCHAR(32) DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'RESOLVED')),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_discipline_student ON discipline_records(student_id);

-- 24. Floor Issues — a floor in-charge's maintenance/operational issue reports
-- (broken projector, AC not working, etc.), triaged by admin/principal.
CREATE TABLE IF NOT EXISTS floor_issues (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  floor INTEGER,
  room_id VARCHAR(64) REFERENCES rooms(id) ON DELETE SET NULL,
  category VARCHAR(64) DEFAULT 'MAINTENANCE',
  description TEXT NOT NULL,
  status VARCHAR(32) DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED')),
  reported_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  resolved_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_floor_issues_branch ON floor_issues(branch_id, status);

-- 25. Exam Management Module (PU-level examinations, rooms, seating, invigilation, attendance, QR)
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (
  role IN (
    'ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'FLOOR_ATTENDER',
    'NON_TEACHING_STAFF', 'GATE_STAFF', 'WARDEN', 'HEAD_WARDEN',
    'STUDENT', 'PARENT', 'EXAM_DEPARTMENT'
  )
);

CREATE TABLE IF NOT EXISTS exam_room_configs (
  room_id VARCHAR(64) PRIMARY KEY REFERENCES rooms(id) ON DELETE CASCADE,
  benches INTEGER NOT NULL DEFAULT 15,
  seats_per_bench INTEGER NOT NULL DEFAULT 3,
  is_available_for_exams INTEGER NOT NULL DEFAULT 1,
  assigned_class_id VARCHAR(64) REFERENCES classes(id) ON DELETE SET NULL,
  assigned_section_id VARCHAR(64) REFERENCES sections(id) ON DELETE SET NULL,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE exam_room_configs ADD COLUMN IF NOT EXISTS assigned_class_id VARCHAR(64) REFERENCES classes(id) ON DELETE SET NULL;
ALTER TABLE exam_room_configs ADD COLUMN IF NOT EXISTS assigned_section_id VARCHAR(64) REFERENCES sections(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS pu_exams (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  academic_year_id VARCHAR(64) NOT NULL REFERENCES academic_years(id) ON DELETE RESTRICT,
  name VARCHAR(255) NOT NULL,
  pu_level VARCHAR(8) NOT NULL CHECK (pu_level IN ('1 PU', '2 PU')),
  instructions TEXT,
  seating_layout VARCHAR(16) NOT NULL DEFAULT 'ZIGZAG' CHECK (seating_layout IN ('ZIGZAG', 'USHAPE')),
  separate_same_class INTEGER NOT NULL DEFAULT 1,
  status VARCHAR(24) NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
    'DRAFT', 'ROOMS_SELECTED', 'STUDENTS_ALLOCATED',
    'INVIGILATORS_ALLOCATED', 'READY_TO_PUBLISH', 'PUBLISHED'
  )),
  created_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  published_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS exam_batches (
  id VARCHAR(64) PRIMARY KEY,
  exam_id VARCHAR(64) NOT NULL REFERENCES pu_exams(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  UNIQUE(exam_id, class_id, section_id)
);

CREATE TABLE IF NOT EXISTS exam_sessions (
  id VARCHAR(64) PRIMARY KEY,
  exam_id VARCHAR(64) NOT NULL REFERENCES pu_exams(id) ON DELETE CASCADE,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  exam_date DATE NOT NULL,
  start_time VARCHAR(16) NOT NULL,
  end_time VARCHAR(16) NOT NULL,
  reporting_time VARCHAR(16),
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS exam_room_allocations (
  id VARCHAR(64) PRIMARY KEY,
  exam_session_id VARCHAR(64) NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
  is_priority_room INTEGER NOT NULL DEFAULT 0,
  priority_class_id VARCHAR(64) REFERENCES classes(id) ON DELETE SET NULL,
  priority_section_id VARCHAR(64) REFERENCES sections(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(exam_session_id, room_id)
);

CREATE TABLE IF NOT EXISTS exam_student_allocations (
  id VARCHAR(64) PRIMARY KEY,
  exam_session_id VARCHAR(64) NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  bench_number INTEGER NOT NULL,
  seat_number INTEGER NOT NULL,
  row_number INTEGER,
  attendance_status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (attendance_status IN ('PENDING', 'PRESENT', 'ABSENT')),
  marked_by VARCHAR(64) REFERENCES teacher_profiles(id) ON DELETE SET NULL,
  marked_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(exam_session_id, student_id),
  UNIQUE(exam_session_id, room_id, seat_number)
);
ALTER TABLE exam_student_allocations ADD COLUMN IF NOT EXISTS attendance_status VARCHAR(16) NOT NULL DEFAULT 'PENDING';
ALTER TABLE exam_student_allocations ADD COLUMN IF NOT EXISTS marked_by VARCHAR(64) REFERENCES teacher_profiles(id) ON DELETE SET NULL;
ALTER TABLE exam_student_allocations ADD COLUMN IF NOT EXISTS marked_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS exam_invigilator_requests (
  id VARCHAR(64) PRIMARY KEY,
  exam_session_id VARCHAR(64) NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
  department_id VARCHAR(64) NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
  required_count INTEGER NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PARTIAL', 'FULFILLED')),
  requested_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  requested_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS exam_invigilator_assignments (
  id VARCHAR(64) PRIMARY KEY,
  exam_session_id VARCHAR(64) NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  assigned_via VARCHAR(16) NOT NULL DEFAULT 'MANUAL' CHECK (assigned_via IN ('AUTO', 'MANUAL', 'HOD')),
  request_id VARCHAR(64) REFERENCES exam_invigilator_requests(id) ON DELETE SET NULL,
  qr_token VARCHAR(64),
  qr_token_generated_at TIMESTAMPTZ,
  duty_attendance_status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
  duty_marked_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  duty_marked_at TIMESTAMPTZ,
  assigned_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(exam_session_id, room_id)
);
ALTER TABLE exam_invigilator_assignments ADD COLUMN IF NOT EXISTS qr_token VARCHAR(64);
ALTER TABLE exam_invigilator_assignments ADD COLUMN IF NOT EXISTS qr_token_generated_at TIMESTAMPTZ;
ALTER TABLE exam_invigilator_assignments ADD COLUMN IF NOT EXISTS duty_attendance_status VARCHAR(16) NOT NULL DEFAULT 'PENDING';
ALTER TABLE exam_invigilator_assignments ADD COLUMN IF NOT EXISTS duty_marked_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE exam_invigilator_assignments ADD COLUMN IF NOT EXISTS duty_marked_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS exam_invigilator_request_selections (
  id VARCHAR(64) PRIMARY KEY,
  request_id VARCHAR(64) NOT NULL REFERENCES exam_invigilator_requests(id) ON DELETE CASCADE,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  selected_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  selected_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(request_id, teacher_id)
);

CREATE INDEX IF NOT EXISTS idx_exam_sessions_exam ON exam_sessions(exam_id);
CREATE INDEX IF NOT EXISTS idx_exam_room_allocations_session ON exam_room_allocations(exam_session_id);
CREATE INDEX IF NOT EXISTS idx_exam_student_allocations_session ON exam_student_allocations(exam_session_id);
CREATE INDEX IF NOT EXISTS idx_exam_student_allocations_student ON exam_student_allocations(student_id);
CREATE INDEX IF NOT EXISTS idx_exam_student_allocations_attendance ON exam_student_allocations(exam_session_id, attendance_status);
CREATE INDEX IF NOT EXISTS idx_exam_invigilator_assignments_session ON exam_invigilator_assignments(exam_session_id);
CREATE INDEX IF NOT EXISTS idx_exam_invigilator_assignments_teacher ON exam_invigilator_assignments(teacher_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_exam_invigilator_assignments_qr_token ON exam_invigilator_assignments(qr_token) WHERE qr_token IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_exam_batches_exam ON exam_batches(exam_id);
CREATE INDEX IF NOT EXISTS idx_exam_invig_req_selections_request ON exam_invigilator_request_selections(request_id);

-- 26. Timetable Generator Module
CREATE TABLE IF NOT EXISTS timetable_configs (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  academic_year_id VARCHAR(64) NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
  name VARCHAR(255) NOT NULL,
  working_days TEXT NOT NULL,
  college_start_time VARCHAR(16) NOT NULL,
  college_end_time VARCHAR(16) NOT NULL,
  period_duration_minutes INTEGER NOT NULL DEFAULT 45,
  breaks_json TEXT,
  use_room_allocation INTEGER DEFAULT 1,
  status VARCHAR(32) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT', 'ACTIVE', 'ARCHIVED')),
  created_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS subject_requirements (
  id VARCHAR(64) PRIMARY KEY,
  config_id VARCHAR(64) NOT NULL REFERENCES timetable_configs(id) ON DELETE CASCADE,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  periods_per_week INTEGER NOT NULL,
  avoid_repeat_same_day INTEGER DEFAULT 1,
  UNIQUE(config_id, subject_id, class_id, section_id)
);

CREATE TABLE IF NOT EXISTS teacher_availability (
  id VARCHAR(64) PRIMARY KEY,
  config_id VARCHAR(64) NOT NULL REFERENCES timetable_configs(id) ON DELETE CASCADE,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  available_days TEXT NOT NULL,
  max_hours_per_week INTEGER NOT NULL,
  UNIQUE(config_id, teacher_id)
);

CREATE TABLE IF NOT EXISTS teacher_unavailable_periods (
  id VARCHAR(64) PRIMARY KEY,
  config_id VARCHAR(64) NOT NULL REFERENCES timetable_configs(id) ON DELETE CASCADE,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE,
  day_of_week VARCHAR(32) NOT NULL,
  period_number INTEGER NOT NULL,
  UNIQUE(config_id, teacher_id, day_of_week, period_number)
);

CREATE TABLE IF NOT EXISTS timetable_drafts (
  id VARCHAR(64) PRIMARY KEY,
  config_id VARCHAR(64) NOT NULL REFERENCES timetable_configs(id) ON DELETE CASCADE,
  status VARCHAR(32) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT', 'GENERATED', 'CONFLICTS_FOUND', 'READY_FOR_APPROVAL', 'PUBLISHED')),
  issues_json TEXT,
  generated_at TIMESTAMPTZ,
  published_at TIMESTAMPTZ,
  published_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS timetable_draft_entries (
  id VARCHAR(64) PRIMARY KEY,
  draft_id VARCHAR(64) NOT NULL REFERENCES timetable_drafts(id) ON DELETE CASCADE,
  day_of_week VARCHAR(32) NOT NULL,
  period_number INTEGER NOT NULL,
  start_time VARCHAR(16) NOT NULL,
  end_time VARCHAR(16) NOT NULL,
  subject_id VARCHAR(64) NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
  class_id VARCHAR(64) NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
  section_id VARCHAR(64) NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  batch_id VARCHAR(64) NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  room_id VARCHAR(64) REFERENCES rooms(id) ON DELETE SET NULL,
  teacher_id VARCHAR(64) NOT NULL REFERENCES teacher_profiles(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_subject_requirements_config ON subject_requirements(config_id);
CREATE INDEX IF NOT EXISTS idx_teacher_availability_config ON teacher_availability(config_id);
CREATE INDEX IF NOT EXISTS idx_teacher_unavailable_config ON teacher_unavailable_periods(config_id, teacher_id);
CREATE INDEX IF NOT EXISTS idx_timetable_drafts_config ON timetable_drafts(config_id);
CREATE INDEX IF NOT EXISTS idx_draft_entries_draft ON timetable_draft_entries(draft_id, day_of_week, period_number);
CREATE INDEX IF NOT EXISTS idx_draft_entries_teacher ON timetable_draft_entries(draft_id, teacher_id);
CREATE INDEX IF NOT EXISTS idx_draft_entries_class ON timetable_draft_entries(draft_id, class_id, section_id);

-- 27. SMS Notification Workflow
CREATE TABLE IF NOT EXISTS sms_logs (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  recipient_phone VARCHAR(32) NOT NULL,
  recipient_name VARCHAR(255),
  trigger_type VARCHAR(64) NOT NULL,
  message TEXT NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'SENT' CHECK (status IN ('SENT', 'FAILED')),
  related_entity_type VARCHAR(64),
  related_entity_id VARCHAR(64),
  sent_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  sent_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sms_logs_branch ON sms_logs(branch_id, sent_at DESC);

CREATE TABLE IF NOT EXISTS sms_workflow_settings (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  trigger_key VARCHAR(64) NOT NULL,
  is_enabled INTEGER NOT NULL DEFAULT 1,
  UNIQUE(branch_id, trigger_key)
);

INSERT INTO sms_workflow_settings (id, branch_id, trigger_key, is_enabled)
SELECT b.id || '-' || t.trigger_key, b.id, t.trigger_key, 1
FROM branches b
CROSS JOIN (VALUES
  ('ATTENDANCE_ABSENT'),
  ('OUTPASS_APPROVED'),
  ('OUTPASS_REJECTED'),
  ('OUTPASS_STUDENT_EXIT'),
  ('OUTPASS_STUDENT_RETURN'),
  ('GRIEVANCE_RESPONDED'),
  ('TEST_SCHEDULED')
) AS t(trigger_key)
ON CONFLICT (branch_id, trigger_key) DO NOTHING;

-- 28. Student Portal (Hostel Grievances, Room Maintenance & Cleaning Schedule)
CREATE TABLE IF NOT EXISTS grievances (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  category VARCHAR(64) DEFAULT 'GENERAL',
  subject VARCHAR(255) NOT NULL,
  description TEXT NOT NULL,
  status VARCHAR(32) DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED')),
  response TEXT,
  responded_by VARCHAR(64) REFERENCES users(id) ON DELETE SET NULL,
  responded_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_grievances_branch ON grievances(branch_id, status);
CREATE INDEX IF NOT EXISTS idx_grievances_student ON grievances(student_id);

CREATE TABLE IF NOT EXISTS hostel_maintenance_requests (
  id VARCHAR(64) PRIMARY KEY,
  branch_id VARCHAR(64) NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
  student_id VARCHAR(64) NOT NULL REFERENCES student_profiles(id) ON DELETE CASCADE,
  room_id VARCHAR(64) NOT NULL REFERENCES hostel_rooms(id) ON DELETE CASCADE,
  category VARCHAR(32) DEFAULT 'MAINTENANCE' CHECK (category IN ('CLEANING', 'MAINTENANCE', 'ELECTRICAL', 'PLUMBING', 'FURNITURE', 'OTHER')),
  description TEXT NOT NULL,
  status VARCHAR(32) DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED')),
  resolved_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_hostel_maint_branch ON hostel_maintenance_requests(branch_id, status);
CREATE INDEX IF NOT EXISTS idx_hostel_maint_room ON hostel_maintenance_requests(room_id);

CREATE TABLE IF NOT EXISTS hostel_cleaning_schedule (
  id VARCHAR(64) PRIMARY KEY,
  block_id VARCHAR(64) NOT NULL REFERENCES hostel_blocks(id) ON DELETE CASCADE,
  day_of_week VARCHAR(16) NOT NULL,
  task VARCHAR(255) NOT NULL,
  time_slot VARCHAR(64) DEFAULT 'Morning (7:00 - 9:00 AM)',
  UNIQUE (block_id, day_of_week, task)
);

-- 29. Parent Connect (Calling schedule, call history, WebRTC signals, blocklist)
CREATE TABLE IF NOT EXISTS pc_schedule (
  day_of_week INTEGER PRIMARY KEY CHECK (day_of_week BETWEEN 0 AND 6),
  start_time VARCHAR(5) NOT NULL DEFAULT '06:00',
  end_time VARCHAR(5) NOT NULL DEFAULT '22:00',
  max_duration_minutes INTEGER NOT NULL DEFAULT 15,
  is_active INTEGER NOT NULL DEFAULT 1
);
INSERT INTO pc_schedule (day_of_week) SELECT g FROM generate_series(0, 6) g ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS pc_calls (
  id VARCHAR(64) PRIMARY KEY,
  student_user_id VARCHAR(64) NOT NULL,
  parent_user_id VARCHAR(64) NOT NULL,
  caller_user_id VARCHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'ringing',
  initiated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  started_at TIMESTAMPTZ,
  ended_at TIMESTAMPTZ,
  duration_seconds INTEGER DEFAULT 0,
  end_reason VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS pc_signals (
  id BIGSERIAL PRIMARY KEY,
  call_id VARCHAR(64) NOT NULL,
  to_user_id VARCHAR(64) NOT NULL,
  type VARCHAR(16) NOT NULL,
  payload TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pc_blocked (
  student_user_id VARCHAR(64) PRIMARY KEY,
  reason TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_pc_signals_to ON pc_signals(to_user_id, id);
CREATE INDEX IF NOT EXISTS idx_pc_calls_users ON pc_calls(student_user_id, parent_user_id);

-- 30. Paper Studio Shared Store
CREATE TABLE IF NOT EXISTS ps_docs (
  kind TEXT NOT NULL,
  id TEXT NOT NULL,
  data JSONB NOT NULL,
  updated_at TIMESTAMPTZ DEFAULT NOW(),
  updated_by TEXT,
  PRIMARY KEY (kind, id)
);
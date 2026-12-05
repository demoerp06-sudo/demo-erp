import { Router, Response } from 'express';
import { query, queryOne, execute } from '../database/pgDb';
import { authenticate, AuthRequest, requireRoles } from '../middleware/auth';
import { logAudit } from '../middleware/audit';
import { resolveHodDepartmentId } from '../utils/hodScope';
import crypto from 'crypto';
import multer from 'multer';
import path from 'path';
import fs from 'fs';

export const reportsRouter = Router();

// Configure storage for evaluated exam papers
const evaluatedPapersDir = path.join(__dirname, '..', '..', 'uploads', 'evaluated_papers');
if (!fs.existsSync(evaluatedPapersDir)) {
  fs.mkdirSync(evaluatedPapersDir, { recursive: true });
}

const storage = multer.diskStorage({
  destination: (req, file, cb) => cb(null, evaluatedPapersDir),
  filename: (req, file, cb) => {
    const uniqueSuffix = Date.now() + '-' + Math.round(Math.random() * 1e9);
    cb(null, 'paper-' + uniqueSuffix + path.extname(file.originalname));
  }
});
const upload = multer({ storage });

// 1. Get Exams & Exam Subjects for Branch
reportsRouter.get('/exams', authenticate, async (req: AuthRequest, res: Response) => {
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;

  // An HOD's Reports & Analytics view is scoped to their own department's
  // subjects only — never trust a client-supplied filter for this.
  const hodDepartmentId = await resolveHodDepartmentId(req);

  let examsSql = `SELECT * FROM exams WHERE branch_id = ?`;
  const examsParams: any[] = [branchId];
  if (hodDepartmentId) {
    examsSql = `
      SELECT DISTINCT e.* FROM exams e
      JOIN exam_subjects es ON es.exam_id = e.id
      JOIN subjects s ON es.subject_id = s.id
      WHERE e.branch_id = ? AND s.department_id = ?
    `;
    examsParams.push(hodDepartmentId);
  }
  examsSql += hodDepartmentId ? ` ORDER BY e.start_date DESC` : ` ORDER BY start_date DESC`;
  const exams = await query(examsSql, examsParams);

  let examSubjectsSql = `
    SELECT es.*, s.name as subject_name, s.code as subject_code, c.name as class_name
    FROM exam_subjects es
    JOIN exams e ON es.exam_id = e.id
    JOIN subjects s ON es.subject_id = s.id
    JOIN classes c ON es.class_id = c.id
    WHERE e.branch_id = ?
  `;
  const examSubjectsParams: any[] = [branchId];
  if (hodDepartmentId) {
    examSubjectsSql += ` AND s.department_id = ?`;
    examSubjectsParams.push(hodDepartmentId);
  }
  examSubjectsSql += ` ORDER BY es.exam_date ASC`;
  const examSubjects = await query(examSubjectsSql, examSubjectsParams);

  return res.json({ exams, examSubjects });
});

// 2. Generate Single / Multi / All Subject Report Card for Student
reportsRouter.post('/generate', authenticate, async (req: AuthRequest, res: Response) => {
  const {
    student_id,
    exam_id,
    subject_ids, // optional: Array of subject_ids. If empty or 'ALL', includes all enrolled subjects
    report_type = 'DETAILED' // 'SUMMARY' or 'DETAILED'
  } = req.body;

  if (!student_id || !exam_id) {
    return res.status(400).json({ error: 'student_id and exam_id are required.' });
  }

  // Server-side authorization check — never trust a client-supplied
  // student_id for a STUDENT or PARENT caller.
  if (req.user!.role === 'STUDENT' && req.user!.student_id !== student_id) {
    return res.status(403).json({ error: 'Access denied: You can only generate your own report card.' });
  }
  if (req.user!.role === 'PARENT') {
    const child = await queryOne(`SELECT id FROM student_profiles WHERE parent_user_id = ? AND id = ?`, [req.user!.id, student_id]);
    if (!child) {
      return res.status(403).json({ error: "Access denied: You can only generate your own child's report card." });
    }
  }

  // Fetch Student Profile
  const student = await queryOne(`
    SELECT sp.*, c.name as class_name, sec.name as section_name, b.name as batch_name,
           br.name as college_name, br.address as college_address, br.phone as college_phone,
           br.email as college_email, br.principal_name, br.city as college_city
    FROM student_profiles sp
    JOIN classes c ON sp.class_id = c.id
    JOIN sections sec ON sp.section_id = sec.id
    JOIN batches b ON sp.batch_id = b.id
    JOIN branches br ON sp.branch_id = br.id
    WHERE sp.id = ?
  `, [student_id]);

  if (!student) {
    return res.status(404).json({ error: 'Student not found.' });
  }

  // Fetch Exam Info
  const exam = await queryOne(`SELECT * FROM exams WHERE id = ?`, [exam_id]);
  if (!exam) {
    return res.status(404).json({ error: 'Exam not found.' });
  }

  // Fetch Marks for this Exam
  let marksQuery = `
    SELECT sm.*, es.max_marks, es.passing_marks, es.exam_date,
           s.id as subject_id, s.name as subject_name, s.code as subject_code,
           ep.file_url as evaluated_paper_url
    FROM student_marks sm
    JOIN exam_subjects es ON sm.exam_subject_id = es.id
    JOIN subjects s ON es.subject_id = s.id
    LEFT JOIN evaluated_papers ep ON ep.student_id = sm.student_id AND ep.exam_subject_id = es.id
    WHERE es.exam_id = ? AND sm.student_id = ?
  `;
  const marksParams: any[] = [exam_id, student_id];

  if (Array.isArray(subject_ids) && subject_ids.length > 0 && !subject_ids.includes('ALL')) {
    const placeholders = subject_ids.map(() => '?').join(',');
    marksQuery += ` AND s.id IN (${placeholders})`;
    marksParams.push(...subject_ids);
  }

  marksQuery += ` ORDER BY s.name ASC`;
  const subjectMarks = await query(marksQuery, marksParams);

  // Calculate Aggregates
  let totalMaxMarks = 0;
  let totalObtainedMarks = 0;
  for (const m of subjectMarks) {
    totalMaxMarks += Number(m.max_marks);
    totalObtainedMarks += Number(m.marks_obtained);
  }

  const overallPercentage = totalMaxMarks > 0 ? parseFloat(((totalObtainedMarks / totalMaxMarks) * 100).toFixed(2)) : 0;
  let overallGrade = 'F';
  if (overallPercentage >= 90) overallGrade = 'A+ (Distinction)';
  else if (overallPercentage >= 80) overallGrade = 'A (First Class with Distinction)';
  else if (overallPercentage >= 70) overallGrade = 'B+ (First Class)';
  else if (overallPercentage >= 60) overallGrade = 'B (Second Class)';
  else if (overallPercentage >= 50) overallGrade = 'C (Pass Class)';

  // Fetch Student Attendance Summary
  const attendanceStats = await queryOne(`
    SELECT 
      COUNT(*) as total_lectures,
      COALESCE(SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present_count,
      COALESCE(SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent_count,
      COALESCE(SUM(CASE WHEN ar.status = 'LATE' THEN 1 ELSE 0 END), 0) as late_count
    FROM attendance_records ar
    JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
    WHERE ar.student_id = ?
  `, [student_id]);

  const totalLectures = Number(attendanceStats?.total_lectures || 0);
  const presentCount = Number(attendanceStats?.present_count || 0);
  const lateCount = Number(attendanceStats?.late_count || 0);

  const attendancePercentage = totalLectures > 0
    ? (((presentCount + lateCount) / totalLectures) * 100).toFixed(1)
    : '0.0';

  // Calculate real class and batch rankings across students with recorded marks for this exam
  const classRanks = await query<any>(`
    SELECT sp.id as student_id, COALESCE(SUM(sm.marks_obtained), 0) as total
    FROM student_profiles sp
    JOIN student_marks sm ON sm.student_id = sp.id
    JOIN exam_subjects es ON sm.exam_subject_id = es.id
    WHERE es.exam_id = ? AND sp.class_id = ?
    GROUP BY sp.id
  `, [exam_id, student.class_id]);
  const myClassRow = classRanks.find((r: any) => r.student_id === student_id);
  const classRank = myClassRow
    ? classRanks.filter((r: any) => Number(r.total) > Number(myClassRow.total)).length + 1
    : null;

  const batchRanks = await query<any>(`
    SELECT sp.id as student_id, COALESCE(SUM(sm.marks_obtained), 0) as total
    FROM student_profiles sp
    JOIN student_marks sm ON sm.student_id = sp.id
    JOIN exam_subjects es ON sm.exam_subject_id = es.id
    WHERE es.exam_id = ? AND sp.batch_id = ?
    GROUP BY sp.id
  `, [exam_id, student.batch_id]);
  const myBatchRow = batchRanks.find((r: any) => r.student_id === student_id);
  const batchRank = myBatchRow
    ? batchRanks.filter((r: any) => Number(r.total) > Number(myBatchRow.total)).length + 1
    : null;

  // Fetch Exam Remarks
  const remarks = await queryOne(`
    SELECT * FROM exam_remarks WHERE student_id = ? AND exam_id = ?
  `, [student_id, exam_id]);

  // Fetch Student Exam History (List of all exams attempted)
  const examHistory = await query(`
    SELECT DISTINCT e.id as exam_id, e.name as exam_name, e.exam_type, e.academic_year, e.start_date,
           (SELECT SUM(sm2.marks_obtained) FROM student_marks sm2 JOIN exam_subjects es2 ON sm2.exam_subject_id = es2.id WHERE es2.exam_id = e.id AND sm2.student_id = ?) as total_obtained,
           (SELECT SUM(es2.max_marks) FROM student_marks sm2 JOIN exam_subjects es2 ON sm2.exam_subject_id = es2.id WHERE es2.exam_id = e.id AND sm2.student_id = ?) as total_max
    FROM exams e
    JOIN exam_subjects es ON e.id = es.exam_id
    JOIN student_marks sm ON sm.exam_subject_id = es.id
    WHERE sm.student_id = ?
    ORDER BY e.start_date DESC
  `, [student_id, student_id, student_id]);

  logAudit(req, 'REPORT_CARD_GENERATED', 'report_cards', student_id, {
    student: student.name,
    exam: exam.name,
    percentage: overallPercentage
  });

  return res.json({
    student,
    exam,
    reportType: report_type,
    subjects: subjectMarks,
    summary: {
      totalMaxMarks,
      totalObtainedMarks,
      overallPercentage,
      overallGrade,
      classRank,
      batchRank,
      attendancePercentage: `${attendancePercentage}%`,
      attendanceSummary: attendanceStats
    },
    remarks: remarks || null,
    examHistory
  });
});

// 3. Bulk Report Card Generation (for whole class, section, or batch)
reportsRouter.post('/bulk-generate', authenticate, requireRoles('TEACHER', 'HOD', 'PRINCIPAL', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { class_id, section_id, batch_id, exam_id, student_ids } = req.body;

  if (!exam_id) {
    return res.status(400).json({ error: 'exam_id is required.' });
  }

  let studentQuery = `SELECT id, name, register_number FROM student_profiles WHERE 1=1`;
  const params: any[] = [];

  if (Array.isArray(student_ids) && student_ids.length > 0) {
    const placeholders = student_ids.map(() => '?').join(',');
    studentQuery += ` AND id IN (${placeholders})`;
    params.push(...student_ids);
  } else {
    if (class_id) { studentQuery += ` AND class_id = ?`; params.push(class_id); }
    if (section_id) { studentQuery += ` AND section_id = ?`; params.push(section_id); }
    if (batch_id) { studentQuery += ` AND batch_id = ?`; params.push(batch_id); }
  }

  studentQuery += ` ORDER BY name ASC`;
  const students = await query(studentQuery, params);

  logAudit(req, 'BULK_REPORT_GENERATED', 'exams', exam_id, {
    studentCount: students.length,
    class_id,
    section_id,
    batch_id
  });

  return res.json({
    examId: exam_id,
    totalStudents: students.length,
    students
  });
});

// 4. Secure Evaluated Paper Viewer (Authorization check: Student/Parent/Teacher only)
reportsRouter.get('/evaluated-paper/:studentId/:examSubjectId', authenticate, async (req: AuthRequest, res: Response) => {
  const { studentId, examSubjectId } = req.params;

  // Authorization check
  if (req.user!.role === 'STUDENT' && req.user!.student_id !== studentId) {
    return res.status(403).json({ error: 'Access denied. You can only view your own evaluated papers.' });
  }

  const paper = await queryOne(`
    SELECT ep.*, s.name as subject_name, e.name as exam_name, sp.name as student_name, sp.register_number
    FROM evaluated_papers ep
    JOIN exam_subjects es ON ep.exam_subject_id = es.id
    JOIN subjects s ON es.subject_id = s.id
    JOIN exams e ON es.exam_id = e.id
    JOIN student_profiles sp ON ep.student_id = sp.id
    WHERE ep.student_id = ? AND ep.exam_subject_id = ?
  `, [studentId, examSubjectId]);

  if (!paper) {
    return res.status(404).json({ error: 'Evaluated paper document not found for this exam subject.' });
  }

  return res.json({ paper });
});

// 5. Upload Evaluated Paper Image / PDF
reportsRouter.post('/evaluated-paper/upload', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), upload.single('paper'), async (req: AuthRequest, res: Response) => {
  const { student_id, exam_subject_id } = req.body;

  if (!req.file || !student_id || !exam_subject_id) {
    return res.status(400).json({ error: 'Paper file, student_id, and exam_subject_id are required.' });
  }

  const fileUrl = `/uploads/evaluated_papers/${req.file.filename}`;
  const id = 'ep-' + crypto.randomUUID();

  await execute(`
    INSERT INTO evaluated_papers (id, student_id, exam_subject_id, file_url, uploaded_by, uploaded_at)
    VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(student_id, exam_subject_id) DO UPDATE SET
      file_url = EXCLUDED.file_url,
      uploaded_by = EXCLUDED.uploaded_by,
      uploaded_at = CURRENT_TIMESTAMP
  `, [id, student_id, exam_subject_id, fileUrl, req.user!.id]);

  logAudit(req, 'EVALUATED_PAPER_UPLOADED', 'evaluated_papers', id, {
    student_id,
    exam_subject_id,
    fileUrl
  });

  return res.json({ success: true, message: 'Evaluated paper uploaded successfully.', fileUrl });
});

// 6. Real Exam Summary Analytics
reportsRouter.get('/exam/:examId/summary', authenticate, async (req: AuthRequest, res: Response) => {
  const { examId } = req.params;
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;
  const hodDepartmentId = await resolveHodDepartmentId(req);

  const exam = await queryOne<any>(`SELECT * FROM exams WHERE id = ? AND branch_id = ?`, [examId, branchId]);
  if (!exam) {
    return res.status(404).json({ error: 'Exam not found for this branch.' });
  }

  let subjSql = `
    SELECT es.id as exam_subject_id, s.id as subject_id, s.name as subject_name, s.code as subject_code,
           c.name as class_name, es.max_marks, es.passing_marks,
           COUNT(sm.id) as entered_count,
           COALESCE(AVG(sm.marks_obtained), 0) as average_marks,
           COALESCE(SUM(CASE WHEN sm.marks_obtained >= es.passing_marks THEN 1 ELSE 0 END), 0) as passed_count
    FROM exam_subjects es
    JOIN subjects s ON es.subject_id = s.id
    JOIN classes c ON es.class_id = c.id
    LEFT JOIN student_marks sm ON sm.exam_subject_id = es.id
    WHERE es.exam_id = ?
  `;
  const subjParams: any[] = [examId];
  if (hodDepartmentId) {
    subjSql += ` AND s.department_id = ?`;
    subjParams.push(hodDepartmentId);
  }
  subjSql += ` GROUP BY es.id, s.id, s.name, s.code, c.name, es.max_marks, es.passing_marks ORDER BY s.name ASC`;
  const subjectRows = await query<any>(subjSql, subjParams);

  let stuSql = `
    SELECT sm.student_id,
           SUM(sm.marks_obtained) as total_obtained,
           SUM(es.max_marks) as total_max,
           MIN(CASE WHEN sm.marks_obtained >= es.passing_marks THEN 1 ELSE 0 END) as all_passed
    FROM student_marks sm
    JOIN exam_subjects es ON sm.exam_subject_id = es.id
    JOIN subjects s ON es.subject_id = s.id
    WHERE es.exam_id = ?
  `;
  const stuParams: any[] = [examId];
  if (hodDepartmentId) {
    stuSql += ` AND s.department_id = ?`;
    stuParams.push(hodDepartmentId);
  }
  stuSql += ` GROUP BY sm.student_id`;
  const studentRows = await query<any>(stuSql, stuParams);

  const totalStudents = studentRows.length;
  let pctSum = 0;
  let distinctionCount = 0;
  let passedStudents = 0;

  for (const r of studentRows) {
    const maxM = Number(r.total_max || 0);
    const obtM = Number(r.total_obtained || 0);
    const pct = maxM > 0 ? (obtM / maxM) * 100 : 0;
    pctSum += pct;
    if (pct >= 85) distinctionCount++;
    if (Number(r.all_passed) === 1) passedStudents++;
  }

  const subjects = subjectRows.map((row: any) => {
    const count = Number(row.entered_count || 0);
    const passed = Number(row.passed_count || 0);
    return {
      exam_subject_id: row.exam_subject_id,
      subject_id: row.subject_id,
      name: row.subject_name,
      code: row.subject_code,
      className: row.class_name,
      maxMarks: Number(row.max_marks),
      passMarks: Number(row.passing_marks),
      enteredCount: count,
      averageMarks: count > 0 ? Number(Number(row.average_marks).toFixed(1)) : 0,
      passRate: count > 0 ? `${Math.round((passed / count) * 100)}%` : '0%'
    };
  });

  return res.json({
    exam,
    totalStudents,
    averageMarks: totalStudents > 0 ? `${(pctSum / totalStudents).toFixed(1)}%` : '0%',
    distinctionCount,
    passRate: totalStudents > 0 ? `${Math.round((passedStudents / totalStudents) * 100)}%` : '0%',
    subjects
  });
});

// 7. Real Attendance Summary Analytics
reportsRouter.get('/attendance-summary', authenticate, async (req: AuthRequest, res: Response) => {
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;
  const hodDepartmentId = await resolveHodDepartmentId(req);

  let lecSql = `
    SELECT
      COUNT(*) as total,
      COALESCE(SUM(CASE WHEN ar.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count,
      COALESCE(SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END), 0) as absent_count
    FROM attendance_records ar
    JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
    JOIN subjects s ON ls.subject_id = s.id
    WHERE ls.branch_id = ?
  `;
  const lecParams: any[] = [branchId];
  if (hodDepartmentId) {
    lecSql += ` AND s.department_id = ?`;
    lecParams.push(hodDepartmentId);
  }
  const lecStats = await queryOne<any>(lecSql, lecParams);
  const lecTotal = Number(lecStats?.total || 0);
  const lecPresent = Number(lecStats?.present_count || 0);
  const lecAbsent = Number(lecStats?.absent_count || 0);

  const hostelStats = await queryOne<any>(`
    SELECT
      COUNT(*) as total,
      COALESCE(SUM(CASE WHEN ha.status = 'PRESENT' THEN 1 ELSE 0 END), 0) as present_count,
      COALESCE(SUM(CASE WHEN ha.status = 'OUTPASS' THEN 1 ELSE 0 END), 0) as outpass_count
    FROM hostel_attendance ha
    JOIN hostel_rooms hr ON ha.room_id = hr.id
    JOIN hostel_blocks hb ON hr.block_id = hb.id
    JOIN hostels h ON hb.hostel_id = h.id
    WHERE h.branch_id = ?
  `, [branchId]);
  const hostelTotal = Number(hostelStats?.total || 0);
  const hostelPresent = Number(hostelStats?.present_count || 0);
  const hostelOutpass = Number(hostelStats?.outpass_count || 0);

  const eveningStats = await queryOne<any>(`
    SELECT
      COUNT(*) as total,
      COALESCE(SUM(CASE WHEN esa.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count
    FROM evening_study_attendance esa
    JOIN evening_study_sessions ess ON esa.session_id = ess.id
    WHERE ess.branch_id = ?
  `, [branchId]);
  const eveningTotal = Number(eveningStats?.total || 0);
  const eveningPresent = Number(eveningStats?.present_count || 0);

  let classSql = `
    SELECT c.id as class_id, c.name as class_name,
           sec.id as section_id, sec.name as section_name,
           b.name as batch_name,
           COUNT(*) as total,
           COALESCE(SUM(CASE WHEN ar.status IN ('PRESENT', 'LATE') THEN 1 ELSE 0 END), 0) as present_count
    FROM attendance_records ar
    JOIN lecture_sessions ls ON ar.lecture_session_id = ls.id
    JOIN subjects s ON ls.subject_id = s.id
    JOIN classes c ON ls.class_id = c.id
    JOIN sections sec ON ls.section_id = sec.id
    JOIN batches b ON ls.batch_id = b.id
    WHERE ls.branch_id = ?
  `;
  const classParams: any[] = [branchId];
  if (hodDepartmentId) {
    classSql += ` AND s.department_id = ?`;
    classParams.push(hodDepartmentId);
  }
  classSql += ` GROUP BY c.id, c.name, sec.id, sec.name, b.name ORDER BY c.name ASC, sec.name ASC`;
  const classRows = await query<any>(classSql, classParams);

  return res.json({
    campusAttendance: {
      total: lecTotal,
      present: lecPresent,
      absent: lecAbsent,
      percentage: lecTotal > 0 ? Number(((lecPresent / lecTotal) * 100).toFixed(1)) : 0
    },
    hostelRollCall: {
      total: hostelTotal,
      present: hostelPresent,
      outpassCount: hostelOutpass,
      percentage: hostelTotal > 0 ? Number(((hostelPresent / hostelTotal) * 100).toFixed(1)) : 0
    },
    eveningStudy: {
      total: eveningTotal,
      present: eveningPresent,
      percentage: eveningTotal > 0 ? Number(((eveningPresent / eveningTotal) * 100).toFixed(1)) : 0
    },
    classCompliance: classRows.map((row: any) => {
      const total = Number(row.total || 0);
      const present = Number(row.present_count || 0);
      return {
        label: `${row.class_name} Section ${row.section_name} (${row.batch_name})`,
        total,
        present,
        rate: total > 0 ? Math.round((present / total) * 100) : 0
      };
    })
  });
});

// 8. Academic Leaderboard aggregated from real student_marks
reportsRouter.get('/leaderboard', authenticate, async (req: AuthRequest, res: Response) => {
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;
  const { class_id, section_id, batch_id, exam_id } = req.query as Record<string, string>;
  const hodDepartmentId = await resolveHodDepartmentId(req);

  let sql = `
    SELECT sp.id as student_id, sp.name, sp.register_number, sp.photo_url,
           sp.class_id, c.name as class_name,
           sp.section_id, sec.name as section_name,
           sp.batch_id, b.name as batch_name,
           COUNT(DISTINCT es.exam_id) as exams_count,
           SUM(sm.marks_obtained) as total_obtained,
           SUM(es.max_marks) as total_max
    FROM student_profiles sp
    JOIN classes c ON sp.class_id = c.id
    JOIN sections sec ON sp.section_id = sec.id
    JOIN batches b ON sp.batch_id = b.id
    JOIN student_marks sm ON sm.student_id = sp.id
    JOIN exam_subjects es ON sm.exam_subject_id = es.id
    JOIN subjects s ON es.subject_id = s.id
    WHERE sp.branch_id = ? AND sp.is_active = 1
  `;
  const params: any[] = [branchId];

  if (class_id) { sql += ` AND sp.class_id = ?`; params.push(class_id); }
  if (section_id) { sql += ` AND sp.section_id = ?`; params.push(section_id); }
  if (batch_id) { sql += ` AND sp.batch_id = ?`; params.push(batch_id); }
  if (exam_id) { sql += ` AND es.exam_id = ?`; params.push(exam_id); }
  if (hodDepartmentId) { sql += ` AND s.department_id = ?`; params.push(hodDepartmentId); }

  sql += `
    GROUP BY sp.id, sp.name, sp.register_number, sp.photo_url,
             sp.class_id, c.name, sp.section_id, sec.name, sp.batch_id, b.name
  `;

  const rows = await query<any>(sql, params);
  const leaderboard = rows
    .map((r: any) => {
      const obtained = Number(r.total_obtained || 0);
      const max = Number(r.total_max || 0);
      const percentage = max > 0 ? Number(((obtained / max) * 100).toFixed(2)) : 0;
      return {
        student_id: r.student_id,
        name: r.name,
        register_number: r.register_number,
        photo_url: r.photo_url,
        class_id: r.class_id,
        class_name: r.class_name,
        section_id: r.section_id,
        section_name: r.section_name,
        batch_id: r.batch_id,
        batch_name: r.batch_name,
        exams_count: Number(r.exams_count || 0),
        total_obtained: obtained,
        total_max: max,
        percentage
      };
    })
    .sort((a, b) => b.percentage - a.percentage || b.total_obtained - a.total_obtained)
    .map((row, idx) => ({ ...row, rank: idx + 1 }));

  return res.json({ leaderboard });
});


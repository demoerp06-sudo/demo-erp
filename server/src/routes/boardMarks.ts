import { Router, Response } from 'express';
import { query, queryOne, execute, transaction } from '../database/pgDb';
import { authenticate, AuthRequest, requireRoles } from '../middleware/auth';
import { logAudit } from '../middleware/audit';
import multer from 'multer';
import path from 'path';
import fs from 'fs';
import crypto from 'crypto';

export const boardMarksRouter = Router();

const EXAM_TYPE = 'Board Exam';

const evaluatedPapersDir = path.join(__dirname, '..', '..', 'uploads', 'evaluated_papers');
if (!fs.existsSync(evaluatedPapersDir)) {
  fs.mkdirSync(evaluatedPapersDir, { recursive: true });
}
const paperUpload = multer({
  storage: multer.diskStorage({
    destination: (req, file, cb) => cb(null, evaluatedPapersDir),
    filename: (req, file, cb) => cb(null, 'board-paper-' + Date.now() + '-' + Math.round(Math.random() * 1e9) + path.extname(file.originalname))
  })
});

// 1. List board exam cycles (Cycle 1 / Cycle 2 / Cycle 3) for a branch
boardMarksRouter.get('/cycles', authenticate, async (req: AuthRequest, res: Response) => {
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;
  const { academic_year } = req.query as Record<string, string>;

  let sql = `SELECT * FROM exams WHERE branch_id = $1 AND exam_type = $2`;
  const params: any[] = [branchId, EXAM_TYPE];
  if (academic_year) {
    params.push(academic_year);
    sql += ` AND academic_year = $${params.length}`;
  }
  sql += ` ORDER BY start_date DESC`;

  const cycles = await query(sql, params);
  return res.json({ cycles });
});

// 2. Create a new board exam cycle
boardMarksRouter.post('/cycles', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL'), async (req: AuthRequest, res: Response) => {
  const { name, academic_year, start_date, end_date, branch_id } = req.body;

  if (!name || !academic_year || !start_date || !end_date) {
    return res.status(400).json({ error: 'name (e.g. "Cycle 1"), academic_year, start_date and end_date are required.' });
  }

  const id = 'exam-board-' + crypto.randomUUID();
  await execute(`
    INSERT INTO exams (id, branch_id, name, exam_type, academic_year, start_date, end_date)
    VALUES ($1, $2, $3, $4, $5, $6, $7)
  `, [id, branch_id || req.user!.branch_id, name, EXAM_TYPE, academic_year, start_date, end_date]);

  await logAudit(req, 'BOARD_CYCLE_CREATED', 'exams', id, { name, academic_year });
  return res.status(201).json({ success: true, id, message: 'Board exam cycle created successfully.' });
});

// 2b. Edit a cycle's name, academic year and dates
boardMarksRouter.put('/cycles/:examId', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL'), async (req: AuthRequest, res: Response) => {
  const { name, academic_year, start_date, end_date } = req.body;
  if (!name || !String(name).trim() || !start_date || !end_date) {
    return res.status(400).json({ error: 'name, start_date and end_date are required.' });
  }
  if (String(end_date) < String(start_date)) return res.status(400).json({ error: 'End date cannot be before the start date.' });
  await execute(
    `UPDATE exams SET name = $1, academic_year = COALESCE($2, academic_year), start_date = $3, end_date = $4 WHERE id = $5 AND exam_type = $6`,
    [String(name).trim(), academic_year || null, start_date, end_date, req.params.examId, EXAM_TYPE]
  );
  await logAudit(req, 'BOARD_CYCLE_UPDATED', 'exams', req.params.examId, { name, start_date, end_date });
  return res.json({ success: true });
});

// 4b. Edit a cycle-subject's exam date and marks
boardMarksRouter.put('/cycles/:examId/subjects/:id', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { max_marks, passing_marks, exam_date } = req.body;
  await execute(
    `UPDATE exam_subjects SET max_marks = COALESCE($1, max_marks), passing_marks = COALESCE($2, passing_marks), exam_date = $3 WHERE id = $4 AND exam_id = $5`,
    [max_marks || null, passing_marks || null, exam_date || null, req.params.id, req.params.examId]
  );
  await logAudit(req, 'BOARD_CYCLE_SUBJECT_UPDATED', 'exam_subjects', req.params.id, { exam_date, max_marks });
  return res.json({ success: true });
});

// 3. List subjects configured for a cycle (PCMB / CS / Electronics), with max/passing marks
boardMarksRouter.get('/cycles/:examId/subjects', authenticate, async (req: AuthRequest, res: Response) => {
  const { examId } = req.params;
  const subjects = await query(`
    SELECT es.*, s.name as subject_name, s.code as subject_code, c.name as class_name
    FROM exam_subjects es
    JOIN subjects s ON es.subject_id = s.id
    JOIN classes c ON es.class_id = c.id
    WHERE es.exam_id = $1
    ORDER BY s.name ASC
  `, [examId]);

  return res.json({ subjects });
});

// 4. Add a subject (e.g. Physics, Chemistry, Maths, Biology, Computer Science, Electronics) to a cycle
boardMarksRouter.post('/cycles/:examId/subjects', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { examId } = req.params;
  const { subject_id, class_id, max_marks, passing_marks, exam_date } = req.body;

  if (!subject_id || !class_id) {
    return res.status(400).json({ error: 'subject_id and class_id are required.' });
  }

  const id = 'es-board-' + crypto.randomUUID();
  await execute(`
    INSERT INTO exam_subjects (id, exam_id, subject_id, class_id, max_marks, passing_marks, exam_date)
    VALUES ($1, $2, $3, $4, $5, $6, $7)
  `, [id, examId, subject_id, class_id, max_marks || 100, passing_marks || 35, exam_date || null]);

  await logAudit(req, 'BOARD_CYCLE_SUBJECT_ADDED', 'exam_subjects', id, { examId, subject_id, class_id });
  return res.status(201).json({ success: true, id, message: 'Subject added to cycle successfully.' });
});

// 5. Marks entry sheet for one cycle-subject — every student in that class with any existing marks
boardMarksRouter.get('/entry/:examSubjectId', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { examSubjectId } = req.params;

  const examSubject = await queryOne<any>(`
    SELECT es.*, s.name as subject_name, c.name as class_name, e.name as exam_name
    FROM exam_subjects es
    JOIN subjects s ON es.subject_id = s.id
    JOIN classes c ON es.class_id = c.id
    JOIN exams e ON es.exam_id = e.id
    WHERE es.id = $1
  `, [examSubjectId]);

  if (!examSubject) {
    return res.status(404).json({ error: 'Cycle subject not found.' });
  }

  const params: any[] = [examSubjectId, examSubject.class_id];
  let scope = '';
  const { section_id, batch_id } = req.query as Record<string, string>;
  if (section_id) { params.push(section_id); scope += ` AND sp.section_id = $${params.length}`; }
  if (batch_id) { params.push(batch_id); scope += ` AND sp.batch_id = $${params.length}`; }

  const students = await query(`
    SELECT sp.id as student_id, sp.register_number, sp.name, sec.name as section_name, b.name as batch_name,
           sm.id as marks_id, sm.marks_obtained, sm.grade, sm.teacher_remarks,
           ep.file_url as evaluated_paper_url
    FROM student_profiles sp
    JOIN sections sec ON sp.section_id = sec.id
    LEFT JOIN batches b ON sp.batch_id = b.id
    LEFT JOIN student_marks sm ON sm.exam_subject_id = $1 AND sm.student_id = sp.id
    LEFT JOIN evaluated_papers ep ON ep.exam_subject_id = $1 AND ep.student_id = sp.id
    WHERE sp.class_id = $2 AND sp.is_active = 1${scope}
    ORDER BY sp.register_number ASC, sp.name ASC
  `, params);

  return res.json({ examSubject, students });
});

// 6. Bulk save marks for a cycle-subject
boardMarksRouter.post('/entry/:examSubjectId', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { examSubjectId } = req.params;
  const { records } = req.body; // Array<{ student_id, marks_obtained, grade?, teacher_remarks? }>

  if (!Array.isArray(records) || records.length === 0) {
    return res.status(400).json({ error: 'records array is required.' });
  }

  await transaction(async (client) => {
    for (const r of records) {
      const id = 'sm-' + crypto.randomUUID();
      await client.query(`
        INSERT INTO student_marks (id, exam_subject_id, student_id, marks_obtained, grade, teacher_remarks)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (exam_subject_id, student_id) DO UPDATE SET
          marks_obtained = excluded.marks_obtained,
          grade = excluded.grade,
          teacher_remarks = excluded.teacher_remarks
      `, [id, examSubjectId, r.student_id, r.marks_obtained, r.grade || null, r.teacher_remarks || null]);
    }

    // Recompute class ranks for this exam_subject
    const ranked = await client.query(`
      SELECT sm.id, RANK() OVER (ORDER BY sm.marks_obtained DESC) as class_rank
      FROM student_marks sm WHERE sm.exam_subject_id = $1
    `, [examSubjectId]);

    for (const r of ranked.rows) {
      await client.query(`UPDATE student_marks SET rank_in_class = $1 WHERE id = $2`, [r.class_rank, r.id]);
    }
  });

  const examSubject = await queryOne<any>(`SELECT class_id FROM exam_subjects WHERE id = $1`, [examSubjectId]);
  await logAudit(req, 'BOARD_MARKS_SAVED', 'student_marks', examSubjectId, { count: records.length, class_id: examSubject?.class_id });

  return res.json({ success: true, message: 'Board marks saved successfully.' });
});

// 6b. Student counts per class, section and batch, so the entry flow can show only choices that have students
boardMarksRouter.get('/scope', authenticate, async (req: AuthRequest, res: Response) => {
  const branchId = (req.query.branch_id as string) || req.user!.branch_id;
  const rows = await query(`
    SELECT sp.class_id, sp.section_id, sp.batch_id, COUNT(*)::int AS students
    FROM student_profiles sp JOIN classes c ON c.id = sp.class_id
    WHERE c.branch_id = $1 AND sp.is_active = 1
    GROUP BY sp.class_id, sp.section_id, sp.batch_id
  `, [branchId]);
  return res.json({ scope: rows });
});

// 6c. One call for the "exam details" step: finds or creates the exam by name, then finds or creates its subject for the class
boardMarksRouter.post('/setup', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), async (req: AuthRequest, res: Response) => {
  const { branch_id, exam_name, academic_year, exam_date, subject_id, class_id, max_marks, passing_marks } = req.body;
  const name = String(exam_name || '').trim();
  const max = Number(max_marks);
  const pass = Number(passing_marks ?? 35);
  if (!name || !subject_id || !class_id || !exam_date) return res.status(400).json({ error: 'Exam name, date, subject and class are required.' });
  if (!Number.isFinite(max) || max <= 0) return res.status(400).json({ error: 'Max marks must be a number above zero.' });
  if (!Number.isFinite(pass) || pass < 0 || pass > max) return res.status(400).json({ error: 'Passing marks must be between 0 and the max marks.' });

  const branch = branch_id || req.user!.branch_id;
  const result = await transaction(async (client) => {
    let exam = (await client.query(`SELECT id, start_date, end_date FROM exams WHERE branch_id = $1 AND exam_type = $2 AND LOWER(name) = LOWER($3) ORDER BY start_date DESC LIMIT 1`, [branch, EXAM_TYPE, name])).rows[0];
    if (!exam) {
      const id = 'exam-board-' + crypto.randomUUID();
      await client.query(`INSERT INTO exams (id, branch_id, name, exam_type, academic_year, start_date, end_date) VALUES ($1,$2,$3,$4,$5,$6,$6)`, [id, branch, name, EXAM_TYPE, academic_year || '2026-27', exam_date]);
      exam = { id };
    } else {
      await client.query(`UPDATE exams SET start_date = LEAST(start_date, $2::text), end_date = GREATEST(end_date, $2::text) WHERE id = $1`, [exam.id, exam_date]);
    }
    let es = (await client.query(`SELECT id FROM exam_subjects WHERE exam_id = $1 AND subject_id = $2 AND class_id = $3`, [exam.id, subject_id, class_id])).rows[0];
    if (es) {
      await client.query(`UPDATE exam_subjects SET max_marks = $2, passing_marks = $3, exam_date = $4 WHERE id = $1`, [es.id, max, pass, exam_date]);
    } else {
      es = { id: 'es-board-' + crypto.randomUUID() };
      await client.query(`INSERT INTO exam_subjects (id, exam_id, subject_id, class_id, max_marks, passing_marks, exam_date) VALUES ($1,$2,$3,$4,$5,$6,$7)`, [es.id, exam.id, subject_id, class_id, max, pass, exam_date]);
    }
    return { examId: exam.id, examSubjectId: es.id };
  });
  await logAudit(req, 'BOARD_EXAM_SETUP', 'exam_subjects', result.examSubjectId, { exam_name: name, class_id, subject_id });
  return res.json({ success: true, ...result });
});

// 7. Upload evaluated answer-paper image/PDF for a student's board-exam subject (shown on student/parent profile)
boardMarksRouter.post('/entry/:examSubjectId/:studentId/upload-paper', authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN'), paperUpload.single('paper'), async (req: AuthRequest, res: Response) => {
  const { examSubjectId, studentId } = req.params;
  if (!req.file) {
    return res.status(400).json({ error: 'paper file is required.' });
  }

  const fileUrl = `/uploads/evaluated_papers/${req.file.filename}`;
  const id = 'ep-board-' + crypto.randomUUID();

  await execute(`
    INSERT INTO evaluated_papers (id, student_id, exam_subject_id, file_url, uploaded_by, uploaded_at)
    VALUES ($1, $2, $3, $4, $5, CURRENT_TIMESTAMP)
    ON CONFLICT (student_id, exam_subject_id) DO UPDATE SET
      file_url = excluded.file_url, uploaded_by = excluded.uploaded_by, uploaded_at = CURRENT_TIMESTAMP
  `, [id, studentId, examSubjectId, fileUrl, req.user!.id]);

  await logAudit(req, 'BOARD_EVALUATED_PAPER_UPLOADED', 'evaluated_papers', id, { studentId, examSubjectId });
  return res.json({ success: true, fileUrl, message: 'Evaluated paper uploaded successfully.' });
});

// 8. Full class x cycle grid (all subjects, all students, with percentage & rank) — for the class-wide board marks view
boardMarksRouter.get('/class/:classId/cycle/:examId', authenticate, async (req: AuthRequest, res: Response) => {
  const { classId, examId } = req.params;

  const subjects = await query<any>(`
    SELECT es.id as exam_subject_id, s.name as subject_name, s.code as subject_code, es.max_marks
    FROM exam_subjects es JOIN subjects s ON es.subject_id = s.id
    WHERE es.exam_id = $1 AND es.class_id = $2
    ORDER BY s.name ASC
  `, [examId, classId]);

  const students = await query<any>(`
    SELECT sp.id, sp.register_number, sp.name, sec.name as section_name
    FROM student_profiles sp JOIN sections sec ON sp.section_id = sec.id
    WHERE sp.class_id = $1
    ORDER BY sec.name ASC, sp.name ASC
  `, [classId]);

  const grid = await Promise.all(students.map(async (student) => {
    const subjectMarks = await Promise.all(subjects.map(async (subj) => {
      const mark = await queryOne<any>(`
        SELECT marks_obtained FROM student_marks WHERE exam_subject_id = $1 AND student_id = $2
      `, [subj.exam_subject_id, student.id]);
      return { subject: subj.subject_name, marks_obtained: mark ? Number(mark.marks_obtained) : null, max_marks: Number(subj.max_marks) };
    }));

    const attempted = subjectMarks.filter((m) => m.marks_obtained !== null);
    const totalObtained = attempted.reduce((sum, m) => sum + (m.marks_obtained as number), 0);
    const totalMax = attempted.reduce((sum, m) => sum + m.max_marks, 0);

    return {
      ...student,
      subjectMarks,
      totalObtained,
      totalMax,
      percentage: totalMax > 0 ? parseFloat(((totalObtained / totalMax) * 100).toFixed(2)) : 0
    };
  }));

  const sortedGrid = grid
    .sort((a, b) => b.totalObtained - a.totalObtained)
    .map((row, idx) => ({ ...row, classRank: idx + 1 }));

  return res.json({ subjects, grid: sortedGrid });
});

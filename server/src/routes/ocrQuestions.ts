import { Router, Response, Request } from 'express';
import crypto from 'crypto';
import { authenticate, AuthRequest, requireRoles } from '../middleware/auth';
import { query, queryOne, execute } from '../database/pgDb';
import { logAudit } from '../middleware/audit';

/**
 * OCR question import. The heavy OCR engine (Python, ~4 GB RAM) runs OUTSIDE this app;
 * this router only stores its exported questions.json (+ figure crops) in a light bank
 * and lets them be added to tests. Nothing in the existing question/test flows is touched.
 */
export const ocrQuestionsRouter = Router();
const WRITE = requireRoles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL');

let ready: Promise<void> | null = null;
function ensure() {
  if (!ready) ready = (async () => {
    await execute(`CREATE TABLE IF NOT EXISTS ocr_questions (
      id TEXT PRIMARY KEY, batch TEXT NOT NULL, source TEXT, exam TEXT, subject TEXT, q_no INT, qtype TEXT,
      stem TEXT NOT NULL, option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
      correct_option TEXT, figures TEXT NOT NULL DEFAULT '[]', needs_review BOOLEAN DEFAULT FALSE,
      created_by TEXT, created_at TIMESTAMPTZ DEFAULT NOW())`);
    await execute(`CREATE TABLE IF NOT EXISTS ocr_images (id TEXT PRIMARY KEY, data TEXT NOT NULL)`);
  })().catch((e) => { ready = null; throw e; });
  return ready;
}

// Figure images are served without auth so <img> works; ids are unguessable UUIDs.
ocrQuestionsRouter.get('/image/:id', async (req: Request, res: Response) => {
  await ensure();
  const row = await queryOne<any>(`SELECT data FROM ocr_images WHERE id = $1`, [req.params.id]);
  const m = row?.data?.match(/^data:(image\/[a-z]+);base64,(.*)$/);
  if (!m) return res.status(404).end();
  res.set('Content-Type', m[1]).set('Cache-Control', 'public, max-age=31536000, immutable');
  return res.send(Buffer.from(m[2], 'base64'));
});

ocrQuestionsRouter.get('/', authenticate, async (req: AuthRequest, res: Response) => {
  await ensure();
  const { subject, batch, q } = req.query as Record<string, string>;
  const where: string[] = []; const p: any[] = [];
  if (subject) { p.push(subject); where.push(`subject = $${p.length}`); }
  if (batch) { p.push(batch); where.push(`batch = $${p.length}`); }
  if (q) { p.push(`%${q}%`); where.push(`stem ILIKE $${p.length}`); }
  const rows = await query<any>(
    `SELECT * FROM ocr_questions ${where.length ? 'WHERE ' + where.join(' AND ') : ''} ORDER BY created_at DESC, q_no ASC LIMIT 500`, p);
  res.json({ questions: rows.map((r) => ({ ...r, figures: JSON.parse(r.figures || '[]') })) });
});

/* ---------- Direct link to the separately-hosted OCR service (env OCR_SERVICE_URL) ---------- */
const OCR_URL = () => (process.env.OCR_SERVICE_URL || '').replace(/\/+$/, '');
async function ocrGet(pathname: string) {
  const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 20000);
  try {
    const r = await fetch(OCR_URL() + pathname, { signal: ctl.signal, headers: process.env.OCR_SERVICE_TOKEN ? { Authorization: `Bearer ${process.env.OCR_SERVICE_TOKEN}` } : {} });
    if (!r.ok) throw new Error(`OCR service answered ${r.status}`);
    return r;
  } finally { clearTimeout(t); }
}

ocrQuestionsRouter.get('/remote/status', authenticate, async (_req: AuthRequest, res: Response) => {
  if (!OCR_URL()) return res.json({ configured: false });
  try { await ocrGet('/api/version'); res.json({ configured: true, online: true, url: OCR_URL() }); }
  catch { res.json({ configured: true, online: false, url: OCR_URL() }); }
});

ocrQuestionsRouter.get('/remote/projects', authenticate, WRITE, async (_req: AuthRequest, res: Response) => {
  if (!OCR_URL()) return res.status(400).json({ error: 'OCR service is not configured (set OCR_SERVICE_URL).' });
  try { res.json({ projects: await (await ocrGet('/api/projects')).json() }); }
  catch (e: any) { res.status(502).json({ error: 'Cannot reach the OCR machine. Check it is switched on. ' + e.message }); }
});

const OPT = /^\s*[\(\[]?([A-Da-d1-4])[\)\].:]\s*/;
function stemOf(text: string, hasOpts: boolean) {
  const lines = text.split('\n');
  if (hasOpts) { const at = lines.findIndex((l, i) => i > 0 && /^\s*[\(\[]?[Aa1][\)\].:]/.test(l)); if (at > 0) return lines.slice(0, at).join('\n').trim(); }
  return text.trim();
}

/** Pull one finished OCR project straight in: no ZIP. Re-importing the same project replaces its earlier import. */
ocrQuestionsRouter.post('/remote/import', authenticate, WRITE, async (req: AuthRequest, res: Response) => {
  await ensure();
  const pid = String(req.body?.projectId || '');
  if (!OCR_URL() || !/^[\w.-]+$/.test(pid)) return res.status(400).json({ error: 'Choose an OCR project.' });
  try {
    const pr: any = await (await ocrGet(`/api/projects/${pid}`)).json();
    if (pr.status !== 'ready') return res.status(409).json({ error: 'That OCR project is not finished yet.' });
    const source = `ocr:${pid}`;
    const old = await query<any>(`SELECT id, figures FROM ocr_questions WHERE source = $1`, [source]);
    for (const o of old) {
      for (const f of JSON.parse(o.figures || '[]')) await execute(`DELETE FROM ocr_images WHERE id = $1`, [String(f.url).split('/').pop()]);
      await execute(`DELETE FROM ocr_questions WHERE id = $1`, [o.id]);
    }
    const batch = 'ocr-' + crypto.randomUUID().slice(0, 8);
    let n = 0;
    for (const r of pr.questions || []) {          // one question at a time keeps memory flat
      const opts: string[] = (r.options || []).map((x: string) => x.replace(OPT, '').trim()).slice(0, 4);
      const stem = stemOf(r.text_edited ?? r.display_text ?? r.text ?? '', opts.length >= 2);
      if (!stem) continue;
      const figs: { label: string; url: string }[] = [];
      for (const f of (r.figures || []).slice(0, 8)) {
        try {
          const rel = String(f.path || '');
          if (rel.includes('..')) continue;
          const buf = Buffer.from(await (await ocrGet(`/api/projects/${pid}/file/${rel}`)).arrayBuffer());
          if (buf.length > 2_000_000) continue;
          const iid = crypto.randomUUID();
          await execute(`INSERT INTO ocr_images (id, data) VALUES ($1,$2)`, [iid, 'data:image/png;base64,' + buf.toString('base64')]);
          figs.push({ label: String(f.label || 'figure'), url: `/api/ocr-questions/image/${iid}` });
        } catch { /* a missing figure should not stop the import */ }
      }
      await execute(
        `INSERT INTO ocr_questions (id,batch,source,exam,subject,q_no,qtype,stem,option_a,option_b,option_c,option_d,correct_option,figures,needs_review,created_by)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,NULL,$13,$14,$15)`,
        ['oq-' + crypto.randomUUID(), batch, source, String(pr.exam || ''), r.subject ?? null, Number.isInteger(r.q_no) ? r.q_no : null,
         String(r.question_type || 'mcq'), stem, opts[0] ?? null, opts[1] ?? null, opts[2] ?? null, opts[3] ?? null,
         JSON.stringify(figs), !!r.needs_review, req.user?.id ?? null]);
      n++;
    }
    await logAudit(req, 'OCR_PROJECT_IMPORTED', 'ocr_questions', pid, { count: n });
    res.status(201).json({ success: true, imported: n });
  } catch (e: any) { res.status(502).json({ error: 'Import failed: ' + e.message }); }
});

/** body: { source, exam, questions: [{ subject, q_no, qtype, stem, options[], correct_option, needs_review, figures:[{label, dataUrl}] }] } */
ocrQuestionsRouter.post('/import', authenticate, WRITE, async (req: AuthRequest, res: Response) => {
  await ensure();
  const { source, exam, questions } = req.body || {};
  if (!Array.isArray(questions) || !questions.length) return res.status(400).json({ error: 'No questions to import.' });
  if (questions.length > 500) return res.status(400).json({ error: 'Import at most 500 questions at a time.' });
  const batch = 'ocr-' + crypto.randomUUID().slice(0, 8);
  let n = 0;
  for (const q of questions) {
    const stem = String(q.stem || '').trim();
    if (!stem) continue;
    const figs: { label: string; url: string }[] = [];
    for (const f of Array.isArray(q.figures) ? q.figures.slice(0, 8) : []) {
      if (typeof f?.dataUrl !== 'string' || !/^data:image\/(png|jpeg|webp);base64,/.test(f.dataUrl) || f.dataUrl.length > 3_000_000) continue;
      const iid = crypto.randomUUID();
      await execute(`INSERT INTO ocr_images (id, data) VALUES ($1,$2)`, [iid, f.dataUrl]);
      figs.push({ label: String(f.label || 'figure'), url: `/api/ocr-questions/image/${iid}` });
    }
    const o = Array.isArray(q.options) ? q.options : [];
    const ans = ['A', 'B', 'C', 'D'].includes(String(q.correct_option).toUpperCase()) ? String(q.correct_option).toUpperCase() : null;
    await execute(
      `INSERT INTO ocr_questions (id,batch,source,exam,subject,q_no,qtype,stem,option_a,option_b,option_c,option_d,correct_option,figures,needs_review,created_by)
       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)`,
      ['oq-' + crypto.randomUUID(), batch, String(source || '').slice(0, 200), String(exam || '').slice(0, 60),
       q.subject ? String(q.subject).slice(0, 60) : null, Number.isInteger(q.q_no) ? q.q_no : null, String(q.qtype || 'mcq'),
       stem, o[0] ?? null, o[1] ?? null, o[2] ?? null, o[3] ?? null, ans, JSON.stringify(figs), !!q.needs_review, req.user?.id ?? null]);
    n++;
  }
  await logAudit(req, 'OCR_QUESTIONS_IMPORTED', 'ocr_questions', batch, { count: n });
  res.status(201).json({ success: true, batch, imported: n });
});

ocrQuestionsRouter.put('/:id', authenticate, WRITE, async (req: AuthRequest, res: Response) => {
  await ensure();
  const b = req.body || {};
  const ans = ['A', 'B', 'C', 'D'].includes(String(b.correct_option).toUpperCase()) ? String(b.correct_option).toUpperCase() : null;
  await execute(`UPDATE ocr_questions SET stem=$1, option_a=$2, option_b=$3, option_c=$4, option_d=$5, correct_option=$6, subject=$7, needs_review=FALSE WHERE id=$8`,
    [String(b.stem || ''), b.option_a ?? null, b.option_b ?? null, b.option_c ?? null, b.option_d ?? null, ans, b.subject ?? null, req.params.id]);
  res.json({ success: true });
});

ocrQuestionsRouter.delete('/:id', authenticate, WRITE, async (req: AuthRequest, res: Response) => {
  await ensure();
  await execute(`DELETE FROM ocr_questions WHERE id = $1`, [req.params.id]);
  res.json({ success: true });
});

/** Add selected bank questions to an existing test (uses the normal test_questions table). */
ocrQuestionsRouter.post('/to-test', authenticate, WRITE, async (req: AuthRequest, res: Response) => {
  await ensure();
  const { testId, ids, marks } = req.body || {};
  if (!testId || !Array.isArray(ids) || !ids.length) return res.status(400).json({ error: 'Choose a test and at least one question.' });
  const test = await queryOne<any>(`SELECT id FROM tests WHERE id = $1`, [testId]);
  if (!test) return res.status(404).json({ error: 'Test not found.' });
  const cnt = await queryOne<any>(`SELECT COUNT(*) as count FROM test_questions WHERE test_id = $1`, [testId]);
  let order = Number(cnt?.count || 0), added = 0, skipped = 0;
  for (const id of ids.slice(0, 200)) {
    const r = await queryOne<any>(`SELECT * FROM ocr_questions WHERE id = $1`, [id]);
    if (!r || !r.correct_option || !r.option_a || !r.option_b) { skipped++; continue; }   // tests need 4 options + answer
    const figs = JSON.parse(r.figures || '[]');
    const text = r.stem + (figs.length ? '\n' + figs.map((f: any) => `![${f.label}](${f.url})`).join('\n') : '');
    await execute(
      `INSERT INTO test_questions (id, test_id, question_text, option_a, option_b, option_c, option_d, correct_option, marks, sort_order)
       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)`,
      ['tq-' + crypto.randomUUID(), testId, text, r.option_a, r.option_b, r.option_c || '', r.option_d || '', r.correct_option, Number(marks) || 1, order++]);
    added++;
  }
  await logAudit(req, 'OCR_QUESTIONS_TO_TEST', 'tests', testId, { added, skipped });
  res.json({ success: true, added, skipped });
});

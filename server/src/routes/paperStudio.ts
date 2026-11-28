import { Router, Response } from 'express';
import { authenticate, AuthRequest, requireRoles } from '../middleware/auth';
import { query, queryOne, execute } from '../database/pgDb';
import { getQuestionPool } from '../database/questionPools';
import { plainMath, figureBoxes } from '../utils/mathText';

/**
 * Paper Studio backend (port of its Python server, read-only on the 8 question databases).
 * Papers/tests/questions that lecturers create are kept in one shared table (ps_docs).
 * OCR (/convert): every cropped box is read by Mathpix, the same reader as the OCR project
 * (env MATHPIX_APP_ID / MATHPIX_APP_KEY). No model runs on this server.
 */
export const paperStudioRouter = Router();
paperStudioRouter.use(authenticate, requireRoles('TEACHER', 'HOD', 'ADMIN', 'PRINCIPAL'));

// The question banks change rarely but are slow to reach (8 remote databases). Answers to the read-only lookups are
// kept in memory for 5 minutes, so the second lecturer (and every later visit) gets them instantly.
const memo = new Map<string, { t: number; body: unknown }>();
paperStudioRouter.use((req, res, next) => {
  if (req.method !== 'GET' || !/^\/(db\/[^/]+\/(chapters|questions)|wizard\/|tests-bank)/.test(req.path)) return next();
  const key = req.originalUrl, hit = memo.get(key);
  if (hit && Date.now() - hit.t < 5 * 60_000) { res.setHeader('X-Cache', 'hit'); return res.json(hit.body); }
  const send = res.json.bind(res);
  res.json = (body: unknown) => {
    if (res.statusCode === 200) {
      if (memo.size > 400) memo.delete(memo.keys().next().value as string);
      memo.set(key, { t: Date.now(), body });
    }
    return send(body);
  };
  next();
});

// ------------------------------------------------------------------ shared document store
let ready: Promise<void> | null = null;
const ensure = () => (ready ||= execute(`CREATE TABLE IF NOT EXISTS ps_docs (
  kind TEXT NOT NULL, id TEXT NOT NULL, data JSONB NOT NULL, updated_at TIMESTAMPTZ DEFAULT NOW(), updated_by TEXT,
  PRIMARY KEY (kind, id))`).then(() => {}).catch((e) => { ready = null; throw e; }));
const KINDS = ['questions', 'papers', 'documents'];

paperStudioRouter.get('/store/:kind', async (req, res) => {
  if (!KINDS.includes(req.params.kind)) return res.status(404).end();
  await ensure();
  const rows = await query<any>(`SELECT data FROM ps_docs WHERE kind = $1 ORDER BY updated_at DESC`, [req.params.kind]);
  res.json(rows.map((r) => r.data));
});
paperStudioRouter.get('/store/:kind/:id', async (req, res) => {
  if (!KINDS.includes(req.params.kind)) return res.status(404).end();
  await ensure();
  const r = await queryOne<any>(`SELECT data FROM ps_docs WHERE kind = $1 AND id = $2`, [req.params.kind, req.params.id]);
  res.json(r ? r.data : null);
});
paperStudioRouter.put('/store/:kind/:id', async (req: AuthRequest, res) => {
  if (!KINDS.includes(req.params.kind) || !req.body || typeof req.body !== 'object') return res.status(400).end();
  await ensure();
  await execute(`INSERT INTO ps_docs (kind, id, data, updated_by) VALUES ($1,$2,$3,$4)
    ON CONFLICT (kind, id) DO UPDATE SET data = EXCLUDED.data, updated_at = NOW(), updated_by = EXCLUDED.updated_by`,
    [req.params.kind, req.params.id, JSON.stringify({ ...req.body, id: req.params.id }), req.user?.id ?? null]);
  res.json({ success: true });
});
paperStudioRouter.delete('/store/:kind/:id', async (req, res) => {
  if (!KINDS.includes(req.params.kind)) return res.status(404).end();
  await ensure();
  await execute(`DELETE FROM ps_docs WHERE kind = $1 AND id = $2`, [req.params.kind, req.params.id]);
  res.json({ success: true });
});

// ------------------------------------------------------------------ OCR reader: Mathpix (as in the OCR project)
// Every box the lecturer crops is read by Mathpix (about 1-3 s): text, formulas as $...$, chemistry as SMILES.
// Keys (never sent to the browser): MATHPIX_APP_ID / MATHPIX_APP_KEY. Monthly spending cap: MATHPIX_MONTHLY_LIMIT_USD (default 20).
// If no Mathpix key is set, /convert falls back to a self-hosted reader (PAPER_STUDIO_OCR_URL), if any.
const MATHPIX_API = process.env.MATHPIX_API_URL || 'https://api.mathpix.com/v3/text';
const COST_PER_IMAGE = 0.002;
const MAX_B64 = 4_500_000;                                   // Mathpix's JSON body limit is 5 MB
const mathpixKey = () => {
  const id = (process.env.MATHPIX_APP_ID || '').trim(), key = (process.env.MATHPIX_APP_KEY || '').trim();
  return id && key ? { id, key } : null;
};
/** Which of the two keys the running server can see (names only, never the values) - to find a wrong project or a missed redeploy. */
const keyReport = () => {
  const miss = ['MATHPIX_APP_ID', 'MATHPIX_APP_KEY'].filter((n) => !(process.env[n] || '').trim());
  return `Not set on this server: ${miss.join(', ')}. Server: ${process.env.VERCEL_ENV || 'local'}${process.env.VERCEL_URL ? ' (' + process.env.VERCEL_URL + ')' : ''}.`;
};
const limitUsd = () => Number(process.env.MATHPIX_MONTHLY_LIMIT_USD || 20);
const monthKey = () => new Date().toISOString().slice(0, 7);

let usageReady: Promise<void> | null = null;
const ensureUsage = () => (usageReady ||= execute(`CREATE TABLE IF NOT EXISTS ps_ocr_usage (month TEXT PRIMARY KEY, images INT NOT NULL DEFAULT 0)`)
  .then(() => {}).catch((e) => { usageReady = null; throw e; }));
async function usedImages(): Promise<number> {
  await ensureUsage();
  const r = await queryOne<any>(`SELECT images FROM ps_ocr_usage WHERE month = $1`, [monthKey()]);
  return Number(r?.images || 0);
}
async function countImage() {
  await ensureUsage();
  await execute(`INSERT INTO ps_ocr_usage (month, images) VALUES ($1, 1) ON CONFLICT (month) DO UPDATE SET images = ps_ocr_usage.images + 1`, [monthKey()]);
}

/** Mathpix Markdown -> the plain text the form expects: figure links become a marker, structures keep their SMILES. */
function cleanMathpix(text: string): string {
  return plainMath(String(text || ''))
    .replace(/<smiles[^>]*>([\s\S]*?)<\/smiles>/gi, (_m, s) => `[chemical structure: ${String(s).trim()}]`)
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '[figure]')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

const OCR = () => (process.env.PAPER_STUDIO_OCR_URL || '').replace(/\/+$/, '');
const ocrHeaders = () => ({ 'Content-Type': 'application/json', ...(process.env.PAPER_STUDIO_OCR_TOKEN ? { Authorization: `Bearer ${process.env.PAPER_STUDIO_OCR_TOKEN}` } : {}) });

paperStudioRouter.get('/ocr-status', async (_req, res) => {
  if (mathpixKey()) {
    try {
      const n = await usedImages();
      return res.json({ loaded: true, engine: 'Mathpix', images_this_month: n, spent_usd: +(n * COST_PER_IMAGE).toFixed(3), limit_usd: limitUsd() });
    } catch { return res.json({ loaded: true, engine: 'Mathpix' }); }
  }
  if (!OCR()) return res.json({ loaded: false, error: 'The OCR reader is not connected. ' + keyReport() });
  try {
    const r = await fetch(OCR() + '/api/ocr/status', { headers: ocrHeaders(), signal: AbortSignal.timeout(8000) });
    res.json(await r.json());
  } catch { res.json({ loaded: false, error: 'The OCR reader is switched off or unreachable.' }); }
});

paperStudioRouter.post('/convert', async (req, res) => {
  const cred = mathpixKey();
  if (!cred) {
    if (!OCR()) return res.status(503).json({ detail: 'The OCR reader is not connected. Ask the admin to set MATHPIX_APP_ID and MATHPIX_APP_KEY. ' + keyReport() });
    try {
      const r = await fetch(OCR() + '/api/convert', { method: 'POST', headers: ocrHeaders(), body: JSON.stringify(req.body), signal: AbortSignal.timeout(240000) });
      return res.status(r.status).json(await r.json().catch(() => ({ detail: 'Bad answer from the OCR reader.' })));
    } catch { return res.status(502).json({ detail: 'Cannot reach the OCR reader. Check it is switched on.' }); }
  }
  const image = String(req.body?.image || '');
  if (!/^data:image\/(png|jpe?g|webp);base64,/i.test(image)) return res.status(400).json({ detail: 'Send the cropped image first.' });
  if (image.length > MAX_B64) return res.status(413).json({ detail: 'The selected part is too large. Select a smaller part of the page.' });
  try {
    if ((await usedImages()) * COST_PER_IMAGE >= limitUsd()) {
      return res.status(429).json({ detail: 'The monthly reading limit has been reached. Ask the admin to raise it.' });
    }
    const t0 = Date.now();
    const r = await fetch(MATHPIX_API, {
      method: 'POST',
      headers: { app_id: cred.id, app_key: cred.key, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        src: image, formats: ['text'], math_inline_delimiters: ['$', '$'], math_display_delimiters: ['$$', '$$'],
        rm_spaces: true, include_smiles: true, idiomatic_eqn_arrays: true, include_line_data: true,
      }),
      signal: AbortSignal.timeout(20000),
    });
    if (r.status === 401 || r.status === 403) return res.status(502).json({ detail: 'The Mathpix key was refused. Ask the admin to check MATHPIX_APP_ID / MATHPIX_APP_KEY.' });
    if (r.status === 429) return res.status(429).json({ detail: 'Mathpix is busy. Try again in a moment.' });
    const data: any = await r.json().catch(() => null);
    if (!r.ok || !data) return res.status(502).json({ detail: `Mathpix error (HTTP ${r.status}).` });
    if (data.error) return res.status(502).json({ detail: `Mathpix: ${data.error_info?.message || data.error}` });
    await countImage().catch(() => {});
    res.json({ raw: cleanMathpix(data.text), figures: figureBoxes(data), confidence: Number(data.confidence ?? data.confidence_rate ?? 0), seconds: +((Date.now() - t0) / 1000).toFixed(1), engine: 'Mathpix' });
  } catch (e: any) {
    const timeout = e?.name === 'TimeoutError' || e?.name === 'AbortError';
    res.status(502).json({ detail: timeout ? 'Mathpix did not answer in time. Try again.' : 'Cannot reach Mathpix (no internet?).' });
  }
});

// ------------------------------------------------------------------ question databases
interface Src { key: string; subject: string; klass: '11' | '12'; pool: string }
const SOURCES: Src[] = [
  { key: 'math_11', subject: 'Mathematics', klass: '11', pool: 'MATH' }, { key: 'math_12', subject: 'Mathematics', klass: '12', pool: 'MATH' },
  { key: 'bio_12', subject: 'Biology', klass: '12', pool: 'BIOLOGY' }, { key: 'bio_11', subject: 'Biology', klass: '11', pool: 'BIOLOGY' },
  { key: 'phy_11', subject: 'Physics', klass: '11', pool: 'PHYSICS' }, { key: 'phy_12', subject: 'Physics', klass: '12', pool: 'PHYSICS' },
  { key: 'chem_11', subject: 'Chemistry', klass: '11', pool: 'CHEMISTRY' }, { key: 'chem_12', subject: 'Chemistry', klass: '12', pool: 'CHEMISTRY' },
];
const BY_KEY = new Map(SOURCES.map((s) => [s.key, s]));
const NOT_TF = "(q_type IS NULL OR (q_type NOT ILIKE '%true%' AND q_type NOT ILIKE '%false%'))";

async function dbq(key: string, sql: string, params: any[] = []): Promise<any[]> {
  const s = BY_KEY.get(key);
  if (!s) throw Object.assign(new Error('Unknown database.'), { status: 404 });
  const { pool } = getQuestionPool(s.pool, s.klass);
  return (await pool.query(sql, params)).rows;
}

paperStudioRouter.get('/db/sources', (_req, res) => {
  res.json(SOURCES.map((s) => ({ key: s.key, subject: s.subject, klass: s.klass, label: `${s.subject} · Class ${s.klass}`, configured: true })));
});

async function chapters(key: string) {
  const rows = await dbq(key, `SELECT chapter, count(*) AS n FROM public.questions WHERE ${NOT_TF} GROUP BY chapter ORDER BY chapter`);
  return rows.map((r) => ({ chapter: r.chapter || '', count: Number(r.n) }));
}
paperStudioRouter.get('/db/:key/chapters', async (req, res) => res.json(await chapters(req.params.key)));

paperStudioRouter.get('/db/:key/questions', async (req, res) => {
  const limit = Math.max(1, Math.min(200, Number(req.query.limit) || 50));
  const offset = Math.max(0, Number(req.query.offset) || 0);
  const where = [NOT_TF]; const p: any[] = [];
  if (req.query.chapter) { p.push(req.query.chapter); where.push(`lower(chapter) = lower($${p.length})`); }
  if (req.query.search) { p.push(`%${req.query.search}%`); where.push(`question ILIKE $${p.length}`); }
  const w = where.join(' AND ');
  const total = Number((await dbq(req.params.key, `SELECT count(*) AS n FROM public.questions WHERE ${w}`, p))[0].n);
  const rows = await dbq(req.params.key, `SELECT * FROM public.questions WHERE ${w} ORDER BY chapter, id LIMIT ${limit} OFFSET ${offset}`, p);
  const src = BY_KEY.get(req.params.key)!;
  res.json({ total, questions: rows.map((r) => toQuestion(r, src)) });
});

function keysFor(subject: string, klass: string): string[] {
  const s = (subject || '').toLowerCase();
  const stem = s.includes('math') ? 'math' : s.includes('phys') ? 'phy' : s.includes('chem') ? 'chem' : ['bio', 'bot', 'zoo'].includes(s.slice(0, 3)) ? 'bio' : '';
  if (!stem) return [];
  return (['11', '12'].includes(klass) ? [klass] : ['11', '12']).map((c) => `${stem}_${c}`).filter((k) => BY_KEY.has(k));
}
paperStudioRouter.get('/wizard/chapters', async (req, res) => {
  const out: any[] = []; let lastErr: any = null, ok = 0;
  const keys = keysFor(String(req.query.subject || ''), String(req.query.klass || 'Both'));
  for (const key of keys) {            // one class database being down should not hide the other
    try { for (const c of await chapters(key)) out.push({ ...c, db: key, klass: BY_KEY.get(key)!.klass }); ok++; }
    catch (e) { lastErr = e; }
  }
  if (!ok && lastErr) throw lastErr;
  res.json(out);
});
paperStudioRouter.post('/wizard/topics', async (req, res) => {
  const byDb = new Map<string, string[]>();
  for (const p of req.body?.picks || []) byDb.set(p.db, [...(byDb.get(p.db) || []), String(p.chapter).toLowerCase()]);
  const out: any[] = [];
  for (const [key, chs] of byDb) {
    const rows = await dbq(key, `SELECT chapter, topic, count(*) AS n FROM public.questions WHERE ${NOT_TF} AND lower(chapter) = ANY($1::text[]) GROUP BY chapter, topic ORDER BY chapter, topic`, [chs]);
    out.push(...rows.map((r) => ({ db: key, chapter: r.chapter || '', topic: r.topic || '', count: Number(r.n) })));
  }
  res.json(out);
});

async function fetchQs(key: string, chapter: string, topics: string[], limit: number, random: boolean, search = '') {
  const where = [NOT_TF, 'lower(chapter) = lower($1)']; const p: any[] = [chapter];
  if (topics?.length) { p.push(topics); where.push(`topic = ANY($${p.length}::text[])`); }
  if (search) { p.push(`%${search}%`); where.push(`question ILIKE $${p.length}`); }
  const rows = await dbq(key, `SELECT * FROM public.questions WHERE ${where.join(' AND ')} ORDER BY ${random ? 'random()' : 'id'} LIMIT ${Math.max(1, Math.floor(limit))}`, p);
  return rows.map((r) => toQuestion(r, BY_KEY.get(key)!));
}
paperStudioRouter.post('/wizard/browse', async (req, res) => {
  const out: any[] = [];
  for (const p of req.body?.picks || []) out.push(...await fetchQs(p.db, p.chapter, req.body.topics || [], 150, false, req.body.search || ''));
  res.json(out);
});
paperStudioRouter.get('/tests-bank', async (req, res) => {
  const { db, chapter, mode = 'all', value = '' } = req.query as Record<string, string>;
  if (!['all', 'topic', 'type', 'difficulty', 'random'].includes(mode)) return res.status(400).json({ detail: 'bad mode' });
  const limit = Math.max(1, Math.min(200, Number(req.query.limit) || 50));
  const offset = Math.max(0, Number(req.query.offset) || 0);
  if (!BY_KEY.has(db)) return res.status(404).json({ detail: 'Unknown database.' });
  if (mode === 'random') { const qs = await fetchQs(db, chapter, [], limit, true); return res.json({ total: qs.length, questions: qs }); }
  let qs = mode === 'topic' ? await fetchQs(db, chapter, value ? [value] : [], 1000, false) : await fetchQs(db, chapter, [], 1000, false);
  if (mode === 'type' && value) qs = qs.filter((q) => q.category === value);
  else if (mode === 'difficulty' && value) qs = qs.filter((q) => (q.difficulty || 'medium') === value);
  res.json({ total: qs.length, questions: qs.slice(offset, offset + limit) });
});

function split(n: number, weights: Record<string, number>) {
  const tot = Object.values(weights).reduce((a, b) => a + b, 0) || 1;
  const raw: Record<string, number> = {}, out: Record<string, number> = {};
  for (const [k, w] of Object.entries(weights)) { raw[k] = n * w / tot; out[k] = Math.floor(raw[k]); }
  const left = n - Object.values(out).reduce((a, b) => a + b, 0);
  Object.keys(raw).sort((a, b) => (raw[b] - out[b]) - (raw[a] - out[a])).slice(0, left).forEach((k) => out[k]++);
  return out;
}
const positive = (o: any) => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, Number(v) || 0]).filter(([, v]) => (v as number) > 0)) as Record<string, number>;
paperStudioRouter.post('/wizard/autofetch', async (req, res) => {
  const { picks: quotas = [], topics = [] } = req.body || {};
  const typeW = positive(req.body?.types), diffW = positive(req.body?.difficulty);
  const picked: any[] = [], short: any[] = [];
  for (const qu of quotas) {
    const n = Number(qu.count) || 0; if (n <= 0) continue;
    let cand = await fetchQs(qu.db, qu.chapter, topics, Math.max(40, n * 8), true);
    if (Object.keys(typeW).length) { const f = cand.filter((q) => q.category in typeW); if (f.length) cand = f; }
    const tq = Object.keys(typeW).length ? split(n, typeW) : {}, dq = Object.keys(diffW).length ? split(n, diffW) : {};
    const chosen: any[] = [], tc: Record<string, number> = {}, dc: Record<string, number> = {};
    for (const strict of [true, false]) for (const q of cand) {
      if (chosen.length >= n || chosen.includes(q)) continue;
      const t = q.category, d = q.difficulty || 'medium';
      if (strict && ((Object.keys(tq).length && (tc[t] || 0) >= (tq[t] || 0)) || (Object.keys(dq).length && d in dq && (dc[d] || 0) >= dq[d]))) continue;
      chosen.push(q); tc[t] = (tc[t] || 0) + 1; dc[d] = (dc[d] || 0) + 1;
    }
    for (let i = chosen.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [chosen[i], chosen[j]] = [chosen[j], chosen[i]]; }
    picked.push(...chosen);
    if (chosen.length < n) short.push({ chapter: qu.chapter, wanted: n, got: chosen.length });
  }
  res.json({ questions: picked, short });
});

// ------------------------------------------------------------------ row -> question (same rules as the Python version)
const MARKERS = /\[(?:QPV|QBP)_[A-Za-z0-9_]+:[^\]]*\]|\[(?:QPV_|QBP_)?DIFFICULTY:\s*[^\]]+\]/gi;
const LEAD_NUM = /^\s*(?:Q\.?\s*)?\d{1,3}\s*[.)]\s+(?=\S)/;
const DIFF_TAG = /\s*\((?:easy|medium|hard)\)\s*$/i;
const clean = (s: any) => String(s ?? '').replace(MARKERS, '').replace(DIFF_TAG, '').trim();
const IMG_SRC = '\\{\\{IMG::\\s*([^}\\s]+)\\s*\\}\\}|\\[DIAGRAM:\\s*(https?://[^\\]\\s]+)\\s*\\]|!\\[[^\\]]*\\]\\((https?://[^)\\s]+)\\)|<img[^>]*?src=["\']([^"\']+)["\'][^>]*>';
const hasImg = (t: any) => new RegExp(IMG_SRC, 'i').test(String(t ?? ''));
const okUrl = (u: string) => /^(https?:\/\/|data:)/.test(u);
const fig = (url: any) => { const u = String(url ?? '').trim(); return okUrl(u) ? [{ src: u, width: 70, labels: [] }] : []; };
function splitImgs(text: string, width = 70): [string, any[]] {
  const figs: any[] = [];
  const out = String(text || '').replace(new RegExp(IMG_SRC, 'gi'), (...m) => {
    const url = m.slice(1, 5).find(Boolean) as string;
    if (url && okUrl(url)) figs.push({ src: url, width, labels: [] });
    return ' ';
  });
  return [out.replace(/[ \t]{2,}/g, ' ').trim(), figs];
}
function options(r: any): string[] {
  for (const keys of [['opt_a', 'opt_b', 'opt_c', 'opt_d'], ['option_a', 'option_b', 'option_c', 'option_d']]) {
    const vals = keys.map((k) => r[k]);
    if (vals.some(Boolean)) return vals.filter((v) => v != null && v !== '').map(clean);
  }
  for (const k of ['options', 'options_json']) {
    let v = r[k];
    if (typeof v === 'string') { try { v = JSON.parse(v); } catch { v = null; } }
    if (Array.isArray(v) && v.length) return v.map((x) => clean(x && typeof x === 'object' ? x.text : x));
  }
  return [];
}
function answerIdx(raw: any, n: number): number[] {
  const out: number[] = [];
  for (const tok of String(raw ?? '').replace(/option/gi, '').match(/[A-Da-d]|[1-4]/g) || []) {
    const i = /[A-Za-z]/.test(tok) ? 'abcd'.indexOf(tok.toLowerCase()) : Number(tok) - 1;
    if (i >= 0 && i < n && !out.includes(i)) out.push(i);
  }
  return out.sort((a, b) => a - b);
}
function difficulty(r: any): string {
  for (const k of ['difficulty', 'level']) {
    const v = String(r[k] ?? '').trim().toLowerCase().slice(0, 3);
    if (v === 'eas') return 'easy'; if (v === 'med') return 'medium'; if (v === 'har') return 'hard';
  }
  for (const k of ['solution_text', 'question']) {
    const m = /\[(?:QBP_|QPV_)?DIFFICULTY:\s*(easy|medium|hard)\s*\]|\((easy|medium|hard)\)\s*$/i.exec(String(r[k] ?? ''));
    if (m) return (m[1] || m[2]).toLowerCase();
  }
  return '';
}
function category(r: any, numerical: boolean): string {
  const t = String(r.q_type ?? '').toLowerCase(), txt = String(r.question ?? '');
  const mk = /\[QBP_TYPE:(statement_based|match|true_false)\]/i.exec(String(r.solution_text ?? ''));
  const marker = mk ? mk[1].toLowerCase() : '';
  if (numerical) return 'numerical';
  if (t.includes('assert') || r.assertion || /Assertion\s*(?:\(A\))?\s*[:\-]/i.test(txt)) return 'ar';
  if (t.includes('match') || marker === 'match' || r.column_a || /Column\s*(?:I|1|A)\b|Match the following/i.test(txt)) return 'match';
  if (t.includes('statement') || marker === 'statement_based' || /Statement\s*(?:I|1)\b/i.test(txt)) return 'stmt';
  if (String(r.image_url ?? '').trim() || t.includes('diagram') || hasImg(txt)) return 'diag';
  if (['opt_a', 'opt_b', 'opt_c', 'opt_d', 'option_a', 'option_b', 'option_c', 'option_d'].some((k) => hasImg(r[k]))) return 'diag';
  return 'mcq';
}
function toQuestion(r: any, src: Src) {
  const opts = options(r), qtype = String(r.q_type ?? '').toLowerCase();
  const numerical = qtype.includes('numer') || qtype.includes('integer') || !opts.length;
  const [text, textFigs] = splitImgs(clean(r.question).replace(LEAD_NUM, ''));
  const [sol, solFigs] = splitImgs(clean(r.solution_text));
  const optObjs = (numerical ? [] : opts.slice(0, 4)).map((t) => { const [ot, of] = splitImgs(t, 90); return { text: ot, images: of }; });
  const main = String(r.image_url ?? '').trim();
  return {
    category: category(r, numerical), difficulty: difficulty(r), klass: src.klass, id: `db_${src.key}_${r.id}`,
    source: { db: src.key, id: String(r.id) }, subject: r.subject || src.subject, chapter: r.chapter || '', topic: r.topic || '',
    type: numerical ? 'NUMERICAL' : 'MCQ', text, images: [...fig(main), ...textFigs.filter((f) => f.src !== main)], options: optObjs,
    answer: numerical ? [] : answerIdx(r.correct_option || r.answer, optObjs.length),
    numAnswer: numerical ? String(r.num_answer || r.correct_option || '') : '', solution: sol,
    solutionImages: [...fig(r.solution_image_url), ...solFigs], lockOptions: false, createdAt: 0,
  };
}

paperStudioRouter.use((err: any, _req: any, res: Response, _next: any) => {
  const status = err?.status || 502;
  res.status(status).json({ detail: status === 404 ? 'Unknown database.' : `Database error: ${err?.message || err}` });
});

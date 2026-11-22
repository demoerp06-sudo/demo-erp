import React, { useEffect, useMemo, useState } from 'react';
import { apiFetch } from '../../services/api';
import { QText } from '../QText';
import { Upload, Trash2, Save, ClipboardCheck, AlertTriangle } from 'lucide-react';

interface Fig { label: string; url: string }
interface OQ {
  id: string; batch: string; source: string; subject: string | null; q_no: number | null; qtype: string;
  stem: string; option_a: string | null; option_b: string | null; option_c: string | null; option_d: string | null;
  correct_option: string | null; figures: Fig[]; needs_review: boolean;
}
interface TestRow { id: string; title: string }
interface Draft { stem: string; subject: string; option_a: string; option_b: string; option_c: string; option_d: string; correct_option: string }

const OPT_LINE = /^\s*[\(\[]?([A-Da-d1-4])[\)\].:]\s*/;
const stripOpt = (s: string) => s.replace(OPT_LINE, '').trim();
const dataUrl = (b: Uint8Array) => {
  let s = ''; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return 'data:image/png;base64,' + btoa(s);
};

/** Stem = the question text without its option lines (options are stored separately). */
function stemOf(text: string, hasOptions: boolean) {
  const lines = text.split('\n');
  if (hasOptions) {
    const at = lines.findIndex((l, i) => i > 0 && /^\s*[\(\[]?[Aa1][\)\].:]/.test(l));
    if (at > 0) return lines.slice(0, at).join('\n').trim();
  }
  return text.trim();
}

export function OcrQuestionBank() {
  const [rows, setRows] = useState<OQ[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState('');
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [edit, setEdit] = useState<{ id: string; d: Draft } | null>(null);
  const [tests, setTests] = useState<TestRow[]>([]);
  const [testId, setTestId] = useState('');
  const [remote, setRemote] = useState<{ configured: boolean; online?: boolean; url?: string } | null>(null);
  const [projects, setProjects] = useState<{ id: string; source_name?: string; exam?: string; status?: string; questions?: number }[]>([]);
  const [pid, setPid] = useState('');

  const load = async () => {
    try { setRows((await apiFetch<{ questions: OQ[] }>('/ocr-questions')).questions); } catch (e: any) { setMsg({ ok: false, t: e.message }); }
  };
  useEffect(() => {
    load();
    apiFetch<{ configured: boolean; online?: boolean; url?: string }>('/ocr-questions/remote/status').then((r) => {
      setRemote(r);
      if (r.online) apiFetch<{ projects: any[] }>('/ocr-questions/remote/projects').then((p) => setProjects(p.projects || [])).catch(() => {});
    }).catch(() => {});
    apiFetch<{ tests: TestRow[] }>('/tests').then((r) => setTests(r.tests || [])).catch(() => {});
  }, []);

  const pullProject = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await apiFetch<{ imported: number }>('/ocr-questions/remote/import', { method: 'POST', body: JSON.stringify({ projectId: pid }) });
      setMsg({ ok: true, t: `Imported ${r.imported} question${r.imported === 1 ? '' : 's'} from the OCR tool. Set the correct answer on each before adding to a test.` });
      await load();
    } catch (e: any) { setMsg({ ok: false, t: e.message || 'Import failed.' }); }
    setBusy(false);
  };

  const onZip = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true); setMsg(null);
    try {
      const { unzipSync, strFromU8 } = await import('fflate');
      const files = unzipSync(new Uint8Array(await file.arrayBuffer()), {
        filter: (f) => f.name === 'questions.json' || /^(crops|clean|edits)\/.*\.png$/.test(f.name),
      });
      if (!files['questions.json']) throw new Error('This ZIP has no questions.json. Use the Export ZIP from the OCR tool.');
      const recs: any[] = JSON.parse(strFromU8(files['questions.json']));
      const questions = recs.map((r) => {
        const opts: string[] = (r.options || []).map(stripOpt);
        const text: string = r.text_edited ?? r.display_text ?? r.text ?? '';
        const figures = (r.figures || []).map((f: any) => {
          const png = files[f.path];
          return png ? { label: f.label, dataUrl: dataUrl(png) } : null;
        }).filter(Boolean);
        return {
          subject: r.subject, q_no: r.q_no, qtype: r.question_type, needs_review: !!r.needs_review,
          stem: stemOf(text, opts.length >= 2), options: opts.slice(0, 4), figures,
        };
      });
      const exam = recs[0]?.exam || '';
      let done = 0;
      for (let i = 0; i < questions.length; i += 25) {          // small batches keep requests light
        const r = await apiFetch<{ imported: number }>('/ocr-questions/import', {
          method: 'POST', body: JSON.stringify({ source: file.name, exam, questions: questions.slice(i, i + 25) }),
        });
        done += r.imported;
      }
      setMsg({ ok: true, t: `Imported ${done} question${done === 1 ? '' : 's'} from ${file.name}. Set the correct answer on each before adding to a test.` });
      await load();
    } catch (e: any) { setMsg({ ok: false, t: e.message || 'Import failed.' }); }
    setBusy(false);
  };

  const shown = useMemo(() => rows.filter((r) => !filter || r.stem.toLowerCase().includes(filter.toLowerCase()) || (r.subject || '').toLowerCase().includes(filter.toLowerCase())), [rows, filter]);
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const startEdit = (r: OQ) => setEdit({ id: r.id, d: { stem: r.stem, subject: r.subject || '', option_a: r.option_a || '', option_b: r.option_b || '', option_c: r.option_c || '', option_d: r.option_d || '', correct_option: r.correct_option || '' } });
  const save = async () => {
    if (!edit) return;
    try { await apiFetch(`/ocr-questions/${edit.id}`, { method: 'PUT', body: JSON.stringify(edit.d) }); setEdit(null); await load(); }
    catch (e: any) { setMsg({ ok: false, t: e.message }); }
  };
  const del = async (id: string) => {
    if (!confirm('Delete this imported question?')) return;
    await apiFetch(`/ocr-questions/${id}`, { method: 'DELETE' }).catch(() => {});
    setSel((s) => { const n = new Set(s); n.delete(id); return n; }); load();
  };
  const toTest = async () => {
    try {
      const r = await apiFetch<{ added: number; skipped: number }>('/ocr-questions/to-test', { method: 'POST', body: JSON.stringify({ testId, ids: [...sel] }) });
      setMsg({ ok: true, t: `Added ${r.added} question${r.added === 1 ? '' : 's'} to the test.${r.skipped ? ` ${r.skipped} skipped: they need two or more options and a correct answer.` : ''}` });
      setSel(new Set());
    } catch (e: any) { setMsg({ ok: false, t: e.message }); }
  };

  return (
    <div className="bg-white p-5 rounded-2xl border border-slate-200 shadow-xs space-y-4">
      <div>
        <h2 className="text-sm font-bold text-slate-900">Scanned questions (OCR)</h2>
        <p className="text-xs text-slate-500 mt-1">Run your paper through the OCR tool, click Export ZIP there, then upload that ZIP here. Questions land in this bank with their diagrams, and can be added to any test.</p>
      </div>
      {remote?.configured && (
        <div className="flex flex-wrap items-center gap-2 p-3 rounded-xl bg-indigo-50 text-xs">
          <span className={`w-2 h-2 rounded-full ${remote.online ? 'bg-emerald-500' : 'bg-red-500'}`} />
          <span className="font-semibold text-slate-800">OCR tool {remote.online ? 'is online' : 'is switched off or unreachable'}</span>
          <a href={remote.url} target="_blank" rel="noreferrer" className="text-indigo-700 underline">Open OCR tool</a>
          {remote.online && (
            <span className="ml-auto flex items-center gap-2">
              <select value={pid} onChange={(e) => setPid(e.target.value)} className="border border-slate-200 rounded-lg px-2 py-1.5 bg-white">
                <option value="">Choose a finished paper…</option>
                {projects.filter((p) => p.status === 'ready').map((p) => <option key={p.id} value={p.id}>{p.source_name || p.id}{p.exam ? ` (${p.exam})` : ''}</option>)}
              </select>
              <button disabled={!pid || busy} onClick={pullProject} className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold disabled:opacity-40">{busy ? 'Importing…' : 'Import'}</button>
            </span>
          )}
        </div>
      )}
      <label className={`inline-flex items-center gap-2 px-3 py-2 rounded-xl text-xs font-semibold cursor-pointer ${busy ? 'bg-slate-200 text-slate-500' : 'bg-indigo-600 text-white hover:bg-indigo-700'}`}>
        <Upload className="w-3.5 h-3.5" /> {busy ? 'Importing…' : 'Or upload an OCR export (.zip)'}
        <input type="file" accept=".zip" className="hidden" disabled={busy} onChange={(e) => { onZip(e.target.files?.[0]); e.target.value = ''; }} />
      </label>
      {msg && <div className={`text-xs px-3 py-2 rounded-lg ${msg.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-700'}`}>{msg.t}</div>}

      <div className="flex flex-wrap items-center gap-2">
        <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Search text or subject" className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs w-56" />
        <span className="text-xs text-slate-500">{shown.length} of {rows.length} · {sel.size} selected</span>
        <div className="ml-auto flex items-center gap-2">
          <select value={testId} onChange={(e) => setTestId(e.target.value)} className="border border-slate-200 rounded-lg px-2 py-1.5 text-xs">
            <option value="">Choose a test…</option>
            {tests.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
          <button disabled={!testId || !sel.size} onClick={toTest} className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 text-white disabled:opacity-40">
            <ClipboardCheck className="w-3.5 h-3.5" /> Add to test
          </button>
        </div>
      </div>

      {shown.length === 0 && <p className="text-xs text-slate-500 py-6 text-center">No scanned questions yet. Upload an OCR export to get started.</p>}
      <div className="space-y-2">
        {shown.map((r) => {
          const e = edit?.id === r.id ? edit.d : null;
          const set = (k: keyof Draft, v: string) => setEdit((x) => x && { ...x, d: { ...x.d, [k]: v } });
          return (
            <div key={r.id} className="border border-slate-200 rounded-xl p-3 text-xs">
              <div className="flex items-start gap-2">
                <input type="checkbox" checked={sel.has(r.id)} onChange={() => toggle(r.id)} className="mt-1" />
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500 mb-1">
                    <span className="font-semibold text-slate-700">Q{r.q_no ?? '?'}</span>
                    {r.subject && <span className="px-1.5 rounded bg-slate-100">{r.subject}</span>}
                    <span className="px-1.5 rounded bg-slate-100">{r.qtype}</span>
                    {r.needs_review && <span className="inline-flex items-center gap-1 text-amber-700"><AlertTriangle className="w-3 h-3" />check OCR</span>}
                    {!r.correct_option && <span className="text-amber-700">no answer set</span>}
                  </div>
                  {e ? (
                    <div className="space-y-1.5">
                      <textarea value={e.stem} onChange={(x) => set('stem', x.target.value)} rows={3} className="w-full border border-slate-200 rounded-lg p-2" />
                      {(['option_a', 'option_b', 'option_c', 'option_d'] as const).map((k, i) => (
                        <input key={k} value={e[k]} onChange={(x) => set(k, x.target.value)} placeholder={`Option ${'ABCD'[i]}`} className="w-full border border-slate-200 rounded-lg px-2 py-1" />
                      ))}
                      <div className="flex items-center gap-2">
                        <select value={e.correct_option} onChange={(x) => set('correct_option', x.target.value)} className="border border-slate-200 rounded-lg px-2 py-1">
                          <option value="">Correct answer…</option>{['A', 'B', 'C', 'D'].map((c) => <option key={c}>{c}</option>)}
                        </select>
                        <input value={e.subject} onChange={(x) => set('subject', x.target.value)} placeholder="Subject" className="border border-slate-200 rounded-lg px-2 py-1" />
                        <button onClick={save} className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 text-white font-semibold"><Save className="w-3 h-3" />Save</button>
                        <button onClick={() => setEdit(null)} className="px-2.5 py-1 rounded-lg bg-slate-100">Cancel</button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <p className="whitespace-pre-wrap text-slate-800"><QText text={r.stem} /></p>
                      {r.figures.map((f) => <img key={f.url} src={f.url} alt={f.label} loading="lazy" className="my-1 max-h-40 max-w-full rounded border border-slate-200" />)}
                      <ul className="mt-1 space-y-0.5 text-slate-700">
                        {(['option_a', 'option_b', 'option_c', 'option_d'] as const).map((k, i) => r[k] ? (
                          <li key={k} className={r.correct_option === 'ABCD'[i] ? 'font-semibold text-emerald-700' : ''}>({'ABCD'[i]}) {r[k]}</li>
                        ) : null)}
                      </ul>
                    </>
                  )}
                </div>
                {!e && (
                  <div className="flex gap-1.5 shrink-0">
                    <button onClick={() => startEdit(r)} className="px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200">Edit</button>
                    <button onClick={() => del(r.id)} className="p-1.5 rounded-lg text-red-600 hover:bg-red-50" title="Delete"><Trash2 className="w-3.5 h-3.5" /></button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

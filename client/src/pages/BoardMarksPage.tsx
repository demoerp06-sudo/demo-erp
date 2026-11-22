import React, { useState, useEffect } from 'react';
import { showToast } from '../utils/toast';
import { apiFetch } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Plus, X, ArrowLeft, BookOpen, Upload, Eye, Save, Pencil } from 'lucide-react';
import { StandardIcon, PickCard, PageHead, Chip } from '../academic/ui';

const CyclesView: React.FC = () => {
  const { currentBranch } = useAuth();
  const [cycles, setCycles] = useState<any[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [selectedCycleId, setSelectedCycleId] = useState<string | null>(null);

  const [editing, setEditing] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  const branchId = currentBranch?.id || '';

  const load = async () => {
    setFailed(false);
    try {
      const res = await apiFetch<any>(`/board-marks/cycles?branch_id=${branchId}`);
      setCycles(res.cycles || []);
    } catch (err) { console.error(err); setFailed(true); }
    setLoading(false);
  };
  useEffect(() => { load(); }, [branchId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (selectedCycleId) {
    return <CycleDetail cycleId={selectedCycleId} branchId={branchId} onBack={() => setSelectedCycleId(null)} />;
  }

  return (
    <div className="space-y-5">
      <div className="flex justify-end">
        <button onClick={() => setShowAdd(true)} className="flex items-center gap-1.5 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl text-xs transition">
          <Plus className="w-3.5 h-3.5" /> Add Cycle
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {cycles.map((c) => (
          <div key={c.id} role="button" tabIndex={0} onClick={() => setSelectedCycleId(c.id)} onKeyDown={(e) => { if (e.key === 'Enter') setSelectedCycleId(c.id); }} className="cursor-pointer bg-white rounded-2xl p-5 border border-slate-200 shadow-xs hover:shadow-md transition text-left space-y-2">
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-indigo-500" />
              <h3 className="font-bold text-slate-900 text-sm flex-1">{c.name}</h3>
              <button onClick={(e) => { e.stopPropagation(); setEditing(c); }} title="Edit cycle name and dates" className="p-1.5 rounded-lg text-slate-500 hover:text-indigo-600 hover:bg-indigo-50"><Pencil className="w-3.5 h-3.5" /></button>
            </div>
            <p className="text-[11px] text-slate-500">{c.academic_year} • {c.start_date} to {c.end_date}</p>
          </div>
        ))}
        {loading && <p className="text-sm text-slate-500 col-span-full text-center py-10">Loading cycles…</p>}
        {failed && !loading && <p className="text-sm text-rose-600 col-span-full text-center py-10">Could not load cycles. <button onClick={load} className="underline font-semibold">Retry</button></p>}
        {!loading && !failed && cycles.length === 0 && <p className="text-sm text-slate-500 col-span-full text-center py-10">No board exam cycles yet. Add Cycle 1 / 2 / 3 to get started.</p>}
      </div>

      {showAdd && <AddCycleModal branchId={branchId} onClose={() => setShowAdd(false)} onCreated={() => { setShowAdd(false); load(); }} />}
      {editing && <AddCycleModal branchId={branchId} cycle={editing} onClose={() => setEditing(null)} onCreated={() => { setEditing(null); load(); }} />}
    </div>
  );
};

const AddCycleModal: React.FC<{ branchId: string; cycle?: any; onClose: () => void; onCreated: () => void }> = ({ branchId, cycle, onClose, onCreated }) => {
  const [form, setForm] = useState<any>(cycle ? { name: cycle.name, academic_year: cycle.academic_year, start_date: String(cycle.start_date || '').slice(0, 10), end_date: String(cycle.end_date || '').slice(0, 10) } : { academic_year: '2026-27' });
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      if (cycle) await apiFetch(`/board-marks/cycles/${cycle.id}`, { method: 'PUT', body: JSON.stringify(form) });
      else await apiFetch(`/board-marks/cycles`, { method: 'POST', body: JSON.stringify({ ...form, branch_id: branchId }) });
      onCreated();
    } catch (err: any) { setError(err.message); }
  };

  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-2xl w-full max-w-sm shadow-xl p-5 space-y-3.5">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-slate-900">{cycle ? 'Edit Board Exam Cycle' : 'Add Board Exam Cycle'}</h3>
          <button onClick={onClose}><X className="w-4 h-4 text-slate-500" /></button>
        </div>
        {error && <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs">{error}</div>}
        <form onSubmit={submit} className="space-y-3">
          <input required list="cycle-names" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Cycle name e.g. Cycle 1" className="input" />
          <datalist id="cycle-names"><option value="Cycle 1" /><option value="Cycle 2" /><option value="Cycle 3" /></datalist>
          <input value={form.academic_year} onChange={(e) => setForm({ ...form, academic_year: e.target.value })} placeholder="Academic Year" className="input" />
          <div className="grid grid-cols-2 gap-2">
            <label className="text-[10px] font-semibold text-slate-500">Starts<input required type="date" value={form.start_date || ''} onChange={(e) => setForm({ ...form, start_date: e.target.value })} className="input mt-1" /></label>
            <label className="text-[10px] font-semibold text-slate-500">Ends<input required type="date" min={form.start_date || undefined} value={form.end_date || ''} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className="input mt-1" /></label>
          </div>
          <button className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl text-xs transition">{cycle ? 'Save changes' : 'Save Cycle'}</button>
        </form>
      </div>
      <style>{`.input { width: 100%; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 0.75rem; padding: 0.55rem 0.75rem; font-size: 0.8rem; outline: none; }`}</style>
    </div>
  );
};

const CycleDetail: React.FC<{ cycleId: string; branchId: string; onBack: () => void }> = ({ cycleId, branchId, onBack }) => {
  const [subjects, setSubjects] = useState<any[]>([]);
  const [meta, setMeta] = useState<any>({ classes: [], subjects: [] });
  const [showAddSubject, setShowAddSubject] = useState(false);
  const [subjectForm, setSubjectForm] = useState<any>({ max_marks: 100, passing_marks: 35 });
  const [selectedExamSubjectId, setSelectedExamSubjectId] = useState<string | null>(null);
  const [editSub, setEditSub] = useState<any | null>(null);

  const saveSub = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch(`/board-marks/cycles/${cycleId}/subjects/${editSub.id}`, { method: 'PUT', body: JSON.stringify({ exam_date: editSub.exam_date || null, max_marks: Number(editSub.max_marks), passing_marks: Number(editSub.passing_marks) }) });
      setEditSub(null); loadSubjects(); showToast('Subject timing saved', 'success');
    } catch (err: any) { showToast(err.message, 'error'); }
  };

  const loadSubjects = async () => {
    const res = await apiFetch<any>(`/board-marks/cycles/${cycleId}/subjects`);
    setSubjects(res.subjects || []);
  };
  useEffect(() => { loadSubjects(); apiFetch<any>(`/branches/${branchId}/meta`).then(setMeta); }, [cycleId]);

  const addSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch(`/board-marks/cycles/${cycleId}/subjects`, { method: 'POST', body: JSON.stringify(subjectForm) });
      setShowAddSubject(false); loadSubjects();
    } catch (err: any) { showToast(err.message, 'error'); }
  };

  if (selectedExamSubjectId) {
    return <MarksEntry examSubjectId={selectedExamSubjectId} onBack={() => { setSelectedExamSubjectId(null); loadSubjects(); }} />;
  }

  return (
    <div className="space-y-5 max-w-3xl mx-auto">
      <button onClick={onBack} className="flex items-center gap-2 text-xs font-bold text-slate-500 hover:text-slate-800">
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Cycles
      </button>

      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold text-slate-900">Subjects (PCMB / CS / Electronics)</h2>
        <button onClick={() => setShowAddSubject(true)} className="flex items-center gap-1.5 px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl text-xs transition">
          <Plus className="w-3.5 h-3.5" /> Add Subject
        </button>
      </div>

      <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="bg-slate-50 text-slate-500">
            <tr><th className="text-left p-3">Subject</th><th className="text-left p-3">Class</th><th className="text-left p-3">Max Marks</th><th className="text-left p-3">Exam Date</th><th className="p-3"></th></tr>
          </thead>
          <tbody>
            {subjects.map((s) => (
              <tr key={s.id} className="border-t border-slate-50">
                <td className="p-3 font-semibold">{s.subject_name}</td>
                <td className="p-3">{s.class_name}</td>
                <td className="p-3">{s.max_marks}</td>
                <td className="p-3">{s.exam_date ? String(s.exam_date).slice(0, 10) : '—'} <button onClick={() => setEditSub({ ...s, exam_date: s.exam_date ? String(s.exam_date).slice(0, 10) : '' })} title="Edit date and marks" className="ml-1 p-1 rounded text-slate-500 hover:text-indigo-600"><Pencil className="w-3 h-3 inline" /></button></td>
                <td className="p-3">
                  <button onClick={() => setSelectedExamSubjectId(s.id)} className="text-indigo-600 font-bold">Enter Marks →</button>
                </td>
              </tr>
            ))}
            {subjects.length === 0 && <tr><td colSpan={5} className="p-8 text-center text-slate-500">No subjects added to this cycle yet.</td></tr>}
          </tbody>
        </table>
        </div>
      </div>

      {editSub && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
          <form onSubmit={saveSub} className="bg-white rounded-2xl w-full max-w-sm shadow-xl p-5 space-y-3">
            <div className="flex items-center justify-between"><h3 className="font-bold text-slate-900">Edit {editSub.subject_name}</h3><button type="button" onClick={() => setEditSub(null)}><X className="w-4 h-4 text-slate-500" /></button></div>
            <label className="block text-[10px] font-semibold text-slate-500">Exam date<input type="date" value={editSub.exam_date || ''} onChange={(e) => setEditSub({ ...editSub, exam_date: e.target.value })} className="w-full mt-1 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs outline-none" /></label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block text-[10px] font-semibold text-slate-500">Max marks<input type="number" min={1} value={editSub.max_marks} onChange={(e) => setEditSub({ ...editSub, max_marks: e.target.value })} className="w-full mt-1 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs outline-none" /></label>
              <label className="block text-[10px] font-semibold text-slate-500">Passing marks<input type="number" min={0} value={editSub.passing_marks} onChange={(e) => setEditSub({ ...editSub, passing_marks: e.target.value })} className="w-full mt-1 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs outline-none" /></label>
            </div>
            <button className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl text-xs">Save changes</button>
          </form>
        </div>
      )}
      {showAddSubject && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl w-full max-w-sm shadow-xl p-5 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">Add Subject to Cycle</h3>
              <button onClick={() => setShowAddSubject(false)}><X className="w-4 h-4 text-slate-500" /></button>
            </div>
            <form onSubmit={addSubject} className="space-y-3">
              <select required value={subjectForm.subject_id || ''} onChange={(e) => setSubjectForm({ ...subjectForm, subject_id: e.target.value })} className="input">
                <option value="">Select Subject</option>
                {meta.subjects?.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              <select required value={subjectForm.class_id || ''} onChange={(e) => setSubjectForm({ ...subjectForm, class_id: e.target.value })} className="input">
                <option value="">Select Class</option>
                {meta.classes?.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <input type="number" value={subjectForm.max_marks} onChange={(e) => setSubjectForm({ ...subjectForm, max_marks: Number(e.target.value) })} placeholder="Max Marks" className="input" />
                <input type="number" value={subjectForm.passing_marks} onChange={(e) => setSubjectForm({ ...subjectForm, passing_marks: Number(e.target.value) })} placeholder="Passing Marks" className="input" />
              </div>
              <input type="date" value={subjectForm.exam_date || ''} onChange={(e) => setSubjectForm({ ...subjectForm, exam_date: e.target.value })} className="input" />
              <button className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-xl text-xs transition">Add Subject</button>
            </form>
          </div>
          <style>{`.input { width: 100%; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 0.75rem; padding: 0.55rem 0.75rem; font-size: 0.8rem; outline: none; }`}</style>
        </div>
      )}
    </div>
  );
};

interface EntryScope { sectionId?: string; batchId?: string }

const MarksEntry: React.FC<{ examSubjectId: string; scope?: EntryScope; onBack: () => void; backLabel?: string; onAnother?: () => void }> = ({ examSubjectId, scope, onBack, backLabel = 'Back to Subjects', onAnother }) => {
  const [examSubject, setExamSubject] = useState<any>(null);
  const [students, setStudents] = useState<any[]>([]);
  const [edits, setEdits] = useState<Record<string, number | null>>({});
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [uploadingFor, setUploadingFor] = useState<string | null>(null);

  const load = async () => {
    const qs = new URLSearchParams();
    if (scope?.sectionId) qs.set('section_id', scope.sectionId);
    if (scope?.batchId) qs.set('batch_id', scope.batchId);
    const res = await apiFetch<any>(`/board-marks/entry/${examSubjectId}${qs.toString() ? `?${qs}` : ''}`);
    setExamSubject(res.examSubject); setStudents(res.students || []);
  };
  useEffect(() => { load().catch((e) => showToast(e.message, 'error')); }, [examSubjectId]); // eslint-disable-line react-hooks/exhaustive-deps

  const max = Number(examSubject?.max_marks || 100);
  const valueOf = (s: any): number | null => (s.student_id in edits ? edits[s.student_id] : s.marks_obtained == null ? null : Number(s.marks_obtained));
  const pct = (v: number | null) => (v == null ? null : Math.round((v / max) * 1000) / 10);
  const tooHigh = students.filter((s) => { const v = valueOf(s); return v != null && (v < 0 || v > max); });

  const save = async () => {
    const records = Object.entries(edits).filter(([, v]) => v != null).map(([student_id, marks_obtained]) => ({ student_id, marks_obtained }));
    if (records.length === 0) { showToast('Enter marks for at least one student first.', 'error'); return; }
    if (tooHigh.length) { showToast(`Marks must be between 0 and ${max}. Check ${tooHigh[0].name}.`, 'error'); return; }
    setIsSaving(true);
    try {
      await apiFetch(`/board-marks/entry/${examSubjectId}`, { method: 'POST', body: JSON.stringify({ records }) });
      setEdits({}); setSaved(true); await load(); showToast('Marks saved', 'success');
    } catch (err: any) { showToast(err.message, 'error'); } finally { setIsSaving(false); }
  };

  const uploadPaper = async (studentId: string, file: File) => {
    setUploadingFor(studentId);
    try {
      const fd = new FormData(); fd.append('paper', file);
      await apiFetch(`/board-marks/entry/${examSubjectId}/${studentId}/upload-paper`, { method: 'POST', body: fd });
      load();
    } catch (err: any) { showToast(err.message, 'error'); } finally { setUploadingFor(null); }
  };

  if (!examSubject) return <div className="text-sm text-slate-500 text-center py-16">Loading…</div>;

  const entered = students.map(valueOf).filter((v): v is number => v != null);
  const avg = entered.length ? Math.round((entered.reduce((a, b) => a + b, 0) / entered.length / max) * 1000) / 10 : null;
  const passed = entered.filter((v) => v >= Number(examSubject.passing_marks)).length;

  return (
    <div className="space-y-5 max-w-5xl mx-auto">
      <button onClick={onBack} className="flex items-center gap-2 text-xs font-bold text-slate-500 hover:text-slate-800">
        <ArrowLeft className="w-3.5 h-3.5" /> {backLabel}
      </button>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">{examSubject.exam_name}: {examSubject.subject_name}</h2>
          <p className="text-xs text-slate-500">{examSubject.class_name}{examSubject.exam_date ? ` · ${String(examSubject.exam_date).slice(0, 10)}` : ''} · Max {max} · Pass {examSubject.passing_marks}</p>
        </div>
        <div className="flex gap-2">
          {onAnother && <button onClick={onAnother} className="px-4 py-2 border border-slate-200 bg-white text-slate-700 font-bold rounded-xl text-xs hover:bg-slate-50">Enter another subject</button>}
          <button onClick={save} disabled={isSaving} className="flex items-center gap-1.5 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white font-bold rounded-xl text-xs transition disabled:opacity-50">
            <Save className="w-3.5 h-3.5" /> {isSaving ? 'Saving…' : 'Save marks'}
          </button>
        </div>
      </div>

      {(saved || entered.length > 0) && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
          {[['Marks entered', `${entered.length} / ${students.length}`], ['Class average', avg == null ? '-' : `${avg}%`], ['Passed', `${passed}`], ['Below pass mark', `${entered.length - passed}`]].map(([k, v]) => (
            <div key={k} className="rounded-2xl bg-white border border-slate-200 p-3"><div className="text-[10px] font-bold text-slate-500 uppercase tracking-wide">{k}</div><div className="text-lg font-extrabold text-slate-900">{v}</div></div>
          ))}
        </div>
      )}

      <div className="bg-white rounded-2xl border border-slate-200 shadow-xs overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs min-w-[620px]">
            <thead className="bg-slate-50 text-slate-500">
              <tr><th className="text-left p-3 w-14">Sl No</th><th className="text-left p-3">Register No.</th><th className="text-left p-3">Name</th><th className="text-left p-3">Section</th><th className="text-left p-3">Marks (/{max})</th><th className="text-left p-3">Percentage</th><th className="text-left p-3">Paper</th></tr>
            </thead>
            <tbody>
              {students.map((s, i) => {
                const v = valueOf(s); const p = pct(v); const bad = v != null && (v < 0 || v > max);
                return (
                  <tr key={s.student_id} className="border-t border-slate-50">
                    <td className="p-3 tabular-nums text-slate-500">{i + 1}</td>
                    <td className="p-3 font-mono">{s.register_number}</td>
                    <td className="p-3 font-semibold">{s.name}</td>
                    <td className="p-3">{s.section_name}{s.batch_name ? <span className="text-slate-500"> · {s.batch_name}</span> : null}</td>
                    <td className="p-3">
                      <input type="number" inputMode="decimal" min={0} max={max} step="0.5" defaultValue={s.marks_obtained ?? ''} aria-label={`Marks for ${s.name}`}
                        onChange={(e) => setEdits((prev) => ({ ...prev, [s.student_id]: e.target.value === '' ? null : Number(e.target.value) }))}
                        className={`w-20 bg-slate-50 border rounded-lg px-2 py-1 text-xs outline-none ${bad ? 'border-rose-400' : 'border-slate-200'}`} />
                    </td>
                    <td className={`p-3 font-bold tabular-nums ${p == null ? 'text-slate-300' : bad ? 'text-rose-600' : v! >= Number(examSubject.passing_marks) ? 'text-emerald-700' : 'text-amber-700'}`}>{p == null ? '-' : `${p}%`}</td>
                    <td className="p-3">
                      <div className="flex items-center gap-1.5">
                        {s.evaluated_paper_url && <a href={s.evaluated_paper_url} target="_blank" rel="noreferrer" aria-label="View paper" className="p-1.5 bg-slate-100 hover:bg-slate-200 rounded-lg"><Eye className="w-3 h-3 text-slate-600" /></a>}
                        <label className="p-1.5 bg-indigo-50 hover:bg-indigo-100 rounded-lg cursor-pointer" aria-label="Upload paper">
                          <Upload className="w-3 h-3 text-indigo-600" />
                          <input type="file" className="hidden" disabled={uploadingFor === s.student_id} onChange={(e) => e.target.files?.[0] && uploadPaper(s.student_id, e.target.files[0])} />
                        </label>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {students.length === 0 && <tr><td colSpan={7} className="p-8 text-center text-slate-500">No students match this class, section and batch.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

// ---- guided entry: class, section, batch, exam details, then the student list ----
const plural = (n: number) => `${n} student${n === 1 ? '' : 's'}`;
const classIconId = (name: string) => (/2|II/i.test(name) ? '12' : '11');
type Step = 'class' | 'section' | 'details' | 'entry';
interface ScopeRow { class_id: string; section_id: string; batch_id: string; students: number }

const MarksWizard: React.FC = () => {
  const { currentBranch } = useAuth();
  const branchId = currentBranch?.id || '';
  const [meta, setMeta] = useState<any>(null);
  const [scope, setScope] = useState<ScopeRow[]>([]);
  const [cycles, setCycles] = useState<any[]>([]);
  const [failed, setFailed] = useState(false);
  const [step, setStep] = useState<Step>('class');
  const [sel, setSel] = useState<{ classId?: string; sectionId?: string; batchId?: string }>({});
  const [form, setForm] = useState<any>({ exam_name: '', academic_year: '2026-27', exam_date: new Date().toISOString().slice(0, 10), subject_id: '', max_marks: 100, passing_marks: 35 });
  const [entry, setEntry] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => {
    setFailed(false);
    Promise.all([
      apiFetch<any>(`/branches/${branchId}/meta`), apiFetch<any>(`/board-marks/scope?branch_id=${branchId}`), apiFetch<any>(`/board-marks/cycles?branch_id=${branchId}`)
    ]).then(([m, sc, cy]) => { setMeta(m); setScope(sc.scope || []); setCycles(cy.cycles || []); }).catch(() => setFailed(true));
  };
  useEffect(() => { if (branchId) load(); }, [branchId]); // eslint-disable-line react-hooks/exhaustive-deps

  const count = (f: (r: ScopeRow) => boolean) => scope.filter(f).reduce((a, r) => a + r.students, 0);
  const cls = meta?.classes?.find((c: any) => c.id === sel.classId);
  const sec = meta?.sections?.find((s: any) => s.id === sel.sectionId);
  const batch = meta?.batches?.find((b: any) => b.id === sel.batchId);
  const crumbs = [
    { label: 'Class', onClick: () => { setSel({}); setStep('class'); } },
    ...(cls ? [{ label: cls.name, onClick: () => { setSel({ classId: cls.id }); setStep('section'); } }] : []),
    ...(sec ? [{ label: `${cls?.name ?? ''} - ${sec.name}`, onClick: () => { setSel({ classId: cls.id, sectionId: sec.id }); setStep('details'); } }] : [])
  ];

  const start = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true);
    try {
      const r = await apiFetch<any>('/board-marks/setup', { method: 'POST', body: JSON.stringify({ ...form, branch_id: branchId, class_id: sel.classId, max_marks: Number(form.max_marks), passing_marks: Number(form.passing_marks) }) });
      setEntry(r.examSubjectId); setStep('entry');
    } catch (err: any) { showToast(err.message, 'error'); } finally { setBusy(false); }
  };

  if (failed) return <p className="text-sm text-rose-600 text-center py-10">Could not load classes. <button onClick={load} className="underline font-semibold">Retry</button></p>;
  if (!meta) return <p className="text-sm text-slate-500 text-center py-10">Loading classes…</p>;

  if (step === 'entry' && entry) {
    return <MarksEntry examSubjectId={entry} scope={{ sectionId: sel.sectionId, batchId: sel.batchId }} backLabel="Back to exam details" onBack={() => setStep('details')} onAnother={() => { setForm((f: any) => ({ ...f, subject_id: '' })); setStep('details'); }} />;
  }

  const field = 'w-full mt-1 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-sm outline-none focus:border-indigo-400';
  return (
    <div className="space-y-5 max-w-5xl mx-auto">
      {step !== 'class' && <PageHead title={step === 'section' ? `${cls?.name ?? 'Class'} sections` : 'Exam details'} sub={step === 'details' ? 'Fill these in, then you will see the student list.' : undefined} crumbs={crumbs}
        onBack={() => setStep(step === 'details' ? 'section' : 'class')} />}

      {step === 'class' && (
        <>
          <p className="text-sm text-slate-600">{meta.classes.length} classes · {count(() => true)} students. Choose a class to enter marks for.</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {meta.classes.map((c: any) => <PickCard key={c.id} icon={<StandardIcon id={classIconId(c.name)} />} title={c.name} lines={[`${meta.sections.filter((x: any) => x.class_id === c.id).length} Classes`, `${count((r) => r.class_id === c.id)} Students`]} onClick={() => { setSel({ classId: c.id }); setStep('section'); }} />)}
          </div>
        </>
      )}

      {step === 'section' && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {meta.sections.filter((x: any) => x.class_id === sel.classId).map((x: any) => {
            const inSec = meta.batches.filter((bt: any) => count((r) => r.section_id === x.id && r.batch_id === bt.id) > 0).map((bt: any) => bt.name);
            return (
              <button key={x.id} onClick={() => { setSel({ ...sel, sectionId: x.id, batchId: undefined }); setStep('details'); }} className="mt-tile mt-tile-card text-left rounded-2xl bg-white p-4">
                <p className="text-sm font-bold text-slate-900 font-heading">{cls?.name} - {x.name}</p>
                <p className="text-[11px] text-slate-500">{inSec.length ? inSec.join(' · ') : 'No batches yet'}</p>
                <p className="mt-4 text-xs text-slate-600">Total students: <b className="text-slate-900">{count((r) => r.section_id === x.id)}</b></p>
              </button>
            );
          })}
          {meta.sections.filter((x: any) => x.class_id === sel.classId).length === 0 && <p className="text-sm text-slate-500 col-span-full text-center py-8">This class has no sections yet.</p>}
        </div>
      )}

      {step === 'details' && (
        <form onSubmit={start} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4 max-w-2xl">
          <div className="grid sm:grid-cols-2 gap-4">
            <label className="block text-xs font-semibold text-slate-600 sm:col-span-2">Exam name
              <input required list="board-exam-names" value={form.exam_name} onChange={(e) => setForm({ ...form, exam_name: e.target.value })} placeholder="e.g. Cycle 1 or Preparatory Exam" className={field} />
              <datalist id="board-exam-names">{cycles.map((c) => <option key={c.id} value={c.name} />)}</datalist>
            </label>
            <label className="block text-xs font-semibold text-slate-600">Exam date<input required type="date" value={form.exam_date} onChange={(e) => setForm({ ...form, exam_date: e.target.value })} className={field} /></label>
            <label className="block text-xs font-semibold text-slate-600">Academic year<input value={form.academic_year} onChange={(e) => setForm({ ...form, academic_year: e.target.value })} className={field} /></label>
            <label className="block text-xs font-semibold text-slate-600 sm:col-span-2">Subject
              <select required value={form.subject_id} onChange={(e) => setForm({ ...form, subject_id: e.target.value })} className={field}>
                <option value="">Select subject</option>
                {meta.subjects.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </label>
            <label className="block text-xs font-semibold text-slate-600">Max marks<input required type="number" min={1} value={form.max_marks} onChange={(e) => setForm({ ...form, max_marks: e.target.value })} className={field} /></label>
            <label className="block text-xs font-semibold text-slate-600">Passing marks<input required type="number" min={0} value={form.passing_marks} onChange={(e) => setForm({ ...form, passing_marks: e.target.value })} className={field} /></label>
          </div>
          {meta.batches.some((bt: any) => count((r) => r.section_id === sel.sectionId && r.batch_id === bt.id) > 0) && (
            <div>
              <p className="text-xs font-semibold text-slate-600 mb-1.5">Batch</p>
              <div className="flex flex-wrap gap-2">
                <Chip active={!sel.batchId} onClick={() => setSel({ ...sel, batchId: undefined })}>All batches ({count((r) => r.section_id === sel.sectionId)})</Chip>
                {meta.batches.filter((bt: any) => count((r) => r.section_id === sel.sectionId && r.batch_id === bt.id) > 0).map((bt: any) => <Chip key={bt.id} active={sel.batchId === bt.id} onClick={() => setSel({ ...sel, batchId: bt.id })}>{bt.name} ({count((r) => r.section_id === sel.sectionId && r.batch_id === bt.id)})</Chip>)}
              </div>
            </div>
          )}
          <p className="text-xs text-slate-500">{cls?.name} - {sec?.name} · {batch ? batch.name : 'All batches'}</p>
          <button disabled={busy} className="px-5 py-2.5 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white font-bold rounded-xl text-xs">{busy ? 'Opening…' : 'Show student list'}</button>
        </form>
      )}
    </div>
  );
};

const BatchBadge: React.FC<{ name: string }> = ({ name }) => (
  <span className="w-14 h-14 rounded-2xl bg-[#a3161b] text-white inline-flex items-center justify-center text-[11px] font-extrabold tracking-wide text-center leading-tight px-1">{name.length > 8 ? name.slice(0, 7) : name}</span>
);

export const BoardMarksPage: React.FC = () => {
  const [mode, setMode] = useState<'enter' | 'cycles'>('enter');
  return (
    <div className="space-y-5">
      <div className="flex gap-1.5">
        <Chip active={mode === 'enter'} onClick={() => setMode('enter')}>Enter marks</Chip>
        <Chip active={mode === 'cycles'} onClick={() => setMode('cycles')}>Exam cycles</Chip>
      </div>
      {mode === 'enter' ? <MarksWizard /> : <CyclesView />}
    </div>
  );
};

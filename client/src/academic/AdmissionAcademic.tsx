import React, { useEffect, useState } from 'react';
import { Plus, Search, X } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { showToast } from '../utils/toast';
import { Avatar, Card, Chip, Empty, PageHead, Pill, StatCard } from './ui';
import { guessGender } from '../utils/userPortrait';

const ADMISSION_LABEL: Record<string, string> = {
  '1ST_PU': '1st PU',
  '2ND_PU': '2nd PU',
  'LONG_TERM': 'Long Term'
};

export const AdmissionAcademic: React.FC<{ onExit: () => void }> = ({ onExit }) => {
  const { currentBranch } = useAuth();
  const branchId = currentBranch?.id || '';

  const [students, setStudents] = useState<any[]>([]);
  const [meta, setMeta] = useState<any>({ classes: [], sections: [], batches: [] });
  const [loading, setLoading] = useState(true);
  const [filterType, setFilterType] = useState('ALL');
  const [queryText, setQueryText] = useState('');
  const [showNew, setShowNew] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [form, setForm] = useState({
    name: '',
    register_number: '',
    class_id: '',
    section_id: '',
    batch_id: '',
    admission_type: '1ST_PU',
    residence_status: 'NON_RESIDENT',
    gender: 'Male',
    phone: '',
    parent_name: '',
    parent_phone: ''
  });

  const loadData = async () => {
    if (!branchId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [stdRes, metaRes] = await Promise.all([
        apiFetch<any>(`/students?branch_id=${branchId}`),
        apiFetch<any>(`/students/options/classes-batches?branch_id=${branchId}`)
      ]);
      setStudents(stdRes.students || []);
      setMeta(metaRes || { classes: [], sections: [], batches: [] });
      setForm((prev) => ({
        ...prev,
        class_id: prev.class_id || metaRes?.classes?.[0]?.id || '',
        section_id: prev.section_id || metaRes?.sections?.[0]?.id || '',
        batch_id: prev.batch_id || metaRes?.batches?.[0]?.id || ''
      }));
    } catch (err) {
      console.error('Failed to load admissions data', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadData(); }, [branchId]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await apiFetch('/students', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          branch_id: branchId,
          is_hostelite: form.residence_status === 'RESIDENT'
        })
      });
      showToast('Student admitted and enrolled successfully.', 'success');
      setShowNew(false);
      setForm({
        name: '',
        register_number: '',
        class_id: meta.classes?.[0]?.id || '',
        section_id: meta.sections?.[0]?.id || '',
        batch_id: meta.batches?.[0]?.id || '',
        admission_type: '1ST_PU',
        residence_status: 'NON_RESIDENT',
        gender: 'Male',
        phone: '',
        parent_name: '',
        parent_phone: ''
      });
      loadData();
    } catch (err: any) {
      showToast(err.message || 'Failed to admit student', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const filtered = students.filter((s) => {
    const matchType = filterType === 'ALL' || (s.admission_type || '1ST_PU') === filterType;
    const q = queryText.trim().toLowerCase();
    const matchQuery =
      !q ||
      s.name?.toLowerCase().includes(q) ||
      s.register_number?.toLowerCase().includes(q) ||
      s.parent_name?.toLowerCase().includes(q);
    return matchType && matchQuery;
  });

  const firstPu = students.filter((s) => (s.admission_type || '1ST_PU') === '1ST_PU').length;
  const secondPu = students.filter((s) => s.admission_type === '2ND_PU').length;
  const hostelCount = students.filter((s) => s.residence_status === 'RESIDENT' || s.is_hostelite === 1).length;
  const availableSections = (meta.sections || []).filter((sec: any) => !form.class_id || sec.class_id === form.class_id);

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      <PageHead
        title="Admissions & Enrollment"
        sub={`${currentBranch?.name || ''} · Enrolled student admissions & batch placement`}
        onBack={onExit}
        right={
          <button
            onClick={() => setShowNew(true)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#a3161b] text-white text-xs font-semibold hover:bg-[#8c1216]"
          >
            <Plus className="w-4 h-4" /> Admit Student
          </button>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="Total Enrolled" value={students.length} tone="slate" />
        <StatCard label="1st PU Admissions" value={firstPu} tone="red" />
        <StatCard label="2nd PU Admissions" value={secondPu} tone="gold" />
        <StatCard label="Hostel Residents" value={hostelCount} tone="green" />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Chip active={filterType === 'ALL'} onClick={() => setFilterType('ALL')}>All ({students.length})</Chip>
        <Chip active={filterType === '1ST_PU'} onClick={() => setFilterType('1ST_PU')}>1st PU ({firstPu})</Chip>
        <Chip active={filterType === '2ND_PU'} onClick={() => setFilterType('2ND_PU')}>2nd PU ({secondPu})</Chip>
        <Chip active={filterType === 'LONG_TERM'} onClick={() => setFilterType('LONG_TERM')}>Long Term</Chip>

        <label className="relative ml-auto min-w-[220px]">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Search student, register no, guardian…"
            className="w-full pl-8 pr-3 py-1.5 bg-white border border-[#ded9cf] rounded-xl text-xs outline-none"
          />
        </label>
      </div>

      <Card>
        {loading ? (
          <Empty text="Loading admissions registry…" />
        ) : filtered.length === 0 ? (
          <Empty text="No enrolled admission records match the current filter." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-xs">
              <thead>
                <tr className="text-left text-slate-500 border-b border-[#f0ebe4]">
                  <th className="py-2 pr-3">Student</th>
                  <th className="pr-3">Class & Section</th>
                  <th className="pr-3">Batch</th>
                  <th className="pr-3">Admission Type</th>
                  <th className="pr-3">Residence</th>
                  <th className="pr-3">Guardian</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((s) => (
                  <tr key={s.id} className="border-b border-[#f7f2ec] hover:bg-[#fffaf8]">
                    <td className="py-2.5 pr-3 flex items-center gap-2.5">
                      <Avatar
                        name={s.name}
                        src={s.photo_url || undefined}
                        pid={s.id}
                        person={{ seed: s.id, gender: guessGender(s.name), age: 17, role: 'student' }}
                        size={32}
                      />
                      <div>
                        <b className="text-slate-900 block">{s.name}</b>
                        <span className="text-[10px] font-mono text-slate-500">{s.register_number}</span>
                      </div>
                    </td>
                    <td className="pr-3">{s.class_name} - {s.section_name}</td>
                    <td className="pr-3">{s.batch_name}</td>
                    <td className="pr-3">
                      <Pill tone="gold">{ADMISSION_LABEL[s.admission_type || '1ST_PU'] || s.admission_type || '1st PU'}</Pill>
                    </td>
                    <td className="pr-3">
                      <Pill tone={s.residence_status === 'RESIDENT' || s.is_hostelite === 1 ? 'green' : 'grey'}>
                        {s.residence_status === 'RESIDENT' || s.is_hostelite === 1 ? 'Hostel' : 'Day Scholar'}
                      </Pill>
                    </td>
                    <td className="pr-3 text-slate-600">{s.parent_name || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {showNew && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full p-5 shadow-2xl border border-[#ded9cf] space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="font-bold text-slate-900 text-base">New Student Admission</h3>
              <button onClick={() => setShowNew(false)} className="text-slate-500 hover:text-slate-800">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleSubmit} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Student Full Name"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                />
                <input
                  required
                  placeholder="Register Number"
                  value={form.register_number}
                  onChange={(e) => setForm({ ...form, register_number: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <select
                  required
                  value={form.class_id}
                  onChange={(e) => setForm({ ...form, class_id: e.target.value, section_id: '' })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-2 outline-none"
                >
                  <option value="">Class</option>
                  {(meta.classes || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
                <select
                  required
                  value={form.section_id}
                  onChange={(e) => setForm({ ...form, section_id: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-2 outline-none"
                >
                  <option value="">Section</option>
                  {availableSections.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <select
                  required
                  value={form.batch_id}
                  onChange={(e) => setForm({ ...form, batch_id: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-2 outline-none"
                >
                  <option value="">Batch</option>
                  {(meta.batches || []).map((b: any) => <option key={b.id} value={b.id}>{b.name}</option>)}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <select
                  value={form.admission_type}
                  onChange={(e) => setForm({ ...form, admission_type: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                >
                  <option value="1ST_PU">1st PU</option>
                  <option value="2ND_PU">2nd PU</option>
                  <option value="LONG_TERM">Long Term</option>
                </select>
                <select
                  value={form.residence_status}
                  onChange={(e) => setForm({ ...form, residence_status: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                >
                  <option value="NON_RESIDENT">Day Scholar</option>
                  <option value="RESIDENT">Hostel Resident</option>
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Guardian Name"
                  value={form.parent_name}
                  onChange={(e) => setForm({ ...form, parent_name: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                />
                <input
                  required
                  placeholder="Guardian Phone"
                  value={form.parent_phone}
                  onChange={(e) => setForm({ ...form, parent_phone: e.target.value })}
                  className="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 outline-none"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setShowNew(false)} className="px-4 py-2 rounded-xl bg-slate-100 text-slate-700 font-semibold">
                  Cancel
                </button>
                <button disabled={submitting} type="submit" className="px-4 py-2 rounded-xl bg-[#a3161b] text-white font-semibold disabled:opacity-50">
                  {submitting ? 'Saving…' : 'Confirm Admission'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

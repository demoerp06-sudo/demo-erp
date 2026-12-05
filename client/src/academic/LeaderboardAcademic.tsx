import React, { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Avatar, Card, Chip, Empty, PageHead } from './ui';
import { guessGender } from '../utils/userPortrait';

interface LeaderRow {
  student_id: string;
  name: string;
  register_number: string;
  photo_url?: string | null;
  class_id: string;
  class_name: string;
  section_id: string;
  section_name: string;
  batch_id: string;
  batch_name: string;
  exams_count: number;
  total_obtained: number;
  total_max: number;
  percentage: number;
  rank: number;
}

export const LeaderboardAcademic: React.FC<{ onExit: () => void }> = ({ onExit }) => {
  const { currentBranch } = useAuth();
  const branchId = currentBranch?.id || '';

  const [meta, setMeta] = useState<any>({ classes: [], sections: [], batches: [] });
  const [exams, setExams] = useState<any[]>([]);
  const [rows, setRows] = useState<LeaderRow[]>([]);
  const [loading, setLoading] = useState(true);

  const [classId, setClassId] = useState('ALL');
  const [sectionId, setSectionId] = useState('ALL');
  const [batchId, setBatchId] = useState('ALL');
  const [examId, setExamId] = useState('ALL');

  useEffect(() => {
    if (!branchId) return;
    Promise.all([
      apiFetch<any>(`/branches/${branchId}/meta`).catch(() => ({ classes: [], sections: [], batches: [] })),
      apiFetch<any>(`/reports/exams?branch_id=${branchId}`).catch(() => ({ exams: [] }))
    ]).then(([m, ex]) => {
      setMeta(m);
      setExams(ex.exams || []);
    });
  }, [branchId]);

  useEffect(() => {
    if (!branchId) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const qs = new URLSearchParams({ branch_id: branchId });
    if (classId !== 'ALL') qs.set('class_id', classId);
    if (sectionId !== 'ALL') qs.set('section_id', sectionId);
    if (batchId !== 'ALL') qs.set('batch_id', batchId);
    if (examId !== 'ALL') qs.set('exam_id', examId);

    apiFetch<{ leaderboard: LeaderRow[] }>(`/reports/leaderboard?${qs}`)
      .then((res) => { if (!cancelled) setRows(res.leaderboard || []); })
      .catch(() => { if (!cancelled) setRows([]); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [branchId, classId, sectionId, batchId, examId]);

  const filteredSections = (meta.sections || []).filter((s: any) => classId === 'ALL' || s.class_id === classId);
  const top3 = rows.slice(0, 3);

  const exportCsv = () => {
    const csvCell = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const body = [
      ['Rank', 'Name', 'Register No', 'Class', 'Section', 'Batch', 'Exams', 'Marks Obtained', 'Max Marks', 'Percentage %'],
      ...rows.map((r) => [r.rank, r.name, r.register_number, r.class_name, r.section_name, r.batch_name, r.exams_count, r.total_obtained, r.total_max, r.percentage])
    ].map((row) => row.map(csvCell).join(',')).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([body], { type: 'text/csv;charset=utf-8' }));
    a.download = `leaderboard-${currentBranch?.code || 'branch'}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      <PageHead
        title="Student Leaderboard"
        sub={`${currentBranch?.name || ''} · Overall rank by recorded exam percentage`}
        onBack={onExit}
        right={rows.length > 0 ? (
          <button onClick={exportCsv} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[#ded9cf] bg-white text-xs font-semibold text-slate-700 hover:border-[#a3161b] hover:text-[#a3161b]">
            <Download className="w-3.5 h-3.5" /> Export
          </button>
        ) : undefined}
      />

      <div className="flex flex-wrap gap-1.5 items-center">
        <Chip active={classId === 'ALL'} onClick={() => { setClassId('ALL'); setSectionId('ALL'); }}>All classes</Chip>
        {(meta.classes || []).map((c: any) => (
          <Chip key={c.id} active={classId === c.id} onClick={() => { setClassId(c.id); setSectionId('ALL'); }}>{c.name}</Chip>
        ))}

        <select
          value={sectionId}
          onChange={(e) => setSectionId(e.target.value)}
          className="ml-auto px-3 py-1.5 rounded-xl border border-[#ded9cf] bg-white text-xs text-slate-700"
        >
          <option value="ALL">All sections</option>
          {filteredSections.map((s: any) => (
            <option key={s.id} value={s.id}>{s.class_name ? `${s.class_name} - ` : ''}{s.name}</option>
          ))}
        </select>

        <select
          value={batchId}
          onChange={(e) => setBatchId(e.target.value)}
          className="px-3 py-1.5 rounded-xl border border-[#ded9cf] bg-white text-xs text-slate-700"
        >
          <option value="ALL">All batches</option>
          {(meta.batches || []).map((b: any) => (
            <option key={b.id} value={b.id}>{b.name}</option>
          ))}
        </select>

        <select
          value={examId}
          onChange={(e) => setExamId(e.target.value)}
          className="px-3 py-1.5 rounded-xl border border-[#ded9cf] bg-white text-xs text-slate-700"
        >
          <option value="ALL">All examinations</option>
          {exams.map((ex: any) => (
            <option key={ex.id} value={ex.id}>{ex.name}</option>
          ))}
        </select>
      </div>

      {!loading && top3.length > 0 && (
        <div className="grid sm:grid-cols-3 gap-3">
          {top3.map((r, i) => (
            <div key={r.student_id} className={`rounded-2xl border p-4 bg-white flex items-center gap-3 ${i === 0 ? 'border-[#d9a85a] bg-[#fffaf0]' : 'border-[#ece4da]'}`}>
              <span className={`w-8 h-8 rounded-full inline-flex items-center justify-center text-xs font-extrabold ${i === 0 ? 'bg-[#d9a85a] text-[#4a0709]' : 'bg-[#f3ede6] text-slate-700'}`}>#{r.rank}</span>
              <Avatar
                name={r.name}
                src={r.photo_url || undefined}
                pid={r.student_id}
                person={{ seed: r.student_id, gender: guessGender(r.name), age: 17, role: 'student' }}
                size={42}
              />
              <div className="min-w-0 flex-1">
                <b className="block text-sm text-slate-900 truncate">{r.name}</b>
                <span className="text-[11px] text-slate-500">{r.class_name} - {r.section_name} · {r.batch_name}</span>
              </div>
              <b className="text-lg text-[#a3161b] tabular-nums">{r.percentage}%</b>
            </div>
          ))}
        </div>
      )}

      <Card>
        {loading ? (
          <Empty text="Loading leaderboard…" />
        ) : rows.length === 0 ? (
          <Empty text="No exam marks recorded for this selection yet." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-xs">
              <thead>
                <tr className="text-left text-slate-500 border-b border-[#f0ebe4]">
                  <th className="py-2 pr-3 w-12">Rank</th>
                  <th className="pr-3">Student</th>
                  <th className="pr-3">Class</th>
                  <th className="pr-3">Batch</th>
                  <th className="pr-3 text-right">Exams</th>
                  <th className="pr-3 text-right">Marks</th>
                  <th className="text-right">Score %</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.student_id} className="border-b border-[#f7f2ec] hover:bg-[#fffaf8]">
                    <td className="py-2.5 pr-3 font-bold text-slate-500 tabular-nums">#{r.rank}</td>
                    <td className="pr-3 flex items-center gap-2.5 py-2">
                      <Avatar
                        name={r.name}
                        src={r.photo_url || undefined}
                        pid={r.student_id}
                        person={{ seed: r.student_id, gender: guessGender(r.name), age: 17, role: 'student' }}
                        size={30}
                      />
                      <div>
                        <b className="text-slate-900">{r.name}</b>
                        <span className="block text-[10px] text-slate-500 font-mono">{r.register_number}</span>
                      </div>
                    </td>
                    <td className="pr-3">{r.class_name} - {r.section_name}</td>
                    <td className="pr-3">{r.batch_name}</td>
                    <td className="pr-3 text-right tabular-nums text-slate-600">{r.exams_count}</td>
                    <td className="pr-3 text-right tabular-nums text-slate-700">{r.total_obtained} / {r.total_max}</td>
                    <td className="text-right font-bold text-[#a3161b] tabular-nums">{r.percentage}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
};

import React, { useState, useEffect } from 'react';
import { brandName } from '../context/BrandContext';
import { apiFetch } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { BarChart3, Award, History } from 'lucide-react';
import { IconReports } from '../components/ModuleIcons';
import { AuditLogsPage } from './AuditLogsPage';

export const ReportsModule: React.FC = () => {
  const { user, currentBranch } = useAuth();
  const isHod = user?.role === 'HOD';
  const [activeTab, setActiveTab] = useState<'academic' | 'attendance' | 'audit'>('academic');

  // Academic Summary State
  const [exams, setExams] = useState<any[]>([]);
  const [selectedExamId, setSelectedExamId] = useState<string>('');
  const [examSummary, setExamSummary] = useState<any | null>(null);
  const [attendanceSummary, setAttendanceSummary] = useState<any | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  // Load Exam Options & Attendance Summary
  useEffect(() => {
    const branchId = currentBranch?.id || '';
    if (!branchId) return;

    async function loadMeta() {
      try {
        const [examRes, attRes] = await Promise.all([
          apiFetch<any>(`/reports/exams?branch_id=${branchId}`),
          apiFetch<any>(`/reports/attendance-summary?branch_id=${branchId}`).catch(() => null)
        ]);
        const list = examRes.exams || [];
        setExams(list);
        setSelectedExamId(list.length > 0 ? list[0].id : '');
        setExamSummary(null);
        setAttendanceSummary(attRes);
      } catch (err: any) {
        console.error('Failed to load reports metadata', err);
      }
    }
    loadMeta();
  }, [currentBranch]);

  // Load Selected Exam Analytics
  useEffect(() => {
    async function loadAnalytics() {
      if (!selectedExamId) {
        setExamSummary(null);
        return;
      }
      setIsLoading(true);
      try {
        const res = await apiFetch<any>(`/reports/exam/${selectedExamId}/summary?branch_id=${currentBranch?.id || ''}`);
        setExamSummary(res);
      } catch (err: any) {
        console.error('Failed to load exam analytics', err);
        setExamSummary(null);
      } finally {
        setIsLoading(false);
      }
    }
    loadAnalytics();
  }, [selectedExamId, currentBranch]);

  const subjects = examSummary?.subjects || [];
  const campusAtt = attendanceSummary?.campusAttendance;
  const hostelAtt = attendanceSummary?.hostelRollCall;
  const eveningAtt = attendanceSummary?.eveningStudy;
  const classCompliance = attendanceSummary?.classCompliance || [];

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Top Banner Card */}
      <div className="bg-[#fdfcfb] rounded-3xl p-6 sm:p-8 border border-[#ded9cf] shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-6">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 rounded-2xl bg-[#fee2e2] border border-[#fecaca] flex items-center justify-center p-2.5 shrink-0">
            <IconReports className="w-10 h-10 text-rose-800" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl sm:text-2xl font-bold text-slate-900 font-heading">
                Institutional Reports & Analytics
              </h1>
              <span className="bg-[#fee2e2] text-rose-900 text-xs px-2.5 py-0.5 rounded-full font-bold border border-[#fecaca]">
                Executive Suite
              </span>
            </div>
            <p className="text-slate-500 text-xs sm:text-sm mt-0.5">
              {isHod
                ? 'Department academic performance metrics and attendance analytics.'
                : 'Academic performance metrics, campus attendance analytics, residential audits, and immutable security trails.'}
            </p>
          </div>
        </div>
      </div>

      {/* Navigation Tabs */}
      <div className="flex border-b border-[#ded9cf] gap-2 sm:gap-6 overflow-x-auto">
        <button
          onClick={() => setActiveTab('academic')}
          className={`pb-3 text-xs sm:text-sm font-bold whitespace-nowrap transition flex items-center gap-2 ${
            activeTab === 'academic'
              ? 'border-b-2 border-rose-600 text-rose-700'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Award className="w-4 h-4" />
          Academic & Exam Performance
        </button>

        <button
          onClick={() => setActiveTab('attendance')}
          className={`pb-3 text-xs sm:text-sm font-bold whitespace-nowrap transition flex items-center gap-2 ${
            activeTab === 'attendance'
              ? 'border-b-2 border-rose-600 text-rose-700'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <BarChart3 className="w-4 h-4" />
          Attendance Analytics
        </button>

        {!isHod && (
          <button
            onClick={() => setActiveTab('audit')}
            className={`pb-3 text-xs sm:text-sm font-bold whitespace-nowrap transition flex items-center gap-2 ${
              activeTab === 'audit'
                ? 'border-b-2 border-rose-600 text-rose-700'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <History className="w-4 h-4" />
            Security Audit Logs
          </button>
        )}
      </div>

      {/* TAB 1: ACADEMIC & EXAM PERFORMANCE */}
      {activeTab === 'academic' && (
        <div className="space-y-6">
          <div className="bg-[#fdfcfb] p-4 rounded-2xl border border-[#ded9cf] flex flex-col sm:flex-row items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-slate-700">Select Examination:</span>
              <select
                value={selectedExamId}
                onChange={(e) => setSelectedExamId(e.target.value)}
                className="bg-white border border-[#ded9cf] rounded-xl px-3 py-1.5 text-xs text-slate-800 font-semibold outline-none"
              >
                {exams.length === 0 ? (
                  <option value="">No examinations configured</option>
                ) : (
                  exams.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.name} ({e.exam_type})
                    </option>
                  ))
                )}
              </select>
            </div>

            <span className="text-xs text-slate-500 font-medium">
              {brandName()}{examSummary?.exam?.academic_year ? ` • ${examSummary.exam.academic_year}` : ''}
            </span>
          </div>

          {/* Highlights Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Total Appeared</div>
              <div className="text-2xl font-extrabold text-slate-900 font-heading mt-1">
                {isLoading ? '—' : (examSummary?.totalStudents ?? 0)}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">Enrolled Candidates</div>
            </div>

            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Campus Average</div>
              <div className="text-2xl font-extrabold text-blue-700 font-heading mt-1">
                {isLoading ? '—' : (examSummary?.averageMarks ?? '0%')}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">Across All Subjects</div>
            </div>

            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Distinction Count</div>
              <div className="text-2xl font-extrabold text-emerald-600 font-heading mt-1">
                {isLoading ? '—' : (examSummary?.distinctionCount ?? 0)}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">≥ 85% Aggregate</div>
            </div>

            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Overall Pass Rate</div>
              <div className="text-2xl font-extrabold text-emerald-600 font-heading mt-1">
                {isLoading ? '—' : (examSummary?.passRate ?? '0%')}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">Qualified Candidates</div>
            </div>
          </div>

          {/* Subject Breakdown Table */}
          <div className="bg-white rounded-3xl border border-[#ded9cf] overflow-hidden shadow-2xs">
            <div className="p-4 border-b border-[#ded9cf] bg-[#fdfcfb] flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-sm font-heading">
                Subject-Wise Aggregation & Grade Distribution
              </h3>
              <span className="text-xs text-slate-500">{examSummary?.exam?.name || 'Subject Breakdown'}</span>
            </div>

            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-[#fdfcfb] border-b border-[#ded9cf] text-slate-600 font-bold">
                  <th className="py-3 px-4">Subject</th>
                  <th className="py-3 px-4">Subject Code</th>
                  <th className="py-3 px-4">Max Marks</th>
                  <th className="py-3 px-4">Pass Marks</th>
                  <th className="py-3 px-4">Average Score</th>
                  <th className="py-3 px-4">Pass Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#f2eee6]">
                {subjects.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-slate-500">
                      {isLoading ? 'Loading subject metrics…' : 'No exam subject records available yet.'}
                    </td>
                  </tr>
                ) : (
                  subjects.map((s: any) => (
                    <tr key={s.exam_subject_id} className="hover:bg-slate-50">
                      <td className="py-3 px-4 font-bold text-slate-900">
                        {s.name}{s.className ? <span className="text-slate-500 font-normal"> ({s.className})</span> : null}
                      </td>
                      <td className="py-3 px-4 font-mono text-slate-500">{s.code}</td>
                      <td className="py-3 px-4 font-semibold">{s.maxMarks}</td>
                      <td className="py-3 px-4">{s.passMarks}</td>
                      <td className="py-3 px-4 font-bold text-blue-700">{s.averageMarks} / {s.maxMarks}</td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 bg-emerald-100 text-emerald-800 rounded font-bold text-[10px]">
                          {s.passRate}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: ATTENDANCE ANALYTICS */}
      {activeTab === 'attendance' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Campus Lecture Attendance</div>
              <div className="text-2xl font-extrabold text-emerald-600 font-heading mt-1">
                {campusAtt ? `${campusAtt.percentage}%` : '0%'}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {campusAtt ? `${campusAtt.present} Present • ${campusAtt.absent} Absent` : 'No records yet'}
              </div>
            </div>

            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Hostel Night Roll-Call</div>
              <div className="text-2xl font-extrabold text-indigo-700 font-heading mt-1">
                {hostelAtt ? `${hostelAtt.percentage}%` : '0%'}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {hostelAtt ? `${hostelAtt.present} Present • ${hostelAtt.outpassCount} On Outpass` : 'No records yet'}
              </div>
            </div>

            <div className="bg-[#fdfcfb] p-5 rounded-2xl border border-[#ded9cf]">
              <div className="text-xs text-slate-500 font-semibold">Evening Study Rate</div>
              <div className="text-2xl font-extrabold text-blue-700 font-heading mt-1">
                {eveningAtt ? `${eveningAtt.percentage}%` : '0%'}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {eveningAtt ? `${eveningAtt.present} / ${eveningAtt.total} Attended` : 'No records yet'}
              </div>
            </div>
          </div>

          <div className="bg-white rounded-3xl border border-[#ded9cf] p-6 shadow-2xs">
            <h3 className="font-bold text-slate-900 text-sm font-heading mb-4">
              Class-Wise Attendance Compliance
            </h3>
            {classCompliance.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center">No lecture attendance records recorded for this branch yet.</p>
            ) : (
              <div className="space-y-3">
                {classCompliance.map((c: any) => (
                  <div key={c.label} className="space-y-1.5">
                    <div className="flex justify-between text-xs font-semibold text-slate-700">
                      <span>{c.label}</span>
                      <span className="text-blue-700 font-bold">{c.rate}% ({c.present}/{c.total})</span>
                    </div>
                    <div className="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-emerald-500 rounded-full"
                        style={{ width: `${c.rate}%` }}
                      ></div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: AUDIT LOGS */}
      {activeTab === 'audit' && !isHod && (
        <AuditLogsPage />
      )}
    </div>
  );
};

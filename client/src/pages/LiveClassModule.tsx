import React, { useEffect, useState } from 'react';
import { Play, Video, Calendar, Clock, User, Filter } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiFetch } from '../services/api';
import { Select } from '../components/Select';

interface RecordingItem {
  id: string;
  subject: string;
  code: string;
  title: string;
  faculty: string;
  date: string;
  duration: string;
  chapter: string;
  description: string;
  videoUrl: string;
}

export const LiveClassModule: React.FC = () => {
  const { currentBranch } = useAuth();
  const [selectedSubject, setSelectedSubject] = useState('ALL');
  const [activeVideo, setActiveVideo] = useState<RecordingItem | null>(null);
  const [recordings, setRecordings] = useState<RecordingItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function loadRecordings() {
      setLoading(true);
      try {
        const res = await apiFetch<any>(`/lectures?branch_id=${currentBranch?.id || ''}`);
        const list: RecordingItem[] = (res.lectures || [])
          .filter((l: any) => l.recording_url && String(l.recording_url).trim().length > 0)
          .map((l: any) => ({
            id: l.id,
            subject: l.subject_name || 'Subject',
            code: l.subject_code || '',
            title: `${l.subject_name || 'Lecture'}${l.chapter ? `: ${l.chapter}` : ''}`,
            faculty: l.substitute_teacher_name || l.original_teacher_name || 'Faculty',
            date: String(l.date || '').slice(0, 10),
            duration: l.scheduled_start && l.scheduled_end ? `${l.scheduled_start} - ${l.scheduled_end}` : 'Recorded Session',
            chapter: l.chapter || l.class_name || '',
            description: l.concept || `${l.class_name || ''} ${l.section_name || ''} (${l.batch_name || ''})`.trim(),
            videoUrl: l.recording_url
          }));
        if (!cancelled) setRecordings(list);
      } catch (err) {
        console.error('Failed to load recorded lectures', err);
        if (!cancelled) setRecordings([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    loadRecordings();
    return () => { cancelled = true; };
  }, [currentBranch]);

  const subjectOptions = [
    { value: 'ALL', label: 'All Subjects' },
    ...Array.from(new Set(recordings.map((r) => r.subject))).map((sub) => ({ value: sub, label: sub }))
  ];

  const filtered = selectedSubject === 'ALL'
    ? recordings
    : recordings.filter((r) => r.subject === selectedSubject);

  return (
    <div className="space-y-6 max-w-7xl mx-auto select-none">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-[#ded9cf]">
        <div>
          <h1 className="text-lg font-bold text-slate-900 font-heading flex items-center gap-2">
            <Video className="w-5 h-5 text-blue-600" />
            <span>Classroom Video Recordings & Live Streams</span>
          </h1>
          <p className="text-xs text-slate-500">
            Recorded classroom lectures linked from lecture sessions for student revision and catchup.
          </p>
        </div>

        {/* Filter */}
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-slate-500" />
          <Select
            value={selectedSubject}
            onChange={setSelectedSubject}
            sheetTitle="Filter by Subject"
            options={subjectOptions}
            className="px-3 py-1.5 bg-white border border-[#ded8cb] rounded-xl text-xs font-semibold text-slate-700 outline-none focus:ring-2 focus:ring-blue-600"
          />
        </div>
      </div>

      {/* Video Player Modal/Section if Active */}
      {activeVideo && (
        <div className="bg-slate-900 rounded-3xl overflow-hidden shadow-2xl p-4 sm:p-6 text-white space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <span className="text-xs font-bold text-blue-400 uppercase tracking-wider">
                {activeVideo.subject}{activeVideo.chapter ? ` • ${activeVideo.chapter}` : ''}
              </span>
              <h2 className="text-base sm:text-lg font-bold text-white">
                {activeVideo.title}
              </h2>
            </div>
            <button
              onClick={() => setActiveVideo(null)}
              className="px-3 py-1 bg-white/10 hover:bg-white/20 rounded-lg text-xs font-bold transition"
            >
              Close Player
            </button>
          </div>

          <div className="aspect-video bg-black rounded-2xl overflow-hidden flex items-center justify-center">
            <video
              src={activeVideo.videoUrl}
              controls
              autoPlay
              className="w-full h-full object-contain"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1"><User className="w-3.5 h-3.5 text-slate-500" /> {activeVideo.faculty}</span>
              <span className="flex items-center gap-1"><Calendar className="w-3.5 h-3.5 text-slate-500" /> {activeVideo.date}</span>
              <span className="flex items-center gap-1"><Clock className="w-3.5 h-3.5 text-slate-500" /> {activeVideo.duration}</span>
            </div>
          </div>
        </div>
      )}

      {/* Recordings Grid */}
      {loading ? (
        <div className="py-12 text-center text-xs text-slate-500">Loading recorded lectures…</div>
      ) : filtered.length === 0 ? (
        <div className="bg-white rounded-2xl border border-[#ded8cb] p-10 text-center space-y-2">
          <Video className="w-10 h-10 text-slate-400 mx-auto" />
          <p className="text-sm font-bold text-slate-800">No recorded lectures available</p>
          <p className="text-xs text-slate-500">Lecture recordings attached to scheduled sessions will appear here automatically.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((item) => (
            <div
              key={item.id}
              className="bg-white rounded-2xl border border-[#ded8cb] hover:border-blue-400/60 shadow-2xs hover:shadow-md transition-all overflow-hidden flex flex-col justify-between"
            >
              <div className="p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-extrabold px-2 py-0.5 rounded-md bg-blue-50 text-blue-700 border border-blue-200">
                    {item.subject}
                  </span>
                  <span className="text-[11px] text-slate-500 font-mono flex items-center gap-1">
                    <Clock className="w-3 h-3" /> {item.duration}
                  </span>
                </div>

                <div>
                  <h3 className="text-sm font-bold text-slate-900 line-clamp-2">
                    {item.title}
                  </h3>
                  {item.description && (
                    <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                      {item.description}
                    </p>
                  )}
                </div>

                <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
                  <span className="flex items-center gap-1 font-medium">
                    <User className="w-3.5 h-3.5 text-slate-500" /> {item.faculty}
                  </span>
                  <span className="text-[11px] text-slate-500 font-mono">
                    {item.date}
                  </span>
                </div>
              </div>

              <div className="p-3 bg-[#faf8f3] border-t border-[#ded8cb]">
                <button
                  onClick={() => setActiveVideo(item)}
                  className="w-full py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition shadow-xs cursor-pointer"
                >
                  <Play className="w-3.5 h-3.5 fill-white" />
                  <span>Watch Class Lecture</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
export default LiveClassModule;

import React, { useEffect, useState } from 'react';
import { Building2, DoorOpen, Bed } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { Card, Empty, PageHead, Pill, StatCard, TabBar } from './ui';
import { usePS } from './persist';

export const BlueprintModule: React.FC<{ onExit: () => void }> = ({ onExit }) => {
  const { user, branches, currentBranch, switchBranch } = useAuth();
  const [tab, setTab] = usePS('blueprint', 'tab', 'Buildings & Rooms');
  const [meta, setMeta] = useState<any>({ rooms: [], classes: [], sections: [] });
  const [examRooms, setExamRooms] = useState<any[]>([]);
  const [hostel, setHostel] = useState<{ hostels: any[]; blocks: any[]; rooms: any[]; beds: any[] }>({
    hostels: [], blocks: [], rooms: [], beds: []
  });
  const [loading, setLoading] = useState(true);

  const branchId = currentBranch?.id || '';
  const canViewExamConfig = ['ADMIN', 'PRINCIPAL', 'EXAM_DEPARTMENT'].includes(user?.role || '');

  useEffect(() => {
    if (!branchId) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([
      apiFetch<any>(`/branches/${branchId}/meta`).catch(() => ({ rooms: [], classes: [], sections: [] })),
      canViewExamConfig ? apiFetch<any>(`/exam-management/rooms?branch_id=${branchId}`).catch(() => ({ rooms: [] })) : Promise.resolve({ rooms: [] }),
      apiFetch<any>(`/hostel/hierarchy?branch_id=${branchId}`).catch(() => ({ hostels: [], blocks: [], rooms: [], beds: [] }))
    ]).then(([m, er, h]) => {
      if (cancelled) return;
      setMeta(m);
      setExamRooms(er.rooms || []);
      setHostel({
        hostels: h.hostels || [],
        blocks: h.blocks || [],
        rooms: h.rooms || [],
        beds: h.beds || []
      });
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [branchId, canViewExamConfig]);

  const rooms = examRooms.length > 0 ? examRooms : (meta.rooms || []);
  const buildingsMap = new Map<string, { name: string; floors: Set<number>; rooms: any[] }>();
  for (const r of rooms) {
    const bName = r.building || r.campus || 'Main Building';
    const existing = buildingsMap.get(bName) || { name: bName, floors: new Set<number>(), rooms: [] as any[] };
    existing.floors.add(Number(r.floor ?? 0));
    existing.rooms.push(r);
    buildingsMap.set(bName, existing);
  }
  const buildings = [...buildingsMap.values()];

  const totalHostelBeds = hostel.beds.length;
  const occupiedBeds = hostel.beds.filter((b: any) => !!b.student_id).length;

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      <PageHead
        title="Campus Blueprint"
        sub={`${currentBranch?.name || ''} · Buildings, classrooms and hostel room infrastructure`}
        onBack={onExit}
      />

      {branches.length > 1 && (
        <div className="flex flex-wrap gap-2">
          {branches.map((b) => (
            <button
              key={b.id}
              onClick={() => switchBranch(b.id)}
              className={`px-4 py-2 rounded-xl text-xs font-bold border transition ${
                b.id === branchId
                  ? 'bg-[#a3161b] text-white border-[#a3161b]'
                  : 'bg-white text-slate-700 border-[#ded9cf] hover:text-[#a3161b]'
              }`}
            >
              {b.code} · {b.city}
            </button>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="Campus Buildings" value={buildings.length} tone="slate" />
        <StatCard label="Academic Classrooms" value={rooms.length} tone="red" />
        <StatCard label="Hostel Blocks" value={hostel.blocks.length} tone="gold" />
        <StatCard label="Hostel Beds" value={totalHostelBeds} suffix={`${occupiedBeds} occupied`} tone="green" />
      </div>

      <TabBar items={['Buildings & Rooms', 'Classrooms', 'Hostel Blocks']} value={tab} onChange={setTab} />

      {loading ? (
        <Card><Empty text="Loading campus infrastructure…" /></Card>
      ) : tab === 'Buildings & Rooms' ? (
        <Card title={`Buildings at ${currentBranch?.name || 'Branch'}`}>
          {buildings.length === 0 ? (
            <Empty text="No buildings or rooms configured in the database for this branch yet." />
          ) : (
            <ul className="divide-y divide-[#f3ede6]">
              {buildings.map((b) => (
                <li key={b.name} className="py-3 flex flex-wrap items-center gap-3">
                  <span className="w-10 h-10 rounded-xl bg-[#fff1ef] text-[#a3161b] inline-flex items-center justify-center shrink-0">
                    <Building2 className="w-5 h-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <b className="block text-sm text-slate-900">{b.name}</b>
                    <span className="text-[11px] text-slate-500">
                      {b.floors.size} floor{b.floors.size === 1 ? '' : 's'} · {b.rooms.length} room{b.rooms.length === 1 ? '' : 's'}
                    </span>
                  </div>
                  <Pill tone="green">{b.rooms.length} Rooms</Pill>
                </li>
              ))}
            </ul>
          )}
        </Card>
      ) : tab === 'Classrooms' ? (
        <Card title="Configured Classrooms & Exam Capacity">
          {rooms.length === 0 ? (
            <Empty text="No classrooms configured in the database yet." />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {rooms.map((r: any) => {
                const cap = r.benches && r.seats_per_bench ? Number(r.benches) * Number(r.seats_per_bench) : r.capacity;
                return (
                  <div key={r.room_id || r.id} className="rounded-2xl border border-[#ece4da] bg-[#fcfaf7] p-4 flex items-start gap-3">
                    <span className="w-9 h-9 rounded-xl bg-white border border-[#ded9cf] text-[#a3161b] inline-flex items-center justify-center shrink-0">
                      <DoorOpen className="w-4 h-4" />
                    </span>
                    <div className="min-w-0 flex-1 text-xs">
                      <b className="text-sm text-slate-900 block">Room {r.room_number}</b>
                      <p className="text-slate-500">Floor {r.floor} · {r.building || 'Main Block'}</p>
                      {cap ? <p className="text-slate-600 mt-1 font-semibold">Capacity: {cap} seats</p> : null}
                      {r.assigned_class_name ? (
                        <p className="text-[11px] text-[#a3161b] mt-1 font-medium">
                          {r.assigned_class_name}{r.assigned_section_name ? ` - ${r.assigned_section_name}` : ''}
                        </p>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      ) : (
        <Card title="Hostel Blocks & Room Layout">
          {hostel.blocks.length === 0 ? (
            <Empty text="No hostel blocks or rooms configured in the database for this branch yet." />
          ) : (
            <ul className="divide-y divide-[#f3ede6]">
              {hostel.blocks.map((block: any) => {
                const blockRooms = hostel.rooms.filter((r: any) => r.block_id === block.id);
                const blockBeds = hostel.beds.filter((b: any) => b.block_id === block.id);
                const occ = blockBeds.filter((b: any) => !!b.student_id).length;
                return (
                  <li key={block.id} className="py-3 flex flex-wrap items-center gap-3">
                    <span className="w-10 h-10 rounded-xl bg-[#fff1ef] text-[#a3161b] inline-flex items-center justify-center shrink-0">
                      <Bed className="w-5 h-5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <b className="block text-sm text-slate-900">{block.name}</b>
                      <span className="text-[11px] text-slate-500">
                        {blockRooms.length} room{blockRooms.length === 1 ? '' : 's'} · {occ} / {blockBeds.length} beds occupied
                      </span>
                    </div>
                    <Pill tone={occ > 0 ? 'green' : 'grey'}>{blockBeds.length} Beds</Pill>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
};

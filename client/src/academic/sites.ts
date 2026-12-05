export interface Building { id: string; name: string; use: string; floors: number; landmark: string; incharge: string; phone: string }
export interface Site { id: string; campus: string; name: string; buildings: Building[] }
export const CAMPUSES = [{ id: 'dvg', name: 'Davangere', code: 'DVG' }, { id: 'smg', name: 'Shivamogga', code: 'SMG' }];
export const BUILDING_USES = ['Classrooms', 'Boys hostel', 'Girls hostel', 'Administration', 'Library', 'Laboratory', 'Canteen', 'Auditorium', 'Other'];

const KEY = 'mt-sites';
const ACTIVE = 'mt-active-site';
// Sample buildings so every branch has something to look at until the real ones are entered.
const bld = (id: string, name: string, use: string, floors: number, landmark: string, incharge: string, phone: string): Building => ({ id, name, use, floors, landmark, incharge, phone });
const DUMMY: Record<string, Building[]> = {
  'dvg-1': [
    bld('dvg1-a', 'Main Academic Block', 'Classrooms', 3, 'Near main gate', 'Mr. Raghavendra Rao', '9448011111'),
    bld('dvg1-b', 'Science Laboratory Block', 'Laboratory', 2, 'Behind main block', 'Mrs. Latha S', '9448011112'),
    bld('dvg1-c', 'Boys Hostel A', 'Boys hostel', 3, 'Hadadi Road side', 'Mr. Basavaraj K', '9448012345'),
    bld('dvg1-d', 'Administration Office', 'Administration', 2, 'Opposite playground', 'Mr. Shivakumar M', '9448011113'),
  ],
  'dvg-2': [
    bld('dvg2-a', 'New Academic Block', 'Classrooms', 4, 'Near ITI College', 'Mr. Mohan Kumar', '9448011121'),
    bld('dvg2-b', 'Library and Study Hall', 'Library', 2, 'Next to new block', 'Mrs. Pallavi R', '9448011122'),
    bld('dvg2-c', 'Girls Hostel', 'Girls hostel', 3, 'Inside campus wall', 'Mrs. Shobha R', '9886023456'),
    bld('dvg2-d', 'Auditorium', 'Auditorium', 1, 'Centre of campus', 'Mr. Veeresh H', '9448011123'),
  ],
  'smg-1': [
    bld('smg1-a', 'Main Academic Block', 'Classrooms', 3, 'Near bus stand', 'Mr. Sandesh P', '9448011211'),
    bld('smg1-b', 'Boys Hostel', 'Boys hostel', 3, 'Behind main block', 'Mr. Manjunath G', '9845034567'),
    bld('smg1-c', 'Canteen and Dining Hall', 'Canteen', 1, 'Ground floor, east side', 'Mr. Kiran D', '9448011212'),
  ],
  'smg-2': [
    bld('smg2-a', 'New Academic Block', 'Classrooms', 4, 'Near ring road', 'Mrs. Ayesha F', '9448011221'),
    bld('smg2-b', 'Physics and Chemistry Labs', 'Laboratory', 2, 'Next to new block', 'Mr. Harish N', '9448011222'),
    bld('smg2-c', 'Girls Hostel', 'Girls hostel', 3, 'Opposite new block', 'Mrs. Meghana Naik', '9448011223'),
    bld('smg2-d', 'Administration Office', 'Administration', 2, 'Entrance lobby', 'Mr. Ramesh B', '9448011224'),
  ],
};
const defaults = (): Site[] => CAMPUSES.flatMap((c) => [
  { id: `${c.id}-1`, campus: c.id, name: 'Old campus', buildings: DUMMY[`${c.id}-1`] || [] },
  { id: `${c.id}-2`, campus: c.id, name: 'New campus', buildings: DUMMY[`${c.id}-2`] || [] }
]);
const SEEDED = 'mt-sites-seeded';

export const loadSites = (): Site[] => {
  try {
    const v = localStorage.getItem(KEY);
    if (v) {
      const list = JSON.parse(v) as Site[];
      // Sites saved before the sample buildings existed: fill the empty ones once.
      if (!localStorage.getItem(SEEDED)) {
        localStorage.setItem(SEEDED, '1');
        if (list.every((x) => x.buildings.length === 0)) {
          const seeded = list.map((x) => ({ ...x, buildings: DUMMY[x.id] || [] }));
          localStorage.setItem(KEY, JSON.stringify(seeded));
          return seeded;
        }
      }
      return list;
    }
    localStorage.setItem(SEEDED, '1');
  } catch { /* storage blocked */ }
  return defaults();
};
export const saveSites = (list: Site[]) => { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* storage blocked */ } };

export const activeSiteId = (): string => {
  try { return localStorage.getItem(ACTIVE) || 'dvg-1'; } catch { return 'dvg-1'; }
};
export const setActiveSiteId = (id: string) => { try { localStorage.setItem(ACTIVE, id); } catch { /* storage blocked */ } };

// The first site keeps the original storage key so classrooms saved before branches existed still load.
export const siteStorageKey = (base: string, siteId = activeSiteId()) => (siteId === 'dvg-1' ? base : `${base}:${siteId}`);

export const siteLabel = (id: string): string => {
  const x = loadSites().find((s) => s.id === id);
  return x ? `${CAMPUSES.find((c) => c.id === x.campus)?.name ?? ''} · ${x.name}`.replace(/^ · /, '') : id;
};

export interface Building { id: string; name: string; use: string; floors: number; landmark: string; incharge: string; phone: string }
export interface Site { id: string; campus: string; name: string; buildings: Building[] }
export const CAMPUSES = [{ id: 'dvg', name: 'Davangere', code: 'DVG' }, { id: 'smg', name: 'Shivamogga', code: 'SMG' }];
export const BUILDING_USES = ['Classrooms', 'Boys hostel', 'Girls hostel', 'Administration', 'Library', 'Laboratory', 'Canteen', 'Auditorium', 'Other'];

const KEY = 'mt-sites';
const ACTIVE = 'mt-active-site';
const defaults = (): Site[] => CAMPUSES.flatMap((c) => [
  { id: `${c.id}-1`, campus: c.id, name: 'Old campus', buildings: [] },
  { id: `${c.id}-2`, campus: c.id, name: 'New campus', buildings: [] }
]);

export const loadSites = (): Site[] => {
  try { const v = localStorage.getItem(KEY); if (v) return JSON.parse(v) as Site[]; } catch { /* storage blocked */ }
  return defaults();
};
export const saveSites = (list: Site[]) => { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* storage blocked */ } };

export const activeSiteId = (): string => {
  try { return localStorage.getItem(ACTIVE) || 'dvg-1'; } catch { return 'dvg-1'; }
};
export const setActiveSiteId = (id: string) => { try { localStorage.setItem(ACTIVE, id); } catch { /* storage blocked */ } };

// The first site keeps the original storage key so classrooms saved before branches existed still load.
export const siteStorageKey = (base: string, siteId = activeSiteId()) => (siteId === 'dvg-1' ? base : `${base}:${siteId}`);

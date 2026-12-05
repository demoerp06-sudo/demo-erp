import { accountStaff } from '../academic/sampleData';
import React, { createContext, useContext, useState, useEffect } from 'react';
import { apiFetch, ensureCsrfToken, setCsrfToken } from '../services/api';

const LAST_USER_KEY = 'mt-last-user';

// Tokens from the pre-Django build lived in localStorage; drop them so nothing readable by JS lingers.
try { localStorage.removeItem('demo_erp_token'); } catch { /* storage blocked */ }

export type UserRole =
  | 'ADMIN'
  | 'PRINCIPAL'
  | 'HOD'
  | 'TEACHER'
  | 'FLOOR_ATTENDER'
  | 'NON_TEACHING_STAFF'
  | 'GATE_STAFF'
  | 'WARDEN'
  | 'HEAD_WARDEN'
  | 'STUDENT'
  | 'PARENT'
  | 'EXAM_DEPARTMENT';

export interface User {
  id: string;
  username: string;
  role: UserRole;
  name: string;
  email?: string;
  phone?: string;
  branch_id: string;
  branch_name?: string;
  branch_code?: string;
  branch_city?: string;
  avatar_url?: string;
  staff_category?: string;
  teacher_id?: string;
  student_id?: string;
  actualRole?: UserRole;   // the login's real role (the screens use ADMIN for every staff account)
  staffId?: string;        // the person in the staff list this login belongs to
}

export interface Branch {
  id: string;
  name: string;
  code: string;
  city: string;
  address: string;
  phone: string;
  email: string;
  principal_name: string;
}

const DEFAULT_BRANCHES: Branch[] = [
  {
    id: 'branch-smg',
    name: 'SIR MV PU College - Shivamogga',
    code: 'SIRMV-SMG',
    city: 'Shivamogga',
    address: 'Jail Road, Tilak Nagar, Shivamogga, Karnataka 577201',
    phone: '08182-278901',
    email: 'info.smg@sirmv.edu.in',
    principal_name: 'College Principal'
  }
];

interface AuthContextType {
  user: User | null;
  branches: Branch[];
  currentBranch: Branch | null;
  isLoading: boolean;
  login: (identifier: string, password?: string) => Promise<void>;
  logout: () => void;
  switchBranch: (branchId: string) => void;
  quickSwitchUser: (identifier: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // a user remembered from the last visit shows the workspace straight away; the server check runs in the background
  // (the session itself is an httpOnly cookie, so only the non-secret profile is cached here)
  const cached = (() => { try { return JSON.parse(localStorage.getItem(LAST_USER_KEY) || 'null') as User | null; } catch { return null; } })();
  const [user, setUser] = useState<User | null>(cached);
  const [branches, setBranches] = useState<Branch[]>(DEFAULT_BRANCHES);
  const [currentBranch, setCurrentBranch] = useState<Branch | null>(DEFAULT_BRANCHES[0]);
  const [isLoading, setIsLoading] = useState<boolean>(!cached);

  // Load branches
  useEffect(() => {
    async function loadBranches() {
      try {
        const res = await apiFetch<{ branches: Branch[] }>('/branches');
        if (res?.branches && res.branches.length > 0) {
          // Keep the FULL branch list here — the effect below (lines ~122)
          // needs it to find the logged-in user's own branch_id. Narrowing
          // this to a single hard-coded branch (as it did before) meant
          // that lookup could never match a non-Shivamogga user, so every
          // admin/teacher/HOD ended up viewing Shivamogga's data (1 student)
          // regardless of which branch they actually belonged to.
          const fallback = res.branches.find((b) => b.code === 'SMG-02' || b.city === 'Shivamogga') || res.branches[0];
          setBranches(res.branches);
          setCurrentBranch(fallback);
        }
      } catch (err) {
        // Fallback
        setBranches(DEFAULT_BRANCHES);
        setCurrentBranch(DEFAULT_BRANCHES[0]);
      }
    }
    loadBranches();
  }, []);

  // Check the session cookie (apiFetch transparently refreshes an expired access cookie once)
  useEffect(() => {
    async function checkAuth() {
      try {
        await ensureCsrfToken();
        const res = await apiFetch<{ user: User }>('/auth/me');
<<<<<<< HEAD
        if (res?.user) {
          setUser(res.user);
        }
      } catch (err) {
        // a demo sign-in (backend asleep) keeps its user so a refresh stays signed in
        let demo: User | null = null;
        try { demo = token === 'sirmv_demo_token_shivamogga' ? (JSON.parse(localStorage.getItem('mt-demo-user') || 'null') as User | null) : null; } catch { /* ignore */ }
        if (demo) setUser(demo);
        else { removeAuthToken(); setUser(null); }
=======
        setUser(res?.user ?? null);
      } catch {
        setUser(null);
>>>>>>> d72d09e47bee864593994e81009522f561b7ec6b
      } finally {
        setIsLoading(false);
      }
    }

    checkAuth();
  }, []);

  useEffect(() => { try { if (user) localStorage.setItem(LAST_USER_KEY, JSON.stringify(user)); else if (!isLoading) localStorage.removeItem(LAST_USER_KEY); } catch { /* ignore */ } }, [user, isLoading]);

  // Update current branch based on user
  useEffect(() => {
    if (user && branches.length > 0) {
      const found = branches.find((b) => b.id === user.branch_id) || branches[0];
      setCurrentBranch(found);
    }
  }, [user, branches]);

  const login = async (identifier: string, password: string = '123456', silent = false) => {
    if (!silent) setIsLoading(true);
    try {
<<<<<<< HEAD
      // demo accounts use "123456" on the sign-in page but "Demo@12345" on the server: try both, so the
      // person gets a real session (calls, notifications, saved data) instead of the offline demo one
      let res: { token: string; user: User } | null = null;
      let lastErr: unknown = null;
      for (const pw of password === '123456' ? ['123456', 'Demo@12345'] : [password]) {
        try {
          res = await apiFetch<{ token: string; user: User }>('/auth/login', { method: 'POST', body: JSON.stringify({ email: identifier, username: identifier, password: pw }) });
          break;
        } catch (e) { lastErr = e; }
      }
      if (!res) throw lastErr;
      setAuthToken(res.token);
=======
      const res = await apiFetch<{ csrfToken: string; user: User }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: identifier, username: identifier, password })
      });
      setCsrfToken(res.csrfToken); // login rotates Django's CSRF token
>>>>>>> d72d09e47bee864593994e81009522f561b7ec6b
      setUser(res.user);
      try { localStorage.removeItem('mt-demo-user'); } catch { /* ignore */ }
    } catch (err) {
      console.error('Login error', err);
      throw err;
    } finally {
      if (!silent) setIsLoading(false);
    }
  };

  const logout = () => {
    setUser(null);
    // Server clears the httpOnly cookies; the UI logs out immediately either way.
    apiFetch('/auth/logout', { method: 'POST' }).catch(() => { /* already signed out */ });
  };

  const switchBranch = (branchId: string) => {
    const b = branches.find((item) => item.id === branchId) || DEFAULT_BRANCHES[0];
    if (b && user) {
      setCurrentBranch(b);
      setUser({ ...user, branch_id: b.id, branch_name: b.name, branch_code: b.code, branch_city: b.city });
    }
  };

  const quickSwitchUser = async (identifier: string) => {
    await login(identifier, '123456', true); // no loading screen: the portal changes in place
  };

  return (
    <AuthContext.Provider
      value={{
        user: user && user.role !== 'STUDENT' && user.role !== 'PARENT' ? (() => { const st = accountStaff(user.email, user.role); return { ...user, name: st?.name || user.name, staffId: st?.id }; })() : user,
        branches,
        currentBranch,
        isLoading,
        login,
        logout,
        switchBranch,
        quickSwitchUser
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}

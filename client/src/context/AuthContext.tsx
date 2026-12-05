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

interface AuthContextType {
  user: User | null;
  branches: Branch[];
  currentBranch: Branch | null;
  isLoading: boolean;
  login: (identifier: string, password: string) => Promise<void>;
  logout: () => void;
  switchBranch: (branchId: string) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // a user remembered from the last visit shows the workspace straight away; the server check runs in the background
  // (the session itself is an httpOnly cookie, so only the non-secret profile is cached here)
  const cached = (() => { try { return JSON.parse(localStorage.getItem(LAST_USER_KEY) || 'null') as User | null; } catch { return null; } })();
  const [user, setUser] = useState<User | null>(cached);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [currentBranch, setCurrentBranch] = useState<Branch | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(!cached);

  // Load branches
  useEffect(() => {
    async function loadBranches() {
      try {
        const res = await apiFetch<{ branches: Branch[] }>('/branches');
        if (res?.branches && res.branches.length > 0) {
          setBranches(res.branches);
          setCurrentBranch(res.branches[0]);
        }
      } catch (err) {
        console.error('Failed to load institutional branches', err);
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
        setUser(res?.user ?? null);
      } catch {
        setUser(null);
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

  const login = async (identifier: string, password: string) => {
    setIsLoading(true);
    try {
      const res = await apiFetch<{ csrfToken: string; user: User }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: identifier, username: identifier, password })
      });
      setCsrfToken(res.csrfToken); // login rotates Django's CSRF token
      setUser(res.user);
    } catch (err) {
      console.error('Login error', err);
      throw err;
    } finally {
      setIsLoading(false);
    }
  };

  const logout = () => {
    setUser(null);
    // Server clears the httpOnly cookies; the UI logs out immediately either way.
    apiFetch('/auth/logout', { method: 'POST' }).catch(() => { /* already signed out */ });
  };

  const switchBranch = (branchId: string) => {
    const b = branches.find((item) => item.id === branchId);
    if (b && user) {
      setCurrentBranch(b);
      setUser({ ...user, branch_id: b.id, branch_name: b.name, branch_code: b.code, branch_city: b.city });
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        branches,
        currentBranch,
        isLoading,
        login,
        logout,
        switchBranch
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

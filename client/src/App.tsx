import { goBackInApp } from './utils/backNav';
import React, { useState, useEffect, useRef, Suspense } from 'react';
import { Sidebar } from './components/Sidebar';
import { Navbar } from './components/Navbar';
import { ToastContainer } from './components/ToastContainer';
import { CommandPalette } from './components/CommandPalette';
import { LoginPage } from './pages/LoginPage';
import { DashboardHome } from './pages/DashboardHome';
import { lazyWithRetry } from './utils/lazyWithRetry';
import { useBrand } from './context/BrandContext';
import { useAuth } from './context/AuthContext';
import { ArrowLeft } from 'lucide-react';
import { StudentsAcademic } from './academic/StudentsAcademic';
import { ClassesAcademic } from './academic/ClassesAcademic';
import { StaffsAcademic } from './academic/StaffsAcademic';
import { sectionsFor as scopedSections, deptOfHod } from './academic/scope';
import { ScreenBoundary } from './components/ScreenBoundary';
import { clearAllState, clearTabState } from './academic/persist';

const TeachersModule = lazyWithRetry(() => import('./pages/TeachersModule').then((m) => ({ default: m.TeachersModule })));
const StudentsModule = lazyWithRetry(() => import('./pages/StudentsModule').then((m) => ({ default: m.StudentsModule })));
const NonTeachingStaffModule = lazyWithRetry(() => import('./pages/NonTeachingStaffModule').then((m) => ({ default: m.NonTeachingStaffModule })));
const ClassesPage = lazyWithRetry(() => import('./pages/ClassesPage').then((m) => ({ default: m.ClassesPage })));
const BatchesPage = lazyWithRetry(() => import('./pages/BatchesPage').then((m) => ({ default: m.BatchesPage })));
const MyProfilePage = lazyWithRetry(() => import('./pages/MyProfilePage').then((m) => ({ default: m.MyProfilePage })));

const AcademicLoading = () => <div className="mt-bars" role="status" aria-label="Loading"><i /><i /><i /></div>;

export function App() {
  // the open screen survives a refresh (kept per logged-in user for this browser tab)
  const [activeTab, setActiveTabRaw] = useState<string>(() => { try { return JSON.parse(sessionStorage.getItem('mt-active-tab') || 'null')?.tab || 'dashboard-home'; } catch { return 'dashboard-home'; } });
  const activeUid = useRef<string | undefined>(undefined);
  const setActiveTab = (tab: string) => { setActiveTabRaw(tab); try { sessionStorage.setItem('mt-active-tab', JSON.stringify({ uid: activeUid.current, tab })); } catch { /* ignore */ } };
  const [staffSubTab, setStaffSubTab] = useState<'teaching' | 'non-teaching'>('teaching');
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const { user, isLoading } = useAuth();
  const { brand } = useBrand();
  // Academic overview (icons -> class -> students) for leadership/teaching roles
  const academicRole = !!user && ['ADMIN', 'PRINCIPAL', 'HOD', 'TEACHER', 'EXAM_DEPARTMENT'].includes(user.role);
  const leadRole = !!user && ['ADMIN', 'PRINCIPAL'].includes(user.role);   // sees every department and class
  const myClasses = scopedSections(user?.role, user?.staffId) || undefined; // HOD / teacher only see their own classes
  const myDept = user?.role === 'HOD' ? deptOfHod(user?.staffId) : null;
  // tapping a sidebar icon always returns to that module's first page
  const [navNonce, setNavNonce] = useState(0);
  const activeTabRef = useRef(activeTab); activeTabRef.current = activeTab;
  // a sidebar tap starts that module from its first page
  const selectTab = (tab: string) => { clearTabState(tab); try { sessionStorage.removeItem('mt-return'); } catch { /* ignore */ } setActiveTab(tab); setNavNonce((n) => n + 1); };
  activeUid.current = user?.id;

  // Browser back works like the on-screen back arrow: close what is open, step back one screen, and from the first screen of a module land on the dashboard. One more back leaves the app.
  const skipPop = useRef(false);
  const sidebarRef = useRef(false); sidebarRef.current = isSidebarOpen;
  useEffect(() => {
    const inner = !!(window.history.state && window.history.state.mtInner);
    if (activeTab !== 'dashboard-home' && !inner) window.history.pushState({ ...(window.history.state || {}), mtInner: true }, '');
    else if (activeTab === 'dashboard-home' && inner) { skipPop.current = true; window.history.back(); }
  }, [activeTab]);
  useEffect(() => {
    const onPop = () => {
      if (skipPop.current) { skipPop.current = false; return; }
      if (activeTabRef.current === 'dashboard-home') return;
      const rearm = () => { if (!(window.history.state && window.history.state.mtInner)) window.history.pushState({ ...(window.history.state || {}), mtInner: true }, ''); };
      if (sidebarRef.current) { setIsSidebarOpen(false); rearm(); return; }
      if (goBackInApp()) { window.setTimeout(() => { if (activeTabRef.current !== 'dashboard-home') rearm(); }, 80); return; }
      setActiveTab('dashboard-home'); setNavNonce((n) => n + 1);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // detail pages (faculty / student) opened from another screen, with a way back to the exact spot
  useEffect(() => {
    const go = (e: Event) => {
      const d = (e as CustomEvent).detail as { tab: string; key: string; id: string };
      const main = document.querySelector('main');
      try {
        sessionStorage.setItem('mt-return', JSON.stringify({ tab: activeTabRef.current, scroll: main?.scrollTop || 0 }));
        sessionStorage.setItem(d.key, d.id);
      } catch { /* ignore */ }
      setActiveTab(d.tab); setNavNonce((n) => n + 1);
    };
    const back = () => {
      let r: { tab: string; scroll: number } | null = null;
      try { r = JSON.parse(sessionStorage.getItem('mt-return') || 'null'); sessionStorage.removeItem('mt-return'); } catch { /* ignore */ }
      if (!r) return;
      setActiveTab(r.tab); setNavNonce((n) => n + 1);
      let n = 0; const t = window.setInterval(() => { const m = document.querySelector('main'); if (m) m.scrollTo({ top: r!.scroll, behavior: 'auto' }); if (++n > 12) window.clearInterval(t); }, 80);
    };
    window.addEventListener('mt-goto', go); window.addEventListener('mt-return', back);
    return () => { window.removeEventListener('mt-goto', go); window.removeEventListener('mt-return', back); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Switching accounts via the role-switcher (or logging in as someone else)
  // changes `user` but previously left `activeTab` pointing at whatever the
  // last role had open — e.g. still on "Timetable Generator" after switching
  // to a Teacher, who can't see that module and whose screen then looked
  // "stuck" on the old role's page. Reset to the dashboard home whenever the
  // logged-in user actually changes (not on every render/data refresh).
  const previousUserIdRef = useRef<string | undefined>(user?.id);
  useEffect(() => {
    if (user?.id !== previousUserIdRef.current) {
      const first = previousUserIdRef.current === undefined && !!user?.id; // page load: the user arrives after the first render
      previousUserIdRef.current = user?.id;
      let saved: { uid?: string; tab?: string } | null = null;
      try { saved = JSON.parse(sessionStorage.getItem('mt-active-tab') || 'null'); } catch { /* ignore */ }
      if (first && saved?.uid === user?.id && saved?.tab) { setActiveTabRaw(saved.tab); return; } // refresh: stay on the same screen
      if (!user?.id) clearAllState();
      clearAllState();
      setActiveTab('dashboard-home');
    }
  }, [user?.id]);

  // Push notification tap routing: the service worker either postMessages an
  // already-open tab (notificationclick focusing an existing window) or opens
  // a new window with ?openTab=... (no window was open) — both land here.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const openTab = params.get('openTab');
    if (openTab) {
      setActiveTab(openTab);
      window.history.replaceState({}, '', window.location.pathname);
    }

    const onMessage = (event: MessageEvent) => {
      if (event.data?.type === 'PUSH_NOTIFICATION_CLICK' && event.data.targetTab) {
        setActiveTab(event.data.targetTab);
      }
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, []);

  const moduleTitles: Record<string, string> = {
    staffs: 'Staffs',
    students: 'Students',
    classes: 'Classes',
    batches: 'Batches',
    'my-profile': 'My Profile'
  };

  const pageTitle = user ? moduleTitles[activeTab] : undefined;
  useEffect(() => {
    document.title = pageTitle ? `${pageTitle} | ${brand.collegeName}` : `${brand.collegeName} | ${brand.tagline}`;
  }, [pageTitle, brand.collegeName, brand.tagline]);

  // The saved session is checked first so a logged-in user never sees the login screen flash by
  if (!user && isLoading) {
    return (
      <div className="mt-splash" role="status" aria-label="Loading">
        <img src="/logo-sm.png" alt="" width="96" height="96" />
        <div className="mt-splash-bar" />
      </div>
    );
  }

  // Show Login Page if unauthenticated
  if (!user && !isLoading) {
    return <LoginPage />;
  }
  // signing the saved session back in on refresh: wait for the user before drawing any screen
  if (!user) {
    return <div className="h-[100dvh] flex items-center justify-center text-sm text-slate-500 bg-[#f6f2ec]">Opening your workspace…</div>;
  }

  return (
    <div className="h-[100dvh] overflow-hidden flex bg-transparent text-slate-800 font-sans">
      <ToastContainer />
      <CommandPalette onNavigate={(tab) => { selectTab(tab); setIsSidebarOpen(false); }} />
      {/* Left Sidebar — off-canvas drawer on mobile, static column from md: up */}
      <Sidebar
        activeTab={activeTab}
        setActiveTab={selectTab}
        isOpen={isSidebarOpen}
        onClose={() => setIsSidebarOpen(false)}
      />

      {/* Right Column: Navbar + Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0 h-full">
        <Navbar onMenuClick={() => setIsSidebarOpen(true)} onNavigate={(tab) => selectTab(tab)} />

        <main key={`${activeTab}-${navNonce}`} className="mt-scroll flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-4 sm:p-6 lg:p-10">
          <ScreenBoundary resetKey={`${activeTab}-${navNonce}`} onHome={() => selectTab('dashboard-home')}>
          <Suspense fallback={<AcademicLoading />}>
          {activeTab === 'dashboard-home' ? (
            <DashboardHome onNavigateTab={(tab) => selectTab(tab)} />
          ) : activeTab === 'staffs' && (leadRole || user?.role === 'EXAM_DEPARTMENT' || user?.role === 'HOD') ? (
            <Suspense fallback={<AcademicLoading />}><StaffsAcademic onExit={() => setActiveTab('dashboard-home')} lockDept={myDept || undefined} /></Suspense>
          ) : activeTab === 'students' && academicRole ? (
            <Suspense fallback={<AcademicLoading />}><StudentsAcademic onExit={() => setActiveTab('dashboard-home')} only={myClasses} staffId={user?.staffId} /></Suspense>
          ) : activeTab === 'classes' && academicRole ? (
            <Suspense fallback={<AcademicLoading />}><ClassesAcademic onExit={() => setActiveTab('dashboard-home')} /></Suspense>
          ) : activeTab === 'staffs' ? (
            <div className="space-y-6 max-w-7xl mx-auto">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-[#ded9cf]">
                <div className="flex items-center gap-3">
                  <button
                    onClick={() => setActiveTab('dashboard-home')}
                    className="p-2 bg-[#fdfcfb] hover:bg-white border border-[#ded9cf] rounded-xl text-slate-600 transition"
                    title="Back to Dashboard"
                  >
                    <ArrowLeft className="w-4 h-4" />
                  </button>
                  <div>
                    <h1 className="text-lg font-bold text-slate-900 font-heading">
                      Staff & Faculty Directory
                    </h1>
                    <p className="text-xs text-slate-500">
                      {brand.collegeName} • Academic & Operational Personnel
                    </p>
                  </div>
                </div>

                {/* Sub Tab Switcher: Teaching vs Non-Teaching */}
                <div className="flex items-center gap-1 bg-[#ded9cf]/60 p-1 rounded-2xl self-start sm:self-auto">
                  <button
                    onClick={() => setStaffSubTab('teaching')}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold transition ${staffSubTab === 'teaching'
                        ? 'bg-white text-slate-900 shadow-2xs'
                        : 'text-slate-600 hover:text-slate-900'
                      }`}
                  >
                    Teaching Faculty
                  </button>
                  <button
                    onClick={() => setStaffSubTab('non-teaching')}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold transition ${staffSubTab === 'non-teaching'
                        ? 'bg-white text-slate-900 shadow-2xs'
                        : 'text-slate-600 hover:text-slate-900'
                      }`}
                  >
                    Non-Teaching Staff
                  </button>
                </div>
              </div>

              {staffSubTab === 'teaching' ? <TeachersModule /> : <NonTeachingStaffModule />}
            </div>
          ) : activeTab === 'students' ? (
            <div className="space-y-6 max-w-7xl mx-auto">
              <div className="flex items-center gap-3 pb-2 border-b border-[#ded9cf]">
                <button
                  onClick={() => setActiveTab('dashboard-home')}
                  className="p-2 bg-[#fdfcfb] hover:bg-white border border-[#ded9cf] rounded-xl text-slate-600 transition"
                  title="Back to Dashboard"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
                <div>
                  <h1 className="text-lg font-bold text-slate-900 font-heading">
                    Students & Academic Registry
                  </h1>
                  <p className="text-xs text-slate-500">
                    {brand.collegeName} • Student Profiles & Batches
                  </p>
                </div>
              </div>
              <StudentsModule />
            </div>
          ) : activeTab === 'classes' ? (
            <div className="space-y-6 max-w-7xl mx-auto">
              <div className="flex items-center gap-3 pb-2 border-b border-[#ded9cf]">
                <button
                  onClick={() => setActiveTab('dashboard-home')}
                  className="p-2 bg-[#fdfcfb] hover:bg-white border border-[#ded9cf] rounded-xl text-slate-600 transition"
                  title="Back to Dashboard"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
                <div>
                  <h1 className="text-lg font-bold text-slate-900 font-heading">{moduleTitles[activeTab]}</h1>
                  <p className="text-xs text-slate-500">{brand.collegeName} • Classes & Sections</p>
                </div>
              </div>
              <ClassesPage />
            </div>
          ) : activeTab === 'batches' ? (
            <div className="space-y-6 max-w-7xl mx-auto">
              <div className="flex items-center gap-3 pb-2 border-b border-[#ded9cf]">
                <button
                  onClick={() => setActiveTab('dashboard-home')}
                  className="p-2 bg-[#fdfcfb] hover:bg-white border border-[#ded9cf] rounded-xl text-slate-600 transition"
                  title="Back to Dashboard"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
                <div>
                  <h1 className="text-lg font-bold text-slate-900 font-heading">{moduleTitles[activeTab]}</h1>
                  <p className="text-xs text-slate-500">{brand.collegeName} • NEET / JEE / KCET Batches</p>
                </div>
              </div>
              <BatchesPage />
            </div>
          ) : activeTab === 'my-profile' ? (
            <div className="space-y-6 max-w-7xl mx-auto">
              <div className="flex items-center gap-3 pb-2 border-b border-[#ded9cf]">
                <button
                  onClick={() => setActiveTab('dashboard-home')}
                  className="p-2 bg-[#fdfcfb] hover:bg-white border border-[#ded9cf] rounded-xl text-slate-600 transition"
                  title="Back to Dashboard"
                >
                  <ArrowLeft className="w-4 h-4" />
                </button>
                <div>
                  <h1 className="text-lg font-bold text-slate-900 font-heading">My Profile</h1>
                  <p className="text-xs text-slate-500">{brand.collegeName} • Staff Profile</p>
                </div>
              </div>
              <MyProfilePage />
            </div>
          ) : (
            <DashboardHome onNavigateTab={(tab) => selectTab(tab)} />
          )}
          </Suspense>
          </ScreenBoundary>
        </main>
      </div>
    </div>
  );
}

export default App;

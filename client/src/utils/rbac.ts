import { IconDashboard, IconStaffs, IconStudents, IconClasses, IconBatches } from '../components/ModuleIcons';
import { UserRole } from '../context/AuthContext';

export interface NavItemConfig {
  id: string;
  label: string;
  icon: any;
  targetTab: string;
  description?: string;
  isOtherTool?: boolean;
}

const ROLE_TITLES: Record<string, string> = {
  ADMIN: 'Institutional Management ERP',
  PRINCIPAL: 'Institutional Management ERP',
  HOD: 'Department Head (HOD) Portal',
  TEACHER: 'Faculty Workspace',
  STUDENT: 'Student Portal',
  PARENT: 'Parent & Guardian Portal',
  EXAM_DEPARTMENT: 'Exam Department Workspace',
};

// Every role sees the same four modules.
const MENU: NavItemConfig[] = [
  { id: 'dashboard', label: 'Dashboard', icon: IconDashboard, targetTab: 'dashboard-home' },
  { id: 'staffs', label: 'Staffs', icon: IconStaffs, targetTab: 'staffs' },
  { id: 'students', label: 'Students', icon: IconStudents, targetTab: 'students' },
  { id: 'classes', label: 'Classes', icon: IconClasses, targetTab: 'classes' },
  { id: 'batches', label: 'Batches', icon: IconBatches, targetTab: 'batches' },
];

export function getRoleNavigation(role: UserRole | string | undefined): {
  menuItems: NavItemConfig[];
  otherTools: NavItemConfig[];
  roleTitle: string;
  roleSubtitle: string;
} {
  return {
    menuItems: MENU,
    otherTools: [],
    roleTitle: ROLE_TITLES[role || ''] || 'Staff Workspace',
    roleSubtitle: 'Staff, students, classes and batches.',
  };
}

import React from 'react';

interface IconProps {
  className?: string;
  size?: number;
}

// 1. Staffs / Teachers Icon
export const IconStaffs: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size}>
    <rect x="8" y="10" width="48" height="30" rx="4" fill="#FDF2E9" stroke="#E07A5F" strokeWidth="2.5" />
    <path d="M14 20H26M14 26H22" stroke="#E07A5F" strokeWidth="2" strokeLinecap="round" />
    <circle cx="44" cy="22" r="7" fill="#F4A261" stroke="#2B2D42" strokeWidth="2" />
    <path d="M38 18C38 16 41 15 44 15C47 15 50 16 50 18" stroke="#2B2D42" strokeWidth="2" strokeLinecap="round" />
    <path d="M34 38C34 31 38 28 44 28C50 28 54 31 54 38V40H34V38Z" fill="#3D5A80" stroke="#2B2D42" strokeWidth="2" />
    <rect x="4" y="40" width="56" height="14" rx="3" fill="#DDA15E" stroke="#BC6C25" strokeWidth="2.5" />
    <rect x="10" y="44" width="12" height="6" rx="1.5" fill="#FEFAE0" stroke="#BC6C25" strokeWidth="1.5" />
    <rect x="42" y="44" width="12" height="6" rx="1.5" fill="#FEFAE0" stroke="#BC6C25" strokeWidth="1.5" />
  </svg>
);





// 6. Board Marks Icon
export const IconDashboard: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size}>
    <rect x="8" y="8" width="20" height="20" rx="5" fill="#EEF2FF" stroke="#4F46E5" strokeWidth="2.5" />
    <rect x="12" y="12" width="12" height="12" rx="3" fill="#4F46E5" />
    <rect x="36" y="8" width="20" height="20" rx="5" fill="#ECFDF5" stroke="#10B981" strokeWidth="2.5" />
    <rect x="40" y="12" width="12" height="12" rx="3" fill="#10B981" />
    <rect x="8" y="36" width="20" height="20" rx="5" fill="#FEF3C7" stroke="#F59E0B" strokeWidth="2.5" />
    <rect x="12" y="40" width="12" height="12" rx="3" fill="#F59E0B" />
    <rect x="36" y="36" width="20" height="20" rx="5" fill="#FEE2E2" stroke="#EF4444" strokeWidth="2.5" />
    <rect x="40" y="40" width="12" height="12" rx="3" fill="#EF4444" />
  </svg>
);

// Backward compatibility alias
export const IconNotifications: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size}>
    <path d="M32 9c-10 0-14 8-14 18v7l-6 8h40l-6-8v-7c0-10-4-18-14-18Z" fill="#FBBF24" stroke="#2B2D42" strokeWidth="2.5" strokeLinejoin="round" />
    <path d="M26 46a6 6 0 0 0 12 0" fill="#EF4444" stroke="#2B2D42" strokeWidth="2.5" strokeLinejoin="round" />
    <circle cx="32" cy="8" r="2.5" fill="#2B2D42" />
    <circle cx="47" cy="14" r="6" fill="#EF4444" stroke="#2B2D42" strokeWidth="2" />
  </svg>
);

export const IconStudents: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size} strokeLinejoin="round" strokeLinecap="round">
    <path d="M10 24C10 10 34 10 34 24V37H10Z" fill="#F2905C" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M9 47C9 38 14 35 22 35C30 35 35 38 35 47V50H9Z" fill="#FFFFFF" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M17 35L22 42L27 35" fill="#2B4C9B" stroke="#2B2D42" strokeWidth="1.8" />
    <ellipse cx="22" cy="26" rx="8" ry="9" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M14 24C15 15 29 15 30 24C26 20 18 20 14 24Z" fill="#F2905C" stroke="#2B2D42" strokeWidth="2" />
    <circle cx="19" cy="27" r="1.3" fill="#2B2D42" /><circle cx="25" cy="27" r="1.3" fill="#2B2D42" />
    <path d="M19.5 31C21 32.5 23 32.5 24.5 31" stroke="#2B2D42" strokeWidth="1.5" />
    <path d="M30 47C30 38 35 35 43 35C51 35 56 38 56 47V50H30Z" fill="#2B4C9B" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M38 35L43 42L48 35" fill="#FFFFFF" stroke="#2B2D42" strokeWidth="1.8" />
    <ellipse cx="43" cy="26" rx="8" ry="9" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M34 25C33 13 53 13 52 25C50 20 46 19 43 19C39 19 36 21 34 25Z" fill="#8B5A3C" stroke="#2B2D42" strokeWidth="2" />
    <circle cx="40" cy="27" r="1.3" fill="#2B2D42" /><circle cx="46" cy="27" r="1.3" fill="#2B2D42" />
    <path d="M40.5 31C42 32.5 44 32.5 45.5 31" stroke="#2B2D42" strokeWidth="1.5" />
    <rect x="5" y="46" width="54" height="13" rx="3" fill="#D98B4A" stroke="#2B2D42" strokeWidth="2.2" />
    <rect x="5" y="46" width="54" height="4.5" rx="2" fill="#F2B56B" stroke="#2B2D42" strokeWidth="2.2" />
  </svg>
);

export const IconClasses: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size} strokeLinejoin="round" strokeLinecap="round">
    <rect x="24" y="5" width="36" height="28" rx="2.5" fill="#FFFFFF" stroke="#2B2D42" strokeWidth="2.2" />
    <rect x="38" y="24" width="5" height="6" fill="#F59E0B" stroke="#2B2D42" strokeWidth="1.5" />
    <rect x="45" y="19" width="5" height="11" fill="#EF4444" stroke="#2B2D42" strokeWidth="1.5" />
    <rect x="52" y="13" width="5" height="17" fill="#22C55E" stroke="#2B2D42" strokeWidth="1.5" />
    <path d="M28 20L36 14L42 16L55 8" stroke="#2B2D42" strokeWidth="1.8" />
    <rect x="5" y="22" width="15" height="19" rx="4" fill="#EF6B7A" stroke="#2B2D42" strokeWidth="2.2" />
    <circle cx="12.5" cy="13" r="6" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M6.5 12C7 6 18 6 18.5 12C16 10 9 10 6.5 12Z" fill="#7A4A2B" stroke="#2B2D42" strokeWidth="1.6" />
    <path d="M19 27L30 21" stroke="#2B2D42" strokeWidth="6" />
    <path d="M19 27L30 21" stroke="#FFD9BC" strokeWidth="3" />
    <rect x="6" y="41" width="6" height="16" rx="2" fill="#F6C177" stroke="#2B2D42" strokeWidth="2.2" />
    <rect x="13" y="41" width="6" height="16" rx="2" fill="#F6C177" stroke="#2B2D42" strokeWidth="2.2" />
    <circle cx="32" cy="46" r="4" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="1.8" /><path d="M26 56a6 6 0 0 1 12 0Z" fill="#38BDF8" stroke="#2B2D42" strokeWidth="1.8" />
    <circle cx="43" cy="46" r="4" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="1.8" /><path d="M37 56a6 6 0 0 1 12 0Z" fill="#FBBF24" stroke="#2B2D42" strokeWidth="1.8" />
    <circle cx="54" cy="46" r="4" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="1.8" /><path d="M48 56a6 6 0 0 1 12 0Z" fill="#34D399" stroke="#2B2D42" strokeWidth="1.8" />
  </svg>
);

export const IconBatches: React.FC<IconProps> = ({ className = 'w-12 h-12', size }) => (
  <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} width={size} height={size} strokeLinejoin="round" strokeLinecap="round">
    <path d="M32 24V30M24 40L28 36M40 40L36 36" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M23 27C23 18 27 16 32 16C37 16 41 18 41 27Z" fill="#F59E0B" stroke="#2B2D42" strokeWidth="2" />
    <circle cx="32" cy="10" r="5.5" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2" />
    <path d="M26.5 9C27 3 37 3 37.5 9C34 7 30 7 26.5 9Z" fill="#3B2A20" stroke="#2B2D42" strokeWidth="1.5" />
    <path d="M4 60C4 51 8 49 13 49C18 49 22 51 22 60Z" fill="#EF4444" stroke="#2B2D42" strokeWidth="2" />
    <circle cx="13" cy="43" r="5.5" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2" />
    <path d="M7.5 42C8 36 18 36 18.5 42C15 40 11 40 7.5 42Z" fill="#7A4A2B" stroke="#2B2D42" strokeWidth="1.5" />
    <path d="M42 60C42 51 46 49 51 49C56 49 60 51 60 60Z" fill="#3B82F6" stroke="#2B2D42" strokeWidth="2" />
    <circle cx="51" cy="43" r="5.5" fill="#FFD9BC" stroke="#2B2D42" strokeWidth="2" />
    <path d="M45.5 42C46 36 56 36 56.5 42C53 40 49 40 45.5 42Z" fill="#3B2A20" stroke="#2B2D42" strokeWidth="1.5" />
    <circle cx="32" cy="35" r="6.5" fill="#22C55E" stroke="#2B2D42" strokeWidth="2.2" />
    <path d="M28.7 35.2L31 37.5L35.5 32.8" stroke="#FFFFFF" strokeWidth="2.2" />
  </svg>
);


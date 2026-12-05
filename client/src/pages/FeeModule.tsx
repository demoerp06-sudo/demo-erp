import React from 'react';
import { CreditCard } from 'lucide-react';

export const FeeModule: React.FC = () => {
  return (
    <div className="space-y-6 max-w-5xl mx-auto select-none">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-[#ded9cf]">
        <div>
          <h1 className="text-lg font-bold text-slate-900 font-heading flex items-center gap-2">
            <CreditCard className="w-5 h-5 text-blue-600" />
            <span>Academic Fee & Receipts Portal</span>
          </h1>
          <p className="text-xs text-slate-500">
            Tuition fee breakdown, installment schedules, online receipts, and payment status.
          </p>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-[#ded8cb] p-10 text-center space-y-2">
        <CreditCard className="w-10 h-10 text-slate-400 mx-auto" />
        <p className="text-sm font-bold text-slate-800">No fee records available</p>
        <p className="text-xs text-slate-500 max-w-md mx-auto">
          Tuition fee schedules and payment receipts will appear here once synced with the accounts database.
        </p>
      </div>
    </div>
  );
};
export default FeeModule;

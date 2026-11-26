import React from 'react';

// same API address the rest of SIRMV uses (a separate backend in production, /api in development)
const API = import.meta.env.VITE_API_URL
  ? (import.meta.env.VITE_API_URL.endsWith('/api') ? import.meta.env.VITE_API_URL : `${import.meta.env.VITE_API_URL.replace(/\/$/, '')}/api`)
  : '/api';

/** Paper Studio (questions, tests, 8-set papers) running inside SIRMV. Same origin, so it uses the SIRMV login. */
export function PaperStudioFrame() {
  return (
    <iframe
      title="Paper Studio"
      src={`/paper-studio/index.html?api=${encodeURIComponent(API)}`}
      className="w-full block"
      style={{ height: 'calc(100vh - 150px)', minHeight: 600, border: 0, background: 'transparent' }}
    />
  );
}

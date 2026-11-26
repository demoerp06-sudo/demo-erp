import React from 'react';

/** Paper Studio (questions, tests, 8-set papers) running inside SIRMV. Same origin, so it uses the SIRMV login. */
export function PaperStudioFrame() {
  return (
    <iframe
      title="Paper Studio"
      src="/paper-studio/index.html"
      className="w-full block"
      style={{ height: 'calc(100vh - 150px)', minHeight: 600, border: 0, background: 'transparent' }}
    />
  );
}

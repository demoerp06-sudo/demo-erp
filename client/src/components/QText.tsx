import React from 'react';

/** Plain text exactly as before; "![label](/api/ocr-questions/image/…)" markers (from OCR-imported questions) render as images. */
const IMG = /!\[([^\]]*)\]\((\/api\/ocr-questions\/image\/[\w-]+)\)/g;

export function QText({ text }: { text: string }) {
  if (!text || !text.includes('![')) return <>{text}</>;
  const out: React.ReactNode[] = [];
  let last = 0, m: RegExpExecArray | null, k = 0;
  IMG.lastIndex = 0;
  while ((m = IMG.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(<img key={k++} src={m[2]} alt={m[1]} loading="lazy" className="block my-1 max-h-56 max-w-full rounded border border-slate-200 bg-white" />);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return <>{out}</>;
}

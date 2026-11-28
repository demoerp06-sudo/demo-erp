// Turns Mathpix Markdown into text that is easy to edit: simple inline maths such as $v$, $x^2$, $\alpha$ or $5 \times 3$
// becomes plain text (v, x², α, 5 × 3). Anything that needs real LaTeX (fractions, roots, sums ...) stays as $...$.

const GREEK: Record<string, string> = {
  alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', varepsilon: 'ε', zeta: 'ζ', eta: 'η', theta: 'θ', iota: 'ι', kappa: 'κ',
  lambda: 'λ', mu: 'μ', nu: 'ν', xi: 'ξ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ', varphi: 'φ', chi: 'χ', psi: 'ψ', omega: 'ω',
  Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Psi: 'Ψ', Omega: 'Ω',
  times: '×', cdot: '·', pm: '±', mp: '∓', leq: '≤', le: '≤', geq: '≥', ge: '≥', neq: '≠', ne: '≠', approx: '≈', infty: '∞',
  circ: '°', degree: '°', rightarrow: '→', to: '→', leftarrow: '←', div: '÷', propto: '∝', ldots: '…', dots: '…', angle: '∠', parallel: '∥', perp: '⊥',
};
const SUP: Record<string, string> = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '+': '⁺', '-': '⁻', n: 'ⁿ' };
const SUB: Record<string, string> = { '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉', '+': '₊', '-': '₋' };

const script = (s: string, map: Record<string, string>): string | null => {
  let out = '';
  for (const ch of s) { if (!map[ch]) return null; out += map[ch]; }
  return out;
};

/** The plain-text form of one inline formula, or null if it really needs LaTeX. */
export function simplifyInline(src: string): string | null {
  let s = src.trim();
  s = s.replace(/\\(?:text|mathrm|mathit|operatorname)\s*\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\[,;:!]/g, ' ').replace(/\\ /g, ' ');
  s = s.replace(/\\\^\\circ|\^\s*\{?\\circ\}?/g, '°');
  s = s.replace(/\^\s*\{([0-9+\-n]+)\}|\^\s*([0-9+\-n])/g, (m, a, b) => script(a ?? b, SUP) ?? m);
  s = s.replace(/_\s*\{([0-9+\-]+)\}|_\s*([0-9])/g, (m, a, b) => script(a ?? b, SUB) ?? m);
  s = s.replace(/\\([A-Za-z]+)/g, (m, n) => (GREEK[n] !== undefined ? GREEK[n] : m));
  s = s.replace(/\s+/g, ' ').trim();
  return /[\\^_{}]/.test(s) ? null : s;
}

/** Replace every simple $...$ in the text; $$...$$ blocks and complex formulas are left as they are. */
export function plainMath(text: string): string {
  return text.replace(/(?<!\$)\$(?!\$)([^$\n]+?)\$(?!\$)/g, (whole, inner) => simplifyInline(inner) ?? whole);
}


export interface FigureBox { x: number; y: number; w: number; h: number }

/**
 * Where the diagrams are in the picture Mathpix read, in reading order (top to bottom, left to right within a row).
 * Taken from Mathpix's line data (type "diagram") and from the crop links it puts in the text.
 */
export function figureBoxes(data: any): FigureBox[] {
  const boxes: FigureBox[] = [];
  const add = (x: number, y: number, w: number, h: number) => {
    if (![x, y, w, h].every(Number.isFinite) || w < 24 || h < 24) return;
    const b = { x: Math.max(0, Math.round(x)), y: Math.max(0, Math.round(y)), w: Math.round(w), h: Math.round(h) };
    const same = boxes.some((o) => {                                  // the same diagram reported twice
      const ix = Math.max(0, Math.min(o.x + o.w, b.x + b.w) - Math.max(o.x, b.x)), iy = Math.max(0, Math.min(o.y + o.h, b.y + b.h) - Math.max(o.y, b.y));
      return ix * iy > 0.5 * Math.min(o.w * o.h, b.w * b.h);
    });
    if (!same) boxes.push(b);
  };
  for (const ln of Array.isArray(data?.line_data) ? data.line_data : []) {
    if (!['diagram', 'figure', 'image', 'chart'].includes(String(ln?.type)) || !Array.isArray(ln.cnt) || !ln.cnt.length) continue;
    const xs = ln.cnt.map((p: number[]) => p[0]), ys = ln.cnt.map((p: number[]) => p[1]);
    add(Math.min(...xs), Math.min(...ys), Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  }
  for (const m of String(data?.text || '').matchAll(/!\[[^\]]*\]\(([^)]*)\)/g)) {
    const q = new URLSearchParams(m[1].split('?')[1] || '');
    add(Number(q.get('top_left_x')), Number(q.get('top_left_y')), Number(q.get('width')), Number(q.get('height')));
  }
  // reading order: rows by vertical overlap, then left to right
  boxes.sort((a, b) => a.y - b.y);
  const rows: FigureBox[][] = [];
  for (const b of boxes) {
    const row = rows.find((r) => {
      const top = Math.min(...r.map((o) => o.y)), bottom = Math.max(...r.map((o) => o.y + o.h));
      return Math.min(bottom, b.y + b.h) - Math.max(top, b.y) > 0.5 * Math.min(b.h, bottom - top);
    });
    if (row) row.push(b); else rows.push([b]);
  }
  return rows.flatMap((r) => r.sort((a, b) => a.x - b.x));
}

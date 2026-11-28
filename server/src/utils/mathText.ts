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

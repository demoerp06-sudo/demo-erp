// The crop window, laid out like the reference video:
//   top    - the page with a crop box, then a large preview of the crop
//   bottom - "Converted text" (editable LaTeX) on the left, rendered preview on the right,
//            "Select image" + Convert, then Cancel and the send buttons.
// Reading is done offline by the server (GLM-OCR); no API key.

import { renderMath } from "./render.js";
import { icon } from "./icons.js";
import { need } from "./lazy.js";

let state = null;

const BUTTONS = {
  question: [["question", "Question", "green"], ["question_options", "Question & Options", "blue"]],
  option: [["image", "Option Image", "blue"], ["text", "Option", "blue"]],
  solution: [["image", "Solution Image", "blue"], ["solution", "Solution", "blue"]],
};

function el(html) {
  const d = document.createElement("div");
  d.innerHTML = html.trim();
  return d.firstChild;
}

/**
 * Open the crop window.
 * target: "question" | "option" | "solution"
 * onResult({ kind: "text"|"image", mode, data, image }) is called for the button pressed.
 */
export function openCropModal(target, onResult) {
  close();
  const m = el(`
    <div class="cm-backdrop">
      <div class="cm" role="dialog" aria-label="Crop and convert">
        <div class="cm-top">
          <div class="cm-stage"><div class="cm-hint">Choose a page image or PDF below, or paste a screenshot (Ctrl+V).<br>Then drag a box over the part you want.</div></div>
          <div class="cm-pdfnav" hidden><button data-a="prev">‹ Page</button><span class="cm-page"></span><button data-a="next">Page ›</button></div>
          <div class="cm-preview" hidden></div>
        </div>
        <div class="cm-bottom">
          <div class="cm-left">
            <label class="cm-lab">Converted Text</label>
            <textarea class="cm-text" rows="7"></textarea>
            <label class="cm-lab">Select Image <span class="req">*</span></label>
            <div class="cm-row">
              <label class="filebox"><b>Choose File</b><span class="fname">No file chosen</span><input type="file" class="cm-file" accept="image/*,application/pdf" hidden></label>
              <button class="btn btn-blue cm-convert">${icon("refresh", 15)} Convert</button>
            </div>
            <div class="cm-status"></div>
          </div>
          <div class="cm-right"><div class="cm-render"></div></div>
        </div>
        <div class="cm-actions">
          <button class="btn btn-grey" data-a="cancel">Cancel</button>
          <span class="cm-spacer"></span>
          ${BUTTONS[target].map(([mode, label, color]) => `<button class="btn btn-${color}" data-send="${mode}">${label}</button>`).join("")}
        </div>
      </div>
    </div>`);
  document.body.appendChild(m);
  state = { m, target, onResult, cropper: null, pdf: null, page: 1, lastMode: null, raw: null };

  const text = m.querySelector(".cm-text"), render = m.querySelector(".cm-render");
  text.addEventListener("input", () => renderMath(render, text.value));
  m.querySelector(".cm-file").onchange = (e) => {
    m.querySelector(".fname").textContent = e.target.files[0]?.name || "No file chosen";
    loadFile(e.target.files[0]);
  };
  m.querySelector(".cm-convert").onclick = () => convert(target === "solution" ? "solution" : target === "option" ? "question" : "question_options");
  m.querySelector('[data-a="cancel"]').onclick = close;
  m.querySelector('[data-a="prev"]').onclick = () => { if (state.pdf && state.page > 1) { state.page--; showPdf(); } };
  m.querySelector('[data-a="next"]').onclick = () => { if (state.pdf && state.page < state.pdf.numPages) { state.page++; showPdf(); } };
  m.querySelectorAll("[data-send]").forEach((b) => (b.onclick = () => send(b.dataset.send)));
  m.addEventListener("click", (e) => { if (e.target === m) close(); });
  document.addEventListener("paste", onPaste);
  document.addEventListener("keydown", onKey);
}

function onPaste(e) {
  const item = [...(e.clipboardData?.items || [])].find((i) => i.type.startsWith("image/"));
  if (item && state) loadFile(item.getAsFile());
}
function onKey(e) { if (e.key === "Escape") close(); }

export function close() {
  if (!state) return;
  if (state.m.classList.contains("cp-backdrop")) {
    document.documentElement.classList.remove("cp-open");
    try { window.parent.__psInnerClose = null; } catch (e) { /* none */ }
    if (saved !== null) { const y = saved; saved = null; requestAnimationFrame(() => scrollNow(y)); }
  }
  state.cropper?.destroy();
  state.m.remove();
  document.removeEventListener("paste", onPaste);
  document.removeEventListener("keydown", onKey);
  state = null;
}

function status(msg, kind = "") {
  const s = state.m.querySelector(".cm-status");
  s.textContent = msg;
  s.className = "cm-status " + kind;
}

async function loadFile(file) {
  if (!file) return;
  status("");
  if (file.type === "application/pdf") {
    status("Loading the PDF reader…");
    await need.pdf();
    status("");
    state.pdf = await window.pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
    state.page = 1;
    state.m.querySelector(".cm-pdfnav").hidden = false;
    await showPdf();
  } else {
    state.pdf = null;
    state.m.querySelector(".cm-pdfnav").hidden = true;
    showImage(URL.createObjectURL(file));
  }
}

async function showPdf() {
  const p = await state.pdf.getPage(state.page);
  const vp = p.getViewport({ scale: 2.5 });          // ~250 dpi: crisp crops for the reader
  const c = document.createElement("canvas");
  c.width = vp.width; c.height = vp.height;
  await p.render({ canvasContext: c.getContext("2d"), viewport: vp }).promise;
  state.m.querySelector(".cm-page").textContent = `Page ${state.page} / ${state.pdf.numPages}`;
  showImage(c.toDataURL("image/png"));
}

async function showImage(src) {
  await need.cropper();
  if (!state) return;
  state.cropper?.destroy();
  const stage = state.m.querySelector(".cm-stage");
  stage.innerHTML = `<img alt="Page">`;
  const img = stage.querySelector("img");
  img.onload = () => {
    state.cropper = new window.Cropper(img, {
      viewMode: 1, autoCropArea: 0.4, background: false, zoomable: true,
      crop: debounce(preview, 120),
    });
  };
  img.src = src;
}

export function cropUrl() {
  const c = state?.cropper?.getCroppedCanvas({ maxWidth: 3000, maxHeight: 3000, fillColor: "#fff", imageSmoothingQuality: "high" });
  return c && c.width > 4 && c.height > 4 ? c.toDataURL("image/png") : null;
}

function preview() {
  if (!state) return;
  const url = cropUrl(), pv = state.m.querySelector(".cm-preview");
  pv.hidden = !url;
  if (url) pv.innerHTML = `<img src="${url}" alt="Crop preview">`;
}

function debounce(fn, ms) { let t; return () => { clearTimeout(t); t = setTimeout(fn, ms); }; }

async function convert(mode) {
  const image = cropUrl();
  if (!image) return status("Choose an image and drag a box over the text first.", "err");
  const btn = state.m.querySelector(".cm-convert");
  btn.disabled = true;
  const t0 = Date.now();
  const tick = setInterval(() => (btn.innerHTML = `${icon("refresh", 15)} Converting… ${Math.round((Date.now() - t0) / 1000)}s`), 500);
  status("Reading the image… this takes a few seconds.");
  try {
    const r = await fetch("/api/convert", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ image, mode: "question_options" }),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || `Error ${r.status}`);
    if (!state) return;
    state.raw = data;
    state.sent = image;
    state.figures = Array.isArray(data.figures) ? data.figures : [];
    const t = state.m.querySelector(".cm-text");
    t.value = data.raw;
    renderMath(state.m.querySelector(".cm-render"), t.value);
    status("Done. Check the text, edit if needed, then press a button below.", "ok");
    state.afterConvert?.(data.raw);
  } catch (e) {
    if (state) status(e.message, "err");
  } finally {
    clearInterval(tick);
    if (state) { btn.disabled = false; btn.innerHTML = `${icon("refresh", 15)} Convert`; }
  }
}

async function send(mode) {
  if (mode === "image") {
    const image = cropUrl();
    if (!image) return status("Drag a box over the diagram first.", "err");
    state.onResult({ kind: "image", image });
    return close();
  }
  const text = state.m.querySelector(".cm-text").value.trim();
  if (!text) return status("Convert the crop first, or type the text in the box.", "err");
  let data;
  if (mode === "question_options") {
    // split the (possibly edited) text into stem + options on the server's rules
    data = splitOptions(text);
    if (data.options.length !== 4) {
      return status("Couldn't find 4 options marked (a)-(d) or (1)-(4). Fix the text or use Question.", "err");
    }
  } else if (mode === "solution") data = { solution: text };
  else data = { question: text, text };
  state.onResult({ kind: "text", mode, data });
  close();
}

// Same rule as the server: the last run of four markers in order, (a)-(d) or (1)-(4).
export function splitOptions(text) {
  const re = /(?:(?<=\s)|^)(?:\(\s*([a-dA-D1-4])\s*\)|([a-dA-D1-4])\s*[.)])\s+/g;
  const marks = [...text.matchAll(re)].map((m) => ({ s: m.index, e: m.index + m[0].length, l: (m[1] || m[2]).toLowerCase() }));
  for (const seq of ["abcd", "1234"]) {
    let chosen = null;
    marks.forEach((m, i) => {
      if (m.l !== seq[0]) return;
      const run = [m];
      for (const n of marks.slice(i + 1)) if (run.length < 4 && n.l === seq[run.length]) run.push(n);
      if (run.length === 4) chosen = run;
    });
    if (chosen) {
      return {
        question: text.slice(0, chosen[0].s).trim(),
        options: chosen.map((m, j) => text.slice(m.e, j < 3 ? chosen[j + 1].s : text.length).trim()),
      };
    }
  }
  return { question: text, options: [] };
}

/**
 * Split converted text into question, 4 options, correct answer (1-4) and solution.
 * Recognises "Answer: (b)" / "Ans. 2" and "Solution:" lines; the options use splitOptions().
 */
export function parseConverted(raw) {
  let t = String(raw || "").trim(), solution = "", answer = "";
  const sm = t.match(/(?:^|\n)\s*(?:solution|sol)\s*[.:)\-\u2013]\s*/i);
  if (sm) { solution = t.slice(sm.index + sm[0].length).trim(); t = t.slice(0, sm.index).trim(); }
  const ar = /(?:^|\n)[ \t]*(?:correct\s+answer|correct\s+option|answer|ans)[ \t]*[.:)\-\u2013]?[ \t]*\(?[ \t]*([a-d1-4])[ \t]*\)?[ \t]*(?=\n|$)/i;
  for (const part of ["t", "solution"]) {
    const src = part === "t" ? t : solution, am = src.match(ar);
    if (am && !answer) {
      answer = "abcd".includes(am[1].toLowerCase()) && isNaN(am[1]) ? String("abcd".indexOf(am[1].toLowerCase()) + 1) : am[1];
      const cut = (src.slice(0, am.index) + src.slice(am.index + am[0].length)).trim();
      if (part === "t") t = cut; else solution = cut;
    }
  }
  const sp = splitOptions(t);
  return { question: sp.question, options: [0, 1, 2, 3].map((k) => sp.options[k] || ""), answer, solution };
}

/**
 * Full-page "Question & Options Image": pick an image or PDF at the top, the page with a crop box on
 * one side and the crop on the other, then the converted text split into question, options,
 * correct answer and solution below. onResult({ mode: "question"|"all", data }).
 */
const drafts = {};           // what was typed on the convert page, kept when you go back
let saved = null;          // where the page was scrolled before the convert page opened

// the element that scrolls the whole screen (SIRMV's main area when embedded, else the window)
function scroller() {
  try {
    let n = window.frameElement && window.frameElement.parentElement;
    while (n && n !== window.parent.document.body) {
      const o = window.parent.getComputedStyle(n).overflowY;
      if ((o === "auto" || o === "scroll") && n.scrollHeight > n.clientHeight) return n;
      n = n.parentElement;
    }
  } catch (e) { /* none */ }
  return null;
}
function scrollNow(top) {
  const sc = scroller();
  if (sc) sc.scrollTo({ top, behavior: "instant" }); else window.scrollTo({ top, behavior: "instant" });
}
function scrollPos() { const sc = scroller(); return sc ? sc.scrollTop : window.scrollY; }
function leave() { close(); }

export function openConvertPage(onResult, target = "question") {
  close();
  const simple = target !== "question";
  const label = { question: "Question", option: "Option", solution: "Solution" }[target];
  const BTN = {
    question: `<button class="btn btn-green" data-send="question">Question</button><button class="btn btn-blue" data-send="all">Insert Question, Options, Answer &amp; Solution</button>`,
    option: `<button class="btn btn-blue" data-send="image">Option Image</button><button class="btn btn-blue" data-send="text">Option</button>`,
    solution: `<button class="btn btn-blue" data-send="image">Solution Image</button><button class="btn btn-blue" data-send="solution">Solution</button>`,
  }[target];
  const m = el(`
    <div class="cp-backdrop">
      <div class="cp${simple ? " cp-simple" : ""}" role="dialog" aria-label="Question & Options Image">
        <div class="cp-head"><b>${simple ? "Crop &amp; convert · " + label : "Question &amp; Options Image"}</b></div>
        <div class="cp-pick">
          <label class="cm-lab">Select Image <span class="req">*</span></label>
          <div class="cm-row">
            <label class="filebox"><b>Choose File</b><span class="fname">No file chosen</span><input type="file" class="cm-file" accept="image/*,application/pdf" hidden></label>
            <button class="btn btn-blue cm-convert">${icon("refresh", 15)} Convert</button>
            <span class="cm-status"></span>
          </div>
        </div>
        <div class="cp-two">
          <div class="cp-pane">
            <div class="cm-lab">Page</div>
            <div class="cm-stage"><div class="cm-hint">Choose an image or PDF above, or paste a screenshot (Ctrl+V).<br>Then drag a box over the part you want.</div></div>
            <div class="cm-pdfnav" hidden><button data-a="prev">‹ Page</button><span class="cm-page"></span><button data-a="next">Page ›</button></div>
          </div>
          <div class="cp-pane">
            <div class="cm-lab">Cropped image</div>
            <div class="cm-preview" hidden></div>
            <div class="cp-empty">The part you select appears here.</div>
          </div>
        </div>
        <div class="cp-fields">
          <div class="cp-f cp-wide"><label class="cm-lab">Converted Text</label><textarea class="cm-text" rows="5"></textarea><div class="cm-render" hidden></div><button class="btn btn-sm cp-split" type="button">Split into fields</button></div>
          <div class="cp-f cp-wide"><label class="cm-lab">Question</label><textarea data-f="question" rows="3"></textarea><div class="qf-render" data-r="question"></div><div class="cp-imgs" data-i="question"></div><button class="btn btn-sm cp-useimg" data-for="question" type="button">Use crop as image</button></div>
          ${[1, 2, 3, 4].map((n) => `<div class="cp-f"><label class="cm-lab">Option ${n}</label><textarea data-f="o${n}" rows="2"></textarea><div class="qf-render" data-r="o${n}"></div><div class="cp-imgs" data-i="o${n}"></div><button class="btn btn-sm cp-useimg" data-for="o${n}" type="button">Use crop as image</button></div>`).join("")}
          <div class="cp-f"><label class="cm-lab">Correct answer</label><select data-f="answer"><option value="">Not set</option>${[1, 2, 3, 4].map((n) => `<option value="${n}">Option ${n}</option>`).join("")}</select></div>
          <div class="cp-f cp-wide"><label class="cm-lab">Solution</label><textarea data-f="solution" rows="3"></textarea><div class="qf-render" data-r="solution"></div><div class="cp-imgs" data-i="solution"></div><button class="btn btn-sm cp-useimg" data-for="solution" type="button">Use crop as image</button></div>
        </div>
        <div class="cm-actions">
          <button class="btn btn-grey" data-a="cancel">Cancel</button>
          <span class="cm-spacer"></span>
          ${BTN}
        </div>
      </div>
    </div>`);
  // opens in place of the form (not as a layer on top), so the whole screen scrolls as one page
  saved = scrollPos();
  document.documentElement.classList.add("cp-open");
  (document.getElementById("main") || document.body).appendChild(m);
  try { const fe = window.frameElement; if (fe) { const t = fe.getBoundingClientRect().top; if (t < 0) scrollNow(scrollPos() + t - 90); } else window.scrollTo(0, 0); } catch (e) { /* none */ }
  state = { m, target, onResult, cropper: null, pdf: null, page: 1, lastMode: null, raw: null };
  const f = (n) => m.querySelector(`[data-f="${n}"]`), r = (n) => m.querySelector(`[data-r="${n}"]`);
  const names = ["question", "o1", "o2", "o3", "o4", "solution"];
  const raw = m.querySelector(".cm-text");
  // images picked for a field: the box you dragged on the page is added as that field's image
  const imgs = Object.fromEntries(names.map((n) => [n, []]));
  const drawImgs = (n) => {
    const box = m.querySelector(`.cp-imgs[data-i="${n}"]`);
    box.innerHTML = "";
    imgs[n].forEach((src, i) => {
      const c = document.createElement("div");
      c.className = "cp-img";
      c.innerHTML = `<img alt="" src="${src}"><button type="button" class="btn btn-sm">Remove</button>`;
      c.querySelector("button").onclick = () => { imgs[n].splice(i, 1); drawImgs(n); };
      box.appendChild(c);
    });
  };
  m.querySelectorAll(".cp-useimg").forEach((b) => (b.onclick = () => {
    const url = cropUrl();
    if (!url) return status("Drag a box over the picture first, then press this.", "err");
    imgs[b.dataset.for].push(url); drawImgs(b.dataset.for); status("");
  }));
  names.forEach((n) => f(n).addEventListener("input", () => renderMath(r(n), f(n).value)));
  const split = () => {
    const d = parseConverted(raw.value);
    f("question").value = d.question;
    d.options.forEach((t, k) => (f("o" + (k + 1)).value = t));
    f("answer").value = d.answer;
    f("solution").value = d.solution;
    names.forEach((n) => renderMath(r(n), f(n).value));
  };
  // diagrams found by the reader are cut out of the picture and put on the right field:
  // options with no text get them in order (the last ones), anything before that belongs to the question
  const autoFigures = async () => {
    const figs = state.figures || [];
    if (!figs.length || !state.sent) return;
    const img = new Image();
    await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = state.sent; }).catch(() => {});
    if (!img.naturalWidth) return;
    const cut = (b) => {
      const pad = 6, x = Math.max(0, b.x - pad), y = Math.max(0, b.y - pad);
      const w = Math.min(img.naturalWidth - x, b.w + 2 * pad), h = Math.min(img.naturalHeight - y, b.h + 2 * pad);
      const c = document.createElement("canvas"); c.width = w; c.height = h;
      const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.drawImage(img, x, y, w, h, 0, 0, w, h);
      return c.toDataURL("image/png");
    };
    const empty = [1, 2, 3, 4].filter((n) => /^\s*(\[figure\]\s*)*$/.test(f("o" + n).value));
    const toOptions = Math.min(empty.length, figs.length);
    const urls = figs.map(cut);
    names.forEach((n) => { imgs[n] = []; });
    const forOptions = empty.length >= figs.length ? empty.slice(0, figs.length) : empty;
    const optionFigs = urls.slice(urls.length - toOptions);
    forOptions.slice(0, toOptions).forEach((n, i) => { imgs["o" + n].push(optionFigs[i]); f("o" + n).value = ""; });
    urls.slice(0, urls.length - toOptions).forEach((u) => imgs.question.push(u));
    f("question").value = f("question").value.replace(/\[figure\]/g, "").trim();
    names.forEach((n) => drawImgs(n));
    status(`Done. ${urls.length} diagram${urls.length > 1 ? "s were" : " was"} added as image${urls.length > 1 ? "s" : ""}. Check them.`, "ok");
  };
  state.afterConvert = (rawText) => { split(); autoFigures(); };
  // text typed here is kept if you go back and open the page again
  const draft = drafts[target];
  if (draft) {
    raw.value = draft.raw;
    if (draft.imgs) names.forEach((n) => { imgs[n] = draft.imgs[n] || []; drawImgs(n); });
    [...names, "answer"].forEach((n) => (f(n).value = draft.f[n] || ""));
    names.forEach((n) => renderMath(r(n), f(n).value));
  }
  const keep = () => { drafts[target] = { imgs: structuredClone(imgs), raw: raw.value, f: Object.fromEntries([...names, "answer"].map((n) => [n, f(n).value])) }; };
  // the page header's back arrow closes this page and returns to the tab that was open
  try { window.parent.__psInnerClose = () => { keep(); close(); }; } catch (e) { /* none */ }
  m.querySelector(".cp-split").onclick = split;
  m.querySelector(".cm-file").onchange = (e) => {
    m.querySelector(".fname").textContent = e.target.files[0]?.name || "No file chosen";
    loadFile(e.target.files[0]);
  };
  m.querySelector(".cm-convert").onclick = () => convert("question_options");
  m.querySelectorAll('[data-a="cancel"]').forEach((b) => (b.onclick = () => { keep(); leave(); }));
  m.querySelector('[data-a="prev"]').onclick = () => { if (state.pdf && state.page > 1) { state.page--; showPdf(); } };
  m.querySelector('[data-a="next"]').onclick = () => { if (state.pdf && state.page < state.pdf.numPages) { state.page++; showPdf(); } };
  m.querySelectorAll("[data-send]").forEach((b) => (b.onclick = () => {
    const mode = b.dataset.send;
    if (mode === "image") {
      const image = cropUrl();
      if (!image) return status("Drag a box over the part you want first.", "err");
      drafts[target] = null; onResult({ kind: "image", image }); return leaveAfter();
    }
    if (simple) {
      const t = raw.value.trim();
      if (!t) return status("Convert an image first, or type the text.", "err");
      drafts[target] = null; onResult({ kind: "text", mode, data: mode === "solution" ? { solution: t } : { text: t } }); return leaveAfter();
    }
    const question = f("question").value.trim();
    if (!question && !imgs.question.length) return status("Convert an image first, or type the question.", "err");
    const txt = (n) => { const v = f(n).value.trim(); return imgs[n].length ? v.replace(/\[figure\]/g, "").trim() : v; };
    const data = {
      question: txt("question"), options: [1, 2, 3, 4].map((n) => txt("o" + n)), answer: f("answer").value, solution: txt("solution"),
      images: { question: imgs.question, options: [1, 2, 3, 4].map((n) => imgs["o" + n]), solution: imgs.solution },
    };
    drafts[target] = null; onResult({ kind: "text", mode, data }); leaveAfter();
  }));
  function leaveAfter() { close(); }
  document.addEventListener("paste", onPaste);
  document.addEventListener("keydown", onKey);
}

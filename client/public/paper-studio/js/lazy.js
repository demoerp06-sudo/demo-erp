// Heavy libraries (PDF reader, crop box, Excel writer) are fetched only when first needed,
// so Questions and Tests open without downloading them.
const CDN = "https://cdnjs.cloudflare.com/ajax/libs/";
const cache = {};
function script(src) {
  return (cache[src] ||= new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = () => { delete cache[src]; fail(new Error("Could not load " + src)); };
    document.head.appendChild(s);
  }));
}
function css(href) {
  if (cache[href]) return;
  cache[href] = 1;
  const l = document.createElement("link"); l.rel = "stylesheet"; l.href = href; document.head.appendChild(l);
}
export const need = {
  cropper: async () => { if (window.Cropper) return; css(CDN + "cropperjs/1.6.2/cropper.min.css"); await script(CDN + "cropperjs/1.6.2/cropper.min.js"); },
  pdf: async () => {
    if (window.pdfjsLib) return;
    await script(CDN + "pdf.js/3.11.174/pdf.min.js");
    window.pdfjsLib.GlobalWorkerOptions.workerSrc = CDN + "pdf.js/3.11.174/pdf.worker.min.js";
  },
  excel: () => script(CDN + "exceljs/4.4.0/exceljs.min.js"),
  // start the downloads in the background once the page is idle, so the first Convert is quick too
  warm: () => (window.requestIdleCallback || setTimeout)(() => { need.cropper().catch(() => {}); }, { timeout: 4000 }),
};

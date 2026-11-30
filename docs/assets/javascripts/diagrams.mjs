// The diagrams of the documentation: written in D2, in `d2` code blocks, and drawn in the
// browser by D2.js, in its sketch mode and in the color scheme of the site.
//
// A `d2` block reaches the page as `<pre class="d2"><code>…</code></pre>` (the custom fence of
// `pymdownx.superfences` in `zensical.toml`). It is replaced with the SVG D2 draws, its source
// kept on the drawing, so that the diagrams are drawn again when the reader switches the
// color scheme. A reader without JavaScript sees the source, which reads as text.
//
// D2.js runs the D2 engine, compiled to WebAssembly, in a web worker: it is started on the
// first page that has a diagram, and kept for the pages the instant navigation shows next.
import { D2 } from "https://esm.sh/@d2lang/d2@0.2.0";

// The options of every drawing: the sketch mode, the ELK layout, a small margin.
const OPTIONS = { sketch: true, layout: "elk", pad: 16, noXMLTag: true };

// The size a diagram is drawn at, of its own: its text then about that of the page.
const SCALE = 0.85;

// The width below which a diagram is no longer shrunk, but scrolled.
const READABLE = "36rem";

// The theme of D2 for each color scheme of the site: Neutral default, and Dark Mauve.
const THEMES = { default: 0, slate: 200 };

let d2;
let queue = Promise.resolve();

function theme() {
  const scheme = document.body.getAttribute("data-md-color-scheme");
  return THEMES[scheme] ?? THEMES.default;
}

async function draw() {
  const blocks = document.querySelectorAll("pre.d2, div.d2");
  if (blocks.length === 0) {
    return;
  }
  d2 ??= new D2();
  const themeID = theme();
  for (const block of blocks) {
    const source = block.dataset.source ?? block.textContent;
    try {
      const svg = await d2.renderSVG(source, { ...OPTIONS, themeID });
      const drawing = document.createElement("div");
      drawing.className = "d2";
      drawing.dataset.source = source;
      drawing.innerHTML = svg;
      // Drawn at `SCALE` of its own size, never stretched to the column: shrunk to the column
      // when wider, but never below `READABLE`, past which it scrolls sideways.
      const drawn = drawing.querySelector("svg");
      const width = drawn?.viewBox.baseVal.width;
      if (drawn && width) {
        const shown = Math.round(width * SCALE);
        drawn.style.width = `${shown}px`;
        drawn.style.minWidth = `min(${shown}px, ${READABLE})`;
      }
      block.replaceWith(drawing);
    } catch (error) {
      // The source stays on the page, as text.
      console.error("d2: cannot draw a diagram", error);
    }
  }
}

// One drawing at a time: a page and a change of scheme may ask at once.
function schedule() {
  queue = queue.then(draw);
}

// Every page of the instant navigation, and every change of the color scheme.
if (window.document$) {
  window.document$.subscribe(schedule);
} else {
  schedule();
}
new MutationObserver(schedule).observe(document.body, {
  attributes: true,
  attributeFilter: ["data-md-color-scheme"],
});

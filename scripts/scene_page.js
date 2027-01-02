/*
 * Runs inside a copy of a HyperFrames composition: scripts/scene.py puts it there. It walks the
 * timeline and answers with one console message, `[wf-scene] {json}`:
 *   every     seconds between the moments it looked at
 *   texts     pieces of big text that were on screen
 *   boxed     the ones that were always behind a box or a picture
 *   covered   [{word, text, drawing, shape, file, marked, seconds, visible, from, to}]: text under an SVG drawing
 *   unseen    [{text, drawing, file, marked, from, to}]: text always behind a drawing that fills the frame
 *   repeated  [{id, file, tag, count, equal, painted}]: ids that several elements of a composition have
 *   sounds    [{id, file, group, off, ramp}]: its data-audio-group, if the mix leaves it out, if its speed changes
 * `hyperframes check` already finds text under boxes, pictures and videos; it ignores SVG shapes.
 */
(() => {
  const LOOK_EVERY = 0.1; // seconds
  const MAX_LOOKS = 600;
  const PATIENCE = 60000; // ms for all the looks: a slow page gets fewer
  const MIN_LETTER = 39 / 1080; // of the frame width: captions and titles, not small print
  const SOLID = 0.5; // opacity from which a thing hides what is under it
  const ROWS = [0.28, 0.39, 0.5, 0.61, 0.72]; // of the line height: where letters have ink
  const ROWS_HIDDEN = 3; // in a row; a strikethrough hides fewer
  const GONE = 0.9; // of a text behind other things: it is not on screen at that moment
  const CURTAIN = 0.9; // of the frame painted by one drawing: the next scene, or a transition
  const SEEN = 0.3; // seconds: nobody reads what is on screen for less
  const GRID = { columns: 6, rows: 10 }; // points of the frame where a curtain is looked for
  const PIXELS = 64; // side of the small copy of a picture where its holes are looked for
  const MAX_REPORTED = 60;
  const SHAPES = "path,circle,ellipse,rect,polygon,polyline,line,text,use";
  const PICTURES = /^(img|image|canvas)$/i;
  const ON_PURPOSE = "[data-layout-allow-occlusion],[data-layout-ignore]"; // of HyperFrames
  const ONLY = "data-wf-only"; // the part of a shape, fill or stroke, that elementsFromPoint finds
  const REACHABLE = `*{pointer-events:auto!important}${ // it skips what has pointer-events: none
    ["fill", "stroke"].map((part) => `[${ONLY}=${part}]{pointer-events:${part}!important}`).join("")}`;

  const answer = (data) => console.warn("[wf-scene] " + JSON.stringify(data));
  const mapOf = (map, key, make) => map.get(key) ?? map.set(key, make()).get(key);
  const sum = (items, key) => items.reduce((total, item) => total + item[key], 0);
  const round = (value) => Math.round(value * 10) / 10;
  const textOf = (el) => [...(el.innerText || el.textContent).trim().replace(/\s+/g, " ")].slice(0, 60).join("");

  // ------------------------------------------------------------------------- names for the report

  /** The id in the source: HyperFrames renames some of a mounted composition, `<composition>--<id>`. */
  function idOf(el) {
    const prefix = `${el.closest("[data-composition-id]")?.dataset.compositionId}--`;
    return el.id.startsWith(prefix) ? el.id.slice(prefix.length) : el.id;
  }

  const fileOf = (el) => el.closest("[data-composition-file]")?.dataset.compositionFile || "index.html";

  function selector(el) {
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && parts.length < 4; e = e.parentElement) {
      if (e.id) return ["#" + idOf(e), ...parts].join(" > ");
      const name = (e.getAttribute("class") || "").trim().split(/\s+/)[0];
      parts.unshift(e.tagName.toLowerCase() + (name ? "." + name : ""));
    }
    return parts.join(" > ");
  }

  // ------------------------------------------------------------------ what hides what is under it

  const COLORS = /\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^()]*\)/g;

  /** Of a colour as the browser writes it: `rgba(1, 2, 3, 0.5)`, `oklch(0.7 0.1 200 / 0.5)`. */
  function alpha(color) {
    if (color === "none" || color === "transparent") return 0;
    const match = /^rgba\(.*,\s*([\d.e-]+)\)$|\/\s*([\d.e-]+)\s*\)$/.exec(color.trim());
    return match ? parseFloat(match[1] ?? match[2]) : 1;
  }

  /** The element that a style uses, as in `url("#sky")`, and the one that another element repeats. */
  const usedIn = (style) => document.getElementById(/url\(["']?#([^"')]+)/.exec(style)?.[1] ?? "");
  const repeatedBy = (el) => document.getElementById((el.href?.baseVal || "").slice(1));

  /** The colours of a gradient: its own ones or, when it has none, the ones of the gradient that it repeats. */
  function stopsOf(gradient, tries = 5) {
    const own = [...gradient.querySelectorAll("stop")];
    const other = own.length || !tries ? null : repeatedBy(gradient);
    return other ? stopsOf(other, tries - 1) : own;
  }

  /** Opacity of a fill or a stroke; of a gradient, the one of its most transparent colour. */
  function paint(value, opacity) {
    if (!value || value === "none") return 0;
    if (!value.includes("url(")) return alpha(value) * parseFloat(opacity);
    const source = usedIn(value);
    if (!source || source.tagName.toLowerCase() === "pattern") return 0;
    const stops = stopsOf(source).map((stop) => {
      const style = getComputedStyle(stop);
      return alpha(style.stopColor) * parseFloat(style.stopOpacity);
    });
    return stops.length ? parseFloat(opacity) * Math.min(...stops) : 0;
  }

  /** Opacity of the fill and of the stroke of a shape; of a `<use>`, the one of the strongest shape that it repeats. */
  function inks(shape) {
    const style = getComputedStyle(shape);
    if (shape.tagName.toLowerCase() !== "use") {
      return [paint(style.fill, style.fillOpacity), paint(style.stroke, style.strokeOpacity)];
    }
    const source = repeatedBy(shape);
    const parts = source ? [source, ...source.querySelectorAll("*")] : [];
    const shapes = parts.filter((e) => e.matches(SHAPES) && e.tagName !== "use");
    const most = shapes.map((e) => Math.max(...inks(e)) * parseFloat(getComputedStyle(e).opacity));
    return Array(2).fill(most.length ? Math.max(...most) : 1);
  }

  function background(style) {
    const image = style.backgroundImage;
    const colors = (image.match(COLORS) || []).map(alpha);
    return Math.max(alpha(style.backgroundColor), image === "none" ? 0 : image.includes("url(") ? 1 : Math.min(1, ...colors));
  }

  function opacityOf(el) {
    let total = 1;
    for (let e = el; e && e.nodeType === 1 && total > 0.01; e = e.parentElement) total *= parseFloat(getComputedStyle(e).opacity);
    return total;
  }

  /** A filter that paints noise instead of what it is put on: the grain of a film. */
  function isGrain(filter) {
    const steps = [...(usedIn(filter)?.children ?? [])];
    return steps[0]?.tagName.toLowerCase() === "feturbulence" && !steps.some((step) => /\sin2?="Source/.test(step.outerHTML));
  }

  /** What only tints (a blend mode), has holes (a mask) or is grain lets the text be seen. */
  function seeThrough(el) {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const style = getComputedStyle(e);
      if (style.mixBlendMode !== "normal" || /url|gradient/.test(`${style.maskImage} ${style.mask}`)) return true;
      if (isGrain(style.filter)) return true;
    }
    return false;
  }

  function strength(el) {
    const isShape = el instanceof SVGElement && el.matches(SHAPES);
    const amount = PICTURES.test(el.tagName) || el.tagName === "VIDEO" ? 1
      : isShape ? Math.max(...inks(el)) : background(getComputedStyle(el));
    return amount && !seeThrough(el) ? amount * opacityOf(el) : 0;
  }

  /** The part of a shape that hides what is under it, when its fill does and its stroke does not, or the other way. */
  function solidPart(shape) {
    const [fill, stroke] = inks(shape).map((ink) => ink * opacityOf(shape) >= SOLID);
    return fill === stroke ? "" : fill ? "fill" : "stroke";
  }

  /** Opacity of each pixel in a small copy of a picture; nothing when it cannot be read, and then it counts as solid. */
  function pixelsOf(picture) {
    try {
      const pen = new OffscreenCanvas(PIXELS, PIXELS).getContext("2d", { willReadFrequently: true });
      pen.drawImage(picture, 0, 0, PIXELS, PIXELS);
      return pen.getImageData(0, 0, PIXELS, PIXELS).data.filter((_, i) => i % 4 === 3);
    } catch {
      return [];
    }
  }

  const stills = new Map(); // pixels of the pictures that do not change

  /** The drawing that a shape belongs to: its outermost `<svg>`, or the part that is marked as on purpose. */
  function drawingOf(shape) {
    const marked = shape.closest(ON_PURPOSE);
    if (marked) return marked;
    let svg = shape.ownerSVGElement || shape;
    while (svg.ownerSVGElement) svg = svg.ownerSVGElement;
    return svg;
  }

  /** What is solid at one moment of the film, worked out once for each thing. */
  function freeze(frame) {
    const known = new Map();
    const parts = new Map();
    const canvases = new Map();
    const curtains = new Map();
    let grid = null;

    const isPainted = (picture, x, y) => {
      const box = picture.getBoundingClientRect();
      const pixels = mapOf(picture.tagName === "CANVAS" ? canvases : stills, picture, () => pixelsOf(picture));
      const at = (from, size) => Math.min(PIXELS - 1, Math.max(0, Math.floor((from / size) * PIXELS)));
      return (pixels[at(y - box.top, box.height) * PIXELS + at(x - box.left, box.width)] ?? 255) >= 255 * SOLID;
    };
    /** Is the solid part of a shape at a point of the frame? The browser answers, also for what a camera turns in 3D. */
    const isInked = (shape, x, y) => {
      const part = mapOf(parts, shape, () => solidPart(shape));
      if (!part) return true;
      shape.setAttribute(ONLY, part);
      const there = document.elementsFromPoint(x, y).includes(shape);
      shape.removeAttribute(ONLY);
      return there;
    };
    const isSolid = (el, x, y) => mapOf(known, el, () => strength(el)) >= SOLID
      && (PICTURES.test(el.tagName) ? isPainted(el, x, y) : !(el instanceof SVGElement) || isInked(el, x, y));

    /** Does a drawing fill the frame? By what it paints there: its box may be empty, or go out of the frame. */
    const isCurtain = (drawing) => mapOf(curtains, drawing, () => {
      grid ??= Array.from({ length: GRID.columns * GRID.rows }, (_, i) => {
        const x = frame.left + (((i % GRID.columns) + 0.5) / GRID.columns) * frame.width;
        const y = frame.top + ((Math.floor(i / GRID.columns) + 0.5) / GRID.rows) * frame.height;
        return { x, y, stack: document.elementsFromPoint(x, y) };
      });
      const painted = ({ x, y, stack }) =>
        stack.some((e) => e instanceof SVGElement && drawingOf(e) === drawing && isSolid(e, x, y));
      return grid.filter(painted).length >= CURTAIN * grid.length;
    });
    return { isSolid, isCurtain };
  }

  // --------------------------------------------------------------------------- text on the screen

  function textElements() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const found = new Map();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement;
      // Letters inside a drawing belong to the drawing.
      if (!node.data.trim() || !el || el instanceof SVGElement) continue;
      if (el.closest("script,style,noscript,template," + ON_PURPOSE)) continue;
      mapOf(found, el, () => []).push(node);
    }
    return found;
  }

  /** The line or title that a word belongs to: captions are often one element per word. */
  function blockOf(el, height) {
    let block = el;
    for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
      const h = e.getBoundingClientRect().height;
      if (h < 0.8 * height || h > 3.6 * height || e.querySelector("svg,img,video,canvas")) break;
      block = e;
    }
    return block;
  }

  function linesOf(nodes, frame) {
    const range = document.createRange();
    return nodes.flatMap((node) => {
      range.selectNodeContents(node);
      return [...range.getClientRects()].filter((r) => r.width > 2 && r.height > 2
        && r.right > frame.left && r.left < frame.right && r.bottom > frame.top && r.top < frame.bottom);
    });
  }

  /** Big text on screen now, by block: Map(block → [{el, lines, letter, key}]). */
  function visibleText(frame) {
    const blocks = new Map();
    for (const [el, nodes] of textElements()) {
      if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const lines = linesOf(nodes, frame);
      const height = Math.max(0, ...lines.map((r) => r.height));
      const letter = height / 1.2;
      if (letter < MIN_LETTER * frame.width || opacityOf(el) < SOLID) continue;
      // An element that changes its words has another text; a counter has not.
      const key = nodes.map((node) => node.data).join(" ").replace(/\d[\d.,:]*/g, "0");
      mapOf(blocks, blockOf(el, height), () => []).push({ el, lines, letter, key });
    }
    return blocks;
  }

  // ---------------------------------------------------------------------------------- one moment

  /** What is over a text at a point: null when the text is not there. */
  function over(text, block, x, y, moment, frame) {
    const inside = x >= frame.left && x <= frame.right && y >= frame.top && y <= frame.bottom;
    const stack = inside ? document.elementsFromPoint(x, y) : [];
    const own = stack.indexOf(text.el);
    if (own < 0) return null;
    const found = { boxed: false, curtain: null, drawing: null, shape: null };
    for (const e of stack.slice(0, own).reverse()) { // from the text up
      if (block.contains(e) || !moment.isSolid(e, x, y)) continue;
      if (e instanceof SVGElement) {
        const drawing = drawingOf(e);
        const marked = drawing.matches(ON_PURPOSE);
        if (!found.drawing || (found.drawing.matches(ON_PURPOSE) && !marked)) Object.assign(found, { drawing, shape: e });
        if (moment.isCurtain(drawing) && (!found.curtain || !marked)) found.curtain = drawing;
      } else if (!e.closest(ON_PURPOSE)) found.boxed = true;
    }
    return found;
  }

  /** One text at one moment: points looked at, points behind a box or a curtain, and the drawings over it. */
  function look(text, block, moment, frame) {
    const seen = { text, points: 0, hidden: 0, curtain: null, drawings: new Map() };
    const drawing = (at) => (at && !at.boxed ? at.drawing : null);
    for (const line of text.lines) {
      const columns = Math.min(16, Math.max(1, Math.round((2 * line.width) / text.letter)));
      for (let c = 0; c < columns; c++) {
        const x = line.left + ((c + 0.5) / columns) * line.width;
        const column = ROWS.map((row) => over(text, block, x, line.top + row * line.height, moment, frame));
        for (const at of column.filter(Boolean)) {
          seen.points++;
          if (at.boxed || at.curtain) seen.hidden++;
          seen.curtain ||= at.curtain;
        }
        for (let r = 0; r + ROWS_HIDDEN <= ROWS.length; r++) {
          const rows = column.slice(r, r + ROWS_HIDDEN);
          const first = drawing(rows[0]);
          if (!first || rows.some((at) => drawing(at) !== first)) continue;
          const shapes = mapOf(seen.drawings, first, () => new Map());
          for (const { shape } of rows) shapes.set(shape, (shapes.get(shape) || 0) + 1);
        }
      }
    }
    return seen;
  }

  // -------------------------------------------------------------------------------- the whole film

  /** The texts of one moment, by block, and what is over them. */
  function lookAt(player, t, frame) {
    player.renderSeek(t);
    const moment = freeze(frame);
    return [...visibleText(frame)].map(([block, texts]) => (
      [block, texts.map((text) => look(text, block, moment, frame)).filter((view) => view.points)]));
  }

  /** Seconds between looks. */
  function pace(player, frame) {
    const duration = player.getDuration();
    const start = performance.now();
    for (const part of [0.2, 0.5, 0.8]) lookAt(player, part * duration, frame);
    const affordable = PATIENCE / Math.max(1, (performance.now() - start) / 3);
    return duration / Math.max(1, Math.round(Math.min(duration / LOOK_EVERY, MAX_LOOKS, affordable)));
  }

  /** Every big text of the film: its time on screen, the part of it in sight, and the time under each drawing. */
  function watch(player, frame, step) {
    const cards = new Map();
    for (let t = step / 2; t < player.getDuration(); t += step) {
      for (const [block, views] of lookAt(player, t, frame)) {
        const gone = sum(views, "hidden") > GONE * sum(views, "points");
        const curtain = gone ? views.find((view) => view.curtain)?.curtain : null;
        for (const { text, drawings } of views) {
          const card = mapOf(mapOf(cards, text.el, () => new Map()), text.key, () => ({
            el: text.el, word: textOf(text.el), text: textOf(block), onScreen: 0, visible: 0, curtain: null, from: t,
            drawings: new Map(),
          }));
          card.onScreen += step;
          card.visible += gone ? 0 : step;
          card.curtain ||= curtain;
          card.to = t;
          for (const [drawing, shapes] of gone ? [] : drawings) {
            const entry = mapOf(card.drawings, drawing, () => (
              { word: textOf(text.el), text: textOf(block), seconds: 0, from: t, shapes: new Map() }));
            entry.seconds += step;
            entry.to = t;
            for (const [shape, hits] of shapes) entry.shapes.set(shape, (entry.shapes.get(shape) || 0) + hits);
          }
        }
      }
    }
    return [...cards.values()].flatMap((texts) => [...texts.values()]);
  }

  const nameOf = (drawing) => ({ drawing: selector(drawing), file: fileOf(drawing), marked: drawing.matches(ON_PURPOSE) });

  function report(cards, step) {
    const span = ({ from, to }) => ({ from: round(from - step / 2), to: round(to + step / 2) });
    // A text that changes colour under a wipe is two: the one in sight speaks for the other.
    const hasTwin = ({ word, from, to }) =>
      cards.some((other) => other.word === word && other.visible >= SEEN && other.from <= to && other.to >= from);
    const neverSeen = cards.filter((card) => card.onScreen >= SEEN && card.visible < SEEN && !hasTwin(card));
    const unseen = neverSeen.filter((card) => card.curtain).map((card) => (
      { text: card.text, ...nameOf(card.curtain), ...span(card) }));
    const boxed = new Set(neverSeen.filter((card) => !card.curtain).map((card) => card.text));
    const covered = cards.flatMap((card) => [...card.drawings].map(([drawing, under]) => ({
      word: under.word, text: under.text, ...nameOf(drawing), ...span(under), visible: round(card.visible),
      seconds: round(under.seconds), shape: selector([...under.shapes].sort((a, b) => b[1] - a[1])[0][0]),
    })));
    const worst = (a, b) => a.marked - b.marked || b.seconds * a.visible - a.seconds * b.visible; // by its part of the time
    return {
      texts: new Set(cards.map((card) => card.el)).size, boxed: [...boxed].slice(0, MAX_REPORTED),
      covered: covered.sort(worst).slice(0, MAX_REPORTED),
      unseen: unseen.sort((a, b) => a.marked - b.marked).slice(0, MAX_REPORTED),
    };
  }

  // ---------------------------------------------------------------------------------- repeated ids

  /** Ids that the page paints with: fill="url(#sky)", href="#sky". */
  function paintedIds() {
    const found = new Set();
    for (const el of document.querySelectorAll("svg, svg *, [style*='url(']")) {
      for (const { name, value } of el.attributes) {
        if (name.startsWith("data-")) continue;
        for (const [, id] of value.matchAll(/url\(["']?#([^"')]+)/g)) found.add(id);
        if (/^(xlink:)?href$/.test(name) && value.startsWith("#")) found.add(value.slice(1));
      }
    }
    return found;
  }

  /** Ids that several elements of one composition have. */
  function repeatedIds() {
    const compositions = new Map();
    for (const el of document.querySelectorAll("[id]")) {
      const ids = mapOf(compositions, el.closest("[data-composition-id]"), () => new Map());
      mapOf(ids, el.id, () => []).push(el);
    }
    const painted = paintedIds();
    const source = (el) => el.outerHTML.replace(/\sdata-hf-[\w-]+="[^"]*"/g, "");
    return [...compositions.values()].flatMap((ids) => [...ids]).filter(([, copies]) => copies.length > 1)
      .slice(0, MAX_REPORTED).map(([id, [first, ...others]]) => ({
        id: idOf(first), file: fileOf(first), tag: first.tagName, count: others.length + 1,
        equal: others.every((other) => source(other) === source(first)), painted: painted.has(id),
      }));
  }

  // ---------------------------------------------------------------------------------------- sounds

  const sounds = () => [...document.querySelectorAll("audio[id], video[id]")].map((el) => ({
    id: el.id, file: decodeURIComponent(new URL(el.src, document.baseURI).pathname).slice(1),
    group: el.dataset.audioGroup || "", off: !!el.closest("[data-hidden]") || (el.tagName === "VIDEO" && el.muted),
    ramp: /"target"\s*:\s*"rate"/.test(el.dataset.automation || ""),
  }));

  function inspect(player) {
    const root = document.querySelector("[data-composition-id]") || document.body;
    const before = player.getTime ? player.getTime() : 0;
    const reachable = document.createElement("style");
    reachable.textContent = REACHABLE;
    document.head.appendChild(reachable);
    try {
      const frame = root.getBoundingClientRect();
      const every = pace(player, frame);
      answer({ every: round(every), ...report(watch(player, frame, every), every), repeated: repeatedIds(), sounds: sounds() });
    } finally {
      reachable.remove();
      player.renderSeek(before);
    }
  }

  (function wait(tries) {
    const player = window.__player;
    if (window.__renderReady && player && player.renderSeek && player.getDuration) {
      try {
        inspect(player);
      } catch (error) {
        answer({ error: String((error && error.stack) || error).slice(0, 600) });
      }
    } else if (tries > 0) setTimeout(wait, 10, tries - 1);
    else answer({ error: "the composition was not ready after 30 s" });
  })(3000);
})();

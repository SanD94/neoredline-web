const fold = (text) => text.replace(/[‘’]/g, "'").replace(/[“”]/g, '"');
const normalize = (text) => fold(text).replace(/\s+/g, " ").trim();
const chapters = [...document.querySelectorAll(".chapter > .chapter-content")];
const notes = [...document.querySelectorAll(".active-comments > .comment")];
const preview = document.querySelector("#comment-preview");
let hideTimer;
let previewMark;

function showPreview(mark, matches) {
  clearTimeout(hideTimer);
  if (previewMark === mark) return;
  if (previewMark) hidePreview();
  previewMark = mark;
  preview.replaceChildren(...matches.flatMap(({ note }) => {
    const heading = document.createElement("div");
    heading.className = "comment-preview-heading";
    heading.append(note.querySelector("strong").cloneNode(true), note.querySelector(".resolve-comment").cloneNode(true));
    return [heading, note.querySelector(".comment-body").cloneNode(true)];
  }));
  preview.showPopover({ source: mark });
  positionPreview(mark.getBoundingClientRect());
}

function positionPreview(rect) {
  const left = Math.max(8, Math.min(rect.left, document.documentElement.clientWidth - preview.offsetWidth - 8));
  const top = rect.bottom + preview.offsetHeight + 8 <= window.innerHeight
    ? rect.bottom + 4 : Math.max(8, rect.top - preview.offsetHeight - 4);
  preview.style.left = `${left}px`;
  preview.style.top = `${top}px`;
}

function hidePreview() {
  clearTimeout(hideTimer);
  previewMark = null;
  preview.hidePopover?.();
}

function previewHasFocus() {
  return document.activeElement === previewMark || preview.contains(document.activeElement);
}

function queueHide() {
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => {
    if (!previewHasFocus() && !preview.matches(":hover")) hidePreview();
  }, 160);
}

preview.addEventListener("pointerenter", () => clearTimeout(hideTimer));
preview.addEventListener("pointerleave", queueHide);
preview.addEventListener("focusout", queueHide);
window.addEventListener("scroll", () => {
  if (!previewMark) return;
  const rect = previewMark.getBoundingClientRect();
  if (previewHasFocus() && rect.bottom > 0 && rect.top < window.innerHeight) positionPreview(rect);
  else hidePreview();
}, { passive: true });
window.addEventListener("resize", hidePreview);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && previewMark) {
    if (preview.contains(document.activeElement)) previewMark.focus({ preventScroll: true });
    hidePreview();
  }
});
document.addEventListener("pointerdown", (event) => {
  if (!event.target.closest(".comment-mark, #comment-preview")) hidePreview();
});

function indexChapter(element) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const nodes = [];
  let raw = "";
  while (walker.nextNode()) {
    nodes.push({ node: walker.currentNode, offset: raw.length });
    raw += walker.currentNode.data;
  }
  // Keep a map back to DOM offsets when rendered whitespace is collapsed.
  const offsets = [];
  let text = "";
  for (const match of raw.matchAll(/\S+|\s+/g)) {
    const word = match[0];
    if (/^\s/.test(word)) {
      text += " ";
      offsets.push(match.index);
    } else {
      text += fold(word);
      for (let i = 0; i < word.length; i++) offsets.push(match.index + i);
    }
  }
  return { element, nodes, offsets, text, matches: [] };
}

function highlightComments() {
  if (!notes.some((note) => note.querySelector("blockquote"))) return;
  const indexed = chapters.map(indexChapter);
  notes.forEach((note, index) => {
    const quote = normalize(note.querySelector("blockquote")?.textContent ?? "");
    if (!quote) return;
    const { chapter, before, after } = note.dataset;
    const hits = [];
    for (const entry of indexed) {
      if (chapter && entry.element.dataset.chapter !== chapter) continue;
      for (let start = entry.text.indexOf(quote); start !== -1; start = entry.text.indexOf(quote, start + 1)) {
        const end = start + quote.length;
        const contextual = entry.text.slice(0, start).trimEnd().endsWith(before)
          && entry.text.slice(end).trimStart().startsWith(after);
        hits.push({ entry, start, end, contextual });
      }
    }
    const candidates = hits.length > 1 && (before || after) ? hits.filter((hit) => hit.contextual) : hits;
    if (candidates.length !== 1) {
      note.querySelector(".comment-unplaced").hidden = false;
      return;
    }
    const { entry, start, end } = candidates[0];
    note.id = `comment-note-${index + 1}`;
    entry.matches.push({
      note, id: `comment-anchor-${index + 1}`, first: true,
      start: entry.offsets[start], end: entry.offsets[end - 1] + 1,
    });
  });

  for (const { nodes, matches } of indexed) {
    if (!matches.length) continue;
    for (const { node, offset } of nodes) {
      const end = offset + node.length;
      const touching = matches.filter((match) => match.start < end && match.end > offset);
      if (!touching.length) continue;
      const cuts = new Set([offset, end]);
      for (const match of touching) {
        cuts.add(Math.max(offset, match.start));
        cuts.add(Math.min(end, match.end));
      }
      const edges = [...cuts].sort((a, b) => a - b);
      const replacement = document.createDocumentFragment();
      for (let i = 0; i < edges.length - 1; i++) {
        const start = edges[i];
        const text = node.data.slice(start - offset, edges[i + 1] - offset);
        const covering = touching.filter((match) => match.start <= start && match.end > start);
        if (!covering.length || !text.trim()) {
          replacement.append(text);
          continue;
        }
        const mark = document.createElement("mark");
        mark.className = "comment-mark";
        mark.textContent = text;
        for (const match of covering.filter((item) => item.first)) {
          match.first = false;
          mark.id ||= match.id;
          mark.tabIndex = 0;
          mark.setAttribute("aria-describedby", covering.map((item) => item.note.id).join(" "));
          const jump = match.note.querySelector(".comment-jump");
          jump.href = `#${mark.id}`;
          jump.hidden = false;
          jump.addEventListener("click", () => mark.focus());
        }
        if (preview.showPopover) {
          mark.addEventListener("pointerenter", () => showPreview(mark, covering));
          mark.addEventListener("pointerleave", queueHide);
          mark.addEventListener("focus", () => showPreview(mark, covering));
          mark.addEventListener("blur", queueHide);
        } else {
          mark.title = covering.map(({ note }) =>
            `${note.querySelector("strong").textContent}: ${note.querySelector(".comment-body").textContent}`).join("\n");
        }
        replacement.append(mark);
      }
      node.replaceWith(replacement);
    }
  }
}

highlightComments();

const form = document.querySelector("#new-comment");
const selectionLabel = document.querySelector("#selected-quote");
const clear = form.querySelector(".clear-quote");

function setQuote(chapter, quote, before = "", after = "") {
  for (const [name, value] of Object.entries({ chapter, quote, before, after })) {
    form.elements.namedItem(name).value = value;
  }
  selectionLabel.textContent = quote ? `Selected text: “${quote}”` : "No text selected. This will be a general comment.";
  clear.hidden = !quote;
}

document.addEventListener("selectionchange", () => {
  const selection = window.getSelection();
  if (!selection.rangeCount || selection.isCollapsed) return;
  const range = selection.getRangeAt(0);
  const chapter = chapters.find((element) => element.contains(range.commonAncestorContainer));
  const quote = normalize(range.toString());
  if (!chapter || !quote) return;
  const before = document.createRange();
  before.selectNodeContents(chapter);
  before.setEnd(range.startContainer, range.startOffset);
  const after = document.createRange();
  after.selectNodeContents(chapter);
  after.setStart(range.endContainer, range.endOffset);
  setQuote(chapter.dataset.chapter, quote, normalize(before.toString()).slice(-40), normalize(after.toString()).slice(0, 40));
});

clear.addEventListener("click", () => {
  window.getSelection().removeAllRanges();
  setQuote("", "");
});

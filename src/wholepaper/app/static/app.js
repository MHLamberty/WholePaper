"use strict";
// Text from a PDF is only ever set with textContent, never as markup.
const $ = (id) => document.getElementById(id);
let state = null, sending = 0;

function make(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === "class" ? (e.className = v) : k.startsWith("aria") ? e.setAttribute(k, v) : (e[k] = v);
  e.append(...children.filter((c) => c !== null && c !== ""));
  return e;
}
const many = (n, one, more = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : more}`;

let toastTimer;
function say(text) {
  $("toast").textContent = text;
  $("toast").classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("on"), 4000 + 70 * text.length);
}

async function ask(path, body = {}) {
  let r;
  try {
    r = await fetch(path, { method: "POST", headers: { "X-WholePaper": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw Object.assign(new Error("WholePaper is not running any more."), { status: 0 });
  }
  const answer = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(answer.error || "That did not work."), { status: r.status });
  return answer;
}
const act = (path, body) => ask(path, body).catch((e) => say(e.message));

// Adding papers --------------------------------------------------------------------------------------------------

async function send(files) {
  let sent = 0;
  const left = [];
  sending += files.length;
  for (const { file, folder } of files) {
    try {
      if (!/\.pdf$/i.test(file.name)) throw new Error("it is not a PDF");
      if (!file.size) throw new Error("the file is empty");
      if (file.size > 2 ** 30) throw new Error("it is larger than 1 GB");
      const q = new URLSearchParams({ name: file.name, folder });
      const r = await fetch("api/add?" + q, { method: "POST", headers: { "X-WholePaper": "1", "Content-Type": "application/pdf" }, body: file });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "could not be added");
      sent++;
    } catch (e) {
      left.push(`${file.name} (${e.message})`);
    } finally {
      sending--;
      paintBar();
    }
  }
  if (left.length) say(`Not added: ${left.slice(0, 6).join(", ")}${left.length > 6 ? ` and ${left.length - 6} more` : ""}.`);
  else if (sent > 1) say(`Added ${many(sent, "paper")}.`);
}

async function unfold(entry, folder, out) {
  if (entry.isFile) {
    const file = await new Promise((yes, no) => entry.file(yes, no));
    if (!folder || /\.pdf$/i.test(file.name)) out.push({ file, folder });
  } else if (entry.isDirectory) {
    const reader = entry.createReader();
    for (;;) {                                         // gives at most 100 at a time
      const some = await new Promise((yes, no) => reader.readEntries(yes, no));
      if (!some.length) break;
      for (const e of some) if (!e.name.startsWith(".")) await unfold(e, folder ? `${folder}/${entry.name}` : entry.name, out);
    }
  }
}

let depth = 0;
const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
addEventListener("dragenter", (e) => { if (hasFiles(e)) { e.preventDefault(); depth++; $("drop").hidden = false; } });
addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; $("drop").hidden = true; } });
addEventListener("drop", async (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  depth = 0;
  $("drop").hidden = true;
  const entries = [...e.dataTransfer.items].filter((i) => i.kind === "file").map((i) => i.webkitGetAsEntry?.() || i.getAsFile());
  const out = [];
  try {
    for (const x of entries) x instanceof File ? out.push({ file: x, folder: "" }) : x && (await unfold(x, "", out));
  } catch { say("Part of that folder could not be read."); }
  out.length ? send(out) : say("There is no PDF in there.");
});

async function choose(what) {
  try {
    const r = await ask("api/choose", { what });
    if (!r.cancelled && what === "export") { wrong("export", ""); $("export").value = state.settings.export; }
    if (!r.cancelled && what !== "export") say(r.added ? `Added ${many(r.added, "paper")}.` : "No new PDF was found there.");
  } catch (e) {
    if (e.status !== 501 || what === "export") return say(e.message);
    const input = make("input", { type: "file", accept: ".pdf,application/pdf", multiple: true, webkitdirectory: what === "folder" });
    input.onchange = () => send([...input.files].map((file) => ({ file, folder: (file.webkitRelativePath || "").split("/").slice(0, -1).join("/") })));
    input.click();
  }
}
$("add-files").onclick = () => choose("pdfs");
$("add-folder").onclick = () => choose("folder");

// Choices --------------------------------------------------------------------------------------------------------

const form = $("choices");
form.onsubmit = (e) => e.preventDefault();
function wrong(where, text) {
  $(where + "-error").textContent = text;
  if (where === "export") $("export").setAttribute("aria-invalid", !!text);
}
let saving = Promise.resolve(true);                       // true if the last change was accepted
form.onchange = (e) => {
  const name = e.target.name, box = e.target.type === "checkbox";
  const value = name === "kind" ? [...form.elements.kind].filter((k) => k.checked).map((k) => k.value) : box ? e.target.checked : form.elements[name].value;
  saving = ask("api/settings", { [name === "kind" ? "kinds" : name]: value }).then(() => {
    if (name === "kind" || name === "export") wrong(name === "kind" ? "kinds" : "export", "");
    return true;
  }, (x) => {
    if (name === "kind" || name === "export") wrong(name === "kind" ? "kinds" : "export", x.message);
    else say(x.message);
    if (name !== "export") paintChoices();                 // back to what is stored
    return name !== "export";
  });
};
const LANGUAGES = { en: "English", es: "Spanish", pt: "Portuguese", fr: "French", de: "German", it: "Italian", nl: "Dutch", sv: "Swedish", da: "Danish",
  no: "Norwegian", fi: "Finnish", pl: "Polish", cs: "Czech", hu: "Hungarian", ro: "Romanian", tr: "Turkish", el: "Greek", ru: "Russian", uk: "Ukrainian",
  zh: "Chinese", ja: "Japanese", ko: "Korean", vi: "Vietnamese", id: "Indonesian" };
form.elements.language.append(...Object.entries(LANGUAGES).map(([value, name]) => make("option", { value }, name)));
$("export-pick").onclick = () => choose("export");

function paintChoices() {
  const s = state.settings, on = document.activeElement;
  for (const k of form.elements.kind) k.checked = s.kinds.includes(k.value);
  form.elements.greek.checked = s.greek;
  form.elements.beside.checked = s.beside;
  form.elements.name_by.value = s.name_by;
  form.elements.keep_unverified.checked = s.keep_unverified;
  const language = form.elements.language;
  if (![...language.options].some((o) => o.value === s.language)) language.append(make("option", { value: s.language }, s.language));
  if (on !== language) language.value = s.language;
  if (on !== $("export") && !$("export-error").textContent) $("export").value = s.export;
  $("export").title = $("export").value;
  $("greek-row").hidden = !s.kinds.includes("x4");
}

// The list -------------------------------------------------------------------------------------------------------

const KIND = { standard: "standard", x4: "X4" };
const STATE = { text: "text", pictures: "mostly pictures", whole: "kept whole as a picture" };

function sentence(j) {
  if (j.status === "waiting") return "Ready to convert";
  if (j.status === "queued") return "Waiting for its turn";
  if (j.status === "cancelled") return "Stopped. Nothing was saved.";
  if (j.status === "failed") return j.message;
  if (j.status === "running") {
    if (j.stage === "reading" && j.total) return `Reading page ${Math.min(j.done + 1, j.total)} of ${j.total}`;
    if (j.stage === "writing") return "Writing the EPUB";
    if (j.stage === "checking") return "Comparing the EPUB with the PDF";
    return "Opening the PDF";
  }
  if (j.status === "attention") return Object.values(j.kinds).some((k) => k.path)
    ? "The EPUB does not match the PDF. It was saved with UNVERIFIED in its name. Compare it with the PDF before you rely on it."
    : "The EPUB did not match the PDF, so it was not saved. To get it anyway, tick “Keep EPUBs that fail a check” under More choices and convert again.";
  return "No letters or pictures are missing. Reading order is not checked.";
}

function remarks(j) {
  const out = [], f = j.facts, k = Object.values(j.kinds)[0];
  if (!k) return out;
  for (const [name, r] of Object.entries(j.kinds)) for (const p of r.problems.slice(0, 4)) out.push(`${KIND[name]}: ${p}`);
  const share = k.characters ? Math.floor((100 * k.as_text) / k.characters) : 0;
  out.push(k.characters ? share === 100 ? "All letters are text you can resize." : `${share}% of the letters are text you can resize. The rest are inside pictures.` : "This is a scan, so every page is a picture.");
  const kept = j.strip.filter((p) => p.state === "whole" && p.why !== "scan").length;
  if (kept) out.push(`${many(kept, "page")} kept whole as a picture, because taking ${kept === 1 ? "it" : "them"} apart would have lost something.`);
  if (f.hidden) out.push(`${many(f.hidden, "letter")} left out because the PDF hides ${f.hidden === 1 ? "it" : "them"} from view.`);
  if (!j.authors && !j.given_authors) out.push("No authors were found. You can add them under Title and authors.");
  if (f.unstyled) out.push(`The PDF does not say if about ${many(f.unstyled, "letter")} are bold or italic. They are shown plain.`);
  return out;
}

function strip(j) {
  if (!j.total && !j.strip.length) return null;
  const box = make("div", { class: "strip" }), count = Math.max(j.total, j.strip.length), done = ["done", "attention"].includes(j.status);
  for (let n = 0; n < Math.min(count, 400); n++) {
    const p = j.strip[n], label = p ? `Page ${n + 1}: ${STATE[p.state]}` : `Page ${n + 1}: not read yet`;
    const cell = make(done ? "button" : "span", { class: p ? p.state : "", title: label });
    if (done) { cell.type = "button"; cell.setAttribute("aria-label", `Compare ${label}`); cell.dataset.page = n + 1; cell.dataset.act = "compare"; cell.tabIndex = n ? -1 : 0; }
    box.append(cell);
  }
  if (done) box.setAttribute("role", "group"), box.setAttribute("aria-label", "Pages. Use the arrow keys to move between them.");
  return box;
}
$("list").addEventListener("keydown", (e) => {              // one tab stop for all pages of a paper
  const cell = e.target.closest(".strip button");
  if (!cell) return;
  const all = [...cell.parentElement.children], at = all.indexOf(cell);
  const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: all.length - 1 }[e.key];
  if (to === undefined || !all[to]) return;
  e.preventDefault();
  cell.tabIndex = -1;
  all[to].tabIndex = 0;
  all[to].focus();
});

function key(j) {
  const seen = new Set(j.strip.map((p) => p.state));
  if (!["done", "attention"].includes(j.status) || !seen.size) return null;
  const words = { text: "Text and figures", pictures: "Mostly pictures", whole: "Whole page as a picture" };
  return make("div", { class: "key" }, ...Object.keys(words).filter((k) => seen.has(k)).map((k) => make("span", { class: k }, words[k])));
}

function buttons(j) {
  const add = (act, text, props = {}) => { const b = make("button", { type: "button", ...props }, text); b.dataset.act = act; b.setAttribute("aria-label", `${text}: ${j.given_title || j.title || j.name}`); return b; };
  const saved = Object.entries(j.kinds).filter(([, k]) => k.path), box = make("div", { class: "acts" });
  if (j.status === "done" || j.status === "attention") {
    if (saved.length) box.append(add("compare", "Compare with the PDF"), add("show", "Show in folder"), ...saved.length > 1 ? saved.map(([k]) => add("copy", `Copy ${KIND[k]} EPUB to…`, { value: k })) : [add("copy", "Copy to…")]);
    box.append(add("start", "Convert again"));
  }
  if (j.status === "failed") box.append(j.code === "password" ? add("unlock", "Enter password", { class: "main" }) : add("start", "Try again"));
  if (j.status === "cancelled") box.append(add("start", "Convert"));
  if (j.status === "running") box.append(add("cancel", "Stop"));
  else if (j.status === "queued") box.append(add("cancel", "Do not convert yet"));
  else box.append(add("details", "Title and authors"), add("remove", "Remove", { title: "Remove from this list. Saved EPUBs stay where they are." }));
  return box;
}

const drawn = new Map();
function paintJobs() {
  const list = $("list"), before = list.querySelector(".running")?.dataset.id, ids = new Set(state.jobs.map((j) => j.id));
  for (const [id, d] of drawn) if (!ids.has(id)) { d.node.remove(); drawn.delete(id); }
  for (const j of state.jobs) {
    const now = JSON.stringify(j), old = drawn.get(j.id);
    if (old && old.now === now) continue;
    const names = Object.values(j.kinds).filter((k) => k.path).map((k) => k.path.split(/[\\/]/).pop()).join(" and ");
    const notes = remarks(j);
    const node = make("li", { class: "job " + j.status },
      make("h3", {}, j.given_title || j.title || j.name),
      make("div", { class: "where" }, names ? `From ${j.name}. Saved as ${names} in ${j.saved_to}` : [...j.folder.split(/[\\/]/), (j.given_title || j.title || j.folder) && j.name].filter(Boolean).join(" / ")),
      make("p", { class: "says" }, sentence(j)), strip(j), key(j),
      notes.length ? make("ul", {}, ...notes.map((n) => make("li", {}, n))) : null, buttons(j));
    node.dataset.id = j.id;
    if (old) {                                           // keep the keyboard where it was
      const had = old.node.contains(document.activeElement) ? document.activeElement.dataset : null;
      old.node.replaceWith(node);
      if (had) (node.querySelector(`[data-act="${had.act}"]${had.page ? `[data-page="${had.page}"]` : ""}`) || node.querySelector(".acts button"))?.focus();
    } else list.append(node);
    drawn.set(j.id, { node, now });
    if (j.status === "running" && before !== String(j.id) && !list.contains(document.activeElement)) node.scrollIntoView({ block: "nearest" });
  }
}

function paintBar() {
  if (!state) return;
  const count = (...s) => state.jobs.filter((j) => s.includes(j.status)).length;
  const waiting = count("waiting"), going = count("queued", "running"), bad = count("failed", "attention"), fine = count("done");
  $("empty").hidden = state.jobs.length > 0;
  $("clear").hidden = !fine;
  $("start").disabled = !waiting || state.model.state !== "ready" || sending > 0;
  $("start").textContent = sending ? `Adding ${many(sending, "file")}` : waiting ? `Convert ${many(waiting, "paper")}` : "Convert";
  $("stop").hidden = !going;
  const sum = [going && `${going} to go`, fine && `${fine} finished`, bad && `${bad} ${bad === 1 ? "needs" : "need"} a look`].filter(Boolean).join(", ");
  if ($("sum").textContent !== sum) $("sum").textContent = sum;       // a screen reader says every change
  document.title = going ? `${going} to go – WholePaper` : "WholePaper";
}

$("start").onclick = async () => {
  if (!(await saving)) { say($("export-error").textContent); return $("export").focus(); }
  await act("api/start");
  if ($("start").disabled) $("stop").focus();
};
document.querySelectorAll("dialog .cancel").forEach((b) => { b.onclick = () => b.closest("dialog").close("cancel"); });
$("stop").onclick = () => act("api/cancel");
$("clear").onclick = () => act("api/clear");
$("quit").onclick = () => {
  const going = state.jobs.some((j) => ["running", "queued"].includes(j.status));
  if (!going || confirm("Papers are still being converted. Quit and stop them?")) ask("api/quit").catch(() => {}).finally(() => { ended = true; $("offline").hidden = false; close(); });
};
$("help-open").onclick = () => $("help").showModal();

$("list").onclick = async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const id = Number(b.closest(".job").dataset.id), j = state.jobs.find((x) => x.id === id), url = `api/jobs/${id}/`;
  if (b.dataset.act === "compare") return openCompare(j, Number(b.dataset.page) || 1);
  if (b.dataset.act === "details") return openDetails(j);
  if (b.dataset.act === "unlock") return openUnlock(j);
  if (b.dataset.act === "copy") {
    try { const r = await ask(url + "copy", b.value ? { kind: b.value } : {}); if (r.copied) say(`Copied ${many(r.copied, "EPUB")} to ${r.folder}`); } catch (x) { say(x.message); }
    return;
  }
  const next = b.closest(".job").nextElementSibling || b.closest(".job").previousElementSibling;
  await act(url + b.dataset.act);
  if (b.dataset.act === "remove") (next?.querySelector(".acts button") || $("add-files")).focus();
};

function openDetails(j) {
  const d = $("details");
  $("details-name").value = j.given_title || j.title;
  $("details-authors").value = j.given_authors || j.authors;
  d.returnValue = "";
  d.onclose = async () => {
    if (d.returnValue !== "save") return;
    const done = ["done", "attention"].includes(j.status);
    await act(`api/jobs/${j.id}/${done ? "start" : "edit"}`, { given_title: $("details-name").value, given_authors: $("details-authors").value });
    if (done) say("Converting again with the new title and authors.");
  };
  $("details-save").textContent = ["done", "attention"].includes(j.status) ? "Save and convert again" : "Save";
  d.showModal();
}

function openUnlock(j) {
  const d = $("unlock");
  $("unlock-word").value = d.returnValue = "";
  d.onclose = () => {
    if (d.returnValue === "save") act(`api/jobs/${j.id}/start`, { password: $("unlock-word").value });
    $("unlock-word").value = "";
  };
  d.showModal();
}

// Compare --------------------------------------------------------------------------------------------------------

let look = null;
async function openCompare(j, page) {
  const kinds = Object.keys(j.kinds).filter((k) => j.kinds[k].path);
  if (!kinds.length) return say("There is no EPUB to compare.");
  look = { id: j.id, pages: j.strip.length, page, kinds, kind: kinds[0], parts: {}, where: {} };
  $("compare-title").textContent = j.title || j.name;
  $("compare-of").textContent = `of ${look.pages}`;
  $("compare-page").max = look.pages;
  $("compare-kinds").replaceChildren(...(kinds.length > 1 ? kinds : []).map((k) => {
    const b = make("button", { type: "button", onclick: () => showKind(k) }, k === "x4" ? "X4" : "Standard");
    b.dataset.kind = k;
    return b;
  }));
  $("compare-pdf").hidden = true;
  $("compare").showModal();
  await showKind(kinds[0]);
}

async function showKind(kind) {
  look.kind = kind;
  for (const b of $("compare-kinds").children) b.setAttribute("aria-pressed", b.dataset.kind === kind);
  $("compare-error").textContent = "";
  try {
    if (!look.parts[kind]) {
      const read = async (n) => {
        const r = await fetch(`book/${look.id}/${kind}/OEBPS/${n}`);
        if (!r.ok) throw new Error("gone");
        return new DOMParser().parseFromString(await r.text(), "application/xhtml+xml");
      };
      const opf = await read("book.opf"), nav = await read("nav.xhtml");
      const items = Object.fromEntries([...opf.querySelectorAll("item")].map((i) => [i.id, i.getAttribute("href")]));
      const heads = Object.fromEntries([...nav.querySelectorAll("nav#toc a")].map((a) => [a.getAttribute("href"), a.textContent]));
      let head = "Start";
      look.parts[kind] = [...opf.querySelectorAll("itemref")].map((r) => items[r.getAttribute("idref")]).map((href) => ({ href, head: (head = heads[href] || head) }));
      look.where[kind] = Object.fromEntries([...nav.querySelectorAll("nav#pages a")].map((a) => [Number(a.textContent), a.getAttribute("href")]));
    }
    $("compare-part").replaceChildren(...look.parts[kind].map((p) => make("option", { value: p.href }, p.head)));
    $("compare-epub").className = kind;
    showPage(look.page, true);
  } catch {
    $("compare-error").textContent = "The EPUB cannot be opened. It may have been moved or deleted. Close this and choose Convert again.";
    $("compare-epub").src = "about:blank";
    $("compare-wait").textContent = "";
  }
}

function showPage(n, force) {
  n = Math.max(1, Math.min(look.pages, n || 1));
  const moved = force || n !== look.page;
  look.page = n;
  $("compare-page").value = n;
  $("compare-prev").disabled = n === 1;
  $("compare-next").disabled = n === look.pages;
  if (!moved) return;
  const img = $("compare-pdf"), wait = $("compare-wait");
  img.hidden = true;
  wait.hidden = false;
  wait.textContent = "Drawing the page…";
  img.onload = () => { img.hidden = false; wait.hidden = true; };
  img.onerror = () => { wait.textContent = "This page cannot be shown."; };
  img.alt = `Page ${n} of the PDF`;
  img.src = `api/jobs/${look.id}/pages/${n}`;
  img.parentElement.scrollTop = 0;
  const places = look.where[look.kind];
  let at = n;
  while (at > 1 && !places[at]) at--;                    // a page may add nothing new, such as a blank one
  const href = places[at] || look.parts[look.kind][0].href;
  $("compare-part").value = href.split("#")[0];
  $("compare-epub").src = `book/${look.id}/${look.kind}/OEBPS/${href}`;
}
$("compare-prev").onclick = () => showPage(look.page - 1);
$("compare-next").onclick = () => showPage(look.page + 1);
$("compare-page").onchange = (e) => showPage(Number(e.target.value));
$("compare-part").onchange = (e) => { $("compare-epub").src = `book/${look.id}/${look.kind}/OEBPS/${e.target.value}`; };
for (const side of ["pdf", "epub"]) $("view-" + side).onclick = () => {
  document.querySelector(".sides").className = "sides " + side;
  for (const other of ["pdf", "epub"]) $("view-" + other).setAttribute("aria-pressed", other === side);
};
$("compare-epub").onload = () => {
  const book = $("compare-epub").contentDocument;
  if (!book) return;
  book.addEventListener("keydown", (e) => { if (e.key === "Escape") $("compare").close(); });
  for (const a of book.querySelectorAll('a[href^="http"]')) a.removeAttribute("href");       // the web is out of reach in this view
};
$("compare-close").onclick = () => $("compare").close();
$("compare").onclose = () => { $("compare-epub").src = "about:blank"; $("compare-pdf").removeAttribute("src"); };

// The layout model ------------------------------------------------------------------------------------------------

$("model-get").onclick = () => act("api/model");
function paintModel() {
  const m = state.model, going = m.state === "fetching";
  $("model").hidden = m.state === "ready";
  $("model-title").textContent = going ? "Downloading the page reader" : "One download is needed first";
  $("model-text").textContent = m.message || (going ? `${Math.round(m.done / 1e6)} of ${Math.round(m.total / 1e6)} MB`
    : "WholePaper needs a 171 MB file from Hugging Face to recognise columns, figures and equations. After that it works without the internet, and your papers never leave this computer.");
  $("model-bar").hidden = !going;
  if (going) { $("model-bar").max = m.total || 1; $("model-bar").value = m.done; }
  $("model-get").hidden = going;
  $("model-get").textContent = m.message ? "Try again" : "Download it now";
}

// Staying in step with the program ----------------------------------------------------------------------------------

let ended = false;
function listen() {
  const events = new EventSource("api/events");
  events.onmessage = (e) => {
    state = JSON.parse(e.data);
    $("offline").hidden = true;
    paintModel(); paintChoices(); paintJobs(); paintBar();
  };
  events.onerror = () => { if (events.readyState === EventSource.CLOSED || !ended) $("offline").hidden = false; };
}
listen();

import { ai, canRunAI, MODEL, pickSentences, pickTopic, startAI } from "./chat.js";

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter((k) => k !== null && k !== undefined && k !== false));
  return node;
};
const PLAN = { india: { name: "gratuity", people: "employees" }, us: { name: "pension", people: "members" } };

// ------------------------------------------------------------ the Python worker

let worker, calls = 0;
const waiting = new Map();

function engine(name, ...args) {
  if (!worker) {
    worker = new Worker(new URL("engine-worker.js", import.meta.url), { type: "module" });
    worker.onmessage = ({ data }) => {
      if (data.progress) return void (loaded || ($("busy-text").textContent = data.progress));
      const { ok, no } = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.error) no(Object.assign(new Error(data.error), { expected: data.expected })); else { loaded = true; ok(data.result); }
    };
    worker.onerror = (e) => {
      for (const { no } of waiting.values()) no(new Error(e.message || "The calculator could not be loaded. Check your connection and reload the page."));
      waiting.clear();
      worker = null;
    };
  }
  const id = ++calls;
  return new Promise((ok, no) => { waiting.set(id, { ok, no }); worker.postMessage({ id, name, args }); });
}

let loaded = false;

async function busy(text, job) {
  $("busy-text").textContent = text;
  $("busy-note").textContent = loaded ? "" : "The first visit downloads the calculator, which can take a minute. Later visits are faster.";
  $("busy").hidden = false;
  $("notice").hidden = true;
  try { return await job(); } catch (e) {
    console.error(e);
    $("notice").textContent = e.expected ? e.message : `Something went wrong: ${e.message}`;
    $("notice").hidden = false;
    $("work").hidden = false;
    $("notice").scrollIntoView({ block: "center" });
  } finally { $("busy").hidden = true; }
}

// ------------------------------------------------------------ where we are

const state = { country: null, step: "results", view: {}, results: {}, asked: {}, person: "" };
const view = () => state.view[state.country];

async function open(country) {
  state.country = country;
  $("start").hidden = true;
  for (const b of $("country-switch").children) b.setAttribute("aria-pressed", b.dataset.country === country);
  $("country-switch").hidden = false;
  if (!view()) {
    await busy("Starting the calculator", async () => {
      state.view[country] = await engine("use_sample", country);
      if (state.country === country) $("busy-text").textContent = "Valuing the sample company";
      state.results[country] = await engine("value", country);
    });
    if (!view()) return;
    state.step = "results";
  }
  if (state.country !== country) return;
  $("work").hidden = false;
  $("chat-open").hidden = !$("chat").hidden;
  show(state.step);
  drawChat();
}

function show(step) {
  state.step = step;
  const v = view();
  for (const b of document.querySelectorAll(".steps button")) b.dataset.step === step ? b.setAttribute("aria-current", "step") : b.removeAttribute("aria-current");
  $("open-count").hidden = !v.blocked;
  $("open-count").textContent = `${v.blocked} open`;
  $("notice").hidden = true;
  $("panel").replaceChildren(...{ data: dataStep, check: checkStep, assume: assumeStep, results: resultsStep }[step](v));
  $("main").scrollIntoView();
}

async function valueNow() {
  const c = state.country;
  const r = await busy("Valuing the plan", () => engine("value", c));
  if (!r) return;
  state.results[c] = r;
  show("results");
}

// ------------------------------------------------------------ step 1: data

function dataStep(v) {
  const c = state.country, inputs = {};
  const name = el("input", { id: "entity", maxLength: 80, placeholder: "Your company's name" });
  const form = el("form", { className: "card" },
    el("h2", { textContent: "Use your own files" }),
    el("p", { className: "soft", textContent: `Add all four as CSV files with the same column names as the templates. ${c === "india" ? "This version covers the year from 31 March 2025 to 31 March 2026."
      : "This version covers calendar year 2025, with funding for 2026."}` }),
    el("p", {}, el("b", { textContent: "Your files stay on this device. " }), "They are read inside this page and are gone when you close it."),
    ...Object.entries(v.files).map(([file, label]) => {
      inputs[file] = el("input", { type: "file", accept: ".csv,text/csv", id: "f-" + file });
      return el("div", { className: "file" }, el("label", { htmlFor: "f-" + file, textContent: label }),
        el("button", { type: "button", className: "link small", textContent: "Get template", onclick: async () => save(file.replace(/_\d.*|\.csv$/, "") + "_template.csv", await engine("template", c, file)) }), inputs[file]);
    }),
    el("p", {}, el("label", { htmlFor: "entity", textContent: "Company name for the reports " }), name),
    el("button", { className: "primary", textContent: "Check my files" }));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const files = {};
    for (const [f, i] of Object.entries(inputs)) files[f] = i.files[0] ? await i.files[0].text() : "";
    const got = await busy("Checking your files", () => engine("use_files", c, files, name.value));
    if (!got) return;
    took(got);
    show("check");
  };
  return [
    el("div", { className: "card" }, el("h2", { textContent: v.own_data ? "You are using your own files" : "You are looking at a made-up company" }),
      el("p", { textContent: v.own_data ? `${v.rows.toLocaleString()} records loaded.` : `${v.rows.toLocaleString()} invented ${PLAN[c].people}, with mistakes planted in the records to show how the data check works.` }),
      v.own_data && el("button", { className: "plain", textContent: "Go back to the sample", onclick: () => sample(true) })),
    form];
}

function took(v) {
  state.view[v.country] = v;
  state.results[v.country] = null;
}

async function sample(withDecisions) {
  const c = state.country, v = await busy("Loading the sample", () => engine("use_sample", c, withDecisions));
  if (!v) return;
  took(v);
  withDecisions ? valueNow() : show("check");
}

// ------------------------------------------------------------ step 2: data check

const PLAIN = { dob: "date of birth", doj: "joining date", id: "ID", da: "dearness allowance", hra: "house rent allowance", pf: "PF", bene: "beneficiary" };
const words = (s) => (s = s.split("_").map((w) => PLAIN[w] ?? w).join(" "), s.charAt(0).toUpperCase() + s.slice(1));

function checkStep(v) {
  const serious = v.findings.filter((f) => f.severity === "BLOCK").length;
  const LIMIT = 60, list = el("div", {}, ...v.findings.slice(0, LIMIT).map((f) => finding(v, f)));
  return [
    el("div", { className: "card" },
      el("h2", { textContent: v.blocked ? `${v.blocked} problem${v.blocked > 1 ? "s" : ""} to settle before anything is calculated` : "Nothing is holding up the valuation" }),
      el("p", { textContent: `${v.rows.toLocaleString()} records checked: ${serious} serious problem${serious === 1 ? "" : "s"} and ${v.findings.length - serious} to look at. Each serious one needs a decision from someone who has seen the records.` }),
      ...v.problems.map((p) => el("p", { className: "notice", textContent: words(p) })),
      el("div", { className: "row" },
        !v.blocked && !v.problems.length && el("button", { className: "primary", textContent: state.results[state.country] ? "See the results" : "Run the valuation", onclick: () => state.results[state.country] ? show("results") : valueNow() }),
        !v.own_data && (v.blocked ? el("button", { className: "plain", textContent: "Use the sample's decisions", onclick: () => sample(true) })
          : el("button", { className: "plain", textContent: "Clear the decisions and try it yourself", onclick: () => sample(false) })))),
    v.findings.length > 0 && el("div", { className: "card" }, el("h2", { textContent: "What was found" }), list,
      v.findings.length > LIMIT && el("p", { className: "soft", textContent: `Showing ${LIMIT} of ${v.findings.length}. The rest appear as you settle these. If one mistake repeats, fix the file and upload it again.` }))].filter(Boolean);
}

function finding(v, f) {
  const did = { CORRECT: `Corrected: ${words(f.field)} set to ${f.value}`, EXCLUDE: "Left out of the valuation", ACCEPT: "Accepted as it is" }[f.action];
  const box = el("div", { className: "finding" },
    el("span", { className: "badge " + (f.open ? "open" : f.action ? "done" : "query"), textContent: f.open ? "! Needs a decision" : f.action ? "✓ Settled" : "To look at" }),
    el("b", { textContent: `${f.emp_id}: ${words(f.check)}` }),
    el("p", { textContent: f.detail }),
    did && el("p", { className: "small soft", textContent: `${did}. ${f.reason.replace(/\.$/, "")}. Decided by ${f.decided_by}.` }));
  const start = el("button", { type: "button", className: "link small", textContent: f.action ? "Change this decision" : "Decide" });
  start.onclick = () => { const form = decideForm(v, f); start.replaceWith(form); form.querySelector("select").focus(); };
  box.append(start);
  return box;
}

function decideForm(v, f) {
  const option = (value, textContent, selected) => el("option", { value, textContent, selected });
  const field = (label, node) => el("label", {}, label, node);
  const action = el("select", {}, f.row !== "0" && option("CORRECT", "Correct the record", f.action === "CORRECT"), f.row !== "0" && option("EXCLUDE", "Leave this record out", f.action === "EXCLUDE"),
    option("ACCEPT", "Accept it as it is", f.action === "ACCEPT"), f.action && option("", "Remove the decision"));
  const column = el("select", {}, ...v.columns.map((c) => option(c, words(c), c === f.field)));
  const value = el("input", { value: f.value }), reason = el("input", { value: f.reason, placeholder: "What the records show" }), by = el("input", { value: f.decided_by || state.person });
  const parts = [field("Column", column), field("Right value (dates as 2020-12-31)", value)], who = [field("Reason", reason), field("Decided by", by)];
  const form = el("form", { className: "decide" }, field("What to do", action), ...parts, ...who, el("button", { className: "primary", textContent: "Save" }));
  const sync = () => { parts.forEach((p) => (p.hidden = action.value !== "CORRECT")); who.forEach((p) => (p.hidden = !action.value)); };
  action.onchange = sync;
  sync();
  form.onsubmit = async (e) => {
    e.preventDefault();
    state.person = by.value;
    const fix = action.value === "CORRECT", top = scrollY;
    const got = await busy("Checking again", () => engine("decide", state.country, { row: f.row, emp_id: f.emp_id, check: f.check, action: action.value, field: fix ? column.value : "", value: fix ? value.value : "", reason: reason.value, decided_by: by.value }));
    if (!got) return;
    took(got);
    show("check");
    scrollTo(0, top);
  };
  return form;
}

// ------------------------------------------------------------ step 3: assumptions

function assumeStep(v) {
  const inputs = new Map(), shown = (f, x) => (f.kind === "percent" ? +(x * 100).toFixed(4) : +(+x).toFixed(2));
  const groups = [...new Set(v.fields.map((f) => f.group))];
  const form = el("form", {}, el("div", { className: "card" }, el("h2", { textContent: "Assumptions" }),
    el("p", { textContent: v.own_data ? "These are still the sample's values. Replace them with your own before you rely on any figure." : "Change any of these and value the plan again. The starting values are invented for the sample unless the notes say otherwise." }),
    el("p", { className: "small soft", textContent: "Death rates come from published tables. The Word report lists every assumption used." })),
    ...groups.map((g, i) => el("details", { className: "card", open: i === 0 || v.own_data }, el("summary", { textContent: g }), el("div", { className: "fields" }, ...v.fields.filter((f) => f.group === g).map((f) => {
      const input = el("input", { type: "number", step: "any", required: true, value: shown(f, f.value) });
      const label = el("label", {}, f.label, el("span", { className: "unit" }, input, f.kind === "percent" && "%"), f.note && el("span", { className: "soft", textContent: f.note }));
      const mark = () => label.classList.toggle("changed", +input.value !== shown(f, f.sample));
      input.oninput = mark;
      mark();
      inputs.set(f, input);
      return label;
    })))),
    el("div", { className: "row" }, el("button", { className: "primary", textContent: v.blocked ? "Save" : "Value the plan" }),
      el("button", { type: "button", className: "plain", textContent: "Put the sample's values back", onclick: () => inputs.forEach((i, f) => { i.value = shown(f, f.sample); i.oninput(); }) })));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const values = {};
    inputs.forEach((i, f) => { if (+i.value !== shown(f, f.value)) values[f.id] = f.kind === "percent" ? +i.value / 100 : +i.value; });
    if (Object.keys(values).length) {
      const fields = await busy("Saving", () => engine("set_fields", state.country, values));
      if (!fields) return;
      took({ ...v, fields });
    }
    view().blocked ? show("check") : valueNow();
  };
  return [form];
}

// ------------------------------------------------------------ step 4: results

function resultsStep(v) {
  const r = state.results[state.country];
  if (!r || r.stopped) return [el("div", { className: "card" }, el("h2", { textContent: r ? "The valuation stopped" : v.blocked ? "Settle the data problems first" : "Ready to value" }),
    el("p", { textContent: r?.stopped ?? (v.blocked ? `${v.blocked} record problem${v.blocked > 1 ? "s" : ""} still need a decision. No figure is shown until then.` : "The inputs changed, so the plan needs valuing again.") }),
    v.blocked ? el("button", { className: "primary", textContent: "Go to the data check", onclick: () => show("check") }) : el("button", { className: "primary", textContent: "Run the valuation", onclick: valueNow }))];
  const fetchFile = async (which) => { const f = await busy("Preparing the file", () => engine("output_file", state.country, which)); if (f) save(f.file, f.bytes); };
  return [
    el("h1", { textContent: `${r.entity}, ${r.date}`, style: "font-size:1.5rem;margin:0 0 10px" }),
    el("p", { className: "draft", textContent: `Draft: not reviewed or signed by an actuary.${r.own_data ? "" : " The company and its people are made up."}` }),
    el("div", { className: "figures" }, ...r.cards.map((c) => el("div", {}, el("span", { className: "name", textContent: c.label }), el("b", { textContent: c.value }), el("span", { textContent: c.note })))),
    el("div", { className: "row", style: "margin-bottom:18px" }, el("button", { className: "primary", textContent: "Download Word report", onclick: () => fetchFile("report") }),
      el("button", { className: "plain", textContent: "Download Excel workbook", onclick: () => fetchFile("workbook") })),
    movement(r), sensitivity(r),
    el("div", { className: "card explain" }, el("h2", { textContent: "In plain English" }), ...r.explanation.flatMap((p) => [el("h3", { textContent: p.title }), el("p", { textContent: p.text })])),
    el("div", { className: "card" }, el("h2", { textContent: "For the actuary to settle" }), el("ul", {}, ...r.judgements.map((j) => el("li", { textContent: j })))),
    el("div", { className: "card" }, el("h2", { textContent: "Disclosure tables" }), el("p", { className: "soft", textContent: `${r.checks} checks that the tables agree with each other all passed.` }),
      ...r.tables.map((t) => el("details", {}, el("summary", { textContent: t.title }), t.reference && el("p", { className: "small soft", textContent: t.reference }), table(t.header, t.rows))))];
}

const table = (header, rows) => el("div", { className: "scroll", tabIndex: 0 }, el("table", {}, el("thead", {}, el("tr", {}, ...header.map((h) => el("th", { textContent: h, scope: "col" })))),
  el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c) => el("td", { textContent: c })))))));
const legend = (...items) => el("ul", { className: "legend" }, ...items.map(([k, name]) => el("li", {}, el("i", { className: k, style: "border-radius:2px" }), name)));
const amount = (x) => Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function bar(name, value, tipValue, tipName, total, ...marks) {
  const row = el("div", { className: "bar" + (total ? " total" : ""), tabIndex: 0 }, el("span", { className: "name", textContent: name }), el("span", { className: "track" }, ...marks), el("span", { className: "value", textContent: value }));
  row.setAttribute("aria-label", `${name}: ${tipValue}, ${tipName}`);
  const tip = (x, y) => { const t = $("tip"); t.replaceChildren(el("b", { textContent: tipValue }), tipName); t.hidden = false; t.style.left = Math.min(x + 14, innerWidth - t.offsetWidth - 8) + "px"; t.style.top = Math.max(8, y - t.offsetHeight - 12) + "px"; };
  row.onpointermove = (e) => tip(e.clientX, e.clientY);
  row.onfocus = () => { const b = row.getBoundingClientRect(); tip(b.left + b.width / 2, b.top); };
  row.onpointerleave = row.onblur = () => ($("tip").hidden = true);
  return row;
}

function movement(r) {
  const { steps, unit } = r.movement;
  let at = 0, top = 0;
  const spans = steps.map((s) => { const from = s.total ? 0 : at; at = s.total ? s.value : at + s.value; top = Math.max(top, at, from); return [from, at]; });
  return el("div", { className: "card" }, el("h2", { textContent: "Why the figure moved" }), el("p", { className: "soft small", textContent: `Amount owed, ${unit}` }), legend(["t", "Amount owed"], ["u", "Added"], ["d", "Took off"]),
    ...steps.map((s, i) => {
      const [a, b] = spans[i], sign = s.total ? "" : s.value > 0 ? "+" : "−";
      return bar(s.label, sign + amount(s.value), `${sign}${Math.abs(s.value).toFixed(2)} ${unit}`, s.total ? "owed in total" : `brings it to ${b.toFixed(2)}`, s.total, el("i", { className: "axis", style: "left:0;top:-9px;height:37px;min-width:1px" }),
        el("i", { className: s.total ? "t" : s.value > 0 ? "u" : "d", style: `left:${Math.min(a, b) / top * 100}%;width:${Math.abs(b - a) / top * 100}%` }));
    }));
}

function sensitivity(r) {
  const top = Math.max(...r.sensitivity.map((s) => Math.abs(s.percent)));
  return el("div", { className: "card" }, el("h2", { textContent: "What could move it" }), el("p", { className: "soft small", textContent: "Change in the amount owed if one assumption is different" }), legend(["u", "Raises it"], ["d", "Lowers it"]),
    ...r.sensitivity.map((s) => {
      const w = Math.abs(s.percent) / top * 50, up = s.percent > 0;
      return bar(s.label, `${up ? "+" : "−"}${Math.abs(s.percent * 100).toFixed(1)}%`, s.change.replace("-", "−"), "change in the amount owed", false, el("i", { className: "axis", style: "left:50%;top:-9px;height:37px;min-width:1px" }),
        el("i", { className: up ? "u" : "d", style: up ? `left:50%;width:${w}%` : `right:50%;width:${w}%` }));
    }));
}

function save(name, content) {
  const url = URL.createObjectURL(new Blob([content])), a = el("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ------------------------------------------------------------ chat

const logs = {};
let aiPossible = null, aiNote = "", answering = false;

function toggleChat(on) {
  $("chat").hidden = !on;
  $("chat-open").hidden = on;
  document.body.classList.toggle("chatting", on);
  if (on) { drawChat(); $("question").focus(); } else $("chat-open").focus();
}

async function drawChat() {
  const c = state.country;
  logs[c] ??= [said("Ask about the figures, the rules or the data check. You can also ask what happens if the discount rate or pay growth changes.")];
  $("log").replaceChildren(...logs[c]);
  $("log").scrollTop = $("log").scrollHeight;
  if (!$("chips").children.length || $("chips").dataset.c !== c) chips(c, SUGGEST[c]);
  aiPossible ??= await canRunAI();
  drawAI();
}

const SUGGEST = { india: ["How much gratuity is owed, and why did it change?", "What if the discount rate falls to 6.5%?", "Who qualifies for gratuity?", "What must the actuary decide?"],
  us: ["How much does the plan owe, and why did it change?", "What if the discount rate is half a point lower?", "Why are there two funded percentages?", "How much cash must the company pay in?"] };

function chips(c, list) {
  $("chips").dataset.c = c;
  $("chips").replaceChildren(...list.map((q) => el("button", { type: "button", textContent: q, onclick: () => ask(q) })));
}

function drawAI() {
  const bar = $("ai-bar"), line = (textContent) => el("p", { textContent });
  if (ai.loading) return;
  if (ai.model) return bar.replaceChildren(line(`${ai.model.name}, an open-source AI on your device, is matching your questions to answers. Every word and figure shown still comes from the valuation.`));
  if (!aiPossible) return bar.replaceChildren(line("Answers come straight from the valuation. This browser can't run the optional AI model."));
  bar.replaceChildren(...[aiNote && line(aiNote), line("Answers come straight from the valuation. To ask in your own words and get shorter replies, turn on an open-source AI. It downloads once and runs on your device."),
    el("button", { type: "button", className: "plain", textContent: `Turn on ${MODEL.name} (${MODEL.size} download)`, onclick: () => turnOn(MODEL) })].filter(Boolean));
}

async function turnOn(model) {
  const meter = el("progress", { max: 1, value: 0, ariaLabel: "Download progress" }), text = el("p", { textContent: `Getting ${model.name} (${model.size}). You can keep asking questions.` });
  $("ai-bar").replaceChildren(text, meter);
  aiNote = "";
  try { await startAI(model, (p) => (meter.value = p)); } catch (e) {
    console.error(e);
    aiNote = "The AI model could not start here. You can carry on without it.";
  }
  drawAI();
}

function said(text, { me, from, full } = {}) {
  return el("div", { className: "said" + (me ? " me" : "") }, el("p", { textContent: text }), from && el("p", { className: "from", textContent: from }),
    full && el("details", {}, el("summary", { textContent: "Show the full answer" }), el("p", { textContent: full })));
}

async function ask(question) {
  question = question.trim();
  if (!question || answering) return;
  answering = true;
  const c = state.country, log = logs[c], add = (node) => { log.push(node); if (state.country === c) { $("log").append(node); node.scrollIntoView({ block: "nearest" }); } };
  $("question").value = "";
  add(said(question, { me: true }));
  const wait = said("Looking it up…");
  add(wait);
  const finish = (node) => { log[log.indexOf(wait)] = node; wait.replaceWith(node); node.scrollIntoView({ block: "nearest" }); };
  try {
    let a = await engine("ask", c, question, state.asked[c] ?? "");
    state.asked[c] = question;
    const paragraphs = (parts) => parts.map((p) => p.join(" ")).join("\n\n");
    let node = said(paragraphs(a.parts) || a.text, { from: a.title });
    if (ai.model && (a.topics.length || a.parts.length)) {
      wait.firstChild.textContent = "Reading your question…";
      try {
        const title = a.topics.length ? await pickTopic(question, a.topics) : null;
        if (title) a = await engine("ask_topic", c, title);
        if (a.parts.length) {
          const kept = [];
          for (const part of a.parts) kept.push(await pickSentences(question, part));
          node = said(paragraphs(kept), { from: `${a.title}. Chosen by ${ai.model.name}; written by the valuation.`, full: kept.flat().length < a.parts.flat().length && paragraphs(a.parts) });
        }
      } catch (e) { console.error(e); }
    }
    finish(node);
    chips(c, a.suggest.filter((q) => q !== question));
  } catch (e) {
    console.error(e);
    finish(said("Sorry, that didn't work. Try asking it another way."));
  } finally { answering = false; }
}

// ------------------------------------------------------------ wiring

for (const b of document.querySelectorAll("[data-country]")) b.onclick = () => open(b.dataset.country);
for (const b of document.querySelectorAll("[data-step]")) b.onclick = () => view() && show(b.dataset.step);
$("home").onclick = () => { $("start").hidden = false; $("work").hidden = true; $("country-switch").hidden = true; $("chat").hidden = $("chat-open").hidden = true; document.body.classList.remove("chatting"); };
$("chat-open").onclick = () => toggleChat(true);
$("chat-close").onclick = () => toggleChat(false);
$("chat").onkeydown = (e) => { if (e.key === "Escape") toggleChat(false); };
$("ask").onsubmit = (e) => { e.preventDefault(); ask($("question").value); };

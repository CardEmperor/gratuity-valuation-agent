// Runs the project's Python engines, unchanged, in the visitor's browser.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const FILES = [
  "gratuity/__init__.py", "gratuity/data_checks.py", "gratuity/disclosures.py", "gratuity/explain.py", "gratuity/movement.py", "gratuity/report.py",
  "gratuity/signoff.py", "gratuity/synthetic.py", "gratuity/valuation.py", "run_agent.py", "config/assumptions.yaml", "config/plan_rules.yaml",
  "data/reference/ialm_2012_14_ult.csv", "data/synthetic/members_2025-03-31.csv", "data/synthetic/members_2026-03-31.csv", "data/synthetic/exits_2025-26.csv",
  "data/synthetic/plan_assets_2025-26.csv", "data/synthetic/data_decisions.csv", "docs/ASSUMPTIONS_AND_REFERENCES.md",
  "us_pension/run_agent.py", "us_pension/config/plan.yaml", "us_pension/docs/ASSUMPTIONS_AND_REFERENCES.md",
  ...["__init__", "accounting", "checks", "engine", "explain", "funding", "report", "synthetic"].map(f => `us_pension/pension/${f}.py`),
  ...["hqm_spot_rates", "irs_2026_static", "irs_430_base_2012", "irs_adjusted_mp2021_female", "irs_adjusted_mp2021_male", "mp_2021_female", "mp_2021_male", "pri_2012_total"].map(f => `us_pension/data/reference/${f}.csv`),
  ...["members_2024-12-31", "members_2025-12-31", "events_2025", "payments_2025", "data_decisions"].map(f => `us_pension/data/synthetic/${f}.csv`),
  "webapp/app_layer.py", "webapp/chat_facts.py"];

const say = (text) => postMessage({ progress: text });
let py;

async function start() {
  say("Starting the calculator");
  const files = Promise.all(FILES.map(async (f) => {
    const r = await fetch(new URL("../" + f, import.meta.url));
    if (!r.ok) throw new Error(`Could not load ${f} (${r.status})`);
    return [f, new Uint8Array(await r.arrayBuffer())];
  }));
  py = await loadPyodide();
  say("Loading the maths libraries");
  await py.loadPackage(["numpy", "pandas", "pyyaml", "scipy", "lxml", "micropip", "typing-extensions"]);
  await py.runPythonAsync(`import micropip\nawait micropip.install(["openpyxl==3.1.5", "python-docx==1.2.0"])`);
  say("Loading the valuation rules");
  for (const [f, bytes] of await files) {
    const path = "/site/" + f;
    py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    py.FS.writeFile(path, bytes);
  }
  for (const d of ["/site/output", "/site/us_pension/output"]) py.FS.mkdirTree(d);
  await py.runPythonAsync(`import sys\nsys.path.insert(0, "/site/webapp")\nimport app_layer`);
}

const ready = start();
let queue = Promise.resolve();

onmessage = ({ data: { id, name, args } }) => {
  queue = queue.then(async () => {
    try {
      await ready;
      const layer = py.globals.get("app_layer") ?? py.pyimport("app_layer");
      if (name === "output_file") {
        const out = layer.output_file(...args), [file, bytes] = out.toJs();
        postMessage({ id, result: { file, bytes } });
      } else {
        postMessage({ id, result: JSON.parse(layer.call(name, JSON.stringify(args))) });
      }
    } catch (e) {
      // Python errors end with "Type: message"; a ValueError is written for the reader
      const last = String(e.message ?? e).trim().split("\n").pop();
      postMessage({ id, error: last.replace(/^ValueError: /, ""), expected: last.startsWith("ValueError: ") });
    }
  });
};

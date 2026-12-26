// The optional open-source model. It only chooses topics and sentences written by the valuation code; it never writes a figure.
const WEBLLM = "https://cdn.jsdelivr.net/npm/@mlc-ai/web-llm@0.2.89/lib/index.js";
export const MODEL = { id: "Qwen3.5-2B-q4f16_1-MLC", name: "Qwen3.5 2B", size: "1.1 GB" };

let engine = null;
export const ai = { model: null, loading: false };

export async function canRunAI() {
  try {
    const gpu = await navigator.gpu?.requestAdapter();
    return Boolean(gpu?.features.has("shader-f16"));
  } catch { return false; }
}

export async function startAI(model, onProgress) {
  ai.loading = true;
  let worker;
  try {
    const { CreateWebWorkerMLCEngine } = await import(WEBLLM);
    worker = new Worker(new URL("llm-worker.js", import.meta.url), { type: "module" });
    const failed = new Promise((_, no) => { worker.onerror = (e) => no(new Error(e.message || "The model could not start")); });
    engine = await Promise.race([failed, CreateWebWorkerMLCEngine(worker, model.id, { initProgressCallback: (p) => onProgress(p.progress, p.text) })]);
    ai.model = model;
  } catch (e) {
    worker?.terminate();
    engine = null;
    throw e;
  } finally { ai.loading = false; }
}

async function choose(system, user, schema) {
  const out = await engine.chat.completions.create({
    messages: [{ role: "system", content: system }, { role: "user", content: user }],
    response_format: { type: "json_object", schema: JSON.stringify(schema) }, temperature: 0, max_tokens: 60, extra_body: { enable_thinking: false } });
  await engine.resetChat();
  return JSON.parse(out.choices[0].message.content.replace(/<think>[\s\S]*?<\/think>/g, ""));
}

/** The topic a question is about, or null. */
export async function pickTopic(question, topics) {
  const none = "None of these";
  const got = await choose("You sort questions about a company's pension or gratuity valuation. Pick the topic that would answer the question. If the question is about something else, pick \"None of these\".",
    `TOPICS:\n${[...topics, none].join("\n")}\n\nQUESTION: ${question}`,
    { type: "object", properties: { topic: { type: "string", enum: [...topics, none] } }, required: ["topic"] });
  return topics.includes(got.topic) ? got.topic : null;
}

// Sentences that need the one before them to make sense
const LEANS = /^(It|That|This|These|Those|They|Of this|The rest|A further|There|Under AS 15|Fixed-term staff also|So|For 20\d\d they)\b/;

/** The sentences of one topic that answer the question, word for word and in order. The topic's first figure always stays. */
export async function pickSentences(question, sentences) {
  if (sentences.length <= 3) return sentences;
  const got = await choose("Pick the numbered sentences that best answer the question. Pick between 1 and 4. Leave out sentences that do not help.",
    `SENTENCES:\n${sentences.map((s, i) => `${i + 1}. ${s}`).join("\n")}\n\nQUESTION: ${question}`,
    { type: "object", properties: { sentences: { type: "array", items: { type: "integer", minimum: 1, maximum: sentences.length }, minItems: 1, maxItems: 4 } }, required: ["sentences"] });
  const headline = sentences.findIndex((s) => /\d/.test(s.replace(/\b(?:19|20)\d\d\b/g, "")));
  const keep = new Set([headline, ...got.sentences.map((n) => n - 1)].filter((n) => sentences[n]));
  for (const n of [...keep]) for (let k = n; k > 0 && LEANS.test(sentences[k]); k--) keep.add(k - 1);
  return sentences.filter((_, i) => keep.has(i));
}

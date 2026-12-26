// The optional open-source language model, running on the visitor's own graphics chip.
import { WebWorkerMLCEngineHandler } from "https://cdn.jsdelivr.net/npm/@mlc-ai/web-llm@0.2.89/lib/index.js";
const handler = new WebWorkerMLCEngineHandler();
onmessage = (m) => handler.onmessage(m);

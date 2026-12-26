# Web app

One page for the Indian gratuity plan and the US pension plan. Visitors need a recent browser and nothing else: no Claude, no account.

## How it works

| Part | What runs | Where |
|---|---|---|
| Valuation, reports | This repository's Python engines, unchanged, through [Pyodide](https://pyodide.org) | The visitor's browser |
| Chat answers | `webapp/chat_facts.py`: picks text the engine has written, or runs a what-if | The visitor's browser |
| Optional AI | [Qwen3.5 2B](https://huggingface.co/Qwen/Qwen3.5-2B) (Apache 2.0) through [WebLLM](https://github.com/mlc-ai/web-llm) (Apache 2.0) | The visitor's graphics chip |

There is no server. Member files are read inside the page and are gone when it closes. Code libraries come from jsDelivr and PyPI, and the
AI model from Hugging Face; those sites see a download, not member data.

## What a visitor can do

1. **Data:** look at the made-up company, or load four CSV files. Templates are on the page.
2. **Data check:** settle each serious problem by correcting, leaving out or accepting the record, with a reason and a name.
3. **Assumptions:** change rates, plan terms and plan money. Last year's figures keep last year's assumptions.
4. **Results:** figures, charts, explanation, tables, and the Word and Excel files. Everything is marked as a draft.

## Why the AI only chooses

The model first rephrased the results. In testing it said the US plan owed $168.6 million (a real figure, but the wrong measure; the answer is
$185.8 million), and a check that every number came from the results did not catch it. It now does two things only: match a question to a
topic, and choose which of the engine's sentences to show. It cannot write a word or figure that a visitor sees.

It can still choose badly, so a reply may miss something or be off the point. "Show the full answer" gives the whole text. The first
sentence with a figure is always kept. Requests to sign, guess data, skip checks or judge compliance never reach the model.

## Limits

- The dates are fixed: 31 March 2025 to 31 March 2026 for India, calendar 2025 for the US. Another year needs new rates and settings.
- Some US settings are not on the assumptions form, including retirement rates, asset mix and contribution dates. They stay as in the sample.
- The first visit took 28 seconds on the test computer, and later visits about 10.
- The AI needs WebGPU with 16-bit support and a 1.1 GB download. Without it the chat still answers, in longer form.
- Tested in one Chromium browser on Windows, with phone size emulated. Not tested on a real phone, Safari or Firefox.
- The app has no sign-off. The actuary reviews the downloaded report and workbook and signs outside the app.

## Test it

```powershell
python -m pytest tests/test_webapp.py
```

The tests run on a copy of the project, because the app layer overwrites inputs and settings.

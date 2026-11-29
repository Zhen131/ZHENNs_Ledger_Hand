# Ledger Hand

English | [中文](README.zh.md)

Say a trade the way you would say it; get a checked ledger entry.

```text
you      bought 0.004 BTC at 63250 USDT on OKX on 20 November 2026 at 14:20, fee 0.25 USDT
program  buy · BTC · quantity 0.004 · price 63250 USDT · total 253 USDT (worked out by the program)
         · fee 0.25 USDT · 2026-11-20 14:20 · OKX        → waits for you to confirm
```

Ledger Hand is a local-first generative AI application for keeping a
trading ledger by talking. A language model reads what you say, in Chinese,
English or both; the program checks every figure, asks about what is
missing instead of guessing, and nothing is written until you confirm it.
It is the natural-language front end of the Local-First Trading Ledger (a
separate project), and the course project for *Introduction to Generative
AI*.

## The idea: the model only copies, the program calculates

A wrong number in a ledger is a silent error, and a language model
miscalculates and invents. So the model is given only the two jobs it is
good at: judging what a passage is about, and copying pieces of it. Every
piece it copies must be found in your own words, and everything that
calculates, checks, decides or writes is ordinary tested code.

```mermaid
flowchart LR
    A[You say a passage] --> B[Check it may be sent]
    B --> C[Model judges<br/>what it reports]
    C --> D[Model copies phrases<br/>program verifies and reads them]
    D --> E[Program checks the draft]
    E --> F[Ask about what is missing]
    F --> G[Preview, you confirm]
```

Three of the steps use the model; the rest is the program.

## What it does

| | |
| --- | --- |
| **Record** | A passage with one or several trades becomes one entry per trade. Missing fields are asked about, one at a time. |
| **Assistant** | A chat that records, answers questions about your ledger, and proposes changes and deletions, through eight tools the model chooses from. It only proposes; you confirm. |
| **Screenshots** | Upload a screenshot of an order: a vision model reads it out as text, you check the text, and it goes the same way as a typed passage. |
| **Your own ledger** | A demo ledger with invented trades by default; one click connects the assistant to your own ledger page. |
| **Local by default** | Runs on a model on your machine (Ollama), so nothing you type leaves it. A cloud model is one setting away. |
| **Export** | Saved trades are exported as a JSON file in the ledger's backup format. |

## Quick start

You need Python 3.12 or newer, Git, and [Ollama](https://ollama.com) running
with two models:

```sh
ollama pull qwen2.5:7b      # reads what you say
ollama pull qwen3-vl:8b     # reads screenshots
```

Then, from the top of a Git checkout (macOS or Linux; for Windows see
[the manual](docs/manual.md)):

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/streamlit run src/ledger_hand/ui/app.py
```

Open <http://127.0.0.1:8501>. It shows the **Assistant** page first. There are
three pages, in this order along the top: **Assistant**, **Record** and
**Settings**. Record is at `/record` and Settings at `/settings`; the
address `/assistant` is not used.

## Try it

On the Assistant page, each in a new chat:

1. `Bought 0.004 BTC at 63250 USDT on OKX on 20 November 2026 at 14:20, fee 0.25 USDT.`
2. `二零二六年十一月二十号下午两点二十分在OKX买了零点零零五个BTC，成交价六万三千五百 USDT，手续费零点三 USDT`
3. `2026年11月20号14点20分在OKX买了0.1个BTC，成交价65000 USDT，总共6000 USDT，手续费5 USDT`
4. `Which coins and shares am I holding at the moment?`
5. `Change the platform of the ADA buy on 25 September 2026 to Binance.`

The second is said in Chinese number words, which the program writes as
digits first. The third does not add up (0.1 × 65000 is 6500, not 6000):
all three figures are marked suspicious and the entry cannot be saved until
you put them right. All sixteen demo sentences, with what each one gets,
are in [the manual](docs/manual.md) under "Sentences for a demo"; the
checks say each of them to the real model.

## Models and settings

Every parameter is a setting with a default and a reason, changed on the
Settings page or with an environment variable. On the Settings page every
change is a click (a button, a list, a slider) and takes effect at once,
for that browser tab only.

| Setting | Default | Why |
| --- | --- | --- |
| Model | `qwen2.5:7b` on Ollama | Trades are personal financial data: local, free, no key |
| Vision model | `qwen3-vl:8b` | Reads screenshots |
| Temperature | 0 | Copying figures must give the same result every time |
| Temperature for wording a question | 0.7 | The one step where the model writes a sentence |
| Top-p | 1.0 | Not narrowed further |
| Longest reply | 1024 tokens | A table of trades needs no more |
| Timeout, retries | 120 s, 2 | |

To use DeepSeek instead of the local model:

```sh
export LEDGER_HAND_MODEL_PLUG=deepseek
export DEEPSEEK_API_KEY=...        # it is never written anywhere
```

Or, for one browser tab: open Settings, press DeepSeek, paste the key and
press "Use this key". It is kept in that tab's memory only, never shown and
never written anywhere (`docs/manual.md`, "DeepSeek").

The same prompts and the same checks run on either. Eight models, six local
and two of DeepSeek's, were compared on the same test sets:
[docs/choosing-a-model.md](docs/choosing-a-model.md).

## Prompt techniques

| Technique | Where | In the product |
| --- | --- | --- |
| Zero-shot | Judging a passage, copying an answer, reading a screenshot | Yes |
| Few-shot | Extracting trades | Yes |
| Persona | Wording a follow-up question as a meticulous bookkeeper | Yes |
| Chain of thought | Extracting trades | Measured, not better, not used |

Each prompt version is a file of its own in
[src/ledger_hand/extraction/prompts/](src/ledger_hand/extraction/prompts/)
and is never changed once measured with a real model. Every experiment,
with the rule fixed before it was run, is in
[evals/RESULTS.md](evals/RESULTS.md).

## When something fails

The interface never shows a raw error. Empty or oversized input is never
sent to the model; a timeout, a refused connection, a missing model, a rate
limit (the program waits as long as the service says, then tries again), a
server error and a malformed reply each have one plain sentence
([src/ledger_hand/ui/failure_words.py](src/ledger_hand/ui/failure_words.py)),
and a test walks through every one.

## How the code is laid out

```text
src/ledger_hand/
    core/          the rules: a trade, numbers, times, checking a draft. No network, no clock
    ports.py       three ports: the model, the storage, the ledger
    extraction/    the model judges and copies; the program verifies. Prompt versions
    asking/        wording a follow-up question
    llm/           the model plugs: Ollama and an OpenAI-style cloud endpoint
    storage/       the book: a versioned SQLite file
    export/        the JSON export file
    ledger/        the ledger plugs: the demo ledger and your own ledger page
    assistant/     the eight tools, judging each call, laying out tables
    flows/         the steps strung together
    settings.py    every setting, its default and its reason
    ui/            the Streamlit pages
tests/             about 18,000 tests; most need no model
evals/             test sets, scoring tools and every result
```

Who may import whom is enforced by a check on every run, so the model, the
database or the interface can be replaced without touching `core/`. There
is no wrapper framework around the model: the run-time dependencies are
httpx, Streamlit and tzlocal.

## Checks

```sh
scripts/check.sh          # format, lint, types, layering, all tests; no model needed (about 3 minutes)
scripts/check.sh live     # the same sentences said to the real local model
scripts/check.sh ledger   # against a checkout of the ledger
scripts/check.sh cloud    # against DeepSeek; costs a little
```

## Known limits

- Sentences said loosely, the way the owner speaks every day, are read less
  reliably than tidy ones; what cannot be read is asked about or left empty
  and marked, but a few wrong figures still get through unmarked.
- About one change or deletion in six has to be said again; none is done
  wrong.
- No real screenshot has been measured yet.
- A time said in another time zone is not converted, only marked.

The full list, each with why it stands, is in
[docs/known-gaps.md](docs/known-gaps.md).

## Documentation

| | |
| --- | --- |
| [docs/project-report.md](docs/project-report.md) | The project for a reader new to it: problem, pipeline, techniques, parameters, experiments, decisions, and the course checklist mapped onto the repository |
| [docs/manual.md](docs/manual.md) | The full manual: every page, script, setting and check |
| [docs/architecture.md](docs/architecture.md) | The layers and the rules every change follows |
| [docs/known-gaps.md](docs/known-gaps.md) | Known limits |
| [docs/choosing-a-model.md](docs/choosing-a-model.md) | Which model for which machine |
| [evals/RESULTS.md](evals/RESULTS.md) | Every experiment and its numbers |

Comments in the source are written in Chinese with English terms; the
documentation is in English.

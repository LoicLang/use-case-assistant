# Use Case Assistant

**I want the person who does the work every day to have a bigger say in how AI changes it.**

I work on AI adoption. One question I love asking is “Could you walk me through the last time you did this by hand?” That’s usually when the interesting details come out.

Imagine someone asks for AI to summarise documents. Talk through the last one they opened and you might discover they spent an hour comparing two versions to find the one clause that changed. Now there’s a much more useful idea to test.

## Can AI help people discover where to use AI?

I built this French-language prototype to see how much of that conversation could happen while the problem is still fresh in someone’s mind. It asks one question at a time. The author sees their project brief taking shape and can challenge the wording as they go. In the interface, **FDCU** stands for *Fiche de déclaration de cas d’usage*, the use case form.

The next question is what the organisation already knows that the author doesn’t. That’s what I’m exploring in [Scopegraph](https://github.com/LoicLang/scopegraph).

This is a personal experiment. It doesn’t represent my employer’s systems or policies.

## What the prototype produces

- A Markdown brief and a PDF.
- A two-sentence summary and a score from 1 to 5 for completeness and consistency.
- A row in a spreadsheet (`backlog.xlsx`) for a person to review.

The score describes the quality of the brief. A beautifully documented idea can still be a poor investment. I’d leave that decision to the people who understand the work.

## What I’d want to measure

I’d give reviewers a mix of briefs written with and without the assistant. Can they identify the next decision? How often do they have to go back to the author? I haven’t measured that yet.

---

## Screenshots

**Start screen — new request + existing fiches**

![Home screen](docs/screenshots/01-home.png)

**Guided interview — chat on the left, the fiche filling up live on the right**

![Conversation](docs/screenshots/02-conversation.png)

**Submission — auto quality score, business summary and PDF export**

![Finalized](docs/screenshots/03-finalized.png)

---

## Features

- **Guided interview** that can update earlier fields as new information comes in. Review the draft before submitting it.
- **Live fiche panel** that mirrors validation status (`pending` / `discussing` / `validated`).
- **Completeness gate** — the *Submit* action only appears once every field is validated, with a
  *Force submit* escape hatch that flags the fiche as incomplete.
- **Automatic quality scoring + business summary** at submission.
- **Persistence & resume** — every session is saved to disk and reloaded on startup, so an
  interrupted interview can be resumed later.
- **Exports** — Markdown fiche, PDF (WeasyPrint), and an aggregated backlog spreadsheet.

## How it works

```
Browser (Alpine.js single page)
        │  REST (JSON)
        ▼
FastAPI app  ──►  agent.py     ──►  Mistral API (chat + scoring)
        │         (LLM logic)
        ▼
storage.py  ──►  sessions/*.json   (resume)
                 fiches/*.md        (per-fiche)
                 exports/*.pdf      (PDF)
                 backlog.xlsx       (prioritisation)
```

- **`main.py`** — FastAPI routes (`/session`, `/chat`, `/finalize`, `/sessions`, `/pdf/{id}`).
- **`agent.py`** — prompt, LLM calls, response parsing, quality scoring. The Mistral client is
  built lazily so the module imports without an API key (keeps the test suite hermetic).
- **`storage.py`** — Markdown / PDF / XLSX generation and session persistence.
- **`templates/index.html`** — the whole frontend (Alpine.js, no build step).

## Design decisions

I wanted the person answering the questions to be able to check what the model inferred. That’s why the draft stays visible alongside the chat. I chose PDF and Excel exports so a reviewer can work with the result without installing the app.

Model calls live in `agent.py`, which lets me test the rest of the flow with a mock provider.

## Tech stack

Python · FastAPI · Mistral (`mistral-small`) via the OpenAI-compatible SDK · Alpine.js ·
openpyxl · WeasyPrint · pytest.

---

## Getting started

**Requirements:** Python 3.11+ and a [Mistral API key](https://console.mistral.ai/).

```bash
# 1. Install dependencies (a virtualenv is recommended)
pip install -r requirements.txt

# 2. Configure your API key
cp .env.example .env        # then edit .env and set MISTRAL_API_KEY

# 3. Run
uvicorn main:app --reload
```

Then open <http://127.0.0.1:8000>.

> **PDF export on Windows** uses WeasyPrint, which needs the GTK3 runtime. Install
> [GTK3-Runtime](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer);
> the app injects its `bin` directory into `PATH` automatically if found.

## Running the tests

```bash
pytest -q
```

The suite mocks the LLM, so it needs neither an API key nor network access.

## Project layout

```
agent.py              LLM logic: prompt, chat, parsing, scoring
main.py               FastAPI app and routes
storage.py            persistence + Markdown/PDF/XLSX export
templates/index.html  Alpine.js single-page frontend
tests/                pytest suite (agent, API, storage)
docs/                 design specs, implementation plans, screenshots
```

## Status & limitations

This is a proof of concept for local testing. Use fictional examples. The app saves sessions as JSON files, has no sign-in or access controls and sends the conversation to the configured model provider. A model can miss an important gap even when it gives the brief a high score.

Before considering wider use, I’d add authentication, define who can read each brief, move storage to a database and test the scoring against human reviews.

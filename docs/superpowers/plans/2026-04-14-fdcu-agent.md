# FDCU Agent — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local web agent (FastAPI + Alpine.js) that guides users through completing FDCU use case forms, validates quality via LLM, and maintains a Markdown + Excel backlog.

**Architecture:** FastAPI backend handles session state in memory and calls the Mistral Small 4 API (OpenAI-compatible). The frontend is a single HTML page with Alpine.js managing a split-pane: chat on the left, live fiche preview on the right. Files are persisted as Markdown; Excel backlog and PDF are generated only at finalization.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, openai SDK (pointed at Mistral), openpyxl, weasyprint, markdown, Jinja2, Alpine.js (CDN), pytest, httpx

---

## File Map

| File | Responsibility |
|---|---|
| `requirements.txt` | Python dependencies |
| `.env` | Mistral API key (not committed) |
| `main.py` | FastAPI routes, in-memory session dict, HTML serving |
| `agent.py` | Mistral client, system prompt, `chat()`, `evaluate_and_finalize()` |
| `storage.py` | `write_fiche_md()`, `update_backlog()`, `generate_pdf()` |
| `templates/index.html` | Split-pane UI with Alpine.js |
| `tests/test_storage.py` | Unit tests for storage.py |
| `tests/test_agent.py` | Unit tests for agent response parsing |
| `tests/test_api.py` | Integration tests for FastAPI routes |
| `fiches/` | Generated .md files (gitignored) |
| `exports/` | Generated PDFs (gitignored) |
| `backlog.xlsx` | Excel backlog (gitignored) |

---

### Task 1: Project setup

**Files:**
- Create: `requirements.txt`
- Create: `.env`
- Create: `.gitignore`
- Create: `tests/__init__.py`

- [ ] **Step 1: Create requirements.txt**

```
fastapi==0.115.0
uvicorn[standard]==0.30.0
openai==1.54.0
openpyxl==3.1.5
weasyprint==62.3
markdown==3.7
python-dotenv==1.0.1
jinja2==3.1.4
pytest==8.3.3
httpx==0.27.2
```

- [ ] **Step 2: Install dependencies**

Run: `pip install -r requirements.txt`
Expected: all packages install without error

- [ ] **Step 3: Create .env**

```
MISTRAL_API_KEY=your_key_here
```

Replace `your_key_here` with the actual Mistral API key.

- [ ] **Step 4: Create .gitignore and tests directory**

```
.env
fiches/
exports/
backlog.xlsx
__pycache__/
*.pyc
.pytest_cache/
```

```bash
mkdir -p tests fiches exports
touch tests/__init__.py
```

- [ ] **Step 5: Verify Mistral API connectivity**

Run this once to confirm the key and model work:

```python
import os
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.environ["MISTRAL_API_KEY"], base_url="https://api.mistral.ai/v1")
resp = client.chat.completions.create(
    model="mistral-small-2603",
    messages=[{"role": "user", "content": "Réponds uniquement avec le JSON: {\"ok\": true}"}],
    response_format={"type": "json_object"},
)
print(resp.choices[0].message.content)
```

Expected output: `{"ok": true}` or equivalent

- [ ] **Step 6: Commit**

```bash
git init
git add requirements.txt .gitignore tests/__init__.py
git commit -m "feat: project setup"
```

---

### Task 2: storage.py — Markdown writer

**Files:**
- Create: `storage.py`
- Create: `tests/test_storage.py`

- [ ] **Step 1: Write failing tests for slugify and write_fiche_md**

Create `tests/test_storage.py`:

```python
import openpyxl
import pytest
from pathlib import Path


def make_session(nom="Test cas usage", demandeur="Jean Dupont", extra_fields=None):
    fields = [
        "nom_demande", "description_besoin", "description_process_actuel",
        "documents_entree", "attendu_cible", "volumes_perimetres_actuels",
        "volumes_perimetres_cibles", "impact", "gains_qualitatifs", "gains_quantitatifs",
    ]
    fiche_state = {f: {"value": "", "status": "pending"} for f in fields}
    fiche_state["nom_demande"] = {"value": nom, "status": "validated"}
    if extra_fields:
        fiche_state.update(extra_fields)
    return {"demandeur": demandeur, "fiche_state": fiche_state}


def test_slugify_basic():
    from storage import slugify
    assert slugify("Mon cas d'usage IA") == "mon-cas-d-usage-ia"


def test_slugify_special_chars():
    from storage import slugify
    assert slugify("Traitement & Analyse (v2)") == "traitement-analyse-v2"


def test_slugify_truncates_at_50():
    from storage import slugify
    assert len(slugify("a" * 100)) <= 50


def test_write_fiche_md_creates_file(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "FICHES_DIR", tmp_path)
    session = make_session(extra_fields={
        "description_besoin": {"value": "Le besoin est X.", "status": "validated"}
    })
    path = storage.write_fiche_md(session, forced=False)
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "Jean Dupont" in content
    assert "Soumis" in content
    assert "Le besoin est X." in content


def test_write_fiche_md_forced_marks_incomplete(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "FICHES_DIR", tmp_path)
    path = storage.write_fiche_md(make_session(), forced=True)
    assert "Soumis (incomplet)" in path.read_text(encoding="utf-8")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_storage.py -v`
Expected: `ModuleNotFoundError: No module named 'storage'`

- [ ] **Step 3: Implement storage.py with slugify and write_fiche_md**

Create `storage.py`:

```python
import re
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl import Workbook, load_workbook

FICHES_DIR = Path("fiches")
EXPORTS_DIR = Path("exports")
BACKLOG_PATH = Path("backlog.xlsx")

FIELD_ORDER = [
    ("nom_demande", "Nom de la demande"),
    ("description_besoin", "Besoin / Problématique"),
    ("description_process_actuel", "Process actuel"),
    ("documents_entree", "Documents en entrée"),
    ("attendu_cible", "Attendu cible"),
    ("volumes_perimetres_actuels", "Volumes et périmètres actuels"),
    ("volumes_perimetres_cibles", "Volumes et périmètres cibles"),
    ("impact", "Impact"),
    ("gains_qualitatifs", "Gains qualitatifs"),
    ("gains_quantitatifs", "Gains quantitatifs"),
]

BACKLOG_HEADERS = [
    "Nom de la demande", "Demandeur", "Date soumission", "Statut",
    "Gains quantitatifs", "Score qualité (1-5)", "Résumé", "Lien fiche",
]


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:50]


def write_fiche_md(session: dict, forced: bool = False) -> Path:
    FICHES_DIR.mkdir(exist_ok=True)
    today = date.today().isoformat()
    nom = session["fiche_state"].get("nom_demande", {}).get("value", "sans-nom")
    path = FICHES_DIR / f"{today}_{slugify(nom)}.md"

    statut = "Soumis (incomplet)" if forced else "Soumis"
    lines = [
        f"# Fiche FDCU — {nom}",
        "",
        f"**Demandeur :** {session.get('demandeur', 'Inconnu')}",
        f"**Date :** {today}",
        f"**Statut :** {statut}",
        "",
    ]
    for field_key, field_label in FIELD_ORDER:
        if field_key == "nom_demande":
            continue
        value = session["fiche_state"].get(field_key, {}).get("value", "")
        lines.append(f"## {field_label}")
        lines.append(value if value else "_Non renseigné_")
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
    return path
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_storage.py::test_slugify_basic tests/test_storage.py::test_slugify_special_chars tests/test_storage.py::test_slugify_truncates_at_50 tests/test_storage.py::test_write_fiche_md_creates_file tests/test_storage.py::test_write_fiche_md_forced_marks_incomplete -v`
Expected: 5 PASSED

- [ ] **Step 5: Commit**

```bash
git add storage.py tests/test_storage.py
git commit -m "feat: storage - markdown fiche writer"
```

---

### Task 3: storage.py — Backlog Excel

**Files:**
- Modify: `storage.py`
- Modify: `tests/test_storage.py`

- [ ] **Step 1: Add failing tests for backlog**

Add to `tests/test_storage.py`:

```python
def test_ensure_backlog_creates_file_with_headers(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    storage.ensure_backlog()
    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    headers = [cell.value for cell in wb.active[1]]
    assert headers == storage.BACKLOG_HEADERS


def test_update_backlog_adds_row(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    session = make_session(nom="Mon cas", extra_fields={
        "gains_quantitatifs": {"value": "2 j/h", "status": "validated"}
    })
    md_path = tmp_path / "2026-04-14_mon-cas.md"
    md_path.touch()

    storage.update_backlog(session, md_path, quality_score=4, summary="Résumé.", forced=False)

    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    row = list(wb.active.iter_rows(min_row=2, values_only=True))[0]
    assert row[0] == "Mon cas"
    assert row[1] == "Jean Dupont"
    assert row[3] == "Soumis"
    assert row[5] == 4
    assert row[6] == "Résumé."


def test_update_backlog_forced_marks_incomplete(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    md_path = tmp_path / "test.md"
    md_path.touch()
    storage.update_backlog(make_session(), md_path, quality_score=2, summary="Incomplet.", forced=True)
    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    row = list(wb.active.iter_rows(min_row=2, values_only=True))[0]
    assert row[3] == "Soumis (incomplet)"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_storage.py::test_ensure_backlog_creates_file_with_headers tests/test_storage.py::test_update_backlog_adds_row tests/test_storage.py::test_update_backlog_forced_marks_incomplete -v`
Expected: `ImportError` — `ensure_backlog` and `update_backlog` not defined

- [ ] **Step 3: Add ensure_backlog and update_backlog to storage.py**

Add after `write_fiche_md` in `storage.py`:

```python
def ensure_backlog():
    if not BACKLOG_PATH.exists():
        wb = Workbook()
        ws = wb.active
        ws.title = "Backlog FDCU"
        ws.append(BACKLOG_HEADERS)
        wb.save(BACKLOG_PATH)


def update_backlog(session: dict, md_path: Path, quality_score: int, summary: str, forced: bool = False):
    ensure_backlog()
    wb = load_workbook(BACKLOG_PATH)
    ws = wb.active
    ws.append([
        session["fiche_state"].get("nom_demande", {}).get("value", ""),
        session.get("demandeur", ""),
        date.today().isoformat(),
        "Soumis (incomplet)" if forced else "Soumis",
        session["fiche_state"].get("gains_quantitatifs", {}).get("value", ""),
        quality_score,
        summary,
        str(md_path),
    ])
    wb.save(BACKLOG_PATH)
```

- [ ] **Step 4: Run all storage tests**

Run: `pytest tests/test_storage.py -v`
Expected: all 8 tests PASSED

- [ ] **Step 5: Commit**

```bash
git add storage.py tests/test_storage.py
git commit -m "feat: storage - excel backlog management"
```

---

### Task 4: storage.py — PDF export

**Files:**
- Modify: `storage.py`
- Modify: `tests/test_storage.py`

- [ ] **Step 1: Add failing test for generate_pdf**

Add to `tests/test_storage.py`:

```python
def test_generate_pdf_creates_file(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "EXPORTS_DIR", tmp_path / "exports")
    md_path = tmp_path / "2026-04-14_test.md"
    md_path.write_text("# Test\n\n**Auteur :** Test\n\n## Section\nContenu.", encoding="utf-8")

    pdf_path = storage.generate_pdf(md_path)
    assert pdf_path.exists()
    assert pdf_path.suffix == ".pdf"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_storage.py::test_generate_pdf_creates_file -v`
Expected: `ImportError` — `generate_pdf` not defined

- [ ] **Step 3: Add generate_pdf to storage.py**

Add to `storage.py`:

```python
def generate_pdf(md_path: Path) -> Path:
    import markdown as md_lib
    from weasyprint import HTML

    EXPORTS_DIR.mkdir(exist_ok=True)
    pdf_path = EXPORTS_DIR / md_path.with_suffix(".pdf").name

    html_body = md_lib.markdown(md_path.read_text(encoding="utf-8"))
    html_full = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; margin: 40px; line-height: 1.6; color: #333; }}
  h1 {{ color: #2c3e50; border-bottom: 2px solid #2c3e50; padding-bottom: 8px; }}
  h2 {{ color: #34495e; margin-top: 28px; border-left: 4px solid #3498db; padding-left: 10px; }}
</style>
</head><body>{html_body}</body></html>"""

    HTML(string=html_full).write_pdf(pdf_path)
    return pdf_path
```

- [ ] **Step 4: Run all storage tests**

Run: `pytest tests/test_storage.py -v`
Expected: all 9 tests PASSED (weasyprint may print GTK warnings — ignore them on Windows)

- [ ] **Step 5: Commit**

```bash
git add storage.py tests/test_storage.py
git commit -m "feat: storage - PDF export via weasyprint"
```

---

### Task 5: agent.py

**Files:**
- Create: `agent.py`
- Create: `tests/test_agent.py`

- [ ] **Step 1: Write failing tests for agent response parsing**

Create `tests/test_agent.py`:

```python
import json
import pytest


def test_initial_fiche_state_has_all_fields():
    from agent import initial_fiche_state, FIELDS
    state = initial_fiche_state()
    assert set(state.keys()) == set(FIELDS)
    for field in FIELDS:
        assert state[field] == {"value": "", "status": "pending"}


def test_parse_agent_response_valid():
    from agent import parse_agent_response
    raw = json.dumps({
        "message": "Parlez-moi du besoin.",
        "fiche_update": {
            "description_besoin": {"value": "Besoin test", "status": "discussing"}
        },
        "status": "ongoing"
    })
    result = parse_agent_response(raw)
    assert result["message"] == "Parlez-moi du besoin."
    assert result["fiche_update"]["description_besoin"]["status"] == "discussing"
    assert result["status"] == "ongoing"


def test_parse_agent_response_missing_key_raises():
    from agent import parse_agent_response
    with pytest.raises(KeyError):
        parse_agent_response(json.dumps({"message": "only message"}))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_agent.py -v`
Expected: `ModuleNotFoundError: No module named 'agent'`

- [ ] **Step 3: Create agent.py**

Create `agent.py`:

```python
import json
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

FIELDS = [
    "nom_demande",
    "description_besoin",
    "description_process_actuel",
    "documents_entree",
    "attendu_cible",
    "volumes_perimetres_actuels",
    "volumes_perimetres_cibles",
    "impact",
    "gains_qualitatifs",
    "gains_quantitatifs",
]

SYSTEM_PROMPT = """Tu es un assistant expert qui aide les utilisateurs à compléter des fiches FDCU \
(Fiche de Déclaration de Cas d'Usage IA).

Ton rôle :
1. Guider l'utilisateur champ par champ dans la fiche, en posant des questions ouvertes et naturelles
2. Relancer avec des questions ciblées si une réponse est vague ou incomplète
3. Ne passer au champ suivant que lorsque le champ actuel satisfait les critères de qualité
4. Être encourageant et constructif dans tes relances

RUBRIQUE DE QUALITÉ :
- Réponses rédigées en phrases complètes (pas de réponses en un mot)
- Le BESOIN est justifié par un problème concret et observable (pas "on aimerait bien")
- Le PROCESS ACTUEL décrit au moins 3 étapes avec acteurs identifiés et durées estimées
- Les GAINS QUANTITATIFS sont chiffrés (j/h, ETP, %) — ou explicitement déclarés "non estimables + raison précise"
- COHÉRENCE : les volumes et gains annoncés sont mutuellement compatibles

CHAMPS À COMPLÉTER (dans cet ordre) :
1. nom_demande : Nom de la demande de cas d'usage
2. description_besoin : Description du besoin ou de la problématique
3. description_process_actuel : Description du process actuel (étapes, acteurs, durées)
4. documents_entree : Les documents, fichiers, informations en entrée
5. attendu_cible : Description d'un attendu cible (format, destinataires, contenu)
6. volumes_perimetres_actuels : Volumes et périmètres actuels
7. volumes_perimetres_cibles : Volumes et périmètres cibles
8. impact : Impact sur les équipes et services
9. gains_qualitatifs : Gains qualitatifs estimés
10. gains_quantitatifs : Gains quantitatifs estimés (j/h, ETP, %)

IMPORTANT — FORMAT DE RÉPONSE :
Tu dois TOUJOURS répondre avec un objet JSON valide ayant exactement ces trois clés :
{
  "message": "Ta réponse conversationnelle à l'utilisateur (en français)",
  "fiche_update": {
    "nom_du_champ": {
      "value": "le contenu validé (chaîne vide si pas encore validé)",
      "status": "validated|discussing|pending"
    }
  },
  "status": "ongoing|ready_to_submit"
}

Règles :
- "validated" → le champ satisfait la rubrique, on peut passer au suivant
- "discussing" → le champ est en cours, mais une relance est nécessaire
- "pending" → le champ n'a pas encore été abordé
- Inclure dans fiche_update uniquement les champs qui ont changé lors de cet échange
- Mettre le statut global à "ready_to_submit" uniquement quand TOUS les champs ont le statut "validated"
"""

client = OpenAI(
    api_key=os.environ["MISTRAL_API_KEY"],
    base_url="https://api.mistral.ai/v1",
)


def initial_fiche_state() -> dict:
    return {field: {"value": "", "status": "pending"} for field in FIELDS}


def parse_agent_response(raw: str) -> dict:
    data = json.loads(raw)
    return {
        "message": data["message"],
        "fiche_update": data["fiche_update"],
        "status": data["status"],
    }


def chat(history: list, fiche_state: dict) -> dict:
    """Send conversation history + fiche state to Mistral and return parsed response."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history)
    messages.append({
        "role": "system",
        "content": f"État actuel de la fiche :\n{json.dumps(fiche_state, ensure_ascii=False, indent=2)}",
    })

    response = client.chat.completions.create(
        model="mistral-small-2603",
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.7,
    )
    return parse_agent_response(response.choices[0].message.content)


def evaluate_and_finalize(fiche_state: dict, demandeur: str) -> dict:
    """Generate quality score (1-5) and 2-sentence summary for the backlog."""
    prompt = (
        f"Évalue la qualité de cette fiche FDCU et génère un score et un résumé.\n\n"
        f"Demandeur : {demandeur}\n"
        f"Fiche :\n{json.dumps(fiche_state, ensure_ascii=False, indent=2)}\n\n"
        'Réponds en JSON avec exactement : {"score": <1-5>, "summary": "<2 phrases max>"}'
    )
    response = client.chat.completions.create(
        model="mistral-small-2603",
        messages=[
            {"role": "system", "content": "Tu es un évaluateur de fiches FDCU. Réponds uniquement en JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    data = json.loads(response.choices[0].message.content)
    return {"score": int(data["score"]), "summary": data["summary"]}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_agent.py -v`
Expected: 3 PASSED

- [ ] **Step 5: Commit**

```bash
git add agent.py tests/test_agent.py
git commit -m "feat: agent - mistral chat and quality evaluation"
```

---

### Task 6: main.py — FastAPI skeleton + session creation

**Files:**
- Create: `main.py`
- Create: `templates/` directory
- Create: `tests/test_api.py`

- [ ] **Step 1: Write failing test for session creation**

Create `tests/test_api.py`:

```python
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

MOCK_AGENT_RESPONSE = {
    "message": "Bonjour ! Je suis prêt à vous aider.",
    "fiche_update": {},
    "status": "ongoing",
}


@pytest.fixture
def client():
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib
        import main
        importlib.reload(main)
        return TestClient(main.app)


def test_create_session(client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        response = client.post("/session", json={
            "demandeur": "Jean Dupont",
            "nom_demande": "Automatisation traitement",
        })
    assert response.status_code == 200
    data = response.json()
    assert "session_id" in data
    assert data["message"] == "Bonjour ! Je suis prêt à vous aider."
    assert data["status"] == "ongoing"
    assert "fiche_state" in data
    assert data["fiche_state"]["nom_demande"]["value"] == "Automatisation traitement"
    assert data["fiche_state"]["nom_demande"]["status"] == "validated"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_api.py::test_create_session -v`
Expected: `ModuleNotFoundError: No module named 'main'`

- [ ] **Step 3: Create templates directory and main.py**

```bash
mkdir -p templates
```

Create `main.py`:

```python
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.requests import Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import agent
import storage

app = FastAPI(title="FDCU Agent")
templates = Jinja2Templates(directory="templates")

# session_id -> session dict (in-memory, cleared on server restart)
sessions: dict[str, dict] = {}


class SessionCreate(BaseModel):
    demandeur: str
    nom_demande: str


class ChatMessage(BaseModel):
    session_id: str
    message: str


class FinalizeRequest(BaseModel):
    session_id: str
    forced: bool = False


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/session")
async def create_session(data: SessionCreate):
    session_id = str(uuid.uuid4())
    fiche_state = agent.initial_fiche_state()
    fiche_state["nom_demande"] = {"value": data.nom_demande, "status": "validated"}

    session = {
        "demandeur": data.demandeur,
        "history": [],
        "fiche_state": fiche_state,
        "status": "ongoing",
        "finalized": False,
        "md_path": None,
    }

    result = agent.chat(session["history"], fiche_state)
    session["history"].append({"role": "assistant", "content": result["message"]})
    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    sessions[session_id] = session

    return {
        "session_id": session_id,
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_api.py::test_create_session -v`
Expected: PASSED

- [ ] **Step 5: Commit**

```bash
git add main.py templates/ tests/test_api.py
git commit -m "feat: fastapi - app skeleton and session creation"
```

---

### Task 7: main.py — Chat endpoint

**Files:**
- Modify: `main.py`
- Modify: `tests/test_api.py`

- [ ] **Step 1: Add failing tests for /chat**

Add to `tests/test_api.py`:

```python
def test_chat_updates_fiche(client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        create_resp = client.post("/session", json={
            "demandeur": "Jean Dupont", "nom_demande": "Test"
        })
    session_id = create_resp.json()["session_id"]

    mock_response = {
        "message": "Très bien, passons à la suite.",
        "fiche_update": {
            "description_besoin": {"value": "Le besoin est X.", "status": "validated"}
        },
        "status": "ongoing",
    }
    with patch("agent.chat", return_value=mock_response):
        response = client.post("/chat", json={
            "session_id": session_id,
            "message": "Le besoin est X.",
        })

    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "Très bien, passons à la suite."
    assert data["fiche_state"]["description_besoin"]["status"] == "validated"
    assert data["status"] == "ongoing"


def test_chat_unknown_session_returns_404(client):
    response = client.post("/chat", json={
        "session_id": "nonexistent-id", "message": "test"
    })
    assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_api.py::test_chat_updates_fiche tests/test_api.py::test_chat_unknown_session_returns_404 -v`
Expected: 404 error on POST /chat (route not defined)

- [ ] **Step 3: Add /chat route to main.py**

Add after `create_session` in `main.py`:

```python
@app.post("/chat")
async def chat_endpoint(data: ChatMessage):
    session = sessions.get(data.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")

    session["history"].append({"role": "user", "content": data.message})
    result = agent.chat(session["history"], session["fiche_state"])
    session["history"].append({"role": "assistant", "content": result["message"]})

    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    return {
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }
```

- [ ] **Step 4: Run all API tests**

Run: `pytest tests/test_api.py -v`
Expected: all tests PASSED

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_api.py
git commit -m "feat: fastapi - chat endpoint"
```

---

### Task 8: main.py — Finalize and PDF endpoints

**Files:**
- Modify: `main.py`
- Modify: `tests/test_api.py`

- [ ] **Step 1: Add failing tests for /finalize and /pdf**

Add to `tests/test_api.py`:

```python
from pathlib import Path


def test_finalize_returns_score_and_summary(tmp_path, client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        create_resp = client.post("/session", json={
            "demandeur": "Jean Dupont", "nom_demande": "Finalisation test"
        })
    session_id = create_resp.json()["session_id"]

    mock_md = tmp_path / "2026-04-14_finalisation-test.md"
    mock_md.write_text("# Test", encoding="utf-8")

    with patch("storage.write_fiche_md", return_value=mock_md), \
         patch("agent.evaluate_and_finalize", return_value={"score": 4, "summary": "Résumé auto."}), \
         patch("storage.update_backlog"):
        response = client.post("/finalize", json={"session_id": session_id, "forced": False})

    assert response.status_code == 200
    data = response.json()
    assert data["score"] == 4
    assert data["summary"] == "Résumé auto."


def test_finalize_unknown_session_returns_404(client):
    response = client.post("/finalize", json={"session_id": "unknown", "forced": False})
    assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_api.py::test_finalize_returns_score_and_summary tests/test_api.py::test_finalize_unknown_session_returns_404 -v`
Expected: FAIL — /finalize not defined

- [ ] **Step 3: Add /finalize and /pdf routes to main.py**

Add to `main.py`:

```python
@app.post("/finalize")
async def finalize(data: FinalizeRequest):
    session = sessions.get(data.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")

    md_path = storage.write_fiche_md(session, forced=data.forced)
    evaluation = agent.evaluate_and_finalize(session["fiche_state"], session["demandeur"])
    storage.update_backlog(session, md_path, evaluation["score"], evaluation["summary"], forced=data.forced)

    session["md_path"] = str(md_path)
    session["finalized"] = True

    return {
        "md_path": str(md_path),
        "score": evaluation["score"],
        "summary": evaluation["summary"],
    }


@app.get("/pdf/{session_id}")
async def export_pdf(session_id: str):
    session = sessions.get(session_id)
    if not session or not session.get("md_path"):
        raise HTTPException(status_code=404, detail="Session introuvable ou non finalisée")

    pdf_path = storage.generate_pdf(Path(session["md_path"]))
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)
```

- [ ] **Step 4: Run all tests**

Run: `pytest tests/ -v`
Expected: all tests PASSED

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_api.py
git commit -m "feat: fastapi - finalize and pdf export endpoints"
```

---

### Task 9: UI — templates/index.html

**Files:**
- Create: `templates/index.html`

No unit tests — validate manually by running the server.

- [ ] **Step 1: Create templates/index.html**

Create `templates/index.html`:

```html
<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>FDCU Agent</title>
  <script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: Arial, sans-serif; background: #f0f2f5; height: 100vh; display: flex; flex-direction: column; }

    header { background: #2c3e50; color: white; padding: 12px 24px; display: flex; align-items: center; gap: 12px; }
    header h1 { font-size: 1.1rem; font-weight: 600; }
    .badge { background: #3498db; padding: 3px 10px; border-radius: 12px; font-size: 0.75rem; }

    .setup { display: flex; align-items: center; justify-content: center; flex: 1; }
    .setup-card { background: white; padding: 40px; border-radius: 12px; box-shadow: 0 2px 12px rgba(0,0,0,0.1); width: 420px; }
    .setup-card h2 { margin-bottom: 24px; color: #2c3e50; }
    .form-group { margin-bottom: 16px; }
    .form-group label { display: block; margin-bottom: 6px; font-weight: 600; font-size: 0.9rem; color: #555; }
    .form-group input { width: 100%; padding: 10px 14px; border: 1px solid #ddd; border-radius: 8px; font-size: 1rem; }
    .form-group input:focus { outline: none; border-color: #3498db; box-shadow: 0 0 0 3px rgba(52,152,219,0.15); }

    .btn { padding: 10px 20px; border: none; border-radius: 8px; cursor: pointer; font-size: 0.9rem; font-weight: 600; }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-primary { background: #2c3e50; color: white; width: 100%; padding: 12px; margin-top: 8px; font-size: 1rem; }
    .btn-primary:hover:not(:disabled) { background: #34495e; }
    .btn-send { background: #3498db; color: white; }
    .btn-send:hover:not(:disabled) { background: #2980b9; }
    .btn-force { background: #e67e22; color: white; }
    .btn-force:hover:not(:disabled) { background: #d35400; }
    .btn-submit { background: #27ae60; color: white; }
    .btn-submit:hover:not(:disabled) { background: #229954; }
    .btn-pdf { background: #8e44ad; color: white; text-decoration: none; display: inline-block; }
    .btn-pdf:hover { background: #7d3c98; }

    .main { display: flex; flex: 1; overflow: hidden; }

    .chat-panel { display: flex; flex-direction: column; width: 50%; border-right: 1px solid #ddd; background: white; }
    .chat-messages { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 12px; }
    .msg { max-width: 85%; padding: 10px 14px; border-radius: 12px; line-height: 1.5; font-size: 0.92rem; white-space: pre-wrap; }
    .msg.agent { background: #eaf4fb; color: #2c3e50; align-self: flex-start; border-bottom-left-radius: 4px; }
    .msg.user { background: #2c3e50; color: white; align-self: flex-end; border-bottom-right-radius: 4px; }
    .msg.system { background: #fef9e7; color: #7d6608; align-self: center; font-size: 0.82rem; border-radius: 8px; padding: 6px 14px; max-width: 100%; text-align: center; }

    .actions { padding: 10px 16px; border-top: 1px solid #eee; display: flex; gap: 8px; flex-wrap: wrap; }
    .chat-input { padding: 16px; border-top: 1px solid #eee; display: flex; gap: 10px; }
    .chat-input textarea { flex: 1; padding: 10px 14px; border: 1px solid #ddd; border-radius: 8px; resize: none; font-size: 0.95rem; font-family: inherit; height: 48px; }
    .chat-input textarea:focus { outline: none; border-color: #3498db; }

    .fiche-panel { width: 50%; overflow-y: auto; padding: 20px; background: #f8f9fa; }
    .fiche-card { background: white; border-radius: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); overflow: hidden; }
    .fiche-header { background: #2c3e50; color: white; padding: 16px 20px; }
    .fiche-header h2 { font-size: 1rem; font-weight: 600; margin-bottom: 4px; word-break: break-word; }
    .fiche-header .meta { font-size: 0.8rem; opacity: 0.8; }
    .status-badge { display: inline-block; margin-top: 8px; padding: 3px 10px; border-radius: 12px; font-size: 0.75rem; }
    .status-badge.ongoing { background: #3498db; }
    .status-badge.ready { background: #27ae60; }
    .status-badge.done { background: #8e44ad; }

    .fiche-field { padding: 12px 20px; border-bottom: 1px solid #f0f0f0; display: flex; align-items: flex-start; gap: 12px; }
    .fiche-field:last-child { border-bottom: none; }
    .field-icon { font-size: 1rem; flex-shrink: 0; margin-top: 3px; width: 20px; text-align: center; }
    .field-label { font-weight: 600; font-size: 0.78rem; color: #666; text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 4px; }
    .field-value { font-size: 0.9rem; color: #333; line-height: 1.5; }
    .field-value.empty { color: #bbb; font-style: italic; }

    .score-box { background: white; border-radius: 12px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); padding: 20px; margin-top: 16px; }
    .score-box h3 { font-size: 0.85rem; color: #666; text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 10px; }
    .score-stars { font-size: 1.5rem; color: #f39c12; margin-bottom: 8px; }
    .score-summary { font-size: 0.9rem; color: #333; line-height: 1.5; }

    .spinner { display: inline-block; width: 14px; height: 14px; border: 2px solid rgba(255,255,255,0.4); border-top-color: white; border-radius: 50%; animation: spin 0.8s linear infinite; vertical-align: middle; }
    .spinner.dark { border-color: rgba(0,0,0,0.2); border-top-color: #3498db; }
    @keyframes spin { to { transform: rotate(360deg); } }
  </style>
</head>
<body x-data="fdcuApp()">

  <header>
    <h1>FDCU Agent</h1>
    <span class="badge" x-show="sessionId" x-text="demandeur"></span>
  </header>

  <!-- Setup screen -->
  <div class="setup" x-show="!sessionId">
    <div class="setup-card">
      <h2>Nouvelle demande FDCU</h2>
      <div class="form-group">
        <label>Votre prénom / nom</label>
        <input type="text" x-model="demandeur" placeholder="Ex : Jean Dupont" @keyup.enter="startSession()">
      </div>
      <div class="form-group">
        <label>Nom de la demande</label>
        <input type="text" x-model="nomDemande" placeholder="Ex : Automatisation traitement courrier" @keyup.enter="startSession()">
      </div>
      <button class="btn btn-primary" @click="startSession()" :disabled="loading || !demandeur.trim() || !nomDemande.trim()">
        <span x-show="!loading">Démarrer</span>
        <span x-show="loading"><span class="spinner"></span> Connexion...</span>
      </button>
    </div>
  </div>

  <!-- Main interface -->
  <div class="main" x-show="sessionId" style="display:none">

    <!-- Chat panel -->
    <div class="chat-panel">
      <div class="chat-messages" x-ref="chatBox">
        <template x-for="msg in messages" :key="msg.id">
          <div :class="'msg ' + msg.role" x-text="msg.content"></div>
        </template>
        <div x-show="loading" class="msg agent">
          <span class="spinner dark"></span> L'agent réfléchit...
        </div>
      </div>

      <div class="actions">
        <button class="btn btn-force" @click="forceFinalize()" x-show="!finalized" :disabled="loading">
          Forcer la finalisation
        </button>
        <button class="btn btn-submit" @click="submitFiche()" x-show="status === 'ready_to_submit' && !finalized" :disabled="loading">
          ✓ Soumettre la fiche
        </button>
        <a class="btn btn-pdf" :href="'/pdf/' + sessionId" target="_blank" x-show="finalized">
          Télécharger PDF
        </a>
      </div>

      <div class="chat-input" x-show="!finalized">
        <textarea
          x-model="inputMessage"
          placeholder="Votre réponse... (Entrée pour envoyer)"
          @keydown.enter.prevent="sendMessage()"
          :disabled="loading"
          x-ref="inputBox"
        ></textarea>
        <button class="btn btn-send" @click="sendMessage()" :disabled="loading || !inputMessage.trim()">
          Envoyer
        </button>
      </div>
    </div>

    <!-- Fiche panel -->
    <div class="fiche-panel">
      <div class="fiche-card">
        <div class="fiche-header">
          <h2 x-text="ficheState.nom_demande?.value || 'Nouvelle fiche'"></h2>
          <div class="meta" x-text="'Demandeur : ' + demandeur"></div>
          <span
            :class="'status-badge ' + (finalized ? 'done' : status === 'ready_to_submit' ? 'ready' : 'ongoing')"
            x-text="finalized ? 'Finalisé' : status === 'ready_to_submit' ? 'Prêt à soumettre' : 'En cours'"
          ></span>
        </div>
        <div>
          <template x-for="field in ficheFields" :key="field.key">
            <div class="fiche-field" x-show="field.key !== 'nom_demande'">
              <div class="field-icon" x-text="fieldIcon(field.key)"></div>
              <div style="flex:1">
                <div class="field-label" x-text="field.label"></div>
                <div
                  :class="ficheState[field.key]?.value ? 'field-value' : 'field-value empty'"
                  x-text="ficheState[field.key]?.value || 'En attente...'"
                ></div>
              </div>
            </div>
          </template>
        </div>
      </div>

      <div class="score-box" x-show="finalized">
        <h3>Évaluation</h3>
        <div class="score-stars" x-text="'★'.repeat(score) + '☆'.repeat(5 - score)"></div>
        <div class="score-summary" x-text="summary"></div>
      </div>
    </div>
  </div>

<script>
function fdcuApp() {
  return {
    sessionId: null,
    demandeur: '',
    nomDemande: '',
    messages: [],
    inputMessage: '',
    loading: false,
    status: 'ongoing',
    finalized: false,
    score: 0,
    summary: '',
    ficheState: {},

    ficheFields: [
      { key: 'nom_demande',                 label: 'Nom de la demande' },
      { key: 'description_besoin',          label: 'Besoin / Problématique' },
      { key: 'description_process_actuel',  label: 'Process actuel' },
      { key: 'documents_entree',            label: 'Documents en entrée' },
      { key: 'attendu_cible',               label: 'Attendu cible' },
      { key: 'volumes_perimetres_actuels',  label: 'Volumes actuels' },
      { key: 'volumes_perimetres_cibles',   label: 'Volumes cibles' },
      { key: 'impact',                      label: 'Impact' },
      { key: 'gains_qualitatifs',           label: 'Gains qualitatifs' },
      { key: 'gains_quantitatifs',          label: 'Gains quantitatifs' },
    ],

    fieldIcon(key) {
      const s = this.ficheState[key]?.status;
      if (s === 'validated') return '✓';
      if (s === 'discussing') return '⏳';
      return '○';
    },

    addMessage(role, content) {
      this.messages.push({ id: Date.now() + Math.random(), role, content });
      this.$nextTick(() => {
        const el = this.$refs.chatBox;
        if (el) el.scrollTop = el.scrollHeight;
      });
    },

    async startSession() {
      if (!this.demandeur.trim() || !this.nomDemande.trim()) return;
      this.loading = true;
      try {
        const resp = await fetch('/session', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ demandeur: this.demandeur, nom_demande: this.nomDemande }),
        });
        const data = await resp.json();
        this.sessionId = data.session_id;
        this.ficheState = data.fiche_state;
        this.status = data.status;
        this.addMessage('agent', data.message);
        this.$nextTick(() => { if (this.$refs.inputBox) this.$refs.inputBox.focus(); });
      } finally {
        this.loading = false;
      }
    },

    async sendMessage() {
      const msg = this.inputMessage.trim();
      if (!msg || this.loading) return;
      this.inputMessage = '';
      this.addMessage('user', msg);
      this.loading = true;
      try {
        const resp = await fetch('/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: this.sessionId, message: msg }),
        });
        const data = await resp.json();
        this.ficheState = data.fiche_state;
        this.status = data.status;
        this.addMessage('agent', data.message);
      } finally {
        this.loading = false;
        this.$nextTick(() => { if (this.$refs.inputBox) this.$refs.inputBox.focus(); });
      }
    },

    async submitFiche() {
      await this._finalize(false);
    },

    async forceFinalize() {
      if (!confirm('Forcer la finalisation ? La fiche sera marquée incomplète si des champs manquent.')) return;
      await this._finalize(true);
    },

    async _finalize(forced) {
      this.loading = true;
      try {
        const resp = await fetch('/finalize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ session_id: this.sessionId, forced }),
        });
        const data = await resp.json();
        this.score = data.score;
        this.summary = data.summary;
        this.finalized = true;
        const label = forced ? 'Fiche finalisée (incomplète)' : 'Fiche soumise avec succès !';
        this.addMessage('system', `${label} Score qualité : ${data.score}/5.\n${data.summary}`);
      } finally {
        this.loading = false;
      }
    },
  };
}
</script>
</body>
</html>
```

- [ ] **Step 2: Start the server and verify the UI loads**

Run: `uvicorn main:app --reload`

Open `http://localhost:8000`
Expected: setup form with two input fields and a "Démarrer" button

- [ ] **Step 3: Commit**

```bash
git add templates/index.html
git commit -m "feat: ui - split-pane chat and live fiche display"
```

---

### Task 10: End-to-end smoke test

**Files:** None — manual test only.

- [ ] **Step 1: Start the server**

Run: `uvicorn main:app --reload`

- [ ] **Step 2: Start a session**

Open `http://localhost:8000`
Enter demandeur = "Test User", nom demande = "POC Smoke Test"
Click "Démarrer"
Expected: chat panel opens with agent greeting; fiche panel shows `nom_demande` with ✓ and the entered value

- [ ] **Step 3: Answer a question**

Type a response to the agent's first question about the besoin.
Click "Envoyer"
Expected: agent replies; `description_besoin` in fiche panel changes from ○ to ⏳ or ✓

- [ ] **Step 4: Force finalize**

Click "Forcer la finalisation" → click OK
Expected:
- System message appears in chat with score
- Score box appears in fiche panel with stars + summary
- "Télécharger PDF" button appears
- `fiches/` contains a new `.md` file
- `backlog.xlsx` contains one row with correct data

- [ ] **Step 5: Download PDF**

Click "Télécharger PDF"
Expected: PDF downloads and opens — shows fiche content with correct formatting

- [ ] **Step 6: Verify backlog**

Open `backlog.xlsx` in Excel
Expected: one row with: nom, demandeur, date, "Soumis (incomplet)", gains, score 1-5, résumé, lien .md

- [ ] **Step 7: Final commit**

```bash
git add .
git commit -m "feat: fdcu agent poc - complete and smoke tested"
```

---

## Self-Review

**Spec coverage:**
- ✓ Agent conversationnel web local (FastAPI + Alpine.js) → Tasks 6-9
- ✓ Dialogue guidé champ par champ + relances qualité → Task 5 (system prompt)
- ✓ Vue live de la fiche (mise à jour après chaque échange) → Task 9 (`ficheState` reactif)
- ✓ Bouton "Forcer la finalisation" avec flag `forced` → Tasks 8, 9
- ✓ Statut `Soumis (incomplet)` si forcé → Tasks 2, 3, 8
- ✓ Stockage Markdown → Task 2
- ✓ Backlog Excel mis à jour à la finalisation seulement → Task 3, 8
- ✓ PDF généré à la demande après finalisation → Tasks 4, 8, 9
- ✓ Score qualité et résumé LLM → Task 5 (`evaluate_and_finalize`) + Task 3 (backlog)
- ✓ Mistral Small 4 via openai SDK → Task 5
- ✓ POC local, pas d'auth ni de DB → Task 6 (in-memory sessions)

**Placeholder scan:** aucun TBD, TODO ou "implement later"

**Type consistency:**
- `fiche_state` dict: `{field: {"value": str, "status": str}}` — cohérent dans Tasks 2, 5, 6, 7, 8, 9
- `chat()` retourne `{"message": str, "fiche_update": dict, "status": str}` — utilisé de manière identique en Tasks 6, 7
- `evaluate_and_finalize()` retourne `{"score": int, "summary": str}` — utilisé identiquement en Tasks 8, 9
- `write_fiche_md()` retourne `Path` — utilisé identiquement en Tasks 8, 9
- `update_backlog(session, md_path, quality_score, summary, forced)` — signature cohérente Tasks 3, 8

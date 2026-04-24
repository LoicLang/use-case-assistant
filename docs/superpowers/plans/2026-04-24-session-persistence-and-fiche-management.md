# Session Persistence & Fiche Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persister les sessions sur disque (JSON) et exposer une liste de fiches sur la home page avec reprise et suppression.

**Architecture:** Chaque session est sauvegardée dans `sessions/<uuid>.json` après chaque interaction. Au démarrage du serveur, toutes les sessions sont rechargées en mémoire. La home page affiche la liste via `GET /sessions` et permet de reprendre (`GET /sessions/{id}`) ou supprimer (`DELETE /sessions/{id}`).

**Tech Stack:** FastAPI, Python stdlib (`json`, `datetime`), Alpine.js (CDN)

---

## File Map

| Fichier | Changement |
|---|---|
| `storage.py` | Ajouter `SESSIONS_DIR`, `save_session()`, `load_all_sessions()`, `delete_session()` + import `json` |
| `main.py` | Startup hook, `session_id`/`created_at`/`forced` dans le dict session, appels `save_session()`, 3 nouveaux endpoints |
| `templates/index.html` | Liste des fiches, reprise de session, suppression |
| `tests/test_storage.py` | Tests pour les 3 nouvelles fonctions storage |
| `tests/test_api.py` | Tests pour les 3 nouveaux endpoints |

---

## Task 1 — Fonctions de persistance dans `storage.py`

**Files:**
- Modify: `storage.py`
- Test: `tests/test_storage.py`

- [ ] **Step 1 : Écrire les tests qui échouent**

Ajouter à la fin de `tests/test_storage.py` :

```python
import json


def test_save_session_creates_json(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    session = {
        "session_id": "abc-123",
        "demandeur": "Jean Dupont",
        "fiche_state": {},
        "history": [],
        "status": "ongoing",
        "finalized": False,
        "forced": False,
        "created_at": "2026-04-24T10:00:00",
        "md_path": None,
    }
    storage.save_session("abc-123", session)
    path = tmp_path / "sessions" / "abc-123.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["demandeur"] == "Jean Dupont"


def test_load_all_sessions_returns_all(tmp_path, monkeypatch):
    import storage
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    monkeypatch.setattr(storage, "SESSIONS_DIR", sessions_dir)
    for sid in ["s1", "s2"]:
        (sessions_dir / f"{sid}.json").write_text(
            json.dumps({"session_id": sid, "demandeur": "A"}), encoding="utf-8"
        )
    result = storage.load_all_sessions()
    assert set(result.keys()) == {"s1", "s2"}


def test_load_all_sessions_ignores_corrupt(tmp_path, monkeypatch):
    import storage
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    monkeypatch.setattr(storage, "SESSIONS_DIR", sessions_dir)
    (sessions_dir / "bad.json").write_text("not-json", encoding="utf-8")
    result = storage.load_all_sessions()
    assert result == {}


def test_delete_session_removes_json_and_md(tmp_path, monkeypatch):
    import storage
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    monkeypatch.setattr(storage, "SESSIONS_DIR", sessions_dir)
    json_path = sessions_dir / "abc-123.json"
    json_path.write_text("{}", encoding="utf-8")
    md_path = tmp_path / "fiches" / "test.md"
    md_path.parent.mkdir()
    md_path.write_text("# Test", encoding="utf-8")
    session = {"md_path": str(md_path)}
    storage.delete_session("abc-123", session)
    assert not json_path.exists()
    assert not md_path.exists()


def test_delete_session_no_md_path(tmp_path, monkeypatch):
    import storage
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    monkeypatch.setattr(storage, "SESSIONS_DIR", sessions_dir)
    json_path = sessions_dir / "abc-123.json"
    json_path.write_text("{}", encoding="utf-8")
    storage.delete_session("abc-123", {"md_path": None})
    assert not json_path.exists()
```

- [ ] **Step 2 : Vérifier que les tests échouent**

```bash
cd "C:\Users\Admin\Documents\Projet 4 - FDCU"
pytest tests/test_storage.py::test_save_session_creates_json tests/test_storage.py::test_load_all_sessions_returns_all tests/test_storage.py::test_load_all_sessions_ignores_corrupt tests/test_storage.py::test_delete_session_removes_json_and_md tests/test_storage.py::test_delete_session_no_md_path -v
```

Attendu : 5 FAILED (ImportError ou AttributeError sur les nouvelles fonctions)

- [ ] **Step 3 : Implémenter les fonctions dans `storage.py`**

En haut du fichier, ajouter `import json` après les imports existants :

```python
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
```

Après la ligne `BACKLOG_PATH = Path("backlog.xlsx")`, ajouter :

```python
SESSIONS_DIR = Path("sessions")
```

Ajouter ces trois fonctions à la fin de `storage.py` :

```python
def save_session(session_id: str, session: dict) -> None:
    SESSIONS_DIR.mkdir(exist_ok=True)
    path = SESSIONS_DIR / f"{session_id}.json"
    path.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")


def load_all_sessions() -> dict:
    sessions = {}
    if not SESSIONS_DIR.exists():
        return sessions
    for path in SESSIONS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            sessions[data["session_id"]] = data
        except Exception:
            pass
    return sessions


def delete_session(session_id: str, session: dict) -> None:
    json_path = SESSIONS_DIR / f"{session_id}.json"
    if json_path.exists():
        json_path.unlink()
    md_path = session.get("md_path")
    if md_path:
        p = Path(md_path)
        if p.exists():
            p.unlink()
```

- [ ] **Step 4 : Vérifier que les tests passent**

```bash
pytest tests/test_storage.py -v
```

Attendu : tous les tests PASS (anciens + nouveaux)

- [ ] **Step 5 : Commit**

```bash
git add storage.py tests/test_storage.py
git commit -m "feat: session persistence - save/load/delete JSON in storage.py"
```

---

## Task 2 — Startup + enrichissement du dict session + appels `save_session` dans `main.py`

**Files:**
- Modify: `main.py`
- Test: `tests/test_api.py`

- [ ] **Step 1 : Écrire les tests qui échouent**

Ajouter à la fin de `tests/test_api.py` :

```python
def test_create_session_saves_json(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test persist"})
    assert resp.status_code == 200
    sid = resp.json()["session_id"]
    json_path = tmp_path / "sessions" / f"{sid}.json"
    assert json_path.exists()
    import json as json_lib
    data = json_lib.loads(json_path.read_text(encoding="utf-8"))
    assert data["demandeur"] == "Alice"
    assert data["finalized"] is False
    assert "created_at" in data


def test_chat_saves_json(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    mock_chat = {"message": "Suite.", "fiche_update": {}, "status": "ongoing"}
    with patch("agent.chat", return_value=mock_chat):
        c.post("/chat", json={"session_id": sid, "message": "Bonjour"})
    import json as json_lib
    data = json_lib.loads((tmp_path / "sessions" / f"{sid}.json").read_text(encoding="utf-8"))
    assert len(data["history"]) == 2  # user + assistant
```

- [ ] **Step 2 : Vérifier que les tests échouent**

```bash
pytest tests/test_api.py::test_create_session_saves_json tests/test_api.py::test_chat_saves_json -v
```

Attendu : FAILED (save_session non appelé)

- [ ] **Step 3 : Modifier `main.py`**

Ajouter l'import `datetime` en haut :

```python
import uuid
from datetime import datetime
from pathlib import Path
```

Remplacer le bloc `@app.post("/session")` par :

```python
@app.post("/session")
async def create_session(data: SessionCreate):
    session_id = str(uuid.uuid4())
    fiche_state = agent.initial_fiche_state()
    fiche_state["nom_demande"] = {"value": data.nom_demande, "status": "validated"}

    session = {
        "session_id": session_id,
        "demandeur": data.demandeur,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "history": [],
        "fiche_state": fiche_state,
        "status": "ongoing",
        "finalized": False,
        "forced": False,
        "md_path": None,
    }

    result = agent.chat(session["history"], fiche_state)
    session["history"].append({"role": "assistant", "content": result["message"]})
    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    sessions[session_id] = session
    storage.save_session(session_id, session)

    return {
        "session_id": session_id,
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }
```

Remplacer le bloc `@app.post("/chat")` par :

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

    storage.save_session(data.session_id, session)

    return {
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }
```

Remplacer le bloc `@app.post("/finalize")` par :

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
    session["forced"] = data.forced
    storage.save_session(data.session_id, session)

    return {
        "md_path": str(md_path),
        "score": evaluation["score"],
        "summary": evaluation["summary"],
    }
```

Ajouter le startup hook juste après `sessions: dict[str, dict] = {}` :

```python
@app.on_event("startup")
async def startup_event():
    loaded = storage.load_all_sessions()
    sessions.update(loaded)
```

- [ ] **Step 4 : Vérifier que les tests passent**

```bash
pytest tests/test_api.py -v
```

Attendu : tous PASS

- [ ] **Step 5 : Commit**

```bash
git add main.py tests/test_api.py
git commit -m "feat: persist sessions to disk on each interaction, reload on startup"
```

---

## Task 3 — Nouveaux endpoints dans `main.py`

**Files:**
- Modify: `main.py`
- Test: `tests/test_api.py`

- [ ] **Step 1 : Écrire les tests qui échouent**

Ajouter à la fin de `tests/test_api.py` :

```python
def test_list_sessions_returns_all(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        c.post("/session", json={"demandeur": "Alice", "nom_demande": "A"})
        c.post("/session", json={"demandeur": "Bob", "nom_demande": "B"})
    resp = c.get("/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert all("session_id" in s for s in data)
    assert all("nom_demande" in s for s in data)


def test_get_session_returns_full_state(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    resp = c.get(f"/sessions/{sid}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["demandeur"] == "Alice"
    assert "history" in data
    assert "fiche_state" in data


def test_get_session_unknown_returns_404(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
    resp = c.get("/sessions/nonexistent")
    assert resp.status_code == 404


def test_delete_session_removes_it(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    resp = c.delete(f"/sessions/{sid}")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert c.get(f"/sessions/{sid}").status_code == 404
```

- [ ] **Step 2 : Vérifier que les tests échouent**

```bash
pytest tests/test_api.py::test_list_sessions_returns_all tests/test_api.py::test_get_session_returns_full_state tests/test_api.py::test_get_session_unknown_returns_404 tests/test_api.py::test_delete_session_removes_it -v
```

Attendu : 4 FAILED (404 ou méthode non trouvée)

- [ ] **Step 3 : Ajouter les 3 endpoints à `main.py`**

Ajouter avant le dernier endpoint `@app.get("/pdf/{session_id}")` :

```python
@app.get("/sessions")
async def list_sessions():
    result = []
    for sid, s in sessions.items():
        result.append({
            "session_id": sid,
            "demandeur": s.get("demandeur", ""),
            "nom_demande": s["fiche_state"].get("nom_demande", {}).get("value", ""),
            "status": s.get("status", "ongoing"),
            "finalized": s.get("finalized", False),
            "forced": s.get("forced", False),
            "created_at": s.get("created_at", ""),
        })
    result.sort(key=lambda x: x["created_at"], reverse=True)
    return result


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")
    return session


@app.delete("/sessions/{session_id}")
async def delete_session_endpoint(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")
    storage.delete_session(session_id, session)
    del sessions[session_id]
    return {"ok": True}
```

- [ ] **Step 4 : Vérifier que tous les tests passent**

```bash
pytest tests/ -v
```

Attendu : tous PASS

- [ ] **Step 5 : Commit**

```bash
git add main.py tests/test_api.py
git commit -m "feat: add GET /sessions, GET /sessions/{id}, DELETE /sessions/{id} endpoints"
```

---

## Task 4 — UI : liste des fiches, reprise et suppression

**Files:**
- Modify: `templates/index.html`

*Pas de tests automatisés pour le frontend — validation manuelle en lançant le serveur.*

- [ ] **Step 1 : Ajouter `sessions`, `init()`, `resumeSession()`, `deleteSession()` dans Alpine**

Remplacer la fonction `fdcuApp()` (le bloc `return { ... }`) en ajoutant les propriétés et méthodes suivantes. La section `return {` devient :

```javascript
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
    forced: false,
    score: 0,
    summary: '',
    ficheState: {},
    sessions: [],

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

    async init() {
      const resp = await fetch('/sessions');
      this.sessions = await resp.json();
    },

    fieldIcon(key) {
      const s = this.ficheState[key]?.status;
      if (s === 'validated') return '✓';
      if (s === 'discussing') return '⏳';
      return '○';
    },

    sessionLabel(s) {
      if (s.finalized && s.forced) return 'Soumis (incomplet)';
      if (s.finalized) return 'Soumis';
      return 'En cours';
    },

    sessionBadgeClass(s) {
      if (s.finalized && s.forced) return 'badge-incomplete';
      if (s.finalized) return 'badge-done';
      return 'badge-ongoing';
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

    async resumeSession(sid) {
      this.loading = true;
      try {
        const resp = await fetch(`/sessions/${sid}`);
        const data = await resp.json();
        this.sessionId = data.session_id;
        this.demandeur = data.demandeur;
        this.ficheState = data.fiche_state;
        this.status = data.status;
        this.finalized = data.finalized;
        this.forced = data.forced || false;
        this.messages = data.history
          .filter(h => h.role !== 'system')
          .map(h => ({
            id: Math.random(),
            role: h.role === 'assistant' ? 'agent' : 'user',
            content: h.content,
          }));
        this.$nextTick(() => {
          const el = this.$refs.chatBox;
          if (el) el.scrollTop = el.scrollHeight;
          if (this.$refs.inputBox) this.$refs.inputBox.focus();
        });
      } finally {
        this.loading = false;
      }
    },

    async deleteSession(sid) {
      if (!confirm('Supprimer cette fiche ? Cette action est irréversible.')) return;
      await fetch(`/sessions/${sid}`, { method: 'DELETE' });
      this.sessions = this.sessions.filter(s => s.session_id !== sid);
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
```

- [ ] **Step 2 : Ajouter les styles des badges dans `<style>`**

Ajouter avant la balise `</style>` :

```css
    .sessions-list { margin-top: 28px; }
    .sessions-list h3 { margin-bottom: 12px; color: #2c3e50; font-size: 0.95rem; }
    .sessions-table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    .sessions-table th { text-align: left; padding: 8px 10px; border-bottom: 2px solid #ddd; color: #666; font-weight: 600; text-transform: uppercase; font-size: 0.75rem; letter-spacing: 0.4px; }
    .sessions-table td { padding: 8px 10px; border-bottom: 1px solid #f0f0f0; vertical-align: middle; }
    .sessions-table tr:last-child td { border-bottom: none; }
    .sessions-table tr:hover td { background: #f8f9fa; }
    .badge-sm { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 0.75rem; font-weight: 600; }
    .badge-ongoing { background: #d6eaf8; color: #1a6fa0; }
    .badge-done { background: #d5f5e3; color: #1e8449; }
    .badge-incomplete { background: #fdebd0; color: #a04000; }
    .btn-sm { padding: 5px 12px; font-size: 0.8rem; border: none; border-radius: 6px; cursor: pointer; font-weight: 600; }
    .btn-resume { background: #2c3e50; color: white; }
    .btn-resume:hover { background: #34495e; }
    .btn-delete { background: #e74c3c; color: white; margin-left: 6px; }
    .btn-delete:hover { background: #c0392b; }
```

- [ ] **Step 3 : Ajouter la liste des fiches dans le HTML**

Remplacer la balise `</div>` qui ferme `.setup-card` (après le bouton Démarrer) par :

```html
      <button class="btn btn-primary" @click="startSession()" :disabled="loading || !demandeur.trim() || !nomDemande.trim()">
        <span x-show="!loading">Démarrer</span>
        <span x-show="loading"><span class="spinner"></span> Connexion...</span>
      </button>

      <div class="sessions-list" x-show="sessions.length > 0">
        <h3>Fiches existantes</h3>
        <table class="sessions-table">
          <thead>
            <tr>
              <th>Nom</th>
              <th>Demandeur</th>
              <th>Statut</th>
              <th>Date</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <template x-for="s in sessions" :key="s.session_id">
              <tr>
                <td x-text="s.nom_demande || '(sans nom)'"></td>
                <td x-text="s.demandeur"></td>
                <td><span :class="'badge-sm ' + sessionBadgeClass(s)" x-text="sessionLabel(s)"></span></td>
                <td x-text="s.created_at ? s.created_at.slice(0, 10) : ''"></td>
                <td>
                  <button class="btn-sm btn-resume" x-show="!s.finalized" @click="resumeSession(s.session_id)" :disabled="loading">Reprendre</button>
                  <button class="btn-sm btn-delete" @click="deleteSession(s.session_id)" :disabled="loading">Supprimer</button>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </div>
  </div>
```

> **Note :** Supprimer l'ancienne balise `</div></div>` qui fermait `.setup-card` et `.setup`.

- [ ] **Step 4 : Validation manuelle**

Lancer le serveur :
```bash
cd "C:\Users\Admin\Documents\Projet 4 - FDCU"
uvicorn main:app --reload
```

Vérifier :
1. La home affiche le formulaire + "Fiches existantes" vide au premier lancement
2. Créer une session → aller dans le chat
3. Recharger la page → la fiche apparaît dans la liste avec statut "En cours"
4. Cliquer "Reprendre" → le chat se restaure avec l'historique
5. Forcer la finalisation → recharger → statut "Soumis (incomplet)" en orange
6. Cliquer "Supprimer" → la ligne disparaît

- [ ] **Step 5 : Lancer la suite de tests complète**

```bash
pytest tests/ -v
```

Attendu : tous PASS

- [ ] **Step 6 : Commit**

```bash
git add templates/index.html
git commit -m "feat: session list with resume and delete on home page"
```

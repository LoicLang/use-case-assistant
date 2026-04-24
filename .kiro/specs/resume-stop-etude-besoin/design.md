# Design Document — Reprise et arrêt d'une étude de besoin

## Overview

Cette fonctionnalité ajoute la **persistance des sessions FDCU sur disque** et deux nouvelles capacités utilisateur : reprendre une session interrompue et l'arrêter explicitement.

Actuellement, les sessions vivent uniquement en mémoire (`sessions: dict[str, dict]` dans `main.py`). Un redémarrage du serveur ou une fermeture de navigateur efface tout. L'objectif est de persister chaque session dans un fichier JSON dédié, de charger automatiquement les sessions au démarrage, et d'exposer les endpoints nécessaires à la gestion du cycle de vie des sessions.

Le périmètre de ce design couvre :
- Un nouveau module `session_store.py` responsable de la persistance (lecture/écriture/suppression de fichiers JSON)
- Deux nouveaux endpoints API : `GET /sessions` et `DELETE /session/{session_id}`
- La mise à jour de `main.py` pour persister après chaque opération et charger au démarrage
- La mise à jour de `templates/index.html` pour afficher la liste des sessions reprises

---

## Architecture

```mermaid
graph TD
    Browser["Navigateur (Alpine.js)"]
    API["FastAPI — main.py"]
    Agent["agent.py (LLM Mistral)"]
    Store["session_store.py (nouveau)"]
    Storage["storage.py (existant)"]
    FS_Sessions["sessions/*.json"]
    FS_Fiches["fiches/*.md"]
    FS_Backlog["backlog.xlsx"]

    Browser -->|POST /session\nPOST /chat\nPOST /finalize\nDELETE /session/{id}\nGET /sessions| API
    API --> Agent
    API --> Store
    API --> Storage
    Store -->|read/write/delete| FS_Sessions
    Storage --> FS_Fiches
    Storage --> FS_Backlog
```

**Principe de séparation des responsabilités :**
- `session_store.py` : persistance JSON des sessions (cycle de vie complet)
- `storage.py` : génération des artefacts métier (Markdown, Excel, PDF) — inchangé
- `agent.py` : logique conversationnelle LLM — inchangé
- `main.py` : orchestration HTTP, appels à session_store après chaque mutation

---

## Components and Interfaces

### Nouveau module : `session_store.py`

```python
SESSIONS_DIR = Path("sessions")

def save_session(session_id: str, session: dict) -> None:
    """Persiste la session dans sessions/{session_id}.json (écriture atomique)."""

def load_session(session_id: str) -> dict:
    """Charge et valide une session depuis sessions/{session_id}.json.
    Lève FileNotFoundError si absent, ValueError si champs manquants ou JSON invalide."""

def delete_session(session_id: str) -> None:
    """Supprime sessions/{session_id}.json.
    Lève FileNotFoundError si absent."""

def load_all_active_sessions() -> dict[str, dict]:
    """Charge toutes les sessions non finalisées depuis sessions/.
    Ignore silencieusement les fichiers corrompus (log warning)."""

def list_active_sessions() -> list[dict]:
    """Retourne la liste des sessions non finalisées avec les champs :
    session_id, demandeur, nom_demande, statut, progression."""

def _compute_progression(fiche_state: dict) -> str:
    """Calcule 'X/10 champs validés' à partir du fiche_state."""
```

**Champs obligatoires validés au chargement :**
`session_id`, `demandeur`, `history`, `fiche_state`, `status`, `finalized`

**Écriture atomique :** écriture dans un fichier temporaire `.tmp` puis `rename()` (atomique sur POSIX, best-effort sur Windows).

### Modifications de `main.py`

**Démarrage de l'application :**
```python
@app.on_event("startup")
async def startup_event():
    sessions.update(session_store.load_all_active_sessions())
```

**Nouveaux endpoints :**

```python
@app.get("/sessions")
async def list_sessions() -> list[dict]:
    """Retourne la liste des sessions actives (non finalisées)."""

@app.delete("/session/{session_id}")
async def delete_session(session_id: str):
    """Supprime une session en mémoire et sur disque.
    409 si finalisée, 404 si introuvable."""
```

**Modifications des endpoints existants :**
- `POST /session` → appel `session_store.save_session()` avant le `return`
- `POST /chat` → fallback `session_store.load_session()` si absent de la mémoire + `save_session()` après mise à jour
- `POST /finalize` → `save_session()` après mise à jour de `finalized` et `md_path`

### Modifications de `templates/index.html`

Ajout d'une section "Sessions en cours" sur l'écran d'accueil (avant le formulaire de nouvelle session) :
- Appel `GET /sessions` au chargement de la page
- Affichage d'une carte par session : nom de la demande, demandeur, progression, bouton "Reprendre", bouton "Arrêter"
- Bouton "Reprendre" : restaure `sessionId`, `ficheState`, `demandeur`, `messages` (historique) et bascule vers l'interface de chat
- Bouton "Arrêter" : confirmation native `confirm()` puis `DELETE /session/{id}`, rafraîchissement de la liste
- Message "Aucune étude de besoin en cours." si liste vide

---

## Data Models

### Format JSON d'une session persistée

```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "demandeur": "Jean Dupont",
  "history": [
    {"role": "assistant", "content": "Bonjour ! ..."},
    {"role": "user", "content": "Je veux automatiser..."}
  ],
  "fiche_state": {
    "nom_demande": {"value": "Automatisation courrier", "status": "validated"},
    "description_besoin": {"value": "", "status": "pending"},
    "...": "..."
  },
  "status": "ongoing",
  "finalized": false,
  "md_path": null
}
```

### Réponse de `GET /sessions`

```json
[
  {
    "session_id": "550e8400-...",
    "demandeur": "Jean Dupont",
    "nom_demande": "Automatisation courrier",
    "statut": "ongoing",
    "progression": "3/10 champs validés"
  }
]
```

### Réponse de `DELETE /session/{session_id}`

- **200** : `{"message": "Session supprimée"}`
- **404** : `{"detail": "Session introuvable"}`
- **409** : `{"detail": "La session est déjà finalisée et ne peut pas être supprimée"}`

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1 : Round-trip de sérialisation JSON

*For any* session valide (avec des données variées : historique long, caractères UTF-8, fiche_state partiellement rempli), sauvegarder puis recharger la session doit produire un objet sémantiquement équivalent à l'original.

**Validates: Requirements 5.1, 5.4**

### Property 2 : Validation des champs obligatoires

*For any* dictionnaire JSON chargé depuis le disque auquel il manque au moins un champ obligatoire parmi (`session_id`, `demandeur`, `history`, `fiche_state`, `status`, `finalized`), le chargement doit lever une `ValueError` dont le message identifie le champ manquant.

**Validates: Requirements 5.2, 5.3**

### Property 3 : Complétude de la persistance

*For any* session avec des données arbitraires, le fichier JSON produit par `save_session` doit contenir tous les champs obligatoires avec des valeurs sémantiquement équivalentes à celles de la session originale.

**Validates: Requirements 1.1, 5.1**

---

## Error Handling

| Situation | Comportement |
|---|---|
| `session_id` absent de la mémoire ET du disque | `404 Session introuvable` |
| Fichier JSON corrompu (JSON invalide) | `404 Session introuvable` (après log warning) |
| Champ obligatoire manquant dans le JSON | `404 Session introuvable` (ValueError interceptée) |
| `DELETE` sur session finalisée | `409 La session est déjà finalisée et ne peut pas être supprimée` |
| Erreur d'écriture disque dans `save_session` | Exception propagée → `500` FastAPI par défaut |
| Répertoire `sessions/` absent | Créé automatiquement par `save_session` et `load_all_active_sessions` |

**Stratégie de chargement au démarrage :** les fichiers corrompus sont ignorés silencieusement avec un `logging.warning`, pour ne pas bloquer le démarrage du serveur.

**Fallback mémoire → disque dans `POST /chat` :** si la session n'est pas en mémoire (ex. redémarrage serveur entre deux messages), on tente `load_session()`. Si le chargement réussit, la session est réinjectée dans `sessions` pour les requêtes suivantes.

---

## Testing Strategy

### Approche duale

Les tests combinent des **tests unitaires** (exemples concrets, cas limites) et des **tests basés sur les propriétés** (couverture large via génération aléatoire).

**Bibliothèque PBT choisie :** [Hypothesis](https://hypothesis.readthedocs.io/) (Python, mature, intégration pytest native).

### Tests unitaires — `tests/test_session_store.py`

- `save_session` crée le fichier JSON dans `sessions/`
- `save_session` crée le répertoire `sessions/` s'il n'existe pas
- `load_session` retourne la session correcte
- `load_session` lève `FileNotFoundError` si fichier absent
- `load_session` lève `ValueError` si JSON corrompu
- `load_session` lève `ValueError` avec message descriptif si champ manquant
- `delete_session` supprime le fichier
- `delete_session` lève `FileNotFoundError` si fichier absent
- `load_all_active_sessions` ne charge que les sessions non finalisées
- `load_all_active_sessions` ignore les fichiers corrompus
- `list_active_sessions` retourne les bons champs avec progression calculée
- `_compute_progression` compte correctement les champs validés

### Tests unitaires — `tests/test_api.py` (extensions)

- `POST /session` crée le fichier de persistance
- `POST /chat` met à jour le fichier de persistance
- `POST /chat` avec session absente de la mémoire charge depuis le disque
- `POST /finalize` met à jour `finalized: true` dans le fichier
- `GET /sessions` retourne uniquement les sessions non finalisées
- `DELETE /session/{id}` retourne 200 et supprime mémoire + fichier
- `DELETE /session/{id}` retourne 404 si session inconnue
- `DELETE /session/{id}` retourne 409 si session finalisée

### Tests basés sur les propriétés — `tests/test_session_store_properties.py`

Chaque test utilise `@given` de Hypothesis avec minimum 100 itérations.

**Property 1 — Round-trip de sérialisation :**
```python
# Feature: resume-stop-etude-besoin, Property 1: round-trip JSON
@given(session=st_session())
@settings(max_examples=100)
def test_session_roundtrip(tmp_path, session):
    save_session(session["session_id"], session, sessions_dir=tmp_path)
    loaded = load_session(session["session_id"], sessions_dir=tmp_path)
    assert loaded == session
```

**Property 2 — Validation des champs obligatoires :**
```python
# Feature: resume-stop-etude-besoin, Property 2: validation champs obligatoires
@given(missing_field=st.sampled_from(REQUIRED_FIELDS))
@settings(max_examples=100)
def test_missing_field_raises_value_error(tmp_path, missing_field):
    session = make_valid_session()
    del session[missing_field]
    # écriture directe du JSON incomplet
    path = tmp_path / f"{session.get('session_id', 'x')}.json"
    path.write_text(json.dumps(session), encoding="utf-8")
    with pytest.raises(ValueError, match=missing_field):
        load_session(session.get("session_id", "x"), sessions_dir=tmp_path)
```

**Property 3 — Complétude de la persistance :**
```python
# Feature: resume-stop-etude-besoin, Property 3: complétude persistance
@given(session=st_session())
@settings(max_examples=100)
def test_save_persists_all_required_fields(tmp_path, session):
    save_session(session["session_id"], session, sessions_dir=tmp_path)
    raw = json.loads((tmp_path / f"{session['session_id']}.json").read_text(encoding="utf-8"))
    for field in REQUIRED_FIELDS:
        assert field in raw
        assert raw[field] == session[field]
```

**Stratégie de génération (`st_session`) :** sessions avec historiques de longueur variable (0 à 20 messages), fiche_state avec statuts aléatoires, demandeur avec caractères UTF-8 (accents, espaces), `finalized` booléen aléatoire.

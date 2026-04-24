# Session Persistence & Fiche Management — Design Spec

**Date :** 2026-04-24  
**Statut :** Approuvé  
**Scope :** Persistance des sessions sur disque + liste/reprise/suppression des fiches depuis la home page

---

## 1. Objectif

Permettre à l'utilisateur de :
- Retrouver toutes ses fiches (en cours et finalisées) sur la page d'accueil
- Reprendre une session "en cours" avec l'historique complet du chat
- Supprimer une fiche (en cours ou finalisée)

---

## 2. Persistance des sessions

### 2.1 Format

Chaque session est sauvegardée dans `sessions/<session_id>.json` :

```json
{
  "session_id": "uuid",
  "demandeur": "Jean Dupont",
  "created_at": "2026-04-24T10:30:00",
  "history": [...],
  "fiche_state": { ... },
  "status": "ongoing|ready_to_submit",
  "finalized": false,
  "forced": false,
  "md_path": null
}
```

### 2.2 Déclencheurs d'écriture

Le fichier JSON est écrit (ou mis à jour) après chaque opération :
- `POST /session` → création initiale
- `POST /chat` → mise à jour après chaque message
- `POST /finalize` → mise à jour finale avec `finalized: true` et `md_path`

### 2.3 Chargement au démarrage

Au démarrage du serveur (`startup` FastAPI), on scanne `sessions/` et on charge tous les JSON en mémoire dans le dict `sessions`. Sessions corrompues ignorées silencieusement.

---

## 3. Nouveaux endpoints

### `GET /sessions`
Retourne la liste de toutes les sessions, triées par `created_at` décroissant :
```json
[
  {
    "session_id": "...",
    "demandeur": "Jean Dupont",
    "nom_demande": "Automatisation courrier",
    "status": "ongoing",
    "finalized": false,
    "created_at": "2026-04-24T10:30:00"
  }
]
```

### `DELETE /sessions/{session_id}`
Supprime :
1. `sessions/<session_id>.json`
2. Le fichier `.md` référencé dans `md_path` (si présent)
3. La session du dict mémoire

La ligne dans `backlog.xlsx` n'est **pas** supprimée automatiquement (POC : le gestionnaire gère le backlog dans Excel).

Retourne `{"ok": true}`.

### `GET /sessions/{session_id}`
Retourne l'état complet d'une session pour la restauration côté frontend.

---

## 4. Reprise de session

Quand l'utilisateur clique "Reprendre" sur une fiche "en cours" :
1. Le frontend appelle `GET /sessions/{session_id}`
2. Il restaure `ficheState`, `messages` (history), `status`, `demandeur`
3. Il passe directement à l'écran de chat (sans repasser par le formulaire)

Le `session_id` existant est réutilisé — aucune nouvelle session n'est créée.

---

## 5. UI — Home page

La page d'accueil affiche deux zones :

### Zone haute — Formulaire "Nouvelle demande" (inchangé)

### Zone basse — "Fiches existantes"

Tableau simple avec colonnes : **Nom**, **Demandeur**, **Statut**, **Date**, **Actions**

Statuts affichés :
| Valeur interne | Libellé affiché | Couleur |
|---|---|---|
| `finalized: false` | En cours | bleu |
| `finalized: true` et `forced: false` | Soumis | vert |
| `finalized: true` et `forced: true` | Soumis (incomplet) | orange |

Actions disponibles :
- **En cours** → bouton "Reprendre"
- **Finalisé** → bouton "Supprimer" (avec confirm)
- **En cours** → bouton "Supprimer" (avec confirm)

La liste se rafraîchit au chargement de la page (`GET /sessions` appelé au `init` Alpine).

---

## 6. Fichiers modifiés

| Fichier | Changement |
|---|---|
| `storage.py` | Ajout de `save_session()`, `load_all_sessions()`, `delete_session()` |
| `main.py` | Startup hook, nouveaux endpoints `GET /sessions`, `GET /sessions/{id}`, `DELETE /sessions/{id}`, appel `save_session()` dans `/session`, `/chat`, `/finalize` |
| `templates/index.html` | Ajout de la liste des fiches + logique de reprise dans Alpine.js |

---

## 7. Hors scope

- Modification des fiches finalisées (suppression uniquement)
- Authentification / multi-utilisateurs
- Pagination de la liste (POC, volumétrie faible)
- Export PDF depuis la liste (toujours accessible via session active)

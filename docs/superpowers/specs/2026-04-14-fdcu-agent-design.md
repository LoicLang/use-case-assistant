# FDCU Agent — Design Spec

**Date :** 2026-04-14  
**Statut :** Approuvé  
**Scope :** POC local, usage mono-utilisateur (un gestionnaire + des demandeurs occasionnels)

---

## 1. Objectif

Construire un agent conversationnel web (POC local) qui :
- Guide un demandeur dans la complétion d'une fiche FDCU via un dialogue structuré
- Challenge les réponses jusqu'à estimer la fiche suffisamment complète et cohérente
- Offre une vue live de la fiche en cours de remplissage
- Stocke la fiche finalisée en Markdown et met à jour un backlog Excel
- Génère un PDF à la demande lors de la finalisation

---

## 2. Architecture

```
fdcu-agent/
├── main.py                        # FastAPI app, routes, SSE endpoints
├── agent.py                       # Logique de dialogue et évaluation qualité
├── storage.py                     # Écriture .md, mise à jour backlog.xlsx
├── templates/
│   └── index.html                 # UI split-pane (Alpine.js via CDN)
├── fiches/                        # Fiches finalisées (.md)
├── exports/                       # PDFs générés
├── backlog.xlsx                   # Backlog gestionnaire
└── FDCU_declaration_besoin.json   # Template source (existant)
```

**Pas de base de données.** Sessions en mémoire (dict Python) pendant la durée de vie du serveur. Persistance uniquement via fichiers.

---

## 3. Stack technique

| Composant | Choix |
|---|---|
| Backend | FastAPI (Python) |
| LLM | Mistral Small 4 (`mistral-small-2603`) via API Mistral |
| Client LLM | `openai` Python SDK pointé sur `https://api.mistral.ai/v1` |
| Streaming | Server-Sent Events (SSE) |
| Frontend | HTML + Alpine.js (CDN), pas de build step |
| Stockage fiches | Fichiers `.md` |
| Backlog | `backlog.xlsx` via `openpyxl` |
| Export PDF | `weasyprint` (Markdown → HTML → PDF) |

Lancement : `uvicorn main:app --reload` — un seul processus, accès sur `http://localhost:8000`.

---

## 4. Flux utilisateur

### 4.1 Démarrage de session
1. L'utilisateur ouvre `http://localhost:8000`
2. Il saisit son **prénom/nom** et le **nom de la demande**
3. Une session est créée en mémoire avec un état de fiche vide

### 4.2 Dialogue de complétion
1. L'agent démarre en accueillant le demandeur et en expliquant le processus
2. Il aborde les champs de la fiche un par un (ordre du JSON template)
3. Pour chaque réponse :
   - Il met à jour l'état interne de la fiche
   - Il envoie un événement SSE `fiche_update` → la vue droite se met à jour
   - Il évalue silencieusement la qualité selon la rubrique (voir §5)
   - Si insuffisant : il relance avec une question ciblée
   - Si validé : il passe au champ suivant
4. Quand tous les champs sont jugés valides : l'agent envoie un signal de complétion et affiche un bouton "Soumettre"

### 4.3 Finalisation
Deux chemins déclenchent la finalisation :
- **Soumission normale** : l'agent a validé tous les champs
- **Forcer la finalisation** : bouton disponible à tout moment dans l'UI → soumet avec le flag `forced: true`

À la finalisation :
1. Génération du fichier `.md` dans `fiches/`
2. Génération du score qualité (1-5) et du résumé (2 phrases) par le LLM
3. Mise à jour de `backlog.xlsx`
4. Affichage d'un bouton "Télécharger PDF" → génération à la demande dans `exports/`

---

## 5. Agent — Logique et prompt

### 5.1 Rubrique de qualité (system prompt)
L'agent évalue chaque champ selon ces critères :
- Rédigé en phrases complètes (pas de réponse à un mot)
- Le **besoin** est justifié par un problème concret et observable
- Le **process actuel** décrit au moins 3 étapes avec acteurs identifiés et durées estimées
- Les **gains quantitatifs** sont chiffrés (j/h, ETP, %) ou explicitement déclarés "non estimables + raison"
- **Cohérence inter-champs** : les volumes et gains sont compatibles entre eux

### 5.2 Mécanique de session
- L'historique complet du chat est envoyé à chaque appel API (context window 256k de Mistral Small 4)
- L'état de la fiche est un dict JSON maintenu côté serveur, mis à jour après chaque message
- Le LLM retourne ses messages en JSON structuré : `{"message": "...", "fiche_update": {...}, "status": "ongoing|ready|complete"}`

### 5.3 SSE — Événements
| Event | Payload | Usage |
|---|---|---|
| `message_chunk` | token texte | Streaming du message agent dans le chat |
| `fiche_update` | dict champs mis à jour | Rafraîchissement de la vue droite |
| `status` | `ready_to_submit` ou `complete` | Affichage du bouton Soumettre |

---

## 6. UI — Vue split-pane

```
┌────────────────────────┬──────────────────────────────────────┐
│   CHAT                 │   FICHE EN COURS                     │
│                        │                                      │
│  Agent: Bonjour Paul,  │  ┌──────────────────────────────┐   │
│  parlez-moi du besoin  │  │ FICHE FDCU                   │   │
│  que vous souhaitez    │  │ Demandeur: Paul D.  ● En cours│   │
│  adresser...           │  ├──────────────────────────────┤   │
│                        │  │ Besoin              ✓         │   │
│  Paul: On perd du      │  │ "Les équipes perdent..."     │   │
│  temps sur...          │  ├──────────────────────────────┤   │
│                        │  │ Process actuel      ⏳        │   │
│  Agent: Pouvez-vous    │  ├──────────────────────────────┤   │
│  préciser combien      │  │ Documents en entrée ○        │   │
│  d'heures par semaine? │  │ ...                          │   │
│                        │  └──────────────────────────────┘   │
│  [Zone de saisie    ]  │  [Forcer la finalisation]           │
└────────────────────────┴──────────────────────────────────────┘
```

**Badges de statut :**
- `✓` — champ validé par l'agent
- `⏳` — champ en cours de discussion
- `○` — champ non encore abordé

**Bouton "Forcer la finalisation"** : toujours visible, déclenche la finalisation immédiate. La fiche sera marquée `Soumis (incomplet)` dans le backlog si des champs sont encore `○`.

---

## 7. Stockage

### 7.1 Fiche Markdown
**Chemin :** `fiches/YYYY-MM-DD_slug-nom-demande.md`

```markdown
# Fiche FDCU — [Nom de la demande]

**Demandeur :** Prénom Nom
**Date :** YYYY-MM-DD
**Statut :** Soumis | Soumis (incomplet)

## Besoin / Problématique
[contenu]

## Process actuel
[contenu]

## Documents en entrée
[contenu]

## Attendu cible
[contenu]

## Volumes et périmètres actuels
[contenu]

## Volumes et périmètres cibles
[contenu]

## Impact
[contenu]

## Gains qualitatifs
[contenu]

## Gains quantitatifs
[contenu]
```

### 7.2 Backlog Excel
**Chemin :** `backlog.xlsx` (racine du projet)

Colonnes :
| Colonne | Source |
|---|---|
| Nom de la demande | `nom_demande` |
| Demandeur | Saisi en début de session |
| Date soumission | Auto (date système) |
| Statut | `Soumis` / `Soumis (incomplet)` / `Priorisé` / `Rejeté` |
| Gains quantitatifs | `gains_quantitatifs` |
| Score qualité (1-5) | Généré par LLM à la soumission |
| Résumé | 2 phrases générées par LLM |
| Lien fiche | Chemin relatif vers le `.md` |

Le gestionnaire peut modifier la colonne **Statut** directement dans Excel. Les autres colonnes ne sont pas modifiées par l'app après la soumission.

### 7.3 Export PDF
**Chemin :** `exports/YYYY-MM-DD_slug-nom-demande.pdf`  
Généré à la demande via bouton "Télécharger PDF" après soumission. Rendu via `weasyprint` (Markdown → HTML → PDF).

---

## 8. Hors scope (POC)

- Authentification / gestion multi-utilisateurs
- Déploiement distant
- Historique de sessions persisté
- Notifications (email, etc.)
- Interface gestionnaire dédiée (le gestionnaire gère le backlog dans Excel)

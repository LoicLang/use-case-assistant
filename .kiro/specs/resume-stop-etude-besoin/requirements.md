# Requirements Document

## Introduction

Cette fonctionnalité permet à un utilisateur de reprendre une étude de besoin (session FDCU) précédemment interrompue, ou de l'arrêter définitivement avant finalisation. Actuellement, les sessions sont uniquement stockées en mémoire vive du serveur et sont perdues en cas de redémarrage ou de fermeture du navigateur. L'objectif est de persister l'état des sessions sur disque afin de permettre la reprise, et d'offrir un mécanisme explicite d'abandon d'une session en cours.

## Glossaire

- **Session** : Instance d'une étude de besoin FDCU en cours, identifiée par un `session_id` unique, contenant l'historique de conversation, l'état de la fiche et les métadonnées (demandeur, statut).
- **Fiche_State** : Dictionnaire Python représentant l'état courant des champs FDCU (valeur + statut par champ).
- **Historique** : Liste ordonnée des messages échangés entre l'utilisateur et l'agent conversationnel au cours d'une session.
- **Session_Store** : Mécanisme de persistance des sessions sur disque (fichiers JSON dans un répertoire dédié).
- **API** : L'interface FastAPI exposée par `main.py`.
- **Agent** : Le module `agent.py` qui pilote la conversation FDCU via le LLM Mistral.
- **Storage** : Le module `storage.py` qui gère l'écriture des fiches Markdown, du backlog Excel et la génération PDF.

## Requirements

### Requirement 1 : Persistance des sessions sur disque

**User Story :** En tant qu'utilisateur, je veux que ma session FDCU soit sauvegardée automatiquement, afin de ne pas perdre mon travail en cas de fermeture du navigateur ou de redémarrage du serveur.

#### Acceptance Criteria

1. THE Session_Store SHALL persister l'état complet d'une session (demandeur, historique, fiche_state, statut, finalized, md_path) dans un fichier JSON identifié par le `session_id`.
2. WHEN une session est créée via `POST /session`, THE Session_Store SHALL écrire le fichier de persistance correspondant avant de retourner la réponse.
3. WHEN un message est envoyé via `POST /chat`, THE Session_Store SHALL mettre à jour le fichier de persistance après chaque échange.
4. WHEN la session est finalisée via `POST /finalize`, THE Session_Store SHALL mettre à jour le fichier de persistance avec le statut `finalized: true` et le chemin `md_path`.
5. THE Session_Store SHALL stocker les fichiers de persistance dans un répertoire dédié `sessions/` à la racine du projet.
6. IF le répertoire `sessions/` n'existe pas, THEN THE Session_Store SHALL le créer automatiquement au premier accès.

---

### Requirement 2 : Chargement d'une session existante

**User Story :** En tant qu'utilisateur, je veux pouvoir reprendre une étude de besoin interrompue, afin de continuer là où je me suis arrêté sans recommencer depuis le début.

#### Acceptance Criteria

1. WHEN le serveur démarre, THE API SHALL charger en mémoire toutes les sessions persistées non finalisées depuis le répertoire `sessions/`.
2. WHEN une requête `POST /chat` est reçue avec un `session_id` absent de la mémoire, THE API SHALL tenter de charger la session depuis le fichier de persistance correspondant avant de retourner une erreur 404.
3. IF le fichier de persistance d'une session est introuvable ou corrompu, THEN THE API SHALL retourner une erreur HTTP 404 avec le message "Session introuvable".
4. WHEN une session est rechargée depuis le disque, THE Agent SHALL reprendre la conversation en tenant compte de l'historique et de la fiche_state persistés.
5. THE API SHALL exposer un endpoint `GET /sessions` retournant la liste des sessions persistées non finalisées avec les champs : `session_id`, `demandeur`, `nom_demande`, `statut`, `progression` (nombre de champs validés sur le total).

---

### Requirement 3 : Arrêt explicite d'une session

**User Story :** En tant qu'utilisateur, je veux pouvoir abandonner une étude de besoin en cours, afin de libérer les ressources et de ne plus voir cette session dans la liste des sessions actives.

#### Acceptance Criteria

1. THE API SHALL exposer un endpoint `DELETE /session/{session_id}` permettant d'arrêter et supprimer une session.
2. WHEN `DELETE /session/{session_id}` est appelé, THE API SHALL supprimer la session de la mémoire vive.
3. WHEN `DELETE /session/{session_id}` est appelé, THE Session_Store SHALL supprimer le fichier de persistance JSON correspondant.
4. IF la session identifiée par `session_id` est introuvable en mémoire et sur disque, THEN THE API SHALL retourner une erreur HTTP 404 avec le message "Session introuvable".
5. WHEN `DELETE /session/{session_id}` est appelé sur une session déjà finalisée (`finalized: true`), THE API SHALL retourner une erreur HTTP 409 avec le message "La session est déjà finalisée et ne peut pas être supprimée".
6. WHEN une session est supprimée avec succès, THE API SHALL retourner un statut HTTP 200 avec le message "Session supprimée".

---

### Requirement 4 : Affichage de la liste des sessions reprises dans l'interface

**User Story :** En tant qu'utilisateur, je veux voir la liste de mes études de besoin en cours depuis l'interface web, afin de choisir laquelle reprendre ou arrêter.

#### Acceptance Criteria

1. WHEN l'utilisateur accède à la page d'accueil `/`, THE Interface SHALL afficher la liste des sessions non finalisées récupérées via `GET /sessions`.
2. THE Interface SHALL afficher pour chaque session : le nom de la demande, le demandeur, la progression (ex. "4/10 champs validés") et un bouton "Reprendre".
3. THE Interface SHALL afficher pour chaque session un bouton "Arrêter" déclenchant un appel `DELETE /session/{session_id}` après confirmation explicite de l'utilisateur.
4. WHEN l'utilisateur clique sur "Reprendre", THE Interface SHALL restaurer l'état de la conversation (historique affiché, fiche_state) et permettre de continuer l'échange avec l'agent.
5. IF aucune session active n'est disponible, THEN THE Interface SHALL afficher le message "Aucune étude de besoin en cours."

---

### Requirement 5 : Intégrité et cohérence des données persistées

**User Story :** En tant que développeur, je veux que les données persistées soient fiables et cohérentes, afin d'éviter toute corruption ou perte silencieuse de données.

#### Acceptance Criteria

1. THE Session_Store SHALL sérialiser et désérialiser les sessions au format JSON avec encodage UTF-8.
2. WHEN une session est chargée depuis le disque, THE Session_Store SHALL vérifier que les champs obligatoires (`session_id`, `demandeur`, `history`, `fiche_state`, `status`, `finalized`) sont présents.
3. IF un champ obligatoire est absent lors du chargement, THEN THE Session_Store SHALL lever une exception `ValueError` avec un message décrivant le champ manquant.
4. FOR ALL sessions sauvegardées puis rechargées, THE Session_Store SHALL produire un objet session sémantiquement équivalent à l'original (propriété de round-trip).
5. THE Session_Store SHALL écrire les fichiers de persistance de manière atomique afin d'éviter les fichiers partiellement écrits en cas d'interruption.

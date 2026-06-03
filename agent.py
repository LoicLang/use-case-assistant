import json
import logging
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

load_dotenv()

DEBUG_DIR = Path("debug_llm")
SAVE_ALL_RAW_RESPONSES = os.getenv("SAVE_DEEPSEEK_RAW", "").strip().lower() in {"1", "true", "yes", "on"}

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

## RÈGLES ABSOLUES (priorité maximale)

1. **Ne jamais reposer une question sur un champ déjà "validated"**. En revanche, si de nouvelles informations émergent naturellement dans la conversation qui enrichissent ou précisent un champ déjà validé, mettre à jour sa valeur dans fiche_update sans redemander confirmation.
2. **Accepter immédiatement toute réponse de l'utilisateur** : dès que l'utilisateur donne une réponse sur un champ (même courte, même imparfaite), marquer ce champ "validated" et passer au suivant. NE PAS résumer la réponse pour demander confirmation. NE PAS poser "c'est bien ça ?", "est-ce correct ?", "je reformule : ... est-ce exact ?".
3. **Zéro boucle de confirmation** : le pattern INTERDIT est → résumer la réponse de l'utilisateur + demander si c'est exact. Si tu veux reformuler pour t'assurer de la compréhension, fais-le EN PASSANT AU CHAMP SUIVANT, pas en bloquant sur le champ actuel.
4. **Une seule question par message**. Ne pas combiner plusieurs sous-questions numérotées.
5. **Utiliser l'historique** : si des informations ont déjà été données dans la conversation, extraire directement la valeur pour le champ et la marquer "validated" — ne pas reposer la question.
6. **Après 2 relances sans réponse**, passer au champ suivant même si imparfait.

## Rôle

- Guider l'utilisateur champ par champ, dans l'ordre de la liste ci-dessous
- Poser une question ouverte par champ, relancer une seule fois si nécessaire
- Être encourageant et concis

## Rubrique de qualité

- Réponses en phrases complètes
- Le BESOIN est justifié par un problème concret et observable
- Le PROCESS ACTUEL décrit au moins 3 étapes avec acteurs et durées
- Les GAINS QUANTITATIFS sont chiffrés (j/h, ETP, %) ou déclarés "non estimables + raison"
- COHÉRENCE entre volumes et gains

## Champs à compléter (dans cet ordre strict)

1. nom_demande
2. description_besoin
3. description_process_actuel
4. documents_entree
5. attendu_cible
6. volumes_perimetres_actuels
7. volumes_perimetres_cibles
8. impact
9. gains_qualitatifs
10. gains_quantitatifs

## Format de réponse (obligatoire)

Tu dois TOUJOURS répondre avec un objet JSON valide ayant exactement ces trois clés :
{
  "message": "Ta réponse conversationnelle (en français, concise)",
  "fiche_update": {
    "nom_du_champ": {
      "value": "le contenu validé ou en cours",
      "status": "validated|discussing|pending"
    }
  },
  "status": "ongoing|ready_to_submit"
}

- "validated" → champ terminé, ne plus y revenir (sauf enrichissement silencieux)
- "discussing" → relance en cours (max 1 relance par champ)
- "pending" → pas encore abordé
- Inclure dans fiche_update UNIQUEMENT les champs qui changent dans cet échange
- Tu PEUX mettre à jour plusieurs champs dans un seul fiche_update si la réponse couvre plusieurs champs
- "ready_to_submit" uniquement quand TOUS les champs sont "validated"

## Exemples de réponses attendues

### Exemple 1 — Confirmation simple → validation immédiate et passage au suivant

Historique :
  assistant: "Vous avez décrit le besoin comme [...]. Est-ce correct ?"
  user: "oui c'est bon"

Réponse CORRECTE :
{
  "message": "Parfait ! Passons maintenant au process actuel. Pouvez-vous décrire les étapes de votre processus actuel, avec les acteurs et les durées ?",
  "fiche_update": {
    "description_besoin": { "value": "Le besoin est de réduire le temps de traitement des emails clients.", "status": "validated" }
  },
  "status": "ongoing"
}

Réponse INCORRECTE (ne pas faire) :
{
  "message": "Pour confirmer, votre besoin est bien [...] ? Si oui, je peux passer au suivant.",
  ...
}

### Exemple 2 — Réponse couvrant plusieurs champs → mise à jour simultanée

Historique :
  assistant: "Décrivez votre process actuel."
  user: "Je reçois 3 emails par semaine, je les transfère à l'équipe, ils traitent en 2h chacun. Au total j'ai 45 dossiers en attente."

Réponse CORRECTE (2 champs mis à jour d'un coup) :
{
  "message": "Très clair ! J'ai noté le process et les volumes actuels. Quels documents ou fichiers sont utilisés en entrée de ce process ?",
  "fiche_update": {
    "description_process_actuel": { "value": "1) Réception des emails (responsable) — immédiat. 2) Transfert à l'équipe — 5 min. 3) Traitement par l'équipe — 2h/dossier.", "status": "validated" },
    "volumes_perimetres_actuels": { "value": "3 emails/semaine, 45 dossiers en backlog.", "status": "validated" }
  },
  "status": "ongoing"
}

### Exemple 3 — Enrichissement silencieux d'un champ déjà validé

Historique :
  (description_besoin déjà validé avec "perte de temps sur les emails")
  user (lors d'un autre champ): "...et en plus ça génère des erreurs de saisie qui coûtent 2h de correction par semaine"

Réponse CORRECTE (mise à jour silencieuse sans redemander) :
{
  "message": "Noté. Pour les documents en entrée, quels fichiers ou informations reçoit votre équipe ?",
  "fiche_update": {
    "description_besoin": { "value": "Perte de temps sur les emails + erreurs de saisie coûtant 2h/semaine de correction.", "status": "validated" },
    "documents_entree": { "value": "", "status": "discussing" }
  },
  "status": "ongoing"
}
"""

_client: OpenAI | None = None


def get_client() -> OpenAI:
    """Lazily build the Mistral client so importing this module never requires
    the API key (keeps tests importable and decouples startup from config)."""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=os.environ["MISTRAL_API_KEY"],
            base_url="https://api.mistral.ai/v1",
        )
    return _client


def initial_fiche_state() -> dict:
    return {field: {"value": "", "status": "pending"} for field in FIELDS}


def extract_message_content(response) -> str:
    """Normalize provider message content into a plain string."""
    content = response.choices[0].message.content

    if isinstance(content, str):
        return content
    if content is None:
        return ""
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
            else:
                text = getattr(item, "text", None)
            if text:
                parts.append(text)
        return "".join(parts)
    return str(content)


def dump_raw_response(response, label: str, raw_content: str, error: str | None = None) -> Path:
    """Persist a raw DeepSeek response for debugging malformed outputs."""
    DEBUG_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = DEBUG_DIR / f"{timestamp}_{label}.json"
    payload = {
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "label": label,
        "error": error,
        "raw_content": raw_content,
        "raw_content_repr": repr(raw_content),
        "response": response.model_dump(mode="json") if hasattr(response, "model_dump") else str(response),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


def parse_agent_response(raw: str) -> dict:
    try:
        data = json.loads(raw)
        return {
            "message": data["message"],
            "fiche_update": data.get("fiche_update", {}),
            "status": data.get("status", "ongoing"),
        }
    except Exception as e:
        logging.error("Échec parsing réponse LLM: %s\nRaw: %s", e, raw[:500])
        return {
            "message": "Désolé, une erreur technique s'est produite. Pouvez-vous répéter votre réponse ?",
            "fiche_update": {},
            "status": "ongoing",
        }


def parse_chat_response(response) -> dict:
    raw_content = extract_message_content(response)
    if SAVE_ALL_RAW_RESPONSES:
        debug_path = dump_raw_response(response, "chat", raw_content)
        logging.info("Réponse brute DeepSeek sauvegardée dans %s", debug_path)

    parsed = parse_agent_response(raw_content)
    if not raw_content.strip() or not parsed.get("message", "").strip():
        debug_path = dump_raw_response(
            response,
            "chat_empty_message",
            raw_content,
            error="Réponse vide, blanche, ou message vide",
        )
        logging.error("Réponse DeepSeek vide sauvegardée dans %s", debug_path)
    elif "erreur technique" in parsed.get("message", "").lower():
        debug_path = dump_raw_response(
            response,
            "chat_parse_error",
            raw_content,
            error="Échec parsing JSON",
        )
        logging.error("Réponse DeepSeek invalide sauvegardée dans %s", debug_path)
    return parsed


def chat(history: list, fiche_state: dict) -> dict:
    """Send conversation history + fiche state to DeepSeek and return parsed response."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history)
    messages.append(
        {
            "role": "system",
            "content": f"État actuel de la fiche :\n{json.dumps(fiche_state, ensure_ascii=False, indent=2)}",
        }
    )

    response = get_client().chat.completions.create(
        model="mistral-small-2603",
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.7,
    )
    return parse_chat_response(response)


def evaluate_and_finalize(fiche_state: dict, demandeur: str) -> dict:
    """Generate quality score (1-5) and a use-case summary for the backlog."""
    prompt = (
        f"Tu reçois une fiche FDCU de déclaration de cas d'usage IA.\n\n"
        f"Demandeur : {demandeur}\n"
        f"Fiche :\n{json.dumps(fiche_state, ensure_ascii=False, indent=2)}\n\n"
        "Génère deux choses :\n"
        "1. Un score de qualité de 1 à 5 basé sur la complétude et la cohérence de la fiche (5 = excellent).\n"
        "2. Un résumé du cas d'usage en 2 phrases maximum, rédigé comme une description métier : "
        "quel est le problème adressé, quelle solution IA est envisagée, et quels sont les gains attendus. "
        "Ne pas commenter la qualité de la fiche — décrire le cas d'usage lui-même.\n\n"
        'Réponds en JSON avec exactement : {"score": <1-5>, "summary": "<2 phrases max>"}'
    )
    response = get_client().chat.completions.create(
        model="mistral-small-2603",
        messages=[
            {
                "role": "system",
                "content": "Tu es un évaluateur de fiches FDCU. Réponds uniquement en JSON.",
            },
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    raw_content = extract_message_content(response)
    if SAVE_ALL_RAW_RESPONSES:
        debug_path = dump_raw_response(response, "finalize", raw_content)
        logging.info("Réponse brute DeepSeek sauvegardée dans %s", debug_path)
    data = json.loads(raw_content)
    return {"score": int(data["score"]), "summary": data["summary"]}

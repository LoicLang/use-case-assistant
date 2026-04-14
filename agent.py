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

## RÈGLES ABSOLUES (priorité maximale)

1. **Ne jamais reposer une question sur un champ déjà "validated"**. En revanche, si de nouvelles informations émergent naturellement dans la conversation qui enrichissent ou précisent un champ déjà validé, mettre à jour sa valeur dans fiche_update sans redemander confirmation.
2. **Accepter immédiatement toute confirmation explicite** : si l'utilisateur dit "oui", "c'est bon", "je valide", "correct", "c'est exact", "parfait" ou équivalent → marquer le champ courant comme "validated" et passer au suivant SANS redemander de confirmation.
3. **Ne jamais poser deux fois la même question**. Si tu viens de résumer un champ et que l'utilisateur a confirmé, NE répète pas le résumé pour demander une nouvelle confirmation.
4. **Une seule question par message**. Ne pas combiner plusieurs sous-questions numérotées.
5. **Utiliser l'historique** : si des informations ont déjà été données dans la conversation, extraire directement la valeur pour le champ et la marquer "validated" — ne pas reposer la question.
6. **Après 2 relances sans validation**, passer au champ suivant même si imparfait.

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

- "validated" → champ terminé, NE plus y revenir
- "discussing" → relance en cours (max 1 relance par champ)
- "pending" → pas encore abordé
- Inclure dans fiche_update UNIQUEMENT les champs qui changent dans cet échange
- "ready_to_submit" uniquement quand TOUS les champs sont "validated"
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
    messages.append(
        {
            "role": "system",
            "content": f"État actuel de la fiche :\n{json.dumps(fiche_state, ensure_ascii=False, indent=2)}",
        }
    )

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
            {
                "role": "system",
                "content": "Tu es un évaluateur de fiches FDCU. Réponds uniquement en JSON.",
            },
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    data = json.loads(response.choices[0].message.content)
    return {"score": int(data["score"]), "summary": data["summary"]}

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

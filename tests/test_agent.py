import json
from types import SimpleNamespace


def test_initial_fiche_state_has_all_fields():
    from agent import FIELDS, initial_fiche_state

    state = initial_fiche_state()
    assert set(state.keys()) == set(FIELDS)
    for field in FIELDS:
        assert state[field] == {"value": "", "status": "pending"}


def test_parse_agent_response_valid():
    from agent import parse_agent_response

    raw = json.dumps(
        {
            "message": "Parlez-moi du besoin.",
            "fiche_update": {
                "description_besoin": {"value": "Besoin test", "status": "discussing"}
            },
            "status": "ongoing",
        }
    )
    result = parse_agent_response(raw)
    assert result["message"] == "Parlez-moi du besoin."
    assert result["fiche_update"]["description_besoin"]["status"] == "discussing"
    assert result["status"] == "ongoing"


def test_parse_agent_response_missing_optional_keys_uses_defaults():
    from agent import parse_agent_response

    result = parse_agent_response(json.dumps({"message": "only message"}))
    assert result["message"] == "only message"
    assert result["fiche_update"] == {}
    assert result["status"] == "ongoing"


def test_parse_agent_response_blank_returns_fallback():
    from agent import parse_agent_response

    result = parse_agent_response("   ")
    assert "erreur technique" in result["message"]
    assert result["fiche_update"] == {}
    assert result["status"] == "ongoing"


def test_extract_message_content_handles_segment_list():
    from agent import extract_message_content

    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=[
                        {"type": "output_text", "text": "Bonjour "},
                        SimpleNamespace(text="le monde"),
                    ]
                )
            )
        ]
    )

    assert extract_message_content(response) == "Bonjour le monde"

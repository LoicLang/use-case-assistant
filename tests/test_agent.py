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

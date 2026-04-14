import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient

MOCK_AGENT_RESPONSE = {
    "message": "Bonjour ! Je suis prêt à vous aider.",
    "fiche_update": {},
    "status": "ongoing",
}


@pytest.fixture
def client():
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib
        import main
        importlib.reload(main)
        return TestClient(main.app)


def test_create_session(client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        response = client.post("/session", json={
            "demandeur": "Jean Dupont",
            "nom_demande": "Automatisation traitement",
        })
    assert response.status_code == 200
    data = response.json()
    assert "session_id" in data
    assert data["message"] == "Bonjour ! Je suis prêt à vous aider."
    assert data["status"] == "ongoing"
    assert "fiche_state" in data
    assert data["fiche_state"]["nom_demande"]["value"] == "Automatisation traitement"
    assert data["fiche_state"]["nom_demande"]["status"] == "validated"


def test_chat_updates_fiche(client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        create_resp = client.post("/session", json={
            "demandeur": "Jean Dupont", "nom_demande": "Test"
        })
    session_id = create_resp.json()["session_id"]

    mock_response = {
        "message": "Très bien, passons à la suite.",
        "fiche_update": {
            "description_besoin": {"value": "Le besoin est X.", "status": "validated"}
        },
        "status": "ongoing",
    }
    with patch("agent.chat", return_value=mock_response):
        response = client.post("/chat", json={
            "session_id": session_id,
            "message": "Le besoin est X.",
        })

    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "Très bien, passons à la suite."
    assert data["fiche_state"]["description_besoin"]["status"] == "validated"
    assert data["status"] == "ongoing"


def test_chat_unknown_session_returns_404(client):
    response = client.post("/chat", json={
        "session_id": "nonexistent-id", "message": "test"
    })
    assert response.status_code == 404

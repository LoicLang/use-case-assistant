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

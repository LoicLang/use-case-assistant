import pytest
from pathlib import Path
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


def test_finalize_returns_score_and_summary(tmp_path, client):
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        create_resp = client.post("/session", json={
            "demandeur": "Jean Dupont", "nom_demande": "Finalisation test"
        })
    session_id = create_resp.json()["session_id"]

    mock_md = tmp_path / "2026-04-14_finalisation-test.md"
    mock_md.write_text("# Test", encoding="utf-8")

    with patch("storage.write_fiche_md", return_value=mock_md), \
         patch("agent.evaluate_and_finalize", return_value={"score": 4, "summary": "Résumé auto."}), \
         patch("storage.update_backlog"):
        response = client.post("/finalize", json={"session_id": session_id, "forced": False})

    assert response.status_code == 200
    data = response.json()
    assert data["score"] == 4
    assert data["summary"] == "Résumé auto."


def test_finalize_unknown_session_returns_404(client):
    response = client.post("/finalize", json={"session_id": "unknown", "forced": False})
    assert response.status_code == 404


def test_create_session_saves_json(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test persist"})
    assert resp.status_code == 200
    sid = resp.json()["session_id"]
    json_path = tmp_path / "sessions" / f"{sid}.json"
    assert json_path.exists()
    import json as json_lib
    data = json_lib.loads(json_path.read_text(encoding="utf-8"))
    assert data["demandeur"] == "Alice"
    assert data["finalized"] is False
    assert "created_at" in data


def test_chat_saves_json(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    mock_chat = {"message": "Suite.", "fiche_update": {}, "status": "ongoing"}
    with patch("agent.chat", return_value=mock_chat):
        c.post("/chat", json={"session_id": sid, "message": "Bonjour"})
    import json as json_lib
    data = json_lib.loads((tmp_path / "sessions" / f"{sid}.json").read_text(encoding="utf-8"))
    assert len(data["history"]) == 3  # assistant (session init) + user + assistant


def test_list_sessions_returns_all(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        c.post("/session", json={"demandeur": "Alice", "nom_demande": "A"})
        c.post("/session", json={"demandeur": "Bob", "nom_demande": "B"})
    resp = c.get("/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert all("session_id" in s for s in data)
    assert all("nom_demande" in s for s in data)
    assert all("history" not in s for s in data)


def test_get_session_returns_full_state(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    resp = c.get(f"/sessions/{sid}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["demandeur"] == "Alice"
    assert "history" in data
    assert "fiche_state" in data


def test_get_session_unknown_returns_404(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
    resp = c.get("/sessions/nonexistent")
    assert resp.status_code == 404


def test_delete_session_removes_it(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    with patch("agent.chat", return_value=MOCK_AGENT_RESPONSE):
        import importlib, main
        importlib.reload(main)
        c = TestClient(main.app)
        create_resp = c.post("/session", json={"demandeur": "Alice", "nom_demande": "Test"})
    sid = create_resp.json()["session_id"]
    resp = c.delete(f"/sessions/{sid}")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert c.get(f"/sessions/{sid}").status_code == 404

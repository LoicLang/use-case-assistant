import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.requests import Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import agent
import storage

# session_id -> session dict (in-memory; persisted to sessions/<id>.json and reloaded on startup)
sessions: dict[str, dict] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    loaded = storage.load_all_sessions()
    sessions.update(loaded)
    yield


app = FastAPI(title="FDCU Agent", lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


class SessionCreate(BaseModel):
    demandeur: str
    nom_demande: str


class ChatMessage(BaseModel):
    session_id: str
    message: str


class FinalizeRequest(BaseModel):
    session_id: str
    forced: bool = False


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/session")
async def create_session(data: SessionCreate):
    session_id = str(uuid.uuid4())
    fiche_state = agent.initial_fiche_state()
    fiche_state["nom_demande"] = {"value": data.nom_demande, "status": "validated"}

    session = {
        "session_id": session_id,
        "demandeur": data.demandeur,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "history": [],
        "fiche_state": fiche_state,
        "status": "ongoing",
        "finalized": False,
        "forced": False,
        "md_path": None,
    }

    result = agent.chat(session["history"], fiche_state)
    session["history"].append({"role": "assistant", "content": result["message"]})
    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    sessions[session_id] = session
    storage.save_session(session_id, session)

    return {
        "session_id": session_id,
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }


@app.post("/chat")
async def chat_endpoint(data: ChatMessage):
    session = sessions.get(data.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")

    session["history"].append({"role": "user", "content": data.message})
    result = agent.chat(session["history"], session["fiche_state"])
    session["history"].append({"role": "assistant", "content": result["message"]})

    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    storage.save_session(data.session_id, session)

    return {
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }


@app.post("/finalize")
async def finalize(data: FinalizeRequest):
    session = sessions.get(data.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")

    md_path = storage.write_fiche_md(session, forced=data.forced)
    evaluation = agent.evaluate_and_finalize(session["fiche_state"], session["demandeur"])
    storage.update_backlog(session, md_path, evaluation["score"], evaluation["summary"], forced=data.forced)

    session["md_path"] = str(md_path)
    session["finalized"] = True
    session["forced"] = data.forced
    storage.save_session(data.session_id, session)

    return {
        "md_path": str(md_path),
        "score": evaluation["score"],
        "summary": evaluation["summary"],
    }


@app.get("/sessions")
async def list_sessions():
    result = []
    for sid, s in sessions.items():
        result.append({
            "session_id": sid,
            "demandeur": s.get("demandeur", ""),
            "nom_demande": s.get("fiche_state", {}).get("nom_demande", {}).get("value", ""),
            "status": s.get("status", "ongoing"),
            "finalized": s.get("finalized", False),
            "forced": s.get("forced", False),
            "created_at": s.get("created_at", ""),
        })
    result.sort(key=lambda x: x["created_at"], reverse=True)
    return result


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")
    return session


@app.delete("/sessions/{session_id}")
async def delete_session_endpoint(session_id: str):
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session introuvable")
    storage.delete_session(session_id, session)
    del sessions[session_id]
    return {"ok": True}


@app.get("/pdf/{session_id}")
async def export_pdf(session_id: str):
    session = sessions.get(session_id)
    if not session or not session.get("md_path"):
        raise HTTPException(status_code=404, detail="Session introuvable ou non finalisée")

    pdf_path = storage.generate_pdf(Path(session["md_path"]))
    return FileResponse(path=str(pdf_path), media_type="application/pdf", filename=pdf_path.name)

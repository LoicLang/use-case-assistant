import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.requests import Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import agent
import storage

app = FastAPI(title="FDCU Agent")
templates = Jinja2Templates(directory="templates")

# session_id -> session dict (in-memory, cleared on server restart)
sessions: dict[str, dict] = {}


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
        "demandeur": data.demandeur,
        "history": [],
        "fiche_state": fiche_state,
        "status": "ongoing",
        "finalized": False,
        "md_path": None,
    }

    result = agent.chat(session["history"], fiche_state)
    session["history"].append({"role": "assistant", "content": result["message"]})
    for field, update in result.get("fiche_update", {}).items():
        session["fiche_state"][field] = update
    session["status"] = result.get("status", "ongoing")

    sessions[session_id] = session

    return {
        "session_id": session_id,
        "message": result["message"],
        "fiche_state": session["fiche_state"],
        "status": session["status"],
    }

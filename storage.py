import json
import re
import unicodedata
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl import Workbook, load_workbook

FICHES_DIR = Path("fiches")
EXPORTS_DIR = Path("exports")
BACKLOG_PATH = Path("backlog.xlsx")
SESSIONS_DIR = Path("sessions")

FIELD_ORDER = [
    ("nom_demande", "Nom de la demande"),
    ("description_besoin", "Besoin / Problématique"),
    ("description_process_actuel", "Process actuel"),
    ("documents_entree", "Documents en entrée"),
    ("attendu_cible", "Attendu cible"),
    ("volumes_perimetres_actuels", "Volumes et périmètres actuels"),
    ("volumes_perimetres_cibles", "Volumes et périmètres cibles"),
    ("impact", "Impact"),
    ("gains_qualitatifs", "Gains qualitatifs"),
    ("gains_quantitatifs", "Gains quantitatifs"),
]

BACKLOG_HEADERS = [
    "Nom de la demande", "Demandeur", "Date soumission", "Statut",
    "Gains quantitatifs", "Score qualité (1-5)", "Résumé", "Lien fiche",
]


def slugify(text: str) -> str:
    text = text.lower().strip()
    # Strip accents: é → e, ç → c, à → a, etc.
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    # Treat apostrophes as word separators
    text = re.sub(r"[''`]", " ", text)
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "-", text)
    text = text.strip("-")
    return text[:50]


def write_fiche_md(session: dict, forced: bool = False) -> Path:
    FICHES_DIR.mkdir(exist_ok=True)
    today = date.today().isoformat()
    nom = session["fiche_state"].get("nom_demande", {}).get("value", "sans-nom")
    path = FICHES_DIR / f"{today}_{slugify(nom)}.md"

    statut = "Soumis (incomplet)" if forced else "Soumis"
    lines = [
        f"# Fiche FDCU — {nom}",
        "",
        f"**Demandeur :** {session.get('demandeur', 'Inconnu')}",
        f"**Date :** {today}",
        f"**Statut :** {statut}",
        "",
    ]
    for field_key, field_label in FIELD_ORDER:
        if field_key == "nom_demande":
            continue
        value = session["fiche_state"].get(field_key, {}).get("value", "")
        lines.append(f"## {field_label}")
        lines.append(value if value else "_Non renseigné_")
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def ensure_backlog():
    if not BACKLOG_PATH.exists():
        wb = Workbook()
        ws = wb.active
        ws.title = "Backlog FDCU"
        ws.append(BACKLOG_HEADERS)
        wb.save(BACKLOG_PATH)


def update_backlog(session: dict, md_path: Path, quality_score: int, summary: str, forced: bool = False):
    ensure_backlog()
    wb = load_workbook(BACKLOG_PATH)
    ws = wb.active
    ws.append([
        session["fiche_state"].get("nom_demande", {}).get("value", ""),
        session.get("demandeur", ""),
        date.today().isoformat(),
        "Soumis (incomplet)" if forced else "Soumis",
        session["fiche_state"].get("gains_quantitatifs", {}).get("value", ""),
        quality_score,
        summary,
        str(md_path),
    ])
    wb.save(BACKLOG_PATH)


def generate_pdf(md_path: Path) -> Path:
    import os, sys, markdown as md_lib
    # WeasyPrint requires GTK on Windows; inject bin dir if not already on PATH
    if sys.platform == "win32":
        gtk_bin = r"C:\Program Files\GTK3-Runtime Win64\bin"
        if os.path.exists(gtk_bin) and gtk_bin not in os.environ.get("PATH", ""):
            os.environ["PATH"] = gtk_bin + ";" + os.environ["PATH"]
    from weasyprint import HTML

    EXPORTS_DIR.mkdir(exist_ok=True)
    pdf_path = EXPORTS_DIR / md_path.with_suffix(".pdf").name

    html_body = md_lib.markdown(md_path.read_text(encoding="utf-8"))
    html_full = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: Arial, sans-serif; margin: 40px; line-height: 1.6; color: #333; }}
  h1 {{ color: #2c3e50; border-bottom: 2px solid #2c3e50; padding-bottom: 8px; }}
  h2 {{ color: #34495e; margin-top: 28px; border-left: 4px solid #3498db; padding-left: 10px; }}
</style>
</head><body>{html_body}</body></html>"""

    HTML(string=html_full).write_pdf(pdf_path)
    return pdf_path


def save_session(session_id: str, session: dict) -> None:
    SESSIONS_DIR.mkdir(exist_ok=True)
    path = SESSIONS_DIR / f"{session_id}.json"
    path.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")


def load_all_sessions() -> dict:
    sessions = {}
    if not SESSIONS_DIR.exists():
        return sessions
    for path in SESSIONS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            sessions[data["session_id"]] = data
        except Exception:
            pass
    return sessions


def delete_session(session_id: str, session: dict) -> None:
    json_path = SESSIONS_DIR / f"{session_id}.json"
    if json_path.exists():
        json_path.unlink()
    md_path = session.get("md_path")
    if md_path:
        p = Path(md_path)
        if p.exists():
            p.unlink()

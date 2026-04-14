import re
import unicodedata
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl import Workbook, load_workbook

FICHES_DIR = Path("fiches")
EXPORTS_DIR = Path("exports")
BACKLOG_PATH = Path("backlog.xlsx")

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

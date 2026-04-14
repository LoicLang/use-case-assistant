import openpyxl
import pytest
from pathlib import Path


def make_session(nom="Test cas usage", demandeur="Jean Dupont", extra_fields=None):
    fields = [
        "nom_demande", "description_besoin", "description_process_actuel",
        "documents_entree", "attendu_cible", "volumes_perimetres_actuels",
        "volumes_perimetres_cibles", "impact", "gains_qualitatifs", "gains_quantitatifs",
    ]
    fiche_state = {f: {"value": "", "status": "pending"} for f in fields}
    fiche_state["nom_demande"] = {"value": nom, "status": "validated"}
    if extra_fields:
        fiche_state.update(extra_fields)
    return {"demandeur": demandeur, "fiche_state": fiche_state}


def test_slugify_basic():
    from storage import slugify
    assert slugify("Mon cas d'usage IA") == "mon-cas-d-usage-ia"


def test_slugify_special_chars():
    from storage import slugify
    assert slugify("Traitement & Analyse (v2)") == "traitement-analyse-v2"


def test_slugify_truncates_at_50():
    from storage import slugify
    assert len(slugify("a" * 100)) <= 50


def test_slugify_french_accents():
    from storage import slugify
    assert slugify("Évaluation des coûts") == "evaluation-des-couts"


def test_write_fiche_md_creates_file(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "FICHES_DIR", tmp_path)
    session = make_session(extra_fields={
        "description_besoin": {"value": "Le besoin est X.", "status": "validated"}
    })
    path = storage.write_fiche_md(session, forced=False)
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "Jean Dupont" in content
    assert "Soumis (incomplet)" not in content
    assert "Soumis" in content
    assert "Le besoin est X." in content


def test_write_fiche_md_forced_marks_incomplete(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "FICHES_DIR", tmp_path)
    path = storage.write_fiche_md(make_session(), forced=True)
    assert "Soumis (incomplet)" in path.read_text(encoding="utf-8")

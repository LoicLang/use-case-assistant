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


def test_ensure_backlog_creates_file_with_headers(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    storage.ensure_backlog()
    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    headers = [cell.value for cell in wb.active[1]]
    assert headers == storage.BACKLOG_HEADERS


def test_update_backlog_adds_row(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    session = make_session(nom="Mon cas", extra_fields={
        "gains_quantitatifs": {"value": "2 j/h", "status": "validated"}
    })
    md_path = tmp_path / "2026-04-14_mon-cas.md"
    md_path.touch()

    storage.update_backlog(session, md_path, quality_score=4, summary="Résumé.", forced=False)

    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    row = list(wb.active.iter_rows(min_row=2, values_only=True))[0]
    assert row[0] == "Mon cas"
    assert row[1] == "Jean Dupont"
    assert row[3] == "Soumis"
    assert row[5] == 4
    assert row[6] == "Résumé."


def test_update_backlog_forced_marks_incomplete(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "BACKLOG_PATH", tmp_path / "backlog.xlsx")
    md_path = tmp_path / "test.md"
    md_path.touch()
    storage.update_backlog(make_session(), md_path, quality_score=2, summary="Incomplet.", forced=True)
    wb = openpyxl.load_workbook(tmp_path / "backlog.xlsx")
    row = list(wb.active.iter_rows(min_row=2, values_only=True))[0]
    assert row[3] == "Soumis (incomplet)"


def test_generate_pdf_creates_file(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "EXPORTS_DIR", tmp_path / "exports")
    md_path = tmp_path / "2026-04-14_test.md"
    md_path.write_text("# Test\n\n**Auteur :** Test\n\n## Section\nContenu.", encoding="utf-8")

    pdf_path = storage.generate_pdf(md_path)
    assert pdf_path.exists()
    assert pdf_path.suffix == ".pdf"

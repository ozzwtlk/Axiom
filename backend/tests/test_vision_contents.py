import pymupdf
from fastapi.testclient import TestClient

from axiom.api.app import create_app
from axiom.ingestion import pdf, vision_contents as vision
from axiom.ingestion.contents import Entry
from axiom.storage import db


def test_vision_scans_past_front_matter_and_checks_two_headings(monkeypatch):
    seen = []
    rows = [Entry("1", "First chapter", 1), Entry("2", "Second chapter", 5)]

    def read_page(doc, page, doc_id, **kwargs):
        seen.append(page)
        return rows if page == 19 else []

    def ask(doc, page, doc_id, prompt, schema, check, max_tokens):
        if "heading" in schema["properties"]:
            return {20: "First chapter", 24: "Second chapter"}.get(page, "")
        return 2 if page == 21 else 0

    monkeypatch.setattr(vision, "read_page", read_page)
    monkeypatch.setattr(vision, "_ask", ask)
    with pymupdf.open() as doc:
        for _ in range(25):
            doc.new_page()
        assert vision.find_contents(doc, "test") == [(rows[0], 20, None), (rows[1], 24, None)]
        assert seen == list(range(1, 21))
        monkeypatch.setattr(vision, "_ask", lambda *a: "First chapter" if "heading" in a[4]["properties"] else 1)
        assert vision.find_contents(doc, "test") == []


def test_outline_endpoint_queues_only_after_deterministic_failure(tmp_db):
    src = tmp_db.data_dir / "untitled.pdf"
    with pymupdf.open() as d:
        d.new_page()
        d.save(src)
    doc_id = pdf.import_pdf(src)
    client = TestClient(create_app(start_worker=False))
    res = client.post(f"/api/documents/{doc_id}/restructure")
    assert res.status_code == 200 and not res.json()["changed"]
    job = db.q1("SELECT kind, model, status FROM jobs WHERE id=?", (res.json()["job_id"],))
    assert tuple(job) == ("outline", "local", "pending")


def test_attach_upright_scan_keeps_original_and_uses_new_page_count(tmp_db):
    src = tmp_db.data_dir / "scan.pdf"
    with pymupdf.open() as d:
        d.new_page()
        d.save(src)
    doc_id = pdf.import_pdf(src)
    original = tmp_db.doc_dir(doc_id) / "original.pdf"
    raw = original.read_bytes()
    upright = tmp_db.data_dir / "prepared.pdf"
    with pymupdf.open() as d:
        for _ in range(3):
            d.new_page()
        d.set_toc([[1, "First chapter", 1], [1, "Second chapter", 3]])
        d.save(upright)
    assert pdf.attach_upright_scan(doc_id, upright)["chapters"] == 2
    assert original.read_bytes() == raw
    with pdf.open_pdf(doc_id) as doc:
        assert doc.page_count == 3
    assert db.q1("SELECT page_count FROM documents WHERE id=?", (doc_id,))["page_count"] == 3

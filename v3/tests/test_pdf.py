"""Tests for PDF text extraction.

No PDF library is installed in this environment and the package index is not
reachable, so the backend is stubbed. That is the honest way to cover the code
that *decides* things — magic-byte routing, encryption, an empty text layer, a
too-short OCR fragment — without pretending a real PDF was parsed here.

The one thing stubs cannot prove is that a real scientific PDF extracts cleanly;
that stays in the blocker list until a backend can be installed.
"""

import sys
import types

import pytest

from v3 import pdf


def _stub(pages, *, encrypted=False, version="9.9-stub"):
    class _Page:
        def __init__(self, text):
            self._text = text

        def extract_text(self):
            return self._text

    class _Reader:
        def __init__(self, stream):
            self.is_encrypted = encrypted
            self.pages = [_Page(text) for text in pages]

    return types.SimpleNamespace(PdfReader=_Reader, __version__=version)


def _no_backend(monkeypatch):
    for name in ("pypdf", "PyPDF2", "pdfminer"):
        monkeypatch.setitem(sys.modules, name, None)


# ------------------------------------------------------------------ routing


def test_pdf_magic_is_detected_even_after_leading_whitespace():
    assert pdf.looks_like_pdf(b"%PDF-1.7\n...")
    assert pdf.looks_like_pdf(b"  \n\t%PDF-1.4")
    assert not pdf.looks_like_pdf(b"plain text, not a pdf")
    assert not pdf.looks_like_pdf(b"")
    assert not pdf.looks_like_pdf(None)  # type: ignore[arg-type]


def test_available_reports_the_backend_or_the_install_command():
    status = pdf.available()
    assert set(status) >= {"available", "backend"}
    if status["available"]:
        assert status["backend"]
    else:
        assert status["install"].startswith("pip install")
        assert "pypdf" in status["tried"]


def test_extract_rejects_a_file_that_is_not_a_pdf():
    with pytest.raises(pdf.PdfError):
        pdf.extract(b"not a pdf at all")


def test_extract_states_the_missing_backend_instead_of_failing_vaguely(monkeypatch):
    _no_backend(monkeypatch)
    assert pdf.available()["available"] is False
    with pytest.raises(pdf.PdfUnavailable) as excinfo:
        pdf.extract(b"%PDF-1.7 whatever")
    assert "pypdf" in str(excinfo.value)


# ------------------------------------------------------------- real branches


def test_extracts_text_page_by_page(monkeypatch):
    body = "A" * 60
    monkeypatch.setitem(sys.modules, "pypdf", _stub([body, "B" * 60]))
    result = pdf.extract(b"%PDF-1.7 ...")
    assert result["backend"] == "pypdf"
    assert result["pages"] == 2
    assert result["empty_pages"] == 0
    assert result["chars"] == len(body) * 2 + 2
    assert "A" * 60 in result["text"]
    assert [item["page"] for item in result["per_page"]] == [1, 2]


def test_encrypted_pdf_is_refused_by_name(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", _stub(["text"], encrypted=True))
    with pytest.raises(pdf.PdfError) as excinfo:
        pdf.extract(b"%PDF-1.7 ...")
    assert "加密" in str(excinfo.value)


def test_scanned_pdf_is_refused_as_having_no_text_layer(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", _stub(["", "   ", ""]))
    with pytest.raises(pdf.PdfError) as excinfo:
        pdf.extract(b"%PDF-1.7 ...")
    message = str(excinfo.value)
    assert "OCR" in message
    assert "扫描件" in message


def test_a_too_short_ocr_fragment_is_not_treated_as_a_paper(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", _stub(["page 1", "page 2"]))
    with pytest.raises(pdf.PdfError):
        pdf.extract(b"%PDF-1.7 ...", min_chars=40)
    # the same bytes pass when the caller lowers the floor deliberately
    result = pdf.extract(b"%PDF-1.7 ...", min_chars=5)
    assert result["chars"] > 0


def test_a_broken_page_does_not_lose_the_rest_of_the_paper(monkeypatch):
    class _Page:
        def __init__(self, text, broken=False):
            self._text = text
            self._broken = broken

        def extract_text(self):
            if self._broken:
                raise RuntimeError("broken page")
            return self._text

    class _Reader:
        is_encrypted = False

        def __init__(self, stream):
            self.pages = [_Page("x" * 50), _Page("", broken=True), _Page("y" * 50)]

    monkeypatch.setitem(
        sys.modules,
        "pypdf",
        types.SimpleNamespace(PdfReader=_Reader, __version__="stub"),
    )
    result = pdf.extract(b"%PDF-1.7 ...")
    assert result["pages"] == 3
    assert result["empty_pages"] == 1
    assert "x" * 50 in result["text"] and "y" * 50 in result["text"]


def test_page_cap_is_recorded_when_it_truncates(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", _stub(["z" * 50] * 6))
    result = pdf.extract(b"%PDF-1.7 ...", max_pages=3)
    assert result["pages"] == 3
    assert result["truncated_to_pages"] == 3


# ------------------------------------------------- real PDFs, real backend


def _real_pdf(*lines):
    """A genuine PDF with a text layer, produced by matplotlib."""
    import io

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(4, 3))
    ax.set_axis_off()
    for offset, line in enumerate(lines):
        ax.text(0.05, 0.9 - 0.2 * offset, line, fontsize=10)
    buffer = io.BytesIO()
    fig.savefig(buffer, format="pdf")
    plt.close(fig)
    return buffer.getvalue()


needs_backend = pytest.mark.skipif(
    not pdf.available()["available"], reason="没有可用的 PDF 后端"
)


@needs_backend
def test_a_real_pdf_text_layer_is_extracted_verbatim():
    raw = _real_pdf(
        "EGFR inhibitor resistance mechanisms",
        "T790M mutation removes the covalent anchor",
        "C797S and MET amplification are bypass routes",
    )
    assert pdf.looks_like_pdf(raw)
    result = pdf.extract(raw)
    assert result["pages"] == 1
    assert result["empty_pages"] == 0
    assert result["chars"] > 100
    assert "T790M" in result["text"]
    assert "C797S" in result["text"]
    assert result["backend"] == pdf.available()["backend"]


@needs_backend
def test_a_real_pdf_without_a_text_layer_is_refused():
    raw = _real_pdf()
    with pytest.raises(pdf.PdfError) as excinfo:
        pdf.extract(raw)
    assert "OCR" in str(excinfo.value)


@needs_backend
def test_a_short_real_pdf_is_held_to_the_floor_unless_lowered():
    raw = _real_pdf("short note")
    with pytest.raises(pdf.PdfError):
        pdf.extract(raw)
    assert pdf.extract(raw, min_chars=5)["chars"] > 0

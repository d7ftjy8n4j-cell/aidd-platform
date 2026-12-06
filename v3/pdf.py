"""PDF text extraction behind whatever backend the environment actually has.

Three rules, in order of importance:

1. **A PDF's bytes are not text.** Decoding them as UTF-8 yields mojibake that
   would be indexed as if it were a paper, and every later citation would point
   at nonsense. So the magic bytes decide the path, not a try/except.
2. **A scanned PDF is not an empty paper.** If a backend returns no text, the
   answer is "this file has no text layer, run OCR", never an empty string that
   silently indexes nothing.
3. **A missing backend is stated, with the command that fixes it.** No pivot to
   a worse parser that would half-work.

Backends are tried in a fixed order (``pypdf`` → ``PyPDF2`` → ``pdfminer.six``)
so the archive records which one produced the text; different backends reflow
hyphenation differently and that changes the extracted passages.
"""

import importlib
import io

BACKEND_ORDER = ("pypdf", "PyPDF2")

INSTALL = "pip install pypdf"


class PdfError(ValueError):
    """The file is a PDF, but its text cannot be taken honestly."""


class PdfUnavailable(PdfError):
    """No PDF backend is installed, so nothing was attempted."""


def looks_like_pdf(raw: bytes) -> bool:
    """A PDF starts with ``%PDF-``; the header may sit after leading whitespace."""
    if not isinstance(raw, (bytes, bytearray)):
        return False
    return bytes(raw[:1024]).lstrip()[:5] == b"%PDF-"


def available() -> dict:
    """Which backend would be used here, and what to install if none is."""
    for name in BACKEND_ORDER:
        try:
            module = importlib.import_module(name)
        except Exception:
            continue
        return {
            "available": True,
            "backend": name,
            "version": getattr(module, "__version__", "unknown"),
        }
    try:
        module = importlib.import_module("pdfminer")
        return {
            "available": True,
            "backend": "pdfminer",
            "version": getattr(module, "__version__", "unknown"),
        }
    except Exception:
        pass
    return {
        "available": False,
        "backend": None,
        "tried": [*BACKEND_ORDER, "pdfminer"],
        "reason": "未安装任何 PDF 解析后端，未尝试解析",
        "install": INSTALL,
    }


def extract(raw: bytes, *, min_chars: int = 40, max_pages: int = 400) -> dict:
    """Return the text of a PDF, or raise with the reason it could not be read.

    ``min_chars`` is a floor, not a target: a scan whose OCR layer is three words
    long is still unusable as a paper.
    """
    if not looks_like_pdf(raw):
        raise PdfError("不是 PDF 文件（缺少 %PDF- 头）")
    status = available()
    if not status["available"]:
        raise PdfUnavailable(
            f"{status['reason']}；安装方式：{status['install']}"
        )

    backend = status["backend"]
    try:
        if backend in BACKEND_ORDER:
            page_texts = _read_with_pypdf_family(raw, backend)
        elif backend == "pdfminer":
            page_texts = _read_with_pdfminer(raw)
        else:  # pragma: no cover - the enumeration above is exhaustive
            raise PdfUnavailable(f"未知后端：{backend}")
    except PdfError:
        raise
    except Exception as exc:
        # A truncated or forged PDF makes the backend raise its own exception
        # type. That is still a client error with a reason, not a server crash.
        raise PdfError(
            f"PDF 解析失败（后端 {backend}）：{type(exc).__name__}: {exc}"
        ) from exc

    if len(page_texts) > max_pages:
        page_texts = page_texts[:max_pages]
    per_page = [{"page": index + 1, "chars": len(text.strip())}
                for index, text in enumerate(page_texts)]
    text = "\n\n".join(part.strip() for part in page_texts if part.strip()).strip()
    if len(text) < min_chars:
        raise PdfError(
            f"PDF 中没有可抽取的文本层（{len(page_texts)} 页，共 {len(text)} 字符）；"
            "这通常是扫描件，需要先做 OCR，而不是把空文本当正文索引"
        )
    return {
        "backend": backend,
        "version": status["version"],
        "pages": len(page_texts),
        "empty_pages": sum(1 for item in per_page if item["chars"] == 0),
        "chars": len(text),
        "per_page": per_page,
        "text": text,
        "truncated_to_pages": max_pages if len(per_page) == max_pages else None,
    }


def _read_with_pypdf_family(raw: bytes, name: str):
    module = importlib.import_module(name)
    reader = module.PdfReader(io.BytesIO(raw))
    if getattr(reader, "is_encrypted", False):
        raise PdfError("PDF 已加密，无法抽取文本；请解密或提供带文本层的版本")
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            # One malformed page must not discard the rest of the paper; it
            # shows up in the gap between pages and non-empty pages.
            pages.append("")
    return pages


def _read_with_pdfminer(raw: bytes):
    from pdfminer.high_level import extract_text

    text = extract_text(io.BytesIO(raw))
    return [text or ""]

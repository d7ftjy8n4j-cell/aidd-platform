"""An older report must be replayed with the renderer that wrote it.

The regression this file pins: `attach_levels` started appending an
evidence-level paragraph to every route's report.md on 2026-12-02. The frozen
EGFR archive was written on 2026-11-30, before that paragraph existed, so a
byte-exact replay of its report.md started diverging at 650 vs 785 bytes even
though every number was reproduced exactly.

The fix is a renderer version recorded in the manifest, not a wider tolerance:
the archive's own rendering is reproduced, the archive's bytes are never
rewritten, and a tampered report still fails.
"""

import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from v3 import archive, handoff, replay_compare

PHASE4 = Path(__file__).resolve().parent.parent / "evidence/phase4/egfr-external.zip"


def test_strip_level_line_restores_the_pre_level_report():
    route_text = "# 标题\n\n正文一句。"
    with_level = (route_text + "\n\n" + handoff.LEVEL_PREFIX + "机器学习。\n").encode()
    assert handoff.strip_level_line(with_level) == route_text.encode()


def test_strip_level_line_leaves_an_unlabelled_report_untouched():
    raw = "# 标题\n\n正文一句。".encode()
    assert handoff.strip_level_line(raw) == raw


def test_strip_level_line_does_not_eat_route_text_that_mentions_evidence():
    """Only the trailing paragraph is removed, and only when it is the label."""
    raw = "# 标题\n\n证据等级见 summary.json。\n".encode()
    assert handoff.strip_level_line(raw) == raw


def test_legacy_archive_without_render_field_is_planned_as_renderer_1():
    plan = archive._renderer_plan({"versions": {}}, {"report.md"})
    assert plan == {"report.md": "1"}


def test_manifest_at_current_renderer_needs_no_substitution():
    plan = archive._renderer_plan(
        {"render": {"report": handoff.REPORT_RENDER}}, {"report.md"}
    )
    assert plan == {}


def test_legacy_report_compares_as_renderer_equivalent():
    archived = "冻结模型核验。".encode()
    recomputed = (archived.decode() + "\n\n" + handoff.LEVEL_PREFIX + "机器学习。\n").encode()
    result = archive._compare_member(
        "report.md", archived, recomputed, rel_tol=1e-12, abs_tol=1e-15,
        archive_render="1",
    )
    assert result.verdict == replay_compare.RENDERER_EQUIVALENT
    assert result.ok


def test_tampered_legacy_report_is_still_refused():
    """Removing the label must not turn a changed sentence into a pass."""
    archived = "冻结模型核验：特异度 0.0000。".encode()
    recomputed = (
        "冻结模型核验：特异度 0.9100。\n\n" + handoff.LEVEL_PREFIX + "机器学习。\n"
    ).encode()
    result = archive._compare_member(
        "report.md", archived, recomputed, rel_tol=1e-12, abs_tol=1e-15,
        archive_render="1",
    )
    assert result.verdict == replay_compare.DIVERGENT
    assert not result.ok


@pytest.mark.skipif(not PHASE4.is_file(), reason="历史科研包不在本仓库")
def test_frozen_egfr_archive_replays_under_its_own_renderer():
    """The real historical archive, against the current renderer's output."""
    with ZipFile(PHASE4) as z:
        archived = z.read("report.md")
        manifest = json.loads(z.read("manifest.json"))
    # The archive was written before renderer versioning existed.
    assert "render" not in manifest
    current = (archived.decode().rstrip() + "\n\n" + handoff.LEVEL_PREFIX + "机器学习。\n").encode()
    result = archive._compare_member(
        "report.md", archived, current, rel_tol=1e-12, abs_tol=1e-15, archive_render="1",
    )
    assert result.verdict == replay_compare.RENDERER_EQUIVALENT
    assert len(archived) < len(current)


def test_write_records_the_renderer_version(tmp_path):
    path = tmp_path / "a.zip"
    record = {
        "project_id": "p",
        "task_id": "t",
        "approved_plan": {"route": "target"},
        "options": {},
    }
    archive.write(path, record, {}, {"report.md": b"x", "summary.json": b"{}"})
    with ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
    assert manifest["render"]["report"] == handoff.REPORT_RENDER

"""Guard against route bodies being silently cut in half by an edit.

A helper inserted at module level in the middle of a function ends that function:
the rest of the body becomes unreachable code inside the helper, the route then
returns None, and nothing fails until a run happens. These assertions are cheap
and catch that shape directly.
"""

import inspect

import pytest

from v3 import science  # imports the vendored Pharm-Lab path first
from v3 import network


def test_run_keeps_its_table_helper():
    source = inspect.getsource(science.run)
    assert "def table(key, frame):" in source
    assert "if route == \"docking_batch\":" in source


def test_network_analyze_still_returns_its_outputs():
    source = inspect.getsource(network.analyze)
    assert "return outputs" in source
    assert "captures.update" in source


def test_dispatch_refuses_an_unknown_route():
    with pytest.raises(ValueError, match="研究路线"):
        science.run("not_a_route", {}, offline=True, progress=lambda _: None)


def test_the_overlap_helpers_are_module_level():
    assert callable(getattr(science, "_target_sets", None))
    assert callable(getattr(science, "_attach_overlap_figure", None))
    assert callable(getattr(network, "_target_sets", None))

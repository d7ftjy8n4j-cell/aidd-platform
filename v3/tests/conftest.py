"""Shared pytest configuration: what needs the internet, and how to run without it.

Most of this suite is offline by design — fixtures, archives and injected stubs.
A few tests exercise a live third-party service on purpose, because the point of
those tests is that the real endpoint answers what the code expects. Those are
marked ``network`` so a verification run can be made deterministic:

    pytest v3/tests -q -m "not network"   # never leaves the machine
    pytest v3/tests -q                    # includes the live checks

Setting ``YCG_OFFLINE=1`` skips them automatically and says why, so an air-gapped
machine does not report a network failure as a defect.

A green run with the markers *on* is still the stronger claim, and that is what
the gate ledger cites; the marker exists so a flake in someone else's service is
identifiable as a flake instead of being mistaken for a regression.
"""

import os

import pytest

#: Test modules that reach a live third-party service when they run. Listed here
#: rather than sprinkled as decorators so the live surface is auditable in one
#: place — adding a module to this set is a deliberate act.
NETWORK_MODULES = {
    # Runs the identity route, which fetches ChEMBL/UniProt/Open Targets live.
    "test_identity_route.py",
    # Resolves EGFR and type 2 diabetes against live UniProt / Ensembl / OLS.
    "test_resolve_live.py",
    # Searches NCBI GEO and downloads one series matrix preview.
    "test_omics_geo_live.py",
}


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "network: reaches a live third-party service; skip with -m 'not network'",
    )


def pytest_collection_modifyitems(config, items):
    offline = os.getenv("YCG_OFFLINE", "") not in ("", "0", "false", "no")
    skip = pytest.mark.skip(reason="YCG_OFFLINE=1：跳过联网用例")
    for item in items:
        module = item.nodeid.split("::", 1)[0].split("/")[-1]
        if module in NETWORK_MODULES:
            item.add_marker(pytest.mark.network)
            if offline:
                item.add_marker(skip)

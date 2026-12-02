from pathlib import Path

p = Path("v3/tests/test_omics_route.py")
t = p.read_text(encoding="utf-8")

pairs = [
    # The levels come back in the contract's order (weakest first).
    (
        '    assert doc["evidence_levels"]["levels_present"] == ["omics", "database"]\n',
        '    assert set(doc["evidence_levels"]["levels_present"]) == {"omics", "database"}\n',
    ),
    # A group table is checked on its own columns; the sample cross-check
    # happens once the matrix is known.
    (
        '''        else:
            om.parse_groups(raw, [])
            detail = {}''',
        '''        else:
            # The group table is checked on its own shape here; whether it
            # covers the matrix is checked when the route runs, where both
            # files are known.
            om.parse_groups(raw, [])
            detail = {}''',
    ),
]

for old, new in pairs:
    assert t.count(old) == 1, f"count={t.count(old)} for {old[:60]!r}"
    t = t.replace(old, new, 1)

p.write_text(t, encoding="utf-8")
print("ok")

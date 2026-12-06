"""Tests for the SMILES language model and its evaluation.

Two things are load-bearing and tested hard here:

* **denominators.** A validity number without its denominator is a rumour. Each
  rate is checked against the exact counts it claims.
* **determinism.** Same weights and same seed must produce the same strings, or
  an archived generator cannot be replayed.

The model itself is trained on a tiny corpus in these tests. That is deliberate:
a generator's *plumbing* can be verified on 15 molecules in under a second, and
the full-corpus quality numbers belong in the route archive, not in CI.
"""

import json
import math
from pathlib import Path

import pytest

import v3.generate as gen

TINY = [
    "CCO", "CCN", "c1ccccc1", "CC(=O)O", "C1CCCCC1", "c1ccncc1",
    "CC(C)O", "CCCl", "O=C(O)c1ccccc1", "CCN(CC)CC", "c1ccc2ccccc2c1",
    "CCOC(=O)C", "NCCO", "CCS", "FC(F)(F)c1ccccc1",
]


@pytest.fixture(scope="module")
def tiny():
    prepared = gen.prepare(TINY, max_len=40)
    model, meta = gen.train_lstm(prepared, epochs=3, batch_size=8, hidden=32, emb=16)
    return {"prepared": prepared, "model": model, "meta": meta}


# ----------------------------------------------------------------- tokenising


def test_vocab_puts_specials_first_and_is_sorted():
    tokens = gen.build_vocab(TINY)
    assert tokens[:3] == list(gen.SPECIALS)
    body = tokens[3:]
    assert body == sorted(set(body))
    assert "C" in body and "(" in body


def test_vocab_is_deterministic():
    assert gen.build_vocab(TINY) == gen.build_vocab(list(reversed(TINY)))


def test_encode_decode_round_trip():
    tokens = gen.build_vocab(TINY)
    ids = gen.encode("CCO", tokens, max_len=20)
    assert ids[0] == tokens.index(gen.START)
    assert ids[-1] == tokens.index(gen.END)
    assert gen.decode(ids, tokens) == "CCO"


def test_decode_stops_at_end_and_drops_padding():
    tokens = gen.build_vocab(TINY)
    pad, start, end = (tokens.index(t) for t in gen.SPECIALS)
    carbon = tokens.index("C")
    ids = [start, carbon, carbon, end, carbon, pad]
    assert gen.decode(ids, tokens) == "CC"


def test_encode_rejects_unknown_characters():
    tokens = gen.build_vocab(TINY)
    with pytest.raises(ValueError):
        gen.encode("CCX", tokens, max_len=20)


def test_encode_rejects_sequences_that_do_not_fit():
    tokens = gen.build_vocab(TINY)
    with pytest.raises(ValueError):
        gen.encode("C" * 30, tokens, max_len=10)


def test_prepare_drops_and_counts_too_long_sequences():
    corpus = [*TINY, "C" * 100]
    prepared = gen.prepare(corpus, max_len=20)
    assert prepared["n_input"] == len(TINY) + 1
    assert prepared["n_used"] == len(TINY)
    assert prepared["n_dropped_too_long"] == 1
    assert "C" * 100 not in prepared["sequences"]


def test_prepare_refuses_a_corpus_that_is_too_small():
    with pytest.raises(ValueError):
        gen.prepare(["CCO", "CCN"], max_len=20)


# -------------------------------------------------------------------- training


def test_training_reduces_the_loss(tiny):
    history = tiny["meta"]["history"]
    assert len(history) == 3
    assert history[-1]["train_loss"] < history[0]["train_loss"]


def test_weights_are_plain_numbers(tiny):
    payload = gen.export_weights(tiny["model"])
    assert payload["schema"] == gen.WEIGHT_SCHEMA
    for item in payload["parameters"]:
        assert all(isinstance(v, float) for v in item["values"])
        assert all(math.isfinite(v) for v in item["values"])
    json.dumps(payload, allow_nan=False)  # must survive a strict round trip


def test_weights_round_trip_reproduces_the_same_strings(tiny):
    prepared = tiny["prepared"]
    payload = gen.export_weights(tiny["model"])
    rebuilt = gen.import_weights(
        payload, vocab_size=len(prepared["tokens"]), emb=16, hidden=32
    )
    first = gen.sample(tiny["model"], prepared["tokens"], 12, seed=3)
    second = gen.sample(rebuilt, prepared["tokens"], 12, seed=3)
    assert first == second


def test_import_rejects_a_foreign_schema(tiny):
    payload = gen.export_weights(tiny["model"])
    payload["schema"] = "something-else/1"
    with pytest.raises(ValueError):
        gen.import_weights(payload, vocab_size=10, emb=16, hidden=32)


# -------------------------------------------------------------------- sampling


def test_sampling_is_deterministic_for_a_seed(tiny):
    prepared = tiny["prepared"]
    first = gen.sample(tiny["model"], prepared["tokens"], 20, seed=11)
    second = gen.sample(tiny["model"], prepared["tokens"], 20, seed=11)
    assert first == second


def test_sampling_changes_with_the_seed(tiny):
    prepared = tiny["prepared"]
    a = gen.sample(tiny["model"], prepared["tokens"], 20, seed=1)
    b = gen.sample(tiny["model"], prepared["tokens"], 20, seed=2)
    assert a != b


def test_sampling_respects_the_length_limit(tiny):
    prepared = tiny["prepared"]
    samples = gen.sample(tiny["model"], prepared["tokens"], 20, seed=5, max_len=12)
    assert all(len(s) <= 12 for s in samples)


def test_sampling_rejects_nonsense_parameters(tiny):
    prepared = tiny["prepared"]
    with pytest.raises(ValueError):
        gen.sample(tiny["model"], prepared["tokens"], 0)
    with pytest.raises(ValueError):
        gen.sample(tiny["model"], prepared["tokens"], 5, temperature=0)


# ------------------------------------------------------------------ evaluation


def test_validity_counts_invalid_strings_in_the_denominator():
    metrics = gen.evaluate(["CCO", "definitely-not-a-molecule", "((("], ["CCO"])
    assert metrics["n_sampled"] == 3
    assert metrics["n_parsed"] == 1
    assert metrics["validity"] == pytest.approx(1 / 3)
    assert metrics["denominators"]["validity"] == 3


def test_uniqueness_divides_by_what_parsed():
    metrics = gen.evaluate(["CCO", "OCC", "CCN"], ["CCO"])
    # OCC is the same molecule as CCO once canonicalised
    assert metrics["n_parsed"] == 3
    assert metrics["n_unique"] == 2
    assert metrics["uniqueness"] == pytest.approx(2 / 3)
    assert metrics["denominators"]["uniqueness"] == 3


def test_novelty_is_exact_canonical_novelty():
    metrics = gen.evaluate(["CCO"], ["CCO"])
    assert metrics["n_novel"] == 0
    assert metrics["novelty"] == 0.0
    fresh = gen.evaluate(["CCCCCCCC"], ["CCO"])
    assert fresh["n_novel"] == 1
    assert fresh["novelty"] == 1.0


def test_scaffold_novelty_is_reported_separately():
    # same benzene scaffold the corpus already has, so no scaffold novelty
    same = gen.evaluate(["c1ccccc1C"], ["c1ccccc1"])
    assert same["n_scaffold_novel"] == 0
    assert same["scaffold_novelty"] == 0.0
    different = gen.evaluate(["C1CCCCC1"], ["c1ccccc1"])
    assert different["n_scaffold_novel"] == 1


def test_internal_diversity_is_a_mean_distance():
    metrics = gen.evaluate(["CCO", "c1ccccc1", "CCCCCCCC"], ["CCO"])
    assert 0.0 <= metrics["internal_diversity"] <= 1.0
    assert metrics["diversity_pairs"] == 3


def test_evaluation_carries_definitions_and_a_scope_note():
    metrics = gen.evaluate(["CCO"], ["CCN"])
    assert set(metrics["definitions"]) == {
        "validity", "uniqueness", "novelty", "scaffold_novelty", "internal_diversity"
    }
    assert "不是活性" in metrics["note"]
    assert metrics["n_corpus_canonical"] >= 1


def test_evaluation_rejects_an_empty_sample():
    with pytest.raises(ValueError):
        gen.evaluate([], ["CCO"])


# ---------------------------------------------------------------------- misc


def test_load_corpus_reads_the_smiles_column_only():
    raw = b"SMILES,pIC50\nCCO,5.0\nCCN,6.0\n"
    assert gen.load_corpus(raw) == ["CCO", "CCN"]


def test_load_corpus_reports_a_missing_column():
    with pytest.raises(ValueError):
        gen.load_corpus(b"foo,bar\n1,2\n")


def test_module_has_no_ui_dependency():
    source = (Path(__file__).resolve().parents[1] / "generate.py").read_text(
        encoding="utf-8"
    )
    assert "streamlit" not in source

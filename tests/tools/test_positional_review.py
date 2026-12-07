"""PX-D P3 (§8) and §22: the blind review's scoring and its sentence split."""

from __future__ import annotations

from tools.positional.review import score, sentences


def test_the_sentences_split_as_the_viewer_does() -> None:
    assert sentences("M. Carlsen 대국에서는 12. Nf3로 압박했다. 흑은 36... Rc3로 답했다. Nf3! 이후 끝났다.") == [
        "M. Carlsen 대국에서는 12. Nf3로 압박했다.", "흑은 36... Rc3로 답했다.", "Nf3! 이후 끝났다."]  # fmt: skip


def test_the_score_counts_wrong_sentences_references_and_usefulness() -> None:
    key = {"C01": {"game": "g", "ply": 15, "cites": ["P15-R2"], "sentences": 2},
           "C02": {"game": "g", "ply": 16, "cites": [], "sentences": 1}}  # fmt: skip
    ratings = {"C01": {"wrong": [{"s": 2, "kind": "invented"}], "refs": {"P15-R2": {"rating": "weak"}},
                       "prescription": "no", "useful": "yes", "level": "strategic"},
               "C02": {"wrong": [], "prescription": "yes", "useful": "some", "level": "tactical"}}  # fmt: skip
    out = score(key, ratings)
    assert out["wrong_per_100"] == 33.3 and out["invented"] == 1 and out["board"] == 0
    assert out["cited_refs"]["weak"] == 1 and out["prescription_cards"] == 1
    assert out["useful"] == {"yes": 1, "some": 1, "no": 0, "missing": 0}
    assert out["level"] == {"strategic": 1, "mixed": 0, "tactical": 1, "missing": 0}

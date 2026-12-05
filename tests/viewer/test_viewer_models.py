"""UI-4: the viewer's model choice — the short names and the requests that carry the model."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def test_the_model_goes_with_the_request_and_shows_on_the_card() -> None:
    run = subprocess.run([NODE, str(ROOT / "tests/viewer/check_models.js"), str(ROOT / "viewer/index.html")],
                         capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["sent"] == [
        ["api/games/a/commentary", {"model": "claude-sonnet-5-5"}],
        ["api/games/a/commentary", {}],
        ["api/games", {"pgn": "1. e4 *", "commentary": True, "commentary_model": "claude-sonnet-5-5"}],
        ["api/games", {"pgn": "1. e4 *"}],
    ]
    assert out["labels"] == ["Haiku 5.5", "Sonnet 5.5", "Haiku 5.5", "openai/gpt-5", ""]
    assert out["tag"] is True


def test_inferences_come_first_and_facts_fold() -> None:
    """Rev. 24: a record whose sourced sentences say fact or inference shows its inferences and
    interpretations first, each keeping its number, and folds the facts; a record of facts only
    shows them; an older record is drawn as before."""

    run = subprocess.run([NODE, str(ROOT / "tests/viewer/check_models.js"), str(ROOT / "viewer/index.html")],
                         capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["marked"] == {"order": ["I1", "H1", "F1", "F2"], "folded": True, "numbered": True, "inference": True}
    assert out["allFacts"] == {"order": ["F1"], "folded": False}
    assert out["older"] == {"order": ["A", "B"], "plain": True}

"""PX-D P2 (§6): the viewer's positional card and the plies that have one."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

SCRIPT = r"""
const fs = require("fs"), vm = require("vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const context = { console };
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf("<script>") + 8, source.lastIndexOf("</script>")), context);
const V = context.CalliopeViewer;
const px = JSON.parse(process.argv[2]);
console.log(JSON.stringify({ split: V.pxSentences("M. Carlsen 대국에서는 12. Nf3로 압박했다. 흑은 36... Rc3로 답했다. Nf3! 이후 끝났다."),
  plies: V.positionalPlies(px), seven: V.positionalHtml(px, 7),
  none: V.positionalHtml(px, 8), empty: V.positionalHtml(null, 7), blank: V.positionalHtml(px, 9) }));
"""

PX = {
    "state": "done",
    "cards": [
        {
            "ply": 7,
            "text": "흑 퀸이 <a5>에 나와 있다. 그 대국에서는 Rc3로 압박했다.",
            "cites": ["R2"],
            "references": [
                {"label": "R1", "white": "X", "black": "Y", "link": "https://lichess.org/a"},
                {
                    "label": "R2",
                    "white": "Suleymanli",
                    "black": "Mamedyarov",
                    "event": "Gashimov Memorial",
                    "year": "2023",
                    "link": "https://lichess.org/broadcast/b",
                },
                {"label": "R3", "white": "Z", "black": "W", "link": "javascript:alert(1)"},
            ],
        },
        {"ply": 3, "text": "참고 대국 없이 쓴 카드", "cites": []},
        {"ply": 9, "text": "  "},
    ],
}


def _run(px: dict) -> dict:
    out = subprocess.run([NODE, "-e", SCRIPT, str(ROOT / "viewer" / "index.html"), json.dumps(px)],
                         capture_output=True, text=True, encoding="utf-8", check=True)  # fmt: skip
    return json.loads(out.stdout)


def test_the_card_cites_only_its_references_and_escapes() -> None:
    got = _run(PX)
    assert got["plies"] == [3, 7]  # in order; a blank card is none
    html = got["seven"]
    assert "국면 해설" in html and "&lt;a5&gt;" in html and "<a5>" not in html
    assert 'href="https://lichess.org/broadcast/b"' in html and "Suleymanli – Mamedyarov" in html
    assert "(Gashimov Memorial, 2023)" in html
    assert "lichess.org/a" not in html  # R1 is not cited
    assert "CC BY-SA 4.0" in html
    assert got["none"] == "" and got["empty"] == "" and got["blank"] == ""
    # §19: the shape of the code card, a line a sentence
    assert html.startswith(
        '<div class="code-one px-one"><div class="ai-head"><span class="tag code">국면 해설</span>'
    )
    assert (
        '<li class="sent lead"><span class="t">흑 퀸이 &lt;a5&gt;에 나와 있다.</span></li>' in html
    )
    assert '<li class="sent"><span class="t">그 대국에서는 Rc3로 압박했다.</span></li>' in html


def test_a_card_without_a_cited_game_has_no_source_line() -> None:
    html = _run(
        {
            "cards": [
                {
                    "ply": 7,
                    "text": "흑 퀸이 중앙을 쥐고 있다.",
                    "cites": [],
                    "references": PX["cards"][0]["references"],
                }
            ]
        }
    )["seven"]
    assert "포지션" in html and "참고 대국:" not in html and "CC BY-SA" not in html


def test_a_link_that_is_not_https_is_not_linked() -> None:
    px = {"cards": [dict(PX["cards"][0], cites=["R3"])]}
    html = _run(px)["seven"]
    assert "javascript:" not in html and "Z – W" in html


def test_the_sentences_are_not_split_after_a_move_number_an_initial_or_a_mark() -> None:
    assert _run(PX)["split"] == ["M. Carlsen 대국에서는 12. Nf3로 압박했다.", "흑은 36... Rc3로 답했다.",
                                 "Nf3! 이후 끝났다."]  # fmt: skip


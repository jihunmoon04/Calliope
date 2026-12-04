"""B0 / B1 tool-free commentary for the 24 moments, with claude-haiku-5-5 through tools.rx.claude.

    python generate.py --dry      # print two prompts and the cost bound
    python generate.py            # run (resumes: moments already written are skipped)
"""
import json, os, re, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path("/mnt/d/00_프로젝트/Calliope")
sys.path.insert(0, str(REPO))
HERE = Path(__file__).parent
DATA = Path(os.path.expanduser("~/.local/share/calliope/rx/baseline"))
DATA.mkdir(parents=True, exist_ok=True)
OUT = DATA / "generations.json"
MODEL = "claude-haiku-5-5"
EFFORT = "medium"  # as the m8-rev20-claude row
MAX_TOKENS = 16_000  # as tools.rx.claude MAX_TOKENS
CAP = 0.45  # stop before the owner's hard cap of $0.50

SYSTEM = ("당신은 체스 해설가입니다. 체스를 즐기는 일반 애호가 독자에게, 사람 해설가처럼 대국의 한 장면을 "
          "한국어(합니다체)로 해설합니다.")

TASK = ("이 수가 왜 좋은 수 또는 나쁜 수였는지, 그리고 이 장면의 결정적 원인이 무엇인지 5~9문장으로 해설하세요. "
        "결정적 원인을 먼저 쓰고, 판의 구체적인 기물·칸·수순을 들어 설명하세요.\n"
        "출력 형식: 한 줄에 한 문장씩, 번호·제목·머리말 없이 해설 문장만 쓰세요.")


def side_ko(side):
    return {"white": "백", "black": "흑"}[side]


def movetext(m):
    n = (m["ply"] + 1) // 2
    played = f"{n}.{m['move']}" if m["side"] == "white" else m["move"]
    if m["side"] == "black" and not m["moves_before"].rstrip().endswith(tuple("abcdefgh12345678QRBNKO#+=")):
        played = f"{n}...{m['move']}"
    return f"{m['moves_before']} {played}".strip(), (f"{n}." if m["side"] == "white" else f"{n}...") + m["move"]


def engine_block(m):
    ev, lines = m["evaluation"], m["lines"] or {}
    best = lines.get("best") or lines.get("played")  # the played move was the engine's best
    grade = m["grade_ko"] + f" ({m['grade']})"
    if m.get("label"):
        grade += f", {m['label_ko']} ({m['label']})"
    return ("엔진 분석 (평가는 백 기준: +는 백 유리, −는 흑 유리, M n은 백이 n수 안에 메이트, −M n은 흑이 n수 안에 메이트):\n"
            f"- 둔 수의 판정: {grade}\n"
            f"- 수 전 평가(엔진 최선수 기준): {ev['best']}\n"
            f"- 둔 수 뒤 평가: {ev['played']}\n"
            f"- 엔진 최선수: {ev['best_move']}\n"
            f"- 최선수의 엔진 라인: {best['pv']}\n")


def prompt(m, arm):
    text, label = movetext(m)
    body = (f"다음은 한 대국의 기보입니다 (PGN, 해설할 수까지).\n\n{text}\n\n"
            f"해설할 수: {label} ({side_ko(m['side'])}의 수)\n\n")
    if arm == "B1":
        body += engine_block(m) + "\n"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": body + TASK}]


def sentences(text):
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip()
        if line:
            out.append(line)
    return out


def main():
    moments = json.load(open(HERE / "moments.json", encoding="utf-8"))
    if "--dry" in sys.argv:
        for arm in ("B0", "B1"):
            msgs = prompt(moments[5], arm)
            print(f"===== {arm}\n[system] {msgs[0]['content']}\n[user]\n{msgs[1]['content']}\n")
        chars = sum(len(prompt(m, a)[1]["content"]) + len(SYSTEM) for m in moments for a in ("B0", "B1"))
        print("prompt chars, all 48:", chars)
        return
    from tools.rx.claude import Claude
    from tools.rx.model import read_env_file
    read_env_file(REPO / ".env")
    client = Claude(MODEL, reasoning_effort=EFFORT, cache=False, max_tokens=MAX_TOKENS)
    shard, of = (int(sys.argv[sys.argv.index("--shard") + 1]), int(sys.argv[sys.argv.index("--of") + 1])) \
        if "--shard" in sys.argv else (0, 1)
    out = DATA / f"generations.s{shard}.json" if of > 1 else OUT
    every = [g for f in DATA.glob("generations*.json") for g in json.load(open(f, encoding="utf-8"))]
    have = {(g["game"], g["ply"], g["arm"]) for g in every}
    done = json.load(open(out, encoding="utf-8")) if out.exists() else []
    # each shard guards its share of the cap; the whole run's spend is the sum over all files
    spent = sum(g["usage"].get("cost") or 0 for g in every) / of
    for i, m in enumerate(moments):
        if i % of != shard:
            continue
        for arm in ("B0", "B1"):
            if (m["game"], m["ply"], arm) in have:
                continue
            if spent > CAP / of:
                print("cap reached, stopping:", spent)
                return
            msgs = prompt(m, arm)
            reply = client.complete(msgs, [])
            text = reply.message.get("content") or ""
            spent += reply.usage.get("cost") or 0
            done.append({"game": m["game"], "ply": m["ply"], "arm": arm, "prompt": msgs[1]["content"],
                         "text": text, "sentences": sentences(text), "stop": reply.stop,
                         "usage": {k: v for k, v in reply.usage.items()}})
            json.dump(done, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(m["game"], m["ply"], arm, reply.stop, len(sentences(text)), reply.usage.get("input_tokens"),
                  reply.usage.get("output_tokens"), round(spent, 5), flush=True)
    print("total cost", round(spent, 5))


if __name__ == "__main__":
    main()

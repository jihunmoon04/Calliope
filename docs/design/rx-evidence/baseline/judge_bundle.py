"""Blind judging parts for the no-citation protocol: per game, its 3 moments x 3 arms (B0, B1, C), shuffled,
random keys, no arm labels, no classes, no evidence. The key map stays outside the parts."""
import json, os, random, shutil, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
DATA = Path(os.path.expanduser("~/.local/share/calliope/rx/baseline"))
PARTS = HERE / "judging"
SEED = 20261204

moments = json.load(open(HERE / "moments.json", encoding="utf-8"))
gens = {(g["game"], g["ply"], g["arm"]): g for f in sorted(DATA.glob("generations*.json"))
        for g in json.load(open(f, encoding="utf-8"))}
assert len(gens) == 48, len(gens)
schema = json.load(open(Path("/mnt/c/Users/jihun/orca/workspaces/Calliope/rx-judging/97ef7175/part01/judge_v2.schema.json"),
                        encoding="utf-8"))
schema["title"] = "judge_v2_nocite"
schema["properties"]["version"] = {"const": "judge_v2_nocite"}

rng = random.Random(SEED)
used, keymap = set(), {}
games = list(dict.fromkeys(m["game"] for m in moments))
for i, game in enumerate(games, 1):
    part = PARTS / f"part{i:02d}"
    if part.exists():
        shutil.rmtree(part)
    (part / "references").mkdir(parents=True)
    items = []
    for m in (m for m in moments if m["game"] == game):
        shutil.copy(m["ref_path"], part / "references" / Path(m["ref_path"]).name)
        for arm in ("B0", "B1", "C"):
            texts = m["calliope"] if arm == "C" else gens[(game, m["ply"], arm)]["sentences"]
            assert texts, (game, m["ply"], arm)
            while (key := f"{rng.getrandbits(32):08x}") in used:
                pass
            used.add(key)
            keymap[key] = {"game": game, "ply": m["ply"], "arm": arm, "part": i, "sentences": len(texts)}
            items.append({"key": key, "moment": f"{m['set']}/{game}-{m['ply']}",
                          "sentences": [{"n": n, "text": t} for n, t in enumerate(texts, 1)]})
    rng.shuffle(items)
    json.dump({"items": items}, open(part / "bundle.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    shutil.copy(HERE / "judge_v2_nocite.md", part / "judge_v2_nocite.md")
    json.dump(schema, open(part / "judge_v2_nocite.schema.json", "w", encoding="utf-8"), indent=2)
    print(part.name, game, len(items), [it["key"] for it in items])
json.dump({"seed": SEED, "key": keymap}, open(DATA / "judging_key.json", "w", encoding="utf-8"), indent=1)

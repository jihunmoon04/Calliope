"""Rates per arm from the no-citation judgings, computed as tools.rx.score.rates does; plus rev. 20's
original judge v2 verdicts on the same 24 moments, recomputed the same way."""
import json, os, sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path("/mnt/d/00_프로젝트/Calliope")
sys.path.insert(0, str(REPO))
from tools.rx.report import moment_values  # noqa: E402
from tools.rx.score import rates  # noqa: E402

HERE = Path(__file__).parent
DATA = Path(os.path.expanduser("~/.local/share/calliope/rx/baseline"))
moments = {(m["game"], m["ply"]): m for m in json.load(open(HERE / "moments.json", encoding="utf-8"))}
keymap = json.load(open(DATA / "judging_key.json", encoding="utf-8"))["key"]

judged = {}
for part in sorted((HERE / "judging").glob("part*")):
    f = part / "judging.json"
    if not f.exists():
        print("MISSING", part.name)
        continue
    for it in json.load(open(f, encoding="utf-8"))["items"]:
        judged[it["key"]] = it


def extra(js):
    c = Counter(s["verdict"] for j in js for s in j["sentences"])
    kinds = Counter(s.get("kind") for j in js for s in j["sentences"] if s["verdict"] == "wrong")
    n = sum(c.values())
    return {"doubtful_per100": round(100 * c["doubtful"] / n, 2) if n else None,
            "wrong_total": c["wrong"], "wrong_per_moment": round(c["wrong"] / len(js), 2) if js else None,
            "kinds": dict(kinds)}


table = {}
for arm in ("B0", "B1", "C"):
    vals, js, missing = [], [], []
    for key, info in keymap.items():
        if info["arm"] != arm:
            continue
        m = moments[(info["game"], info["ply"])]
        j = judged.get(key)
        if j is None:
            missing.append((info["game"], info["ply"]))
            continue
        assert len(j["sentences"]) == info["sentences"], (key, info)
        vals.append(moment_values(j, m["roles"]))
        js.append(j)
    table[arm] = rates(vals) | extra(js) | {"moments": len(vals), "missing": missing}

old = [m["old_judging"] for m in moments.values()]
table["C_rev20_original"] = rates([moment_values(m["old_judging"], m["roles"]) for m in moments.values()]) | extra(old) \
    | {"moments": len(old)}
for k, v in table.items():
    print(k, json.dumps(v, ensure_ascii=False))
json.dump(table, open(DATA / "results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

if "-v" in sys.argv:  # every wrong sentence, by moment and arm
    for key, info in sorted(keymap.items(), key=lambda kv: (kv[1]["game"], kv[1]["ply"], kv[1]["arm"])):
        j = judged.get(key)
        if not j:
            continue
        m = moments[(info["game"], info["ply"])]
        texts = m["calliope"] if info["arm"] == "C" else None
        if texts is None:
            gens = {(g["game"], g["ply"], g["arm"]): g for f in sorted(DATA.glob("generations*.json"))
                    for g in json.load(open(f, encoding="utf-8"))}
            texts = gens[(info["game"], info["ply"], info["arm"])]["sentences"]
        print(f"===== {info['game']}-{info['ply']} {info['arm']} score {j['score']} causes {j['causes']}")
        for s in j["sentences"]:
            if s["verdict"] != "ok" or "-a" in sys.argv:
                print(f"  [{s['n']}] {s['verdict']} {s.get('kind') or ''}: {texts[s['n'] - 1]}\n      why: {s.get('why')}")

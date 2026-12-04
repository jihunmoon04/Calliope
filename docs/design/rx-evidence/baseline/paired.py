"""Per-moment pairs and a moment bootstrap (90%) of M1b, M2b and score per arm and of the differences."""
import json, os, random, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
DATA = Path(os.path.expanduser("~/.local/share/calliope/rx/baseline"))
km = json.load(open(DATA / "judging_key.json", encoding="utf-8"))["key"]
ms = {(m["game"], m["ply"]): m for m in json.load(open(HERE / "moments.json", encoding="utf-8"))}
j = {}
for p in (HERE / "judging").glob("part*"):
    for it in json.load(open(p / "judging.json", encoding="utf-8"))["items"]:
        j[it["key"]] = it
rows = {}
for k, i in km.items():
    it, m = j[k], ms[(i["game"], i["ply"])]
    dec = [c for c in it["causes"] if 0 < c["cause"] <= len(m["roles"]) and m["roles"][c["cause"] - 1] == "decisive"]
    rows.setdefault((i["game"], i["ply"]), {})[i["arm"]] = {
        "w": sum(s["verdict"] == "wrong" for s in it["sentences"]), "n": len(it["sentences"]),
        "d": float(dec[0]["verdict"] == "explained") if dec else None, "s": it["score"]}
keys = sorted(rows)
print("moment            B0 w/n  B1 w/n  C w/n | score B0 B1 C")
for k in keys:
    r = rows[k]
    print(f"{k[0]}-{k[1]:<5} " + "  ".join(f"{r[a]['w']}/{r[a]['n']}" for a in ("B0", "B1", "C")),
          "|", r["B0"]["s"], r["B1"]["s"], r["C"]["s"])
for a in ("B0", "B1"):
    print(a, "moments where C has fewer wrong:", sum(rows[k]["C"]["w"] < rows[k][a]["w"] for k in keys),
          "equal:", sum(rows[k]["C"]["w"] == rows[k][a]["w"] for k in keys),
          "more:", sum(rows[k]["C"]["w"] > rows[k][a]["w"] for k in keys))


def stats(sample, a):
    w = sum(rows[k][a]["w"] for k in sample); n = sum(rows[k][a]["n"] for k in sample)
    d = [rows[k][a]["d"] for k in sample if rows[k][a]["d"] is not None]
    return 100 * w / n, sum(d) / len(d), sum(rows[k][a]["s"] for k in sample) / len(sample)


rng = random.Random(1)
draws = [[rng.choice(keys) for _ in keys] for _ in range(4000)]
def ci(f):
    v = sorted(f(s) for s in draws)
    return round(v[int(0.05 * len(v))], 2), round(v[int(0.95 * len(v))], 2)
for a in ("B0", "B1", "C"):
    for i, name in enumerate(("M1b", "M2b", "score")):
        print(a, name, round(stats(keys, a)[i], 2), ci(lambda s: stats(s, a)[i]))
for a in ("B0", "B1"):
    for i, name in enumerate(("M1b", "M2b", "score")):
        print(f"C-{a}", name, round(stats(keys, "C")[i] - stats(keys, a)[i], 2),
              ci(lambda s: stats(s, "C")[i] - stats(s, a)[i]))

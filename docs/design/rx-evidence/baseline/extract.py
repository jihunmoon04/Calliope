"""Collect the 24 tier-2 moments of judging 97ef7175: Calliope rev. 20 sentences, references, B1 facts."""
import json, os, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
WS = Path("/mnt/c/Users/jihun/orca/workspaces/Calliope/rx-judging/97ef7175")
OUT = Path(__file__).parent
KEY = json.load(open(os.path.expanduser("~/.local/share/calliope/rx/judging/97ef7175/bundle_key.json")))
MOMENTS = {"hung": [14, 25, 68], "rapid": [40, 52, 54], "fresh": [56, 62, 76], "fourth": [37, 38, 56],
           "184800218248": [12, 57, 58], "185264271324": [29, 45, 67],
           "185371835722": [30, 31, 32], "185922072242": [138, 139, 140]}

old_verdicts = {}
items = {}
for part in sorted(WS.glob("part0*")):
    if not part.is_dir():
        continue
    b = json.load(open(part / "bundle.json", encoding="utf-8"))
    j = json.load(open(part / "judging.json", encoding="utf-8"))
    for it in j["items"]:
        old_verdicts[it["key"]] = it
    for it in b["items"]:
        items[it["key"]] = (part, it)

out = []
for key, info in KEY["key"].items():
    if info["ply"] not in MOMENTS.get(info["game"], []):
        continue
    part, it = items[key]
    ref_name = f"{info['game']}-{info['ply']}.json"
    ref = json.load(open(part / "references" / ref_name, encoding="utf-8"))
    d = ref["digest"]
    out.append({
        "game": info["game"], "ply": info["ply"], "set": info["set"], "run": info["run_id"],
        "old_key": key, "part": part.name, "ref_path": str(part / "references" / ref_name),
        "move": ref["move"], "side": d.get("side"), "grade": d.get("grade"), "grade_ko": d.get("grade_ko"),
        "label": d.get("label"), "label_ko": d.get("label_ko"),
        "evaluation": d.get("evaluation"), "lines": d.get("lines"),
        "moves_before": ref["moves_before"], "fen_before": ref["fen_before"],
        "calliope": [s["text"] for s in it["sentences"]],
        "old_judging": old_verdicts.get(key),
        "n_key_causes": len(ref.get("key_causes") or []),
        "roles": [c.get("role") for c in ref.get("key_causes") or []],
    })
out.sort(key=lambda m: (list(MOMENTS).index(m["game"]), m["ply"]))
print(len(out))
for m in out:
    print(m["game"], m["ply"], m["move"], m["side"], m["grade"], m["label"], json.dumps(m["evaluation"]),
          "| best pv:", ((m["lines"] or {}).get("best") or {}).get("pv"), list((m["lines"] or {}).keys()), "| roles", m["roles"], "| sents", len(m["calliope"]))
print(type(out[0]["moves_before"]), json.dumps(out[0]["moves_before"])[:300])
json.dump(out, open(OUT / "moments.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

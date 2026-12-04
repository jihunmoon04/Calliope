import json, sys
from pathlib import Path
import jsonschema
HERE = Path(__file__).parent
for part in sorted((HERE / "judging").glob("part*")):
    j = json.load(open(part / "judging.json", encoding="utf-8"))
    s = json.load(open(part / "judge_v2_nocite.schema.json", encoding="utf-8"))
    b = json.load(open(part / "bundle.json", encoding="utf-8"))
    jsonschema.validate(j, s)
    bk = {i["key"]: len(i["sentences"]) for i in b["items"]}
    jk = {i["key"]: sorted(x["n"] for x in i["sentences"]) for i in j["items"]}
    assert set(bk) == set(jk), (part.name, set(bk) ^ set(jk))
    for k, n in bk.items():
        assert jk[k] == list(range(1, n + 1)), (part.name, k, jk[k], n)
    print(part.name, "valid", len(jk))

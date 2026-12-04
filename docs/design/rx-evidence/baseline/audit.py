"""A light audit of each judge session's stream log: every tool call, and any path or command outside the
part's directory. Regex over the raw log, since parts 1-4's logs were decoded with the console codepage."""
import json, re, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
CALL = re.compile(r'"type":"tool_use","id":"[^"]+","name":"(\w+)","input":(\{.*?\})(?:,"caller"|\})')
FIELD = re.compile(r'"(file_path|path|command|pattern)":"((?:[^"\\]|\\.)*)"')
out = {}
for log in sorted((HERE / "sessions").glob("part*.jsonl")):
    part = log.stem
    root = str(HERE / "judging" / part).lower().replace("\\", "/")
    raw = log.read_text(encoding="utf-8", errors="replace")
    calls, flags = [], []
    # the session's own spilled tool output, as tools.rx.judge.own_dirs allows
    own = re.compile(r"/claude-profiles/[^/]+/home/projects/[^/]*judging-" + part + r"/[0-9a-f-]+/tool-results/")
    def norm(s):
        return s.replace("\\\\", "/").replace("\\", "/").replace('"', "").lower()
    for name, inp in CALL.findall(raw):
        fields = dict(FIELD.findall(inp))
        calls.append(name)
        for k in ("file_path", "path"):
            if k in fields:
                p = norm(fields[k])
                if re.match(r"^[a-z]:/|^/", p) and not p.startswith(root) and not own.search(p):
                    flags.append(f"{name} {k}={fields[k]}")
        if name in ("Bash", "PowerShell"):
            c = norm(fields.get("command", "")).replace(root, "<part>")
            if re.search(r"[a-z]:/|\.\./|/mnt/|~|\$home|\$env(?!:pythonioencoding)", c):
                flags.append(f"{name} {fields.get('command', '')[:200]}")
    done = '"subtype":"success"' in raw
    have = (HERE / "judging" / part / "judging.json").exists()
    out[part] = {"calls": len(calls), "by_tool": {n: calls.count(n) for n in sorted(set(calls))},
                 "flags": flags, "result_success": done, "judging_json": have}
    print(part, json.dumps(out[part], ensure_ascii=False))
json.dump(out, open(HERE / "audit.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

"""列出這次 push 新增／修改的 job 資料夾（jobs/YYYYMMDD_HHMM），一行一個；已發布（result.json 有 post_id）的跳過。"""
import json, os, re, sys
ev = json.load(open(os.environ["GITHUB_EVENT_PATH"]))
files = set()
for c in ev.get("commits", []):
    for k in ("added", "modified"):
        files.update(c.get(k, []))
jobs = sorted({m.group(1) for f in files if (m := re.match(r"(jobs/[^/]+)/", f)) and not f.endswith("/result.json")})
for j in jobs:
    if not os.path.exists(os.path.join(j, "script.json")) or not os.path.exists(os.path.join(j, "meta.json")):
        print(f"::notice::{j} 還沒有 script.json／meta.json，略過", file=sys.stderr); continue
    rp = os.path.join(j, "result.json")
    if os.path.exists(rp) and json.load(open(rp)).get("post_id"):
        print(f"::notice::{j} 已發布過，略過（要重發請用 workflow_dispatch force）", file=sys.stderr); continue
    print(j)

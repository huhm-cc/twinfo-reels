"""列出這次 push 新增／修改的 job 資料夾（jobs/YYYYMMDD_HHMM），一行一個；已發布（result.json 有 post_id）的跳過。"""
import json, os, re, sys
ev = json.load(open(os.environ["GITHUB_EVENT_PATH"]))
files = set()
for c in ev.get("commits", []):
    for k in ("added", "modified"):
        files.update(c.get(k, []))
# push 事件的 commits[].added/modified 不一定有；用 git diff before..sha 補
before, after = ev.get("before", ""), ev.get("after") or os.environ.get("GITHUB_SHA", "")
if before and not set(before) <= {"0"}:
    import subprocess
    subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", before], check=False)
    r = subprocess.run(["git", "diff", "--name-only", before, after], capture_output=True, text=True)
    files.update(l.strip() for l in r.stdout.splitlines() if l.strip())
    if r.returncode:
        print("::warning::git diff 失敗：" + r.stderr[-300:], file=sys.stderr)
print("changed files: %d" % len(files), file=sys.stderr)
jobs = sorted({m.group(1) for f in files if (m := re.match(r"(jobs/[^/]+)/", f)) and not f.endswith("/result.json")})
for j in jobs:
    if not os.path.exists(os.path.join(j, "script.json")) or not os.path.exists(os.path.join(j, "meta.json")):
        print(f"::notice::{j} 還沒有 script.json／meta.json，略過", file=sys.stderr); continue
    rp = os.path.join(j, "result.json")
    if os.path.exists(rp) and json.load(open(rp)).get("post_id"):
        print(f"::notice::{j} 已發布過，略過（要重發請用 workflow_dispatch force）", file=sys.stderr); continue
    print(j)

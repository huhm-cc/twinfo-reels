#!/usr/bin/env python3
"""給排程產製用：列出各系列下一集集數、最近已發主題（去重用）、還沒發的 job。
用法：python3 pipeline/plan.py [--json]
集數＝max(history/baseline.json, jobs/*/ 已發 post_id 的同系列集數) ＋ 1。
"""
import glob, json, os, re, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SERIES = ["今日焦點", "台灣科技", "台灣歷史", "台灣冷知識", "Discover Taiwan"]


def load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


base = load(os.path.join(ROOT, "history", "baseline.json"))
last = dict(base.get("series", {}))
topics, pending = list(base.get("topics", [])), []
for j in sorted(glob.glob(os.path.join(ROOT, "jobs", "*", "meta.json"))):
    d = os.path.dirname(j); name = os.path.basename(d)
    meta, res = load(j), load(os.path.join(d, "result.json"))
    ser = str(meta.get("series") or "")
    m = re.match(r"(.+?)\s*#(\d+)", ser)
    if res.get("post_id"):
        if m:
            last[m.group(1).strip()] = max(last.get(m.group(1).strip(), 0), int(m.group(2)))
        topics.append(f"{name} {ser}：{meta.get('topic', '')}")
    elif not meta.get("dry_run") and not name.startswith(("dryrun", "promo")):
        pending.append(f"{name} {ser} status={res.get('status', '未跑')} {('error=' + str(res.get('error'))[:80]) if res.get('error') else ''}")
        if m and res.get("status") in (None, "running"):
            # 已推但還沒跑完的 job 也佔用集數
            last[m.group(1).strip()] = max(last.get(m.group(1).strip(), 0), int(m.group(2)))
out = {"next": {s: last.get(s, 0) + 1 for s in sorted(set(SERIES) | set(last))},
       "recent_topics": topics[-40:], "pending_or_failed": pending}
if "--json" in sys.argv:
    print(json.dumps(out, ensure_ascii=False, indent=1))
else:
    print("下一集：")
    for k, v in out["next"].items():
        print(f"  {k} #{v}")
    print("最近已發主題（不要重複）：")
    for t in out["recent_topics"]:
        print("  - " + t)
    print("未發或失敗的 job：")
    for t in out["pending_or_failed"] or ["  （無）"]:
        print("  - " + t)

#!/usr/bin/env python3
"""補同步：向 Zernio 查已排程／已發布貼文的 IG、YouTube 連結，寫回 jobs/*/result.json，並重新同步網站。

用法：python3 pipeline/resync.py [jobs/20261129_0800 ...]   （不給就掃全部 jobs/*，只處理 links_final=false 或 site.ok=false 的）
     加 --all 連已定案的也重送網站。
結束碼：有任何貼文在 Zernio 失敗（failed）或網站同步失敗 → 1（Action 標紅）。
"""
import glob, json, os, sys, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import Fail, TPE, load_result, post_links, reel_item, save_result, site_post, summary

ROOT = os.path.dirname(HERE)


def main():
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    every = "--all" in sys.argv
    jobs = [os.path.normpath(x) for x in args] or sorted(glob.glob(os.path.join(ROOT, "jobs", "*")))
    todo, bad, lines = [], [], []
    for job in jobs:
        r = load_result(job)
        if not r.get("post_id"):
            continue
        if not every and r.get("links_final") and (r.get("site") or {}).get("ok"):
            continue
        try:
            z = post_links(r["post_id"])
        except Fail as e:
            bad.append(f"{job}: {e}"); continue
        for k in ("ig_url", "yt_url"):
            r[k] = z[k] or r.get(k)
        r.update({"zernio_status": z["status"], "ig_status": z["ig_status"], "yt_status": z["yt_status"],
                  "links_final": z["final"], "published_at": z["published_at"] or r.get("published_at")})
        if z["final"]:
            r["status"] = "published"
        elif z["failed"]:
            r["status"] = "publish_failed"
            r["error"] = f"Zernio 發布失敗：IG {z['ig_status']} {z['ig_error'] or ''}／YT {z['yt_status']} {z['yt_error'] or ''}".strip()
            bad.append(f"{job}: {r['error']}")
        save_result(job, r)
        todo.append((job, r))
        lines.append(f"- {os.path.basename(job)}：{r['status']}｜IG {r.get('ig_url') or '—'}｜YT {r.get('yt_url') or '—'}")
    if todo:
        try:
            s = site_post([reel_item(j, r) for j, r in todo])
            now = dt.datetime.now(TPE).strftime("%Y-%m-%dT%H:%M:%S+08:00")
            for j, r in todo:
                r["site"] = {"ok": True, "auth": s["auth"], "at": now}
                save_result(j, r)
        except Fail as e:
            for j, r in todo:
                r["site"] = {"ok": False, "error": str(e)}
                save_result(j, r)
            bad.append(str(e))
    summary("### resync\n" + ("\n".join(lines) or "- 沒有需要補同步的 job") + ("\n" + "\n".join("- ❌ " + b for b in bad) if bad else ""))
    if bad:
        for b in bad:
            print("::error::" + b)
        sys.exit(1)


if __name__ == "__main__":
    main()

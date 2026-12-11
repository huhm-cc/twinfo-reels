#!/usr/bin/env python3
"""一支 Reel 的完整流程：檢查 → 配音 → 渲染（含封面）→ Zernio 排程發 IG＋YouTube → 同步網站 → result.json。

用法：
  python3 pipeline/run_job.py jobs/20261129_0800 [--publish-at "2026-11-29 08:00"] [--dry-run] [--force]
  --publish-at  預定發文時間（Asia/Taipei）。沒給時讀 meta.json 的 publish_at，再沒有就用資料夾名稱 YYYYMMDD_HHMM。
                實際時間在預定時間 ±4 分鐘內隨機（meta.json "exact_time": true 則不加）；已到預定時間前 2 分鐘內就立即發布；
                超過預定時間 8 分鐘就拒發（避免偏離時段）。
  --dry-run     只配音＋渲染（＋檢查），不發布、不同步網站。
  --force       result.json 已有 post_id 時仍再發一次（預設拒絕，避免重複發文）。
"""
import argparse, datetime as dt, json, os, random, re, subprocess, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import (Fail, IG_ACCOUNT, YT_ACCOUNT, TPE, iso8, load_result, reel_item, save_result, site_post,
                    summary, zernio, zernio_key, zernio_upload)
import site_links

PLACEHOLDER = re.compile(r"#NN\b|#N\b|#XX\b")


def parse_time(s):
    s = s.strip().replace("T", " ")
    s = re.sub(r"(\+08:00|Z)$", "", s).strip()
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(s, f).replace(tzinfo=TPE)
        except ValueError:
            pass
    raise Fail(f"看不懂預定發文時間 {s!r}（格式：2026-11-29 08:00，Asia/Taipei）")


def folder_time(job):
    m = re.search(r"(\d{8})_(\d{2})(\d{2})$", os.path.basename(os.path.normpath(job)))
    return dt.datetime.strptime(m.group(1) + m.group(2) + m.group(3), "%Y%m%d%H%M").replace(tzinfo=TPE) if m else None


def validate(job, meta, script, publish):
    errs = []
    for k in ("date", "category", "out"):
        if not meta.get(k):
            errs.append(f"meta.json 缺 {k}")
    ser = str(meta.get("series") or "")
    if not ser:
        errs.append("meta.json 缺 series（例如「台灣冷知識 #11」，集數由 Hark 依 posted.json 算好寫入）")
    elif PLACEHOLDER.search(ser):
        errs.append(f"meta.json series「{ser}」不可有集數佔位符 #NN")
    elif not re.search(r"#\d+", ser) and not meta.get("one_off"):
        errs.append(f"meta.json series「{ser}」要有實際集數（單支非系列影片請加 \"one_off\": true，例如「粉絲活動」）")
    if not isinstance(script, list) or not script:
        errs.append("script.json 必須是非空陣列")
    for x in script if isinstance(script, list) else []:
        if not x.get("say"):
            errs.append(f"script 段 {x.get('id')} 沒有 say")
        if x.get("img") and not os.path.exists(os.path.join(job, "img", x["img"])):
            errs.append(f"缺圖片 img/{x['img']}")
    if publish:
        cp = os.path.join(job, "caption.txt")
        if not os.path.exists(cp):
            errs.append("缺 caption.txt")
        else:
            cap = open(cp, encoding="utf-8").read()
            if PLACEHOLDER.search(cap):
                errs.append("caption.txt 仍有集數佔位符 #NN")
        if not meta.get("topic"):
            errs.append("meta.json 缺 topic（網站與紀錄用的主題摘要）")
        ap = os.path.join(job, "article.json")
        if not os.path.exists(ap):
            errs.append("缺 article.json")
        else:
            a = json.load(open(ap, encoding="utf-8"))
            n = len(re.sub(r"[\s\W]", "", a.get("zh") or ""))
            if n < 200:
                errs.append(f"article.json 中文只有 {n} 字（至少 200）")
    if errs:
        raise Fail("；".join(errs))


def sh(cmd, label, tries=1):
    for k in range(tries):
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True)
        sys.stdout.write(r.stdout[-4000:]); sys.stderr.write(r.stderr[-4000:])
        if r.returncode == 0:
            return r.stdout, time.time() - t0
        print(f"{label} 第 {k + 1} 次失敗")
    raise Fail(f"{label} 失敗：{(r.stderr or r.stdout)[-500:]}")


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height:format=duration", "-of", "json", path])
    j = json.loads(out)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job"); ap.add_argument("--publish-at", default="")
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    job = os.path.normpath(a.job)
    if not os.path.isdir(job):
        sys.exit(f"找不到 job 資料夾 {job}")
    res = load_result(job)
    prev_post = res.get("post_id")
    if prev_post and not a.dry_run and not a.force:
        # 不動 result.json，保留上一次成功的紀錄
        msg = f"這個 job 已經發過（post_id {prev_post}），拒絕重複發文；真的要重發請用 force"
        summary(f"### {job}\n- ❌ {msg}")
        print("::error::" + msg); sys.exit(1)
    if a.dry_run and prev_post:
        sys.exit(f"這個 job 已發布（post_id {prev_post}），dry_run 會覆寫 result.json；請複製成新的 job 再測")
    res.update({"job": job, "dry_run": a.dry_run, "status": "running", "error": None, "timing": {}})
    t_all = time.time()
    try:
        meta = json.load(open(os.path.join(job, "meta.json"), encoding="utf-8"))
        script = json.load(open(os.path.join(job, "script.json"), encoding="utf-8"))
        publish = not a.dry_run
        import fetch_images
        for n in fetch_images.ensure(job, meta, script):
            print("圖片：" + n)
        validate(job, meta, script, publish)
        res["zernio_key_set"] = bool(zernio_key())
        if publish and not zernio_key():
            raise Fail("ZERNIO_API_KEY 沒有設定（repo Settings → Secrets and variables → Actions 新增 ZERNIO_API_KEY），無法發布")
        # 預定時間先算好，太晚就不要浪費時間渲染
        base = parse_time(a.publish_at or meta.get("publish_at") or "") if (a.publish_at or meta.get("publish_at")) else folder_time(job)
        if publish:
            if not base:
                raise Fail("沒有預定發文時間：workflow 輸入 publish_at、meta.json publish_at 或資料夾名 YYYYMMDD_HHMM 擇一")
            if dt.datetime.now(TPE) - base > dt.timedelta(minutes=8):
                raise Fail(f"已超過預定時間 {base:%Y-%m-%d %H:%M} 八分鐘以上，依規則不發（避免偏離時段）")
        # 配音
        _, t = sh([sys.executable, os.path.join(HERE, "tts.py"), job], "配音", tries=2); res["timing"]["tts_s"] = round(t, 1)
        # 渲染（含 cover.jpg、render_info.json）
        out, t = sh([sys.executable, os.path.join(HERE, "render.py"), job], "渲染"); res["timing"]["render_s"] = round(t, 1)
        video = os.path.join(job, meta["out"])
        w, h, dur = probe(video)
        res["video"] = {"file": meta["out"], "width": w, "height": h, "duration": round(dur, 2),
                        "warnings": [l for l in out.splitlines() if "WARNING" in l]}
        if (w, h) != (1080, 1920):
            raise Fail(f"影片尺寸 {w}x{h}，不是 1080x1920")
        if dur > 30.5:
            raise Fail(f"影片 {dur:.1f} 秒超過 30 秒，請刪字重做")
        if a.dry_run:
            # 只驗證網站驗證（送空陣列，不寫入任何資料）
            try:
                s = site_post([])
                res["site_auth_check"] = {"ok": True, "auth": s["auth"], "response": s["response"]}
            except Fail as e:
                res["site_auth_check"] = {"ok": False, "error": str(e)}
            res["status"] = "dry_run_ok"
            return
        # 發布：Zernio 排程 IG＋YouTube
        lang = meta.get("lang") or "zh"
        cat = meta.get("category") or "other"
        raw_cap = open(os.path.join(job, "caption.txt"), encoding="utf-8").read().strip()
        site_url = site_links.site_link(cat, lang, meta.get("site_link"))
        ig_cap = site_links.ig_caption(raw_cap, lang)
        yt_desc = site_links.yt_description(raw_cap, site_url, lang, shorts=True)
        title = re.sub(r"\s+", " ", ig_cap.splitlines()[0]).strip().replace("<", "").replace(">", "")
        if "#shorts" not in title.lower():
            title = title[:91].rstrip() + " #Shorts"
        thumb = 0
        ri = os.path.join(job, "render_info.json")
        if os.path.exists(ri):
            thumb = int(json.load(open(ri)).get("thumb_offset_ms", 0))
        now = dt.datetime.now(TPE)
        target = base if meta.get("exact_time") else base + dt.timedelta(seconds=random.randint(-240, 240))
        if now - base > dt.timedelta(minutes=8):
            raise Fail(f"渲染完已超過預定時間 {base:%H:%M} 八分鐘以上，依規則不發")
        body = {"content": ig_cap, "mediaItems": [], "platforms": [
            {"platform": "instagram", "accountId": IG_ACCOUNT, "platformSpecificData": {"thumbOffset": thumb}},
            {"platform": "youtube", "accountId": YT_ACCOUNT, "customContent": yt_desc,
             "platformSpecificData": {"title": title[:100], "visibility": "public", "madeForKids": False}}]}
        if target - now < dt.timedelta(minutes=2):
            body["publishNow"] = True; when = now
        else:
            body["scheduledFor"] = target.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"); when = target
        t0 = time.time()
        body["mediaItems"] = [{"type": "video", "url": zernio_upload(video)}]
        r = zernio("POST", "/posts", body)
        p = r.get("post", r)
        if not p.get("_id"):
            raise Fail("Zernio 沒回傳 post id：" + json.dumps(r, ensure_ascii=False)[:400])
        res["timing"]["publish_s"] = round(time.time() - t0, 1)
        res.update({"post_id": p["_id"], "zernio_status": p.get("status"), "publish_now": bool(body.get("publishNow")),
                    "scheduled_for": when.strftime("%Y-%m-%dT%H:%M:%S+08:00"), "date": base.strftime("%Y-%m-%d"),
                    "slot": base.strftime("%H:%M"), "category": cat, "lang": lang, "topic": meta.get("topic"),
                    "series": meta.get("series"), "ig_url": None, "yt_url": None, "links_final": False,
                    "site_link": site_url, "status": "scheduled" if not body.get("publishNow") else "publishing"})
        save_result(job, res)
        # 網站同步（排定時間到才會在網站顯示；連結由 resync 補）
        try:
            s = site_post([reel_item(job, res)])
            res["site"] = {"ok": True, "auth": s["auth"], "at": dt.datetime.now(TPE).strftime("%Y-%m-%dT%H:%M:%S+08:00")}
        except Fail as e:
            res["site"] = {"ok": False, "error": str(e)}
            raise Fail(f"已排程（post_id {res['post_id']}），但網站同步失敗：{e}（resync 會再試）")
    except Exception as e:
        if not isinstance(e, Fail):
            traceback.print_exc()
        new_post = res.get("post_id") and res.get("post_id") != prev_post
        if not new_post:
            res["status"] = "failed"   # 有新 post_id 時保留 scheduled／publishing，site.ok=false 表示網站待補
        res["error"] = str(e) if isinstance(e, Fail) else f"{type(e).__name__}: {e}"
    finally:
        res["timing"]["total_s"] = round(time.time() - t_all, 1)
        save_result(job, res)
        summary(f"### {job}\n- 狀態：**{res['status']}**\n- post_id：{res.get('post_id') or '—'}\n"
                f"- 預定：{res.get('scheduled_for') or '—'}\n- 影片：{res.get('video')}\n- 耗時：{res['timing']}\n"
                + (f"- ❌ 錯誤：{res['error']}\n" if res.get("error") else ""))
    if res.get("error"):
        print("::error::" + res["error"])
        sys.exit(1)


if __name__ == "__main__":
    main()

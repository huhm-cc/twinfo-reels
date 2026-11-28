"""twinfo-reels 共用：Zernio API、網站驗證（GitHub OIDC 或 REELS_INGEST_TOKEN）、網站 reels 資料整理、result.json。"""
import datetime as dt
import json, os, re, sys, unicodedata, urllib.error, urllib.request

ZERNIO = "https://zernio.com/api/v1"
IG_ACCOUNT = "6ae3634ac6119e2091f95fe0"   # @taiwan.info
YT_ACCOUNT = "6ae5c4f547f80ced94f3dc95"   # YouTube TaiwanINFO 台灣資訊
SITE_API = os.environ.get("REELS_API", "https://twinfo.huhm.cc/api/reels")
OIDC_AUD = "twinfo.huhm.cc"
TPE = dt.timezone(dt.timedelta(hours=8))
CAT = {"新聞": "news", "news": "news", "科技": "tech", "tech": "tech", "歷史": "history", "history": "history",
       "其他": "other", "other": "other", "冷知識": "news", "台灣冷知識": "news", "trivia": "news"}


class Fail(Exception):
    """預期中的失敗：訊息會寫進 result.json 的 error，並讓 Action 標紅。"""


def http(url, data=None, headers=None, method=None, timeout=60):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


# ---------------- Zernio ----------------
def zernio_key():
    return os.environ.get("ZERNIO_API_KEY", "").strip()


def zernio(method, path, body=None, require_key=True):
    h = {"Content-Type": "application/json"}
    k = zernio_key()
    if k:
        h["Authorization"] = "Bearer " + k
    elif require_key and os.environ.get("GITHUB_ACTIONS"):
        raise Fail("ZERNIO_API_KEY 沒有設定（repo Settings → Secrets and variables → Actions 新增 ZERNIO_API_KEY）")
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    code, b = http(ZERNIO + path, data=data, headers=h, method=method, timeout=90)
    try:
        j = json.loads(b)
    except Exception:
        raise Fail(f"Zernio {method} {path} 回應不是 JSON（HTTP {code}）：{b[:300]!r}")
    if code >= 400:
        raise Fail(f"Zernio {method} {path} HTTP {code}：{json.dumps(j, ensure_ascii=False)[:500]}")
    return j


def zernio_upload(path, ctype="video/mp4"):
    r = zernio("POST", "/media/presign", {"filename": os.path.basename(path), "contentType": ctype})
    if "uploadUrl" not in r:
        raise Fail("Zernio presign 失敗：" + json.dumps(r, ensure_ascii=False)[:300])
    with open(path, "rb") as f:
        code, b = http(r["uploadUrl"], data=f.read(), headers={"Content-Type": ctype}, method="PUT", timeout=300)
    if not 200 <= code < 300:
        raise Fail(f"影片上傳失敗 HTTP {code}：{b[:200]!r}")
    return r["publicUrl"]


def post_links(post_id):
    """查 Zernio 貼文 → {status, ig_url, yt_url, published_at, final, platforms:[...]}"""
    j = zernio("GET", f"/posts/{post_id}")
    p = j.get("post", j)
    pl = p.get("platforms") or []
    ig = next((x for x in pl if x.get("platform") == "instagram"), {})
    yt = next((x for x in pl if x.get("platform") == "youtube"), {})
    pub = [x for x in pl if x.get("status") == "published"]
    out = {"status": p.get("status"), "ig_url": ig.get("platformPostUrl"), "yt_url": yt.get("platformPostUrl"),
           "ig_status": ig.get("status"), "yt_status": yt.get("status"),
           "ig_error": ig.get("errorMessage") or ig.get("error"), "yt_error": yt.get("errorMessage") or yt.get("error"),
           "published_at": iso8((pub[0].get("publishedAt") if pub else None) or p.get("publishedAt") or p.get("scheduledFor"))}
    out["final"] = bool((out["ig_url"] or not ig) and (out["yt_url"] or not yt) and (ig or yt))
    out["failed"] = any(x.get("status") == "failed" for x in pl) or p.get("status") == "failed"
    return out


def iso8(s):
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return t.astimezone(TPE).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    except Exception:
        return None


# ---------------- 網站 ----------------
_auth = None


def site_auth():
    """優先用 GitHub Actions OIDC（不用存權杖）；本機或沒有 id-token 權限時用 REELS_INGEST_TOKEN。"""
    global _auth
    if _auth:
        return _auth
    u, t = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"), os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if u and t:
        code, b = http(u + "&audience=" + OIDC_AUD, headers={"Authorization": "bearer " + t})
        if code == 200:
            _auth = ("oidc", json.loads(b)["value"])
            return _auth
    tok = os.environ.get("REELS_INGEST_TOKEN", "").strip()
    if tok:
        _auth = ("token", tok)
        return _auth
    raise Fail("沒有網站驗證：workflow 需要 permissions id-token: write（或設定 REELS_INGEST_TOKEN）")


def site_post(items):
    kind, tok = site_auth()
    code, b = http(SITE_API, data=json.dumps({"items": items}, ensure_ascii=False).encode(),
                   headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok}, method="POST")
    txt = b.decode("utf-8", "replace")
    if code != 200 or '"ok":true' not in txt.replace(" ", ""):
        raise Fail(f"網站同步失敗（{kind}，HTTP {code}）：{txt[:300]}")
    return {"ok": True, "auth": kind, "response": json.loads(txt)}


def _clean(line):
    s = "".join(ch for ch in line if not (unicodedata.category(ch) in ("So", "Sk", "Cs") or ord(ch) in (0xFE0F, 0x200D)))
    return re.sub(r"\s+", " ", s).strip(" ：:-—")


CTA = re.compile(r"追蹤\s*Taiwan\s*INFO|Follow Taiwan INFO", re.I)


def reel_item(job, result):
    """job 資料夾＋result.json → 網站 /api/reels 的一筆（格式同 pipeline/sync_reels.py）。"""
    meta = json.load(open(os.path.join(job, "meta.json"), encoding="utf-8"))
    lang = "en" if str(meta.get("lang", "")).startswith("en") else "zh"
    cap = open(os.path.join(job, "caption.txt"), encoding="utf-8").read() if os.path.exists(os.path.join(job, "caption.txt")) else ""
    lines = [_clean(l) for l in cap.splitlines()]
    lines = [l for l in lines if l and not l.startswith("#")][:2]
    tz = te = None
    if lines:
        if lang == "en":
            te = lines[0][:160]
        else:
            tz = lines[0][:160]
            if len(lines) > 1 and sum(1 for c in lines[1] if ord(c) < 128) / max(1, len(lines[1])) > 0.85:
                te = lines[1][:160]
    segs = []
    for g in json.load(open(os.path.join(job, "script.json"), encoding="utf-8")):
        say = (g.get("say") or "").strip()
        if not say or CTA.search(say):
            continue
        zh, en = ((g.get("zh") or "").strip() or None, say) if lang == "en" else (say, (g.get("en") or "").strip() or None)
        segs.append({"zh": zh, "en": en})
    src = None
    for l in cap.splitlines():
        m = re.search(r"(?:資料來源|Sources?)\s*[：:]\s*(.+)", l)
        if m:
            src = _clean(re.split(r"\s*[｜|]\s*|\.\s+(?=[A-Z])", m.group(1))[0]).rstrip("。.")[:300] or None
            break
    az = ae = None
    ap = os.path.join(job, "article.json")
    if os.path.exists(ap):
        a = json.load(open(ap, encoding="utf-8"))
        az, ae = (a.get("zh") or "").strip() or None, (a.get("en") or "").strip() or None
    sched = result.get("scheduled_for")
    return {"post_id": result["post_id"], "date": result["date"], "slot": result.get("slot", ""),
            "category": CAT.get(str(meta.get("category", "新聞")).strip(), "news"), "lang": lang,
            "topic": meta.get("topic") or tz or te or "", "title_zh": tz, "title_en": te,
            "ig_url": result.get("ig_url"), "yt_url": result.get("yt_url"),
            "published_at": result.get("published_at") or sched,
            "body_zh": "".join(x["zh"] for x in segs if x["zh"]) or None,
            "body_en": " ".join(x["en"] for x in segs if x["en"]) or None,
            "segments": segs, "article_zh": az, "article_en": ae, "sources": src}


# ---------------- result.json ----------------
def load_result(job):
    p = os.path.join(job, "result.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def save_result(job, r):
    r["updated_at"] = dt.datetime.now(TPE).strftime("%Y-%m-%dT%H:%M:%S+08:00")
    if os.environ.get("GITHUB_RUN_ID"):
        r["run_url"] = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    json.dump(r, open(os.path.join(job, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def summary(md):
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        open(p, "a", encoding="utf-8").write(md + "\n")
    print(md)

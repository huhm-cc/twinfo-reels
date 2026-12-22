#!/usr/bin/env python3
"""全自動：從 twinfo.huhm.cc 開發者 API 抓最新新聞 → 產生 jobs/YYYYMMDD_HHMM/（script／meta／caption／article）。
不經過任何 AI，純規則產生；之後由 run_job.py 配音、渲染、預約發文。

用法：
  python3 pipeline/auto_job.py                    # 自動找「下一個」還沒做的時段（10～110 分鐘內）
  python3 pipeline/auto_job.py --slot 2026-12-12 20:00 --max-chars 90
  python3 pipeline/auto_job.py --dry-news news.json  # 用本機 JSON 測試（不呼叫 API）
輸出：最後一行印出 job 資料夾路徑；沒有要做的時段時不印並 exit 0。
需要環境變數 TWINFO_API_KEY（twk_…，到 twinfo.huhm.cc 個人檔案 → API 金鑰產生，放在 repo Secrets）。
"""
import argparse, datetime as dt, glob, json, os, re, subprocess, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
TPE = dt.timezone(dt.timedelta(hours=8))
API = os.environ.get("TWINFO_API", "https://twinfo.huhm.cc/api/v1")
SLOTS = ["0800", "1220", "2000", "2200"]
CTA = "追蹤 Taiwan INFO，每天帶你看懂台灣。"
SERIES = {"tech": ("科技", "台灣科技", "🔬"), "news": ("新聞", "今日焦點", "📰"), "trivia": ("冷知識", "台灣冷知識", "💡")}
TRIVIA_SLOTS = {"1220", "2200"}   # 這兩個時段優先做冷知識（表現最好），其他時段做新聞
SEG = 14            # 字幕每個逗號段最多字數
ASCII = re.compile(r"[A-Za-z0-9.\-+%/&'’]")


def log(*a):
    print(*a, file=sys.stderr)


# ---------------- 新聞 API ----------------
def api(path, **q):
    key = os.environ.get("TWINFO_API_KEY", "").strip()
    if not key:
        sys.exit("TWINFO_API_KEY 沒有設定（repo Settings → Secrets and variables → Actions 新增，值為 twk_ 開頭的金鑰）")
    url = API + path + ("?" + urllib.parse.urlencode(q) if q else "")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key, "User-Agent": "twinfo-reels-actions"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def zh(v):
    if isinstance(v, dict):
        return (v.get("zh") or v.get("en") or "").strip()
    return (v or "").strip()


def en(v):
    return (v.get("en") or "").strip() if isinstance(v, dict) else ""


# ---------------- 文字切段 ----------------
def clean(t):
    t = re.sub(r"<[^>]+>", "", t or "")
    t = re.sub(r"[「」『』【】《》〈〉\"“”]", "", t)
    t = re.sub(r"[（(][^）)]{0,40}[）)]", "", t)          # 括號補充不唸
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])", "，", t)
    return t


_CC = None


def words(t):
    """斷詞：先轉簡體給 jieba 切（jieba 只認簡體），再用同樣長度切回原本的繁體字。"""
    global _CC
    try:
        import jieba
        jieba.setLogLevel(60)
        if _CC is None:
            try:
                from opencc import OpenCC
                _CC = OpenCC("t2s")
            except ImportError:
                _CC = False
        st = _CC.convert(t) if _CC else t
        if len(st) != len(t):
            st = t
        out, i = [], 0
        for w in jieba.cut(st):
            out.append(t[i:i + len(w)]); i += len(w)
        return [w for w in out if w]
    except ImportError:
        return re.findall(r"[A-Za-z0-9.\-+%/&'’]+|.", t)


def wrap(piece, n=SEG):
    """把一段沒有標點的文字切成 ≤n 字、長度平均的小段，盡量不切斷詞。"""
    piece = piece.strip()
    if len(piece) <= n:
        return [piece] if piece else []
    k = -(-len(piece) // n)
    target = -(-len(piece) // k)
    out, cur = [], ""
    for w in words(piece):
        while len(w) > n:                      # 單一詞太長才硬切
            if cur:
                out.append(cur); cur = ""
            out.append(w[:n]); w = w[n:]
        glue = bool(re.search(r"[0-9A-Za-z]\s*$", cur))     # 數字後面接單位（2027 年）不要斷開
        if cur and (len(cur) + len(w) > n or (len(cur) >= target and len(out) < k - 1 and not glue)):
            out.append(cur); cur = ""
        cur += w
    if cur:
        out.append(cur)
    return [x.strip() for x in out if x.strip()]


def sentences(text):
    text = clean(text)
    return [s.strip() for s in re.split(r"(?<=[。！？!?；;])", text) if len(s.strip()) > 1]


def to_say(sentence):
    """一句 → 逗號段都 ≤14 字的旁白字串。"""
    body = sentence.rstrip("。！？!?；;")
    end = sentence[len(body):][:1] or "。"
    end = "。" if end in "；;" else end
    parts = []
    for p in re.split(r"[，,、：:]", body):
        p = p.strip(" ")
        if p:
            parts += wrap(p)
    return "，".join(parts) + end


def nchar(s):
    return len(re.sub(r"[\s，。！？、：；,.!?]", "", s))


def short(t, n):
    """取前面 ≤n 字，以詞為單位，不切斷詞。"""
    t = clean(t)
    if len(t) > n:
        t = re.split(r"[，,：:｜|]", t)[0]
    if len(t) <= n:
        return t
    out = ""
    for w in words(t):
        if len(out) + len(w) > n:
            break
        out += w
    return out or t[:n]


# ---------------- 集數、已用新聞 ----------------
def plan():
    out = subprocess.run([sys.executable, os.path.join(HERE, "plan.py"), "--json"], capture_output=True, text=True)
    return json.loads(out.stdout)


def used_news():
    ids = set()
    for p in glob.glob(os.path.join(ROOT, "jobs", "*", "meta.json")):
        try:
            m = json.load(open(p, encoding="utf-8"))
            if m.get("news_id"):
                ids.add(str(m["news_id"]))
        except Exception:
            pass
    return ids


def job_done(name):
    rp = os.path.join(ROOT, "jobs", name, "result.json")
    if not os.path.exists(rp):
        return False
    r = json.load(open(rp, encoding="utf-8"))
    return bool(r.get("post_id"))


def next_slot(now):
    for d in (0, 1):
        day = (now + dt.timedelta(days=d)).date()
        for s in SLOTS:
            t = dt.datetime.combine(day, dt.time(int(s[:2]), int(s[2:])), TPE)
            if dt.timedelta(minutes=10) <= t - now <= dt.timedelta(minutes=110):
                name = t.strftime("%Y%m%d_%H%M")
                if not job_done(name):
                    return t
    return None


# ---------------- 產生 job ----------------
def pick(items, used, now):
    items = [x for x in items if str(x.get("id")) not in used and zh(x.get("title"))]
    def ts(x):
        try:
            return dt.datetime.fromisoformat(str(x.get("published_at")).replace("Z", "+00:00"))
        except Exception:
            return dt.datetime(2000, 1, 1, tzinfo=TPE)
    items.sort(key=ts, reverse=True)
    return items[0] if items else None


def img_query(title, tags):
    """找圖關鍵字：標籤優先，再加標題裡的名詞（地名、機構、人名）。"""
    q = [t for t in tags if len(t) >= 2]
    try:
        import jieba.posseg as pg
        q += [w.word for w in pg.cut(clean(title)) if w.flag in ("ns", "nt", "nr", "nz", "n") and len(w.word) >= 2]
    except ImportError:
        pass
    return list(dict.fromkeys(q))[:6] + ["Taiwan"]


def build(item, slot, max_chars, series_next):
    c = str(item.get("category", "")).lower()
    cat_key = "trivia" if c == "trivia" else "tech" if c.startswith("tech") else "news"
    trivia = cat_key == "trivia"
    category, sname, emoji = SERIES[cat_key]
    series = f"{sname} #{series_next.get(sname, 1)}"
    title = clean(zh(item.get("title")))
    summary, article = zh(item.get("summary")), zh(item.get("article"))
    tags = [str(t).strip().lstrip("#") for t in (item.get("tags") or []) if str(t).strip()][:5]
    srcs = item.get("sources") or []
    src_names = "、".join(dict.fromkeys(s.get("name") for s in srcs if s.get("name"))) or "Taiwan INFO 新聞整理"
    if trivia:
        src_names = "維基百科（CC BY-SA 4.0）"

    # 旁白：標題 → 摘要句子（不夠再從內文補）→ CTA
    hook_say = to_say(title if trivia else title + "！")
    body = []
    budget = max_chars - nchar(hook_say) - nchar(CTA) - 8
    for s in sentences(summary) + sentences(article):
        if any(s[:10] in b for b in body):
            continue
        sv = to_say(s)
        if nchar(sv) > budget:
            if not body and budget >= 16:      # 第一句就太長：截到最後一個逗號段
                segs = sv.rstrip("。！？").split("，"); acc = []
                for g in segs:
                    if nchar("，".join(acc + [g])) > budget:
                        break
                    acc.append(g)
                if acc:
                    body.append("，".join(acc) + "。")
            break
        body.append(sv); budget -= nchar(sv)
        if len(body) >= 3:
            break
    # 一張圖一段：太長的句子拆成多段（每段 ≤30 字），畫面節奏跟以前的 Reels 一樣
    split = []
    for sv in body:
        end = sv[-1] if sv[-1] in "。！？" else "。"
        acc = []
        for g in sv.rstrip("。！？").split("，"):
            if acc and nchar("，".join(acc + [g])) > 30:
                split.append("，".join(acc) + "。"); acc = []
            acc.append(g)
        if acc:
            split.append("，".join(acc) + end)
    body = split[:4]
    hook_word = next((t for t in tags if 2 <= len(t) <= 5 and t in hook_say), None) or short(title, 4)
    imgs = ["a.jpg", "b.jpg", "c.jpg"]
    script = [{"id": 1, "say": hook_say, "en": en(item.get("title")) or None, "img": "a.jpg",
               "tag": sname, "title": short(title, 8).strip(), "sub": short(src_names, 8), "hook": hook_word,
               "kw": [hook_word] if hook_word in hook_say else []}]
    for i, sv in enumerate(body):
        kw = [t for t in tags if t in sv][:2]
        head = kw[0] if kw else short(sv, 8)
        script.append({"id": i + 2, "say": sv, "en": None, "img": imgs[(i + 1) % 3], "tag": f"重點{i + 1}",
                       "title": short(head, 8), "sub": short(src_names, 8), "kw": kw})
    script.append({"id": len(script) + 1, "say": "你原本知道嗎？" if trivia else "你選A還是B？", "en": "Did you know?" if trivia else "A or B?",
                   "img": None, "tag": "你覺得", "title": short(title, 8).strip(), "sub": "二選一", "poll": ["知道", "不知道"] if trivia else ["看好", "不看好"]})
    script.append({"id": len(script) + 1, "say": CTA, "en": "Follow Taiwan INFO to understand Taiwan every day.",
                   "img": None, "tag": "", "title": "", "sub": ""})

    topic = f"{title}（{src_names}）"
    meta = {"date": slot.strftime("%Y.%m.%d"), "category": category, "series": series, "topic": topic[:200],
            "cover_title": short(title, 12), "cover_sub": short(en(item.get("title")), 40) or None,
            "publish_at": slot.strftime("%Y-%m-%d %H:%M"), "out": "reel.mp4", "credits": {},
            "img_query": img_query(title, tags), "img_files": item.get("img_files") or [],
            "news_id": str(item.get("id")), "news_url": item.get("url"), "auto": True, "max_chars": max_chars}
    if item.get("url") and str(item["url"]).startswith("https://twinfo.huhm.cc"):
        meta["site_link"] = urllib.parse.urlparse(item["url"]).path

    pts = [s.rstrip("。") for s in sentences(summary)][:3] or [s.rstrip("。") for s in sentences(article)][:3]
    hashtags = " ".join("#" + re.sub(r"\s+", "", t) for t in [sname] + tags) + " #taiwan #TaiwanINFO #台灣新聞"
    caption = (f"{emoji} {series}｜{title}\n\n" + "\n".join("📌 " + p for p in pts) +
               ("\n\n你原本知道嗎？留言 A 知道、B 不知道！👇" if trivia else "\n\n看好還是不看好？留言 A 或 B！👇") + f"\n\n資料來源：{src_names}\n🌐 twinfo.huhm.cc\n\n{hashtags}\n")

    art = clean(article)
    if nchar(art) < 200:
        art = "\n\n".join(x for x in [clean(summary), art] if x)
    if nchar(art) < 200:
        art += "\n\n資料來源：" + "；".join(f"{s.get('name', '')}〈{s.get('title', '')}〉" for s in srcs)
    if nchar(art) < 200:
        art += f"\n\n本則為 Taiwan INFO {sname}整理，完整內容與原始報導連結請見 twinfo.huhm.cc 新聞頁面，歡迎追蹤我們的 IG 與 YouTube，每天用短影音帶你掌握台灣最新動態。"
    article_json = {"zh": art, "checked": True, "source": "twinfo.huhm.cc/api/v1/news", "news_id": str(item.get("id"))}
    return script, meta, caption, article_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", nargs=2, metavar=("DATE", "HH:MM"))
    ap.add_argument("--max-chars", type=int, default=120)
    ap.add_argument("--dry-news")
    ap.add_argument("--reuse", help="已存在的 job 資料夾：沿用同一則新聞重做（縮字數用）")
    a = ap.parse_args()
    now = dt.datetime.now(TPE)
    if a.slot:
        slot = dt.datetime.strptime(" ".join(a.slot), "%Y-%m-%d %H:%M").replace(tzinfo=TPE)
    else:
        slot = next_slot(now)
        if not slot:
            log(f"{now:%m-%d %H:%M} 現在沒有 10～110 分鐘內、還沒做的時段（{'、'.join(SLOTS)}），不做事")
            return
    name = slot.strftime("%Y%m%d_%H%M")
    job = os.path.join(ROOT, "jobs", name)
    if job_done(name):
        log(f"{name} 已經發過，略過"); return

    if a.reuse:
        item = json.load(open(os.path.join(a.reuse, "news.json"), encoding="utf-8"))
    elif a.dry_news:
        d = json.load(open(a.dry_news, encoding="utf-8")); item = pick(d.get("data", d), set(), now)
    else:
        import sources
        used = used_news()
        old = os.path.join(job, "meta.json")
        if os.path.exists(old):   # 同一時段重跑：不要換題材
            used.discard(str(json.load(open(old, encoding="utf-8")).get("news_id")))
        order = ["trivia", "news"] if slot.strftime("%H%M") in TRIVIA_SLOTS else ["news", "trivia"]
        item = None
        for kind in order:
            pools = [sources.trivia] if kind == "trivia" else [sources.news_api, sources.news_rss]
            for f in pools:
                try:
                    cand = [x for x in f() if str(x.get("id")) not in used and sources.interesting(x)]
                except Exception as e:
                    log(f"{f.__name__} 失敗：{e}"); cand = []
                if kind == "news":
                    cand = [x for x in cand if zh(x.get("title"))]
                for x in cand[:5]:
                    x = sources.enrich(x)
                    if nchar(zh(x.get("summary")) + zh(x.get("article"))) >= 40:
                        item = x; break
                if item:
                    break
            if item:
                break
    if not item:
        sys.exit("所有來源（網站 API、中央社 RSS、維基你知道嗎）都沒有可用的題材")
    log(f"選用新聞 {item.get('id')}｜{zh(item.get('title'))}｜{item.get('published_at')}")
    nxt = plan()["next"]
    old = os.path.join(job, "meta.json")
    if os.path.exists(old):   # 同一時段重做：沿用原本的集數
        m = re.match(r"(.+?)\s*#(\d+)", str(json.load(open(old, encoding="utf-8")).get("series", "")))
        if m:
            nxt[m.group(1).strip()] = int(m.group(2))
    script, meta, caption, art = build(item, slot, a.max_chars, nxt)
    prev = os.path.join(job, "news.json")
    if os.path.exists(prev) and str(json.load(open(prev, encoding="utf-8")).get("id")) != str(item.get("id")):
        import shutil   # 換了新聞：舊圖片與舊結果不能沿用
        shutil.rmtree(os.path.join(job, "img"), ignore_errors=True)
        for f in ("result.json",):
            if os.path.exists(os.path.join(job, f)):
                os.remove(os.path.join(job, f))
    os.makedirs(os.path.join(job, "img"), exist_ok=True)
    for f, v in (("script.json", script), ("meta.json", meta), ("article.json", art), ("news.json", item)):
        json.dump(v, open(os.path.join(job, f), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(job, "caption.txt"), "w", encoding="utf-8").write(caption)
    log(f"{name}：{meta['series']}，旁白 {sum(nchar(x['say']) for x in script)} 字，{len(script)} 段")
    print(os.path.relpath(job, ROOT))


if __name__ == "__main__":
    main()

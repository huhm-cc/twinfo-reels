"""Reels 題材來源（全部在 GitHub Actions 跑，不用 AI）：
- news_api()   ：twinfo.huhm.cc 開發者 API（只收 36 小時內的新聞）
- news_rss()   ：中央社 RSS（網站新聞停更時的備援），會再抓原文段落
- trivia()     ：中文維基百科「你知道嗎？」（新條目推薦）問句，優先台灣相關，當作台灣冷知識
每個來源都回傳跟 API 相同格式的 item 列表：
{id, category, title{zh}, summary{zh}, article{zh}, tags, sources[{name,title,url}], published_at, url, img_files?}
"""
import datetime as dt, email.utils, hashlib, html, json, os, re, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

TPE = dt.timezone(dt.timedelta(hours=8))
UA = "TaiwanINFO-reels/1.0 (https://twinfo.huhm.cc; GitHub Actions)"
BORING = re.compile(r"股市|美股|歐股|台股|股指|股價|收盤|收紅|收黑|道瓊|那斯達克|匯率|期貨|債券|殖利率|升息|降息|央行|漲跌|盤中|開盤|ETF|基金淨值")
TAIWAN = re.compile(r"台灣|臺灣|台北|臺北|新北|桃園|台中|臺中|台南|臺南|高雄|基隆|新竹|苗栗|彰化|南投|雲林|嘉義|屏東|宜蘭|花蓮|台東|臺東|澎湖|金門|馬祖|日治|清治|原住民|中華民國")


def log(*a):
    import sys
    print(*a, file=sys.stderr)


def get(url, headers=None, timeout=30):
    h = {"User-Agent": UA}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def text(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", s or "", flags=re.S)
    s = re.sub(r"<sup[^>]*>.*?</sup>", "", s, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def wrap_item(**k):
    k.setdefault("tags", [])
    for f in ("title", "summary", "article"):
        k[f] = {"zh": k.get(f) or ""}
    return k


# ---------------- 網站 API ----------------
def news_api(max_age_h=36):
    key = os.environ.get("TWINFO_API_KEY", "").strip()
    if not key:
        return []
    url = "https://twinfo.huhm.cc/api/v1/news?" + urllib.parse.urlencode({"category": "all", "language": "zh", "limit": 30})
    d = json.loads(get(url, {"Authorization": "Bearer " + key}))
    out, now = [], dt.datetime.now(TPE)
    for x in d.get("data", []):
        try:
            t = dt.datetime.fromisoformat(str(x.get("published_at")).replace("Z", "+00:00"))
        except Exception:
            continue
        if now - t <= dt.timedelta(hours=max_age_h):
            out.append(x)
    log(f"網站 API：{len(d.get('data', []))} 則，{max_age_h} 小時內 {len(out)} 則")
    return out


# ---------------- 中央社 RSS ----------------
CNA = [("politics", "news"), ("social", "news"), ("lifehealth", "news"), ("local", "news"),
       ("technology", "tech"), ("culture", "news"), ("intworld", "news")]


def cna_article(url):
    try:
        h = get(url, timeout=20)
        m = re.search(r'<div class="paragraph">(.*?)</div>\s*</div>', h, re.S) or re.search(r'<div class="paragraph">(.*?)<div', h, re.S)
        ps = [text(p) for p in re.findall(r"<p>(.*?)</p>", m.group(1) if m else "", re.S)]
        ps = [p for p in ps if len(p) > 15 and "（編輯" not in p and "更新" not in p[:6]]
        return "\n".join(ps[:6])
    except Exception as e:
        log("中央社內文抓取失敗", url, e)
        return ""


def news_rss(max_age_h=30, limit=25):
    items, now = [], dt.datetime.now(TPE)
    for feed, cat in CNA:
        try:
            root = ET.fromstring(get(f"https://feeds.feedburner.com/rsscna/{feed}"))
        except Exception as e:
            log("RSS 失敗", feed, e)
            continue
        for it in root.iter("item"):
            title, link = text(it.findtext("title")), (it.findtext("link") or "").strip()
            desc = text(it.findtext("description"))
            try:
                t = email.utils.parsedate_to_datetime(it.findtext("pubDate")).astimezone(TPE)
            except Exception:
                t = now
            if not title or not link or now - t > dt.timedelta(hours=max_age_h):
                continue
            items.append(wrap_item(id="cna:" + hashlib.sha1(link.encode()).hexdigest()[:12], category=cat,
                                   title=title, summary=desc, article="", published_at=t.isoformat(), url=link,
                                   sources=[{"name": "中央社", "title": title, "url": link}]))
    seen, uniq = set(), []
    for x in sorted(items, key=lambda x: x["published_at"], reverse=True):
        if x["title"]["zh"] not in seen:
            seen.add(x["title"]["zh"]); uniq.append(x)
    log(f"中央社 RSS：{len(uniq)} 則")
    return uniq[:limit]


def enrich_cna(item):
    """選中之後才抓原文，避免每則都抓。"""
    if item.get("id", "").startswith("cna:") and not item["article"]["zh"]:
        art = cna_article(item["url"])
        item["article"]["zh"] = art
        if len(item["summary"]["zh"]) < 40 and art:
            item["summary"]["zh"] = art.split("\n")[0]
    return item


# ---------------- 維基百科 你知道嗎？ ----------------
def wiki_api(**q):
    q.update(format="json", formatversion=2)
    return json.loads(get("https://zh.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q)))


def dyk_pages(now):
    pages = []
    for d in (0, 31, 62):
        t = now - dt.timedelta(days=d)
        pages.append(f"Wikipedia:新条目推荐/存档/{t.year}年{t.month}月")
    return pages + ["Wikipedia:新条目推荐"]


def trivia(limit=40):
    now = dt.datetime.now(TPE)
    cands = []
    for page in dyk_pages(now):
        try:
            d = wiki_api(action="parse", page=page, prop="text", variant="zh-tw", redirects=1)
        except Exception as e:
            log("維基 DYK 讀取失敗", page, e)
            continue
        h = (d.get("parse") or {}).get("text") or ""
        for li in re.findall(r"<li>(.*?)</li>", h, re.S):
            q = text(li)
            if not q.endswith(("？", "?")) or len(q) < 12:
                continue
            m = re.search(r'<b>\s*<a href="/wiki/([^"#]+)"', li) or re.search(r'<a href="/wiki/([^"#:]+)"', li)
            if not m:
                continue
            title = urllib.parse.unquote(m.group(1)).replace("_", " ")
            q = re.sub(r"^[…\.。．\s]+", "", q)
            cands.append((q, title))
        if len(cands) >= limit * 2:
            break
    log(f"維基 你知道嗎：{len(cands)} 則")
    cands.sort(key=lambda c: 0 if TAIWAN.search(c[0]) else 1)
    return [wrap_item(id="wiki:" + t, category="trivia", title=q, summary="", article="",
                      published_at=now.isoformat(), url="https://zh.wikipedia.org/wiki/" + urllib.parse.quote(t),
                      wiki_title=t, sources=[{"name": "維基百科", "title": t,
                                              "url": "https://zh.wikipedia.org/wiki/" + urllib.parse.quote(t)}])
            for q, t in cands[:limit]]


def enrich_wiki(item):
    t = item.get("wiki_title")
    if not t:
        return item
    d = wiki_api(action="query", prop="extracts|pageimages|pageprops", titles=t, explaintext=1, exintro=1,
                 variant="zh-tw", piprop="name", redirects=1)
    p = (d.get("query", {}).get("pages") or [{}])[0]
    ext = re.sub(r"\s+", " ", p.get("extract") or "").strip()
    # 用 zh-tw 轉換一次（extracts 不一定吃 variant）
    try:
        conv = wiki_api(action="parse", text=ext[:1500], contentmodel="wikitext", prop="text", variant="zh-tw", disablelimitreport=1)
        ext = text(conv["parse"]["text"]) or ext
    except Exception:
        pass
    ext = re.sub(r"\s*（[^）]{0,60}）", "", ext)   # 拿掉括號裡的外文、生卒年
    item["summary"]["zh"] = ext[:400]
    item["article"]["zh"] = ext[:1500]
    item["tags"] = [t] if len(t) <= 8 else []
    if p.get("pageimage"):
        item["img_files"] = ["File:" + p["pageimage"]]
    return item


def enrich(item):
    try:
        return enrich_wiki(enrich_cna(item))
    except Exception as e:
        log("補內容失敗", item.get("id"), e)
        return item


def interesting(item):
    return not BORING.search(item["title"]["zh"] if isinstance(item["title"], dict) else str(item.get("title")))

"""在 Actions 上依關鍵字找公開授權圖片：中文維基百科條目主圖 → Wikimedia Commons 搜尋。
只收公有領域／CC 授權（非 NC/ND）的點陣圖，回傳 [(url, credit), ...]。"""
import html, json, re, urllib.parse, urllib.request

UA = "TaiwanINFO-reels/1.0 (https://twinfo.huhm.cc; GitHub Actions)"
OK_LIC = re.compile(r"public domain|^pd|cc0|cc[- ]by(-sa)?( \d|$)", re.I)
BAD = re.compile(r"logo|flag|map|icon|seal|emblem|coat.of.arms|signature|diagram|chart|graph|infographic|valuation|statistic|comparison|ranking|largest|徽|旗|地圖|標誌", re.I)


def get(url, **q):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(q), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def text(v):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", v or ""))).strip()


def info(api, titles):
    d = get(api, action="query", titles="|".join(titles), prop="imageinfo", format="json",
            iiprop="url|extmetadata|size|mime", iiurlwidth=1600)
    out = []
    for p in (d.get("query", {}).get("pages") or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = text((md.get("LicenseShortName") or {}).get("value"))
        if not ii.get("thumburl") or ii.get("mime") not in ("image/jpeg", "image/png"):
            continue
        if ii.get("width", 0) < 700 or not OK_LIC.search(lic) or re.search(r"\bnc\b|\bnd\b", lic, re.I):
            continue
        if BAD.search(p.get("title", "")):
            continue
        artist = text((md.get("Artist") or {}).get("value"))[:40] or "佚名"
        out.append((ii["thumburl"], f"圖片：{artist}／Wikimedia Commons（{lic}）"))
    return out


def wiki_main_image(word):
    d = get("https://zh.wikipedia.org/w/api.php", action="query", generator="search", gsrsearch=word, gsrlimit=2,
            prop="pageimages", piprop="name", format="json")
    names = ["File:" + p["pageimage"] for p in (d.get("query", {}).get("pages") or {}).values() if p.get("pageimage")]
    return info("https://commons.wikimedia.org/w/api.php", names) if names else []


def commons(word, n=6):
    d = get("https://commons.wikimedia.org/w/api.php", action="query", list="search", srnamespace=6, srlimit=n,
            srsearch=f"{word} filetype:bitmap", format="json")
    names = [x["title"] for x in d.get("query", {}).get("search", [])]
    return info("https://commons.wikimedia.org/w/api.php", names) if names else []


def find(keywords, want=3):
    got, seen = [], set()
    for fn in (wiki_main_image, commons):
        for k in keywords:
            try:
                for url, cr in fn(k):
                    if url not in seen:
                        seen.add(url); got.append((url, cr))
            except Exception as e:
                print(f"找圖 {k} 失敗：{e}")
            if len(got) >= want:
                return got[:want]
    return got[:want]

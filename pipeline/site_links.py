#!/usr/bin/env python3
"""Taiwan INFO 網站導流連結（YouTube Shorts 說明第一行、IG 文案導流行）。

用法：
  python3 pipeline/site_links.py --list                 # 列出九展廳＋全部事件頁網址
  python3 pipeline/site_links.py --match 解嚴 戒嚴       # 依關鍵字找展廳／事件頁（中英標題、slug）
  python3 pipeline/site_links.py --category 歷史 --lang en [--link URL]   # 印出最後會用的連結

zernio_post.py 會 import 這個模組的 site_link()／ig_cta()。
"""
import argparse, glob, json, os, re, sys
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

SITE = "https://twinfo.huhm.cc"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "history_museum", "content")
HALLS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth"]
HALL_BASE = "/republicofchina/history/exhibitionhall"

# 類別 → 預設頁面
CATEGORY_PATH = {
    "news": "/news", "新聞": "/news",
    "tech": "/tech", "科技": "/tech",
    "history": "/republicofchina/history/timeline", "歷史": "/republicofchina/history/timeline",
    "other": "/", "其他": "/",
    # 2026-11-19：22:00 台灣冷知識清單型 → 網站列在 /news（sync_reels.py 也把它寫成 news 類）
    "trivia": "/news", "冷知識": "/news",
}
UTM = {"utm_source": "youtube", "utm_medium": "shorts"}

IG_CTA = {
    "zh": "📖 完整內容與更多台灣資訊：簡介連結 twinfo.huhm.cc",
    "en": "📖 Full story & more about Taiwan: link in bio, twinfo.huhm.cc",
}
YT_LEAD = {"zh": "📖 完整內容：", "en": "📖 Full story: "}
IG_MAX = 2200          # Instagram caption 上限
IG_MAX_TAGS = 30
YT_DESC_MAX = 5000


def norm_cat(cat):
    c = (cat or "").strip().lower()
    return {"新聞": "news", "科技": "tech", "歷史": "history", "其他": "other", "冷知識": "trivia", "台灣冷知識": "trivia"}.get(c, c) or "other"


def with_params(url, lang=None, utm=True):
    """加上 ?lang=en（英文）與 utm 參數；保留原本的參數。"""
    if not url.startswith("http"):
        url = SITE + (url if url.startswith("/") else "/" + url)
    p = urlsplit(url)
    q = dict(parse_qsl(p.query))
    if lang == "en":
        q.setdefault("lang", "en")
    if utm:
        for k, v in UTM.items():
            q.setdefault(k, v)
    return urlunsplit((p.scheme, p.netloc, p.path or "/", urlencode(q), ""))


def site_link(category, lang="zh", link=None, utm=True):
    """回傳 YouTube 說明第一行要放的網址。link 可為完整網址或站內路徑（優先）。"""
    path = link or CATEGORY_PATH.get(norm_cat(category), "/")
    return with_params(path, lang=lang, utm=utm)


def entries():
    """九展廳與所有事件：dict(kind, hall, slug, zh, en, period, path)。"""
    out = []
    for h in HALLS:
        f = os.path.join(CONTENT, h + ".json")
        if not os.path.exists(f):
            continue
        d = json.load(open(f, encoding="utf-8"))
        fe = os.path.join(CONTENT, "en", h + ".json")
        de = json.load(open(fe, encoding="utf-8")) if os.path.exists(fe) else {}
        en_events = {e.get("slug"): e for e in de.get("events", [])}
        out.append({"kind": "hall", "hall": h, "slug": h, "zh": d.get("title", ""), "en": de.get("title", ""),
                    "period": d.get("period", ""), "path": f"{HALL_BASE}/{h}"})
        for e in d.get("events", []):
            ee = en_events.get(e.get("slug"), {})
            out.append({"kind": "event", "hall": h, "slug": e["slug"], "zh": e.get("title", ""),
                        "en": ee.get("title", ""), "period": e.get("date", ""),
                        "path": f"{HALL_BASE}/{h}/{e['slug']}"})
    return out


def match(words):
    """所有關鍵字都要出現在中文標題、英文標題或 slug 之一（不分大小寫）。事件優先於展廳。"""
    res = []
    for it in entries():
        hay = " ".join([it["zh"], it["en"], it["slug"], it["period"]]).lower()
        if all(w.lower() in hay for w in words):
            res.append(it)
    res.sort(key=lambda x: x["kind"] != "event")
    return res


def ig_cta(lang="zh"):
    return IG_CTA["en" if lang == "en" else "zh"]


def _is_tag_line(line):
    toks = line.split()
    return bool(toks) and all(t.startswith("#") for t in toks)


def ig_caption(caption, lang="zh"):
    """IG 文案：在 hashtag 區塊前加導流行（取代舊的「🌐 twinfo.huhm.cc」行），並控制在 IG 上限內。"""
    cta = ig_cta(lang)
    lines = caption.strip().splitlines()
    if any(cta in l for l in lines):
        out = "\n".join(lines)
    else:
        # 舊格式的「🌐 twinfo.huhm.cc」行由導流行取代，避免重複
        lines = [l for l in lines if not re.fullmatch(r"\s*🌐\s*(https?://)?twinfo\.huhm\.cc/?\s*", l)]
        # 找結尾的 hashtag 區塊
        i = len(lines)
        while i > 0 and (_is_tag_line(lines[i - 1]) or not lines[i - 1].strip()):
            i -= 1
        body, tags = lines[:i], [l for l in lines[i:] if l.strip()]
        while body and not body[-1].strip():
            body.pop()
        out = "\n".join(body + [cta] + ([""] + tags if tags else []))
    # hashtag 數量上限
    tags_all = re.findall(r"(?<!\S)#\S+", out)
    if len(tags_all) > IG_MAX_TAGS:
        sys.stderr.write(f"warning: {len(tags_all)} hashtags > {IG_MAX_TAGS}\n")
    # 長度上限：從導流行之前的內文刪減，hashtag 與導流行保留
    if len(out) > IG_MAX:
        head, _, tail = out.partition(cta)
        keep = IG_MAX - len(cta) - len(tail) - 2
        head = head.rstrip()[:max(0, keep)].rstrip() + "…\n"
        out = head + cta + tail
    return out


def yt_description(caption, url, lang="zh", shorts=True):
    """YouTube 說明：第一行是網站連結，之後接原文案。"""
    cap = caption.strip().replace("<", "").replace(">", "")
    lines = [l for l in cap.splitlines() if ig_cta("zh") not in l and ig_cta("en") not in l]
    desc = YT_LEAD["en" if lang == "en" else "zh"] + url + "\n\n" + "\n".join(lines).strip()
    if shorts and "#shorts" not in desc.lower():
        desc += "\n#Shorts"
    return desc[:YT_DESC_MAX]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--match", nargs="+")
    ap.add_argument("--category"); ap.add_argument("--lang", default="zh"); ap.add_argument("--link")
    a = ap.parse_args()
    if a.list or a.match:
        for it in (match(a.match) if a.match else entries()):
            print(f"{it['kind']:5} {it['hall']:7} {it['period']:26} {it['zh']} / {it['en']}\n      {SITE}{it['path']}")
        return
    print(site_link(a.category, a.lang, a.link))


if __name__ == "__main__":
    main()

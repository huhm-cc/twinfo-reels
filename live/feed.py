"""每 60 秒抓頻道訂閱數與最新新聞標題，寫入 live/data.json 給 overlay.html 讀。"""
import datetime as dt, json, os, re, time, urllib.request
CH = "https://www.youtube.com/@taiwaninfo.huhmcc/about?hl=en&gl=US"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36", "Accept-Language": "en-US,en;q=0.9",
      "Cookie": "CONSENT=YES+1; SOCS=CAI"}

def get(url, headers=UA):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def subs():
    h = get(CH)
    m = re.search(r'"(\d[\d.,]*)\s*([KM]?)\s*subscribers?"', h) or re.search(r'(\d[\d.,]*)\s*([KM]?)\s*subscribers?', h)
    if not m:
        return None, None
    n = float(m.group(1).replace(",", "")) * {"": 1, "K": 1e3, "M": 1e6}[m.group(2)]
    return int(round(n)), (m.group(1) + m.group(2))

def news():
    key = os.environ.get("TWINFO_API_KEY")
    if not key:
        return []
    d = json.loads(get("https://twinfo.huhm.cc/api/v1/news?language=zh&limit=8", {"Authorization": "Bearer " + key, "User-Agent": "twinfo-live"}))
    return [(x.get("title") or {}).get("zh", "") for x in d.get("data", []) if (x.get("title") or {}).get("zh")]

data, n = {"subs": None, "news": []}, 0
while True:
    try:
        s, txt = subs()
        if s is not None:
            data["subs"], data["subs_text"] = s, f"{s:,}"
    except Exception as e:
        print("subs", e, flush=True)
    if n % 10 == 0:
        try:
            data["news"] = news() or data["news"]
        except Exception as e:
            print("news", e, flush=True)
    data["updated"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%H:%M:%S")
    json.dump(data, open(OUT + ".tmp", "w", encoding="utf-8"), ensure_ascii=False); os.replace(OUT + ".tmp", OUT)
    print(data.get("subs"), len(data["news"]), flush=True)
    n += 1; time.sleep(60)

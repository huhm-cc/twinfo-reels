"""在 Actions 上下載 meta.json "img_src" 指定的圖片；下載失敗就自動做一張文字圖卡，確保不會因缺圖而漏發。

meta.json 範例：
  "img_src": {"a.jpg": "https://upload.wikimedia.org/wikipedia/commons/....jpg", "b.jpg": "https://..."}
已存在於 img/ 的檔案不會重抓。script.json 用到但 img_src 沒列、img/ 也沒有的圖，同樣補一張圖卡。
"""
import os, sys, urllib.request
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "..", "assets", "fonts", "NotoSansTC.ttf")
UA = "TaiwanINFO-reels/1.0 (https://twinfo.huhm.cc; GitHub Actions)"
PALETTE = [((18, 52, 86), (40, 110, 150)), ((70, 30, 60), (150, 60, 90)), ((20, 70, 50), (50, 140, 100)),
           ((60, 50, 20), (150, 110, 40)), ((30, 30, 70), (80, 80, 160))]


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = r.read()
    tmp = path + ".part"
    open(tmp, "wb").write(data)
    im = Image.open(tmp)
    im.load()
    im = im.convert("RGB")
    if max(im.size) > 2400:
        im.thumbnail((2400, 2400))
    im.save(path, "JPEG", quality=90)
    os.remove(tmp)


def font(size, wght):
    f = ImageFont.truetype(FONT, size)
    try:
        f.set_variation_by_axes([wght])
    except Exception:
        pass
    return f


def card(path, title, sub, k):
    W, H = 1080, 1080
    c1, c2 = PALETTE[k % len(PALETTE)]
    im = Image.new("RGB", (W, H), c1)
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    title = (title or "Taiwan INFO").strip()
    size = 150 if len(title) <= 5 else 120 if len(title) <= 7 else 90
    f = font(size, 900)
    lines = [title[i:i + 8] for i in range(0, len(title), 8)][:3]
    total = len(lines) * int(size * 1.25)
    y = (H - total) // 2 - (40 if sub else 0)
    for ln in lines:
        w = d.textlength(ln, font=f)
        d.text(((W - w) / 2, y), ln, font=f, fill=(255, 255, 255))
        y += int(size * 1.25)
    if sub:
        fs = font(56, 500)
        w = d.textlength(sub, font=fs)
        d.text(((W - w) / 2, y + 20), sub, font=fs, fill=(230, 230, 230))
    im.save(path, "JPEG", quality=90)


def ensure(job, meta, script):
    os.makedirs(os.path.join(job, "img"), exist_ok=True)
    src = dict(meta.get("img_src") or {})
    notes = []
    names = list(dict.fromkeys(x["img"] for x in script if x.get("img")))
    need = [n for n in names if n not in src and not os.path.exists(os.path.join(job, "img", n))]
    if need and (meta.get("img_query") or meta.get("img_files")):
        import find_images
        found = []
        if meta.get("img_files"):   # 維基條目本身的主圖（只收 Commons 上公開授權的）
            try:
                found = find_images.info("https://commons.wikimedia.org/w/api.php", meta["img_files"])
            except Exception as e:
                notes.append(f"條目主圖失敗：{e}")
        if len(found) < len(need) and meta.get("img_query"):
            more = find_images.find(meta["img_query"], len(need) - len(found) + 1)
            found += [f for f in more if f[0] not in {u for u, _ in found}]
        found = found[:len(need)]
        for n, (url, cr) in zip(need, found):
            src[n] = url
            meta.setdefault("credits", {})[n] = cr
            notes.append(f"{n} 找到圖片 {url}")
        if found:
            import json
            json.dump(meta, open(os.path.join(job, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            cp = os.path.join(job, "caption.txt")
            if os.path.exists(cp):
                cap = open(cp, encoding="utf-8").read()
                line = "圖片來源：" + "；".join(dict.fromkeys(c.replace("圖片：", "") for _, c in found))
                if "圖片來源" not in cap:
                    cap = cap.replace("🌐 twinfo.huhm.cc", line + "\n🌐 twinfo.huhm.cc", 1)
                    open(cp, "w", encoding="utf-8").write(cap)
    for name, url in src.items():
        p = os.path.join(job, "img", name)
        if os.path.exists(p):
            continue
        for attempt in range(3):
            try:
                download(url, p)
                notes.append(f"{name} 已下載")
                break
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
        else:
            notes.append(f"{name} 下載失敗（{err[:120]}），改用文字圖卡")
    for k, x in enumerate(script):
        n = x.get("img")
        if n and not os.path.exists(os.path.join(job, "img", n)):
            card(os.path.join(job, "img", n), x.get("title") or x.get("tag"), x.get("sub"), k)
            meta.setdefault("credits", {}).pop(n, None)
            notes.append(f"{n} 不存在，已產生文字圖卡")
    return notes


if __name__ == "__main__":
    import json
    j = sys.argv[1]
    m = json.load(open(os.path.join(j, "meta.json"), encoding="utf-8"))
    s = json.load(open(os.path.join(j, "script.json"), encoding="utf-8"))
    print("\n".join(ensure(j, m, s)))

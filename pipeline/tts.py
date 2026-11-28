#!/usr/bin/env python3
"""配音：edge-tts，中文 zh-TW-YunJheNeural（雲哲，+15%），英文 en-US-AndrewNeural（+5%）。
絕對不可改用其他聲音（尤其 zh-CN）。雲哲常回 NoAudioReceived，每段最多重試 30 次，段落平行處理。
用法：python3 pipeline/tts.py <job 資料夾>     產出 <job>/audio/s<id>.wav（已存在就跳過）
"""
import json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

d = sys.argv[1]
os.makedirs(d + "/audio", exist_ok=True)
script = json.load(open(d + "/script.json", encoding="utf-8"))
meta = json.load(open(d + "/meta.json", encoding="utf-8"))
LANG = meta.get("lang", "zh")
VOICE, RATE = ("en-US-AndrewNeural", "+5%") if LANG == "en" else ("zh-TW-YunJheNeural", "+15%")
ENV = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
TRIES = int(os.environ.get("TTS_TRIES", "30"))


def one(x):
    raw = f"{d}/audio/raw{x['id']}.mp3"
    wav = f"{d}/audio/s{x['id']}.wav"
    if os.path.exists(wav) and os.path.getsize(wav) > 1000:
        return x["id"], "skip", 0
    texts = [x["say"], re.sub(r"[！!？?～~「」『』]", "，", x["say"]).strip("，")]
    err = ""
    for attempt in range(TRIES):
        r = subprocess.run([sys.executable, "-m", "edge_tts", "--voice", VOICE, "--rate=" + RATE,
                            "--text", texts[attempt % 2], "--write-media", raw], env=ENV, capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(raw) and os.path.getsize(raw) > 1000:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ar", "44100", "-ac", "1", wav], check=True)
            return x["id"], "ok", attempt + 1
        err = (r.stderr or "")[-300:]
        time.sleep(min(1 + attempt, 8))
    return x["id"], "fail: " + err, TRIES


t0 = time.time()
with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(one, script))
print("tts", VOICE, RATE, res, f"{time.time() - t0:.1f}s")
bad = [r for r in res if str(r[1]).startswith("fail")]
if bad:
    sys.exit(f"edge-tts 失敗（不要換聲音，重跑即可）：{bad}")

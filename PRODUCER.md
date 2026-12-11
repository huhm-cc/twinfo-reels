# 每日自動產製規則（雲端排程任務照這份做）

2026-12-12 起，Reels 全部在雲端自動跑，不再依賴本機檔案：
**雲端排程任務**（每天 2 次）選題、寫好 job 資料夾 → push 到本 repo → `reel.yml` 自動配音、渲染、用 Zernio **預約**在時段發 IG＋YouTube → 寫回 `result.json`。
因為是預約發文，job 只要在時段前推上來就好（建議提早 1 小時以上）；超過時段 8 分鐘才推會被拒發。

## 時段與系列（Asia/Taipei）

| 時段 | 資料夾 | category | series | 內容 |
|---|---|---|---|---|
| 08:00 | `jobs/YYYYMMDD_0800` | 新聞 | 今日焦點 #N | 前一天到今天早上的台灣重要新聞，一則 |
| 12:20 | `jobs/YYYYMMDD_1220` | 科技 | 台灣科技 #N | 台灣科技／產業（半導體、新創、交通建設等） |
| 20:00 | `jobs/YYYYMMDD_2000` | 歷史 | 台灣歷史 #N | 台灣歷史事件或人物 |
| 22:00 | `jobs/YYYYMMDD_2200` | 冷知識 | 台灣冷知識 #N | 台灣地理、生活、文化冷知識 |

早上那次任務做 08:00＋12:20，傍晚那次做 20:00＋22:00。
集數與去重：先跑 `python3 pipeline/plan.py`，用它印的「下一集」，主題不可和「最近已發主題」重複。
同一次要做兩支同系列時（不會發生，但以防萬一）第二支再 +1。

## 每支要放的檔案

### `meta.json`
```json
{"date": "2026.12.12", "category": "歷史", "series": "台灣歷史 #29",
 "topic": "一句話主題摘要（含關鍵日期與來源）",
 "cover_title": "封面大字（≤12 字，問句或驚人數字）", "cover_sub": "英文副標（可省）",
 "publish_at": "2026-12-12 20:00", "out": "reel.mp4",
 "img_src": {"a.jpg": "https://upload.wikimedia.org/wikipedia/commons/x/xx/原始檔名.jpg"},
 "credits": {"a.jpg": "圖片來源：Wikimedia Commons（作者／授權）"}}
```
- `img_src`：圖片網址，Actions 會自己下載（雲端工作環境不能下載圖片，**不要自己抓**）。只用 Wikimedia Commons 的公有領域／CC 授權圖片，網址必須是 `upload.wikimedia.org` 的原始檔直連（從 Commons 檔案頁的「原始檔案」連結取得，不要用縮圖 `/thumb/` 網址、也不要用 `File:` 頁面網址）。找不到合適圖片就不要寫，Actions 會自動產生文字圖卡。
- 2～3 張圖即可，可重複使用。

### `script.json`（影片總長要 ≤30 秒，約 5～6 段）
```json
[
 {"id":1,"say":"十天！日軍從登陸到攻進台北城。","en":"Ten days. That's all it took.","img":"a.jpg","tag":"1895","title":"十天攻陷台北","sub":"乙未戰爭","hook":"十天","kw":["十天"]},
 {"id":2,"say":"…","en":"…","img":"b.jpg","tag":"…","title":"…","sub":"…","kw":["…"]},
 {"id":5,"say":"你覺得是A還是B？留言A或B！","en":"A or B? Comment below!","img":null,"tag":"你覺得","title":"…","sub":"二選一","poll":["A選項","B選項"]},
 {"id":6,"say":"追蹤 Taiwan INFO，每天帶你看懂台灣。","en":"Follow Taiwan INFO to understand Taiwan every day.","img":null,"tag":"","title":"","sub":""}
]
```
- 第 1 段是鉤子（`hook` 為畫面大字，取 say 裡的 2～4 字）；倒數第 2 段是二選一投票（`poll` 每個選項 ≤4 字）；最後一段固定是上面那句追蹤 CTA。
- **say 每個逗號段 ≤14 字**（英文字母各算 1 字），否則字幕會被硬切。數字用中文唸法寫（「一八九五年」），畫面的 `tag`／`title` 用阿拉伯數字。
- `title` ≤8 字、`sub` ≤8 字、`kw` 是 say 裡要上色的詞。

### `caption.txt`
```
📜 台灣歷史 #29｜鉤子一句話 傳給愛歷史的朋友 👇

📌 重點一
📌 重點二
📌 重點三（來源：XXX）

二選一問題？留言 A 或 B！👇

圖片來源：Wikimedia Commons（公有領域）
🌐 twinfo.huhm.cc

#台灣歷史 #相關標籤 #taiwan #TaiwanINFO #台灣新聞
```
第一行 emoji：今日焦點 📰、台灣科技 🔬、台灣歷史 📜、台灣冷知識 💡。不可出現 `#NN`。

### `article.json`
`{"zh": "網站用的中文文章，至少 200 字，3～5 段，寫清楚日期、數字與來源", "checked": true}`

## 查證
- 每個數字、日期、人名都要用網路搜尋查證（新聞至少兩個來源；歷史／冷知識以維基百科或政府、博物館網站為準），來源寫進 topic 與 caption。
- 不確定的事就不要講。新聞避免政治立場，只陳述事實。

## 推送
```bash
git pull -q --rebase origin main
git add jobs/<資料夾們> && git commit -qm "job <資料夾們>" && git push -q origin main
```
兩支在同一個 commit 一起推（reel.yml 一次處理）。推完約 3～6 分鐘後 `git pull`，讀 `jobs/*/result.json`：
- `status` 為 `scheduled` → 成功（`scheduled_for` 是預約時間）。
- `failed` → 看 `error` 修正檔案後再 push 同一個資料夾（會重跑）。配音失敗（edge-tts）時 workflow 已自動重試過一次；仍失敗就在 `meta.json` 加或改 `"retry": 次數` 再推，即可重跑。

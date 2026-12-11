# twinfo-reels

Taiwan INFO（IG @taiwan.info、YouTube「TaiwanINFO 台灣資訊」）每日 Reels／Shorts 的自動產製管線。
**2026-12-12 起全自動（不經過 Claude／Hark）**：`auto.yml` 在每個時段（台北 08:00、12:20、20:00、22:00）前約 1.5 小時由 GitHub 排程啟動，
從 `https://twinfo.huhm.cc/api/v1/news` 抓**最新一則還沒做過的新聞**，用 `pipeline/auto_job.py` 依規則產生旁白、字幕、文案、文章（圖片為自動文字圖卡），
再配音、渲染、用 Zernio **預約**在準點發 IG＋YouTube，最後把 job 與 result.json commit 回來。
新聞類別 news → 今日焦點 #N、tech → 台灣科技 #N。影片超過 30 秒會自動縮短旁白重做；配音失敗會自動重試；
一次排程沒成功，30 分鐘後的下一次檢查會用同一則新聞再做。手動：Actions → auto → Run workflow（可填時段）。

**必要 Secrets**：`TWINFO_API_KEY`（twinfo.huhm.cc 個人檔案 → API 金鑰，`twk_` 開頭）、`ZERNIO_API_KEY`。

手動 push `jobs/…` 資料夾的舊流程（reel.yml）仍可用。

```
Hark push jobs/YYYYMMDD_HHMM/ ──► reel.yml
   配音（edge-tts 雲哲／Andrew）→ 渲染 v7（含封面、背景音樂）→ Zernio 排程發 IG＋YouTube
   → 同步 twinfo.huhm.cc（GitHub OIDC）→ jobs/.../result.json commit 回 repo
resync.yml（台北 08:30、12:50、20:30、22:30、00:10，也可手動）
   → 向 Zernio 補 IG／YouTube 連結 → result.json → 再同步網站
```

## 目錄

| 路徑 | 內容 |
|---|---|
| `jobs/YYYYMMDD_HHMM/` | 一支影片一個資料夾（Hark 產出，見下表）；Action 寫回 `result.json` |
| `pipeline/run_job.py` | 單支流程：檢查 → 配音 → 渲染 → 發布 → 同步 → result.json |
| `pipeline/tts.py` | edge-tts 配音：中文 `zh-TW-YunJheNeural` +15%、英文 `en-US-AndrewNeural` +5%（**不可換聲音**），每段最多重試 30 次 |
| `pipeline/render.py` | 畫面 v7（2026-11-19 留存改版），輸出 `reel.mp4`、`cover.jpg`、`render_info.json`、`preview_*.png` |
| `pipeline/site_links.py` | IG 導流行、YouTube 說明第一行網站連結（utm） |
| `pipeline/common.py` | Zernio API、網站驗證、網站資料整理 |
| `pipeline/resync.py` | 補 IG／YouTube 連結與網站同步 |
| `assets/` | 字型（Noto Sans／Serif TC，授權見 `assets/fonts/CREDITS.txt`）、正式 logo、原創背景音樂（flac，無版權問題） |

## job 資料夾要放什麼

| 檔案 | 必要 | 說明 |
|---|---|---|
| `script.json` | ✅ | 段落陣列（id、say、en／zh、img、tag、title、sub、kw、hook、poll）。最後一段固定 CTA |
| `meta.json` | ✅ | `date`、`category`（新聞／科技／歷史／冷知識／其他）、`series`（**實際集數**，例如「台灣冷知識 #11」）、`topic`、`cover_title`、`credits`、`out:"reel.mp4"`；可選 `lang:"en"`、`site_link`、`publish_at`、`exact_time`、`bgm`、`dry_run` |
| `caption.txt` | 發布時 ✅ | IG 文案（第一行＝系列名＋實際集數＋鉤子）；不可有 `#NN` |
| `article.json` | 發布時 ✅ | `{"zh": ≥200 字文章, "en": 英文片才寫, "checked": true}` |
| `img/*.jpg` | ✅ | script 用到的圖片 |

## 觸發

- **push**：新增／修改 `jobs/<資料夾>/` 底下的檔案就會跑（`result.json` 除外；已有 `post_id` 的資料夾會略過，不會重發）。
- **workflow_dispatch**：`job`（例如 `jobs/20261129_0800`）、`publish_at`（Asia/Taipei，例如 `2026-11-29 08:00`）、`dry_run`、`force`。

預定時間：`publish_at` 輸入 ＞ `meta.json` 的 `publish_at` ＞ 資料夾名稱 `YYYYMMDD_HHMM`。實際發文時間在預定時間 ±4 分鐘內隨機；渲染完已在 2 分鐘內就立即發布；**超過預定時間 8 分鐘就拒發**。

## 結果 `result.json`

`status`：`dry_run_ok`｜`scheduled`｜`publishing`｜`published`｜`failed`｜`publish_failed`；另有 `post_id`、`scheduled_for`、`ig_url`、`yt_url`、`links_final`、`site{ok,auth}`、`video{width,height,duration,warnings}`、`timing`、`error`、`run_url`。失敗時 Action 會標紅，`error` 寫原因。影片與預覽圖在該次 run 的 artifact（保留 7 天）。

## Secrets 與驗證

- `ZERNIO_API_KEY`（repo Secrets，必填才能發布）：沒設時發布步驟會明確報錯，dry_run 不受影響。
- 網站寫入不需要 secret：workflow 用 `permissions: id-token: write` 取 GitHub OIDC token（aud `twinfo.huhm.cc`），網站 `/api/reels` 只接受本 repo（repository_id 1475749483）main 分支的 token；原本的 `REELS_INGEST_TOKEN` 方式仍可用。

## 注意

- 私有 repo 的 Actions 分鐘數有限（免費方案每月 2,000 分鐘）；一支約 1.5–2 分鐘（dry-run 實測 90 秒），每天 4 支＋5 次 resync 約每月 400 分鐘。
- GitHub 排程（cron）可能延遲或不觸發，resync 也可由 Hark 以 workflow_dispatch 觸發。
- IG 授權 2026-12-28 到期，Zernio 回 needsReconnection 時要到 Zernio 重新連接。

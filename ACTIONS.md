# Reels 改由 GitHub Actions 產製（huhm-cc/twinfo-reels）— Hark 每次要做什麼

2026-11-29 建立。repo：github.com/huhm-cc/twinfo-reels（私有；本地工作副本 work/twinfo-reels/）。
Hark 只負責「想」：選題、查證、寫 script.json／meta.json／caption.txt／article.json、下載圖片；
配音（雲哲／Andrew）、渲染 v7、封面、Zernio 排程發 IG＋YouTube、網站同步都在 Actions 跑。
**尚未切換**：現有 4 個排程任務仍走 RUNBOOK.md 的本機流程，切換前見文末清單。

## 1. 每次要產出的檔案（放在 jobs/YYYYMMDD_HHMM/，HHMM＝時段，例如 20261129_0800）
選題、腳本、caption、文章規則全部照 RUNBOOK.md（2026-11-19 留存規則）與 ARTICLE_SPEC.md，不變。
- `script.json`：同 RUNBOOK。
- `meta.json`：RUNBOOK 的欄位＋下面三個 **Actions 必填**：
  - `"series"`：系列名＋**實際集數**，例如 `"台灣冷知識 #11"`（Action 不讀 posted.json；集數＝posted.json 同系列筆數＋1，算法同 render.py 舊版：英文片＝Discover Taiwan、新聞＝今日焦點、科技＝台灣科技、歷史＝台灣歷史、冷知識＝台灣冷知識）。caption 第一行用同一個系列名與集數。
  - `"topic"`：一句主題摘要（同 posted.json 的 topic，網站用）。
  - `"publish_at"`（可選）：`"2026-11-29 08:00"`（Asia/Taipei）。不寫就用資料夾名稱的時間。
  - 其他可選：`lang:"en"`、`site_link`（歷史類展廳／事件頁，用 `python3 pipeline/site_links.py --match …` 找）、`exact_time:true`（不加 ±4 分鐘隨機）、`bgm`、`dry_run:true`（只渲染）。
- `caption.txt`：同 RUNBOOK（不可有 `#NN`，Action 會拒發）。
- `article.json`：同 ARTICLE_SPEC（中文 ≥200 字，Action 會檢查）。
- `img/`：script 用到的圖片。
同一份檔案也照舊放一份在 ROOT/reels/YYYYMMDD_HHMM/（posted.json 去重、本機 sync_reels.py 備援都靠它）。

## 2. 觸發
- **推送即觸發（建議）**：把資料夾一次 commit 進 repo 的 `jobs/` 並 push 到 main。
  ```bash
  cd ROOT/work/twinfo-reels && git pull -q --rebase origin main
  cp -r ROOT/reels/20261129_0800/{script.json,meta.json,caption.txt,article.json,img} jobs/20261129_0800/
  git add jobs/20261129_0800 && git -c user.name=illusd-com -c user.email=243588510+illusd-com@users.noreply.github.com commit -qm "job 20261129_0800" && git push -q origin main
  ```
  （shell 帶 credentials provider github；clone／push 加 `-c http.sslCAInfo="$SSL_CERT_FILE"`。）同一 commit 只放完整資料夾，分批推會觸發多次——之後的推送會因 result.json 已有 post_id 而略過，但渲染前的半成品會報錯。
- **手動**：`apicall github workflow_dispatch owner=huhm-cc repo=twinfo-reels workflow_id=reel.yml ref=main inputs='{"job":"jobs/20261129_0800","publish_at":"2026-11-29 08:00","dry_run":"false"}'`（inputs 值都用字串）。
- 時間規則：實際發文＝預定 ±4 分鐘隨機；已在 2 分鐘內就立即發；**超過預定 8 分鐘拒發**（標紅）。Actions 排隊＋配音＋渲染約 2–3 分鐘（實測 90 秒），**至少在時段前 15 分鐘 push**（排程任務 35 分鐘前啟動，時間足夠）。
- 已有 post_id 的 job 不會重發（要重發 dispatch 加 `"force":"true"`，小心重複）。

## 3. 讀結果
- 跑完會 commit `jobs/<job>/result.json`（commit 訊息 `result …`）。讀法：`git pull` 後讀檔，或 `apicall github contents_get owner=huhm-cc repo=twinfo-reels path=jobs/<job>/result.json`（content 為 base64）。
- 欄位：`status`（dry_run_ok／scheduled／publishing／published／failed／publish_failed）、`post_id`（Zernio）、`scheduled_for`（+08:00）、`ig_url`、`yt_url`、`links_final`、`site{ok,auth}`、`video{width,height,duration,warnings}`、`timing`、`error`、`run_url`。
- run 狀態：`apicall github workflow_runs_list owner=huhm-cc repo=twinfo-reels`；失敗＝conclusion failure，`error` 寫原因（例：ZERNIO_API_KEY 未設、#NN、超過 8 分鐘、edge-tts 失敗）。log：`workflow_run_jobs_list` → `workflow_job_logs_get`。影片在該 run 的 artifact `reel-<run_id>`（7 天）。
- 拿到 `post_id` 後照舊把 {date, slot, category, lang, topic, post_id, folder} 加進 ROOT/news/posted.json（集數與去重靠它）。
- `status` 為 scheduled 而 `site.ok` 為 true：已排程且網站已寫入（時間到才顯示）。render 的 WARNING（例如 poll 太長）出現在 `video.warnings`，下次改短。

## 4. 補連結（resync.yml）
- 排程：台北 08:30、12:50、20:30、22:30、00:10 自動向 Zernio 取 IG／YT 連結寫回 result.json（`links_final:true`、`status:published`）並重送網站；Zernio 回 failed 會標紅並寫 `error`。
- GitHub cron 不保證準時或一定觸發（twinfo-newsbot 曾 0 次觸發），Hark 也可手動：`workflow_dispatch workflow_id=resync.yml inputs='{"jobs":"jobs/20261129_0800"}'`（空白＝全部未定案）。
- 本機 `python3 pipeline/sync_reels.py`（token）仍可用，兩邊都是 upsert，不衝突。

## 5. 驗證與金鑰
- 網站 `/api/reels` 接受 Bearer REELS_INGEST_TOKEN（舊）或 GitHub OIDC（aud twinfo.huhm.cc、repository huhm-cc/twinfo-reels、repository_id 1475749483、ref refs/heads/main、event push|workflow_dispatch|schedule）。程式：history_museum/site/src/pages/api/reels.ts、lib/news.ts verifyGithubOidc。
- `ZERNIO_API_KEY` 由使用者在 repo Secrets 設定（連接器不能設 secrets）。每次 run 的 Summary 第一行會寫「ZERNIO_API_KEY：已設定／未設定」。

## 6. 測試紀錄
- 2026-11-29 00:11 dry-run（jobs/dryrun_20261128_2200＝已發的 11/28 22:00 玉山冷知識，series 台灣冷知識 #10）：run 46163789287 綠燈，整個 job 90 秒（ffmpeg 安裝 26 秒、配音 4 秒、渲染 46 秒）；1080x1920、16.6 秒、與本機原片一致（第 0 幀鉤子大字「新高」、logo、系列標、雙語字幕正常）；網站 OIDC 驗證 ok（POST 空陣列 upserted 0）。push 觸發版（jobs/dryrunpush_…）也綠燈。ZERNIO_API_KEY 已設定且 GET /accounts 200。
- 2026-11-29 09:08 dry-run（jobs/promo_20261129_50followers＝衝 50 抽獎宣傳片，非排程、series「粉絲活動」＋`"one_off": true`）：run 46209781829 綠燈，配音 8.8 秒、渲染 42 秒；1080x1920、29.77 秒、無 WARNING。照片區用自製圖卡（重點放中央安全區 x 250–830、y 140–660，因 v7 會推近 1.5 倍＋平移）。
- run_job.py：series 沒有 #集數 時，meta.json 加 `"one_off": true` 即可通過（單支非系列影片）；#NN 一律拒絕。
- 字幕分段注意：中文 say 每個逗號段 ≤14 字（英文字母各算 1 字），否則 render 會在第 12 字硬切，可能把「7-ELEVEN」「Taiwan INFO」切斷。
- 沒有做過真正發布（未呼叫 POST /posts）。

## 7. 切換排程前剩下的步驟
1. 使用者同意後，用一支真的時段 job 實發一次，確認 IG＋YT 排程、result.json、網站、resync 補連結都正常。
2. 確認 resync 的 GitHub cron 真的會觸發（newsbot 曾 0 次）；不會的話在排程任務裡於發文後 30 分鐘 dispatch resync.yml，或保留現有「網站同步 Reels」任務。
3. 改 4 個排程任務提示：照 RUNBOOK 選題寫檔（meta.json 加 series／topic），push 到 twinfo-reels，輪詢 result.json（約 2–3 分鐘），把 post_id 寫進 posted.json，回報；不再跑本機 tts／render／zernio_post／sync_reels。
4. 留意私有 repo Actions 分鐘數（免費 2,000 分鐘／月；每支約 1.5–2 分鐘計費，每天 4 支＋5 次 resync 約 400 分鐘／月）。

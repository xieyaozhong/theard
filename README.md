# THEARD — Threads × Shopee Affiliate AI

A maintainable, file-based content production system for creating Taiwan-style Threads posts, matching Shopee affiliate products, validating publishing payloads, and safely preparing posts for the Threads API.

## What is included

- Content Agent: generates short Traditional Chinese lifestyle captions.
- Product Agent: selects active products by topic/category and avoids recent reuse.
- Affiliate Performance Layer: imports Shopee affiliate performance CSV and ranks products with CVR, EPC, commission rate, confidence, topic relevance, and freshness.
- Local AI Adapter: optional Ollama/Qwen generation path that does not require OpenAI API credits; deterministic generation remains the fallback.
- Smart Topic Selector: rotates topics with priority and history penalties.
- Daily Production: creates three preview posts with four products each and exposes affiliate score signals in the preview payload.
- URL Strategy: validates reply links and prefers official Shopee affiliate short links.
- Publisher Pipeline: validates content before any network call.
- Threads Publisher: uses the official Threads Graph API when explicitly enabled.
- Safe Runner: dry-run by default; real publishing needs explicit confirmation.
- Affiliate Engine Dashboard: browser-local CSV ranking lab and architecture guide under `site/affiliate/`.
- Showcase Site: static immersive portfolio-style project page under `site/`.

## Quick start

```powershell
python --version
python -m unittest discover -s tests -v
python scripts/daily_production.py
python scripts/publisher_pipeline.py
python scripts/publisher_run.py
npm test
npm run build
```

Dry-run is the default. A real publish requires environment variables plus:

```powershell
python scripts/publisher_run.py --publish --confirm PUBLISH_THREADS_NOW
```

## Affiliate learning loop

THEARD can now use real affiliate performance as an input to the Product Agent without turning platform access into an unsafe browser bot.

```text
Official affiliate product/link pool
        ↓
Shopee performance CSV export
        ↓
affiliate/import_performance.py
        ↓
products.json
(CVR / EPC / commission / score)
        ↓
Product Agent + topic relevance
        ↓
Daily Production
        ↓
Optional local Ollama content
        ↓
Preview / quality / URL checks
        ↓
Guarded Threads publisher
        ↓
Next performance export → repeat
```

Import the included example report:

```powershell
python affiliate/import_performance.py data/affiliate-performance.example.csv
python scripts/daily_production.py
```

The importer accepts common English/Traditional Chinese column aliases for product ID, Sub ID, clicks, orders, revenue, commission, CTR, and commission rate. Rows are matched by `product_id` first and then `sub_id`.

### Product ranking

The Product Agent keeps topic relevance and content diversity as major signals, then blends in affiliate performance. The performance score considers:

- conversion rate (CVR)
- earnings per click (EPC)
- commission rate
- click-volume confidence
- recent-use penalty
- topic/category relevance

Low-volume products receive a confidence penalty so one accidental conversion does not automatically dominate selection. A high score is a ranking signal, not a promise of future revenue.

### Optional local AI / zero OpenAI credits

The default content generator remains deterministic and needs no model API. To generate copy with a local Ollama model instead:

```text
THEARD_LOCAL_AI=1
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:4b
```

Then run:

```powershell
python scripts/daily_production.py
```

If Ollama is unavailable, Daily Production falls back to the deterministic Content Agent instead of failing the whole production run.

The local prompt explicitly avoids inventing price, discount, sales-volume, medical/effect claims, or personal-use claims. Affiliate URLs remain in the reply/link pipeline rather than being fabricated by the model.

### Affiliate dashboard

When Pages is deployed, open:

```text
https://xieyaozhong.github.io/theard/affiliate/
```

The dashboard includes:

- the full Product → Ranking → Content → Performance architecture
- local CSV drag-and-drop
- CVR/EPC/commission calculations
- confidence-adjusted product ranking
- downloadable CSV template
- production commands and platform guardrails

CSV processing in this page runs in the browser and does not upload the report to THEARD.

## Environment

Copy `.env.example` to `.env` and fill values locally. Never commit `.env`.

```text
THREADS_ACCESS_TOKEN=
THREADS_USER_ID=
THREADS_API_BASE_URL=https://graph.threads.net/v1.0

# Optional local AI; no OpenAI API key is required.
THEARD_LOCAL_AI=0
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:4b

# Set these in the backend hosting environment, never in the public site.
THEARD_ADMIN_KEY=
THEARD_RATE_KEY=
ALLOWED_ORIGINS=https://xieyaozhong.github.io
```

## Showcase

Open `site/index.html` locally, or deploy `site/` with the included GitHub Pages workflow. The visual direction is inspired by contemporary creative-developer portfolios: large typography, numbered sections, strong contrast, motion, and an interactive canvas background — without copying another site's content or assets.

The main navigation also exposes the Affiliate Engine at `site/affiliate/`.

## Affiliate safety boundary

THEARD does not automate around CAPTCHA, MFA, device verification, account authorization, payment steps, or undocumented private endpoints. The stable handoff is official affiliate links plus reports exported through authorized platform flows. Missing affiliate links are never invented.

Performance automation and publishing authorization remain separate. A product receiving a high ranking score does not grant permission to publish; the existing preview, publisher state, dry-run, and explicit publish confirmation remain in force.

### Daily Threads publishing

The GitHub Actions workflow `daily-affiliate-post.yml` targets 12:30 Asia/Taipei.
GitHub may start cron runs many hours late; the planner skips when a daily
post already exists that Taipei day, keeping it to one post per day. Each
run uses the actual Taipei date. It ranks
Taiwan Google Trends and Google News items from the last 24 hours, then matches
a reviewed Traditional Chinese scene to four distinct needs in the Shopee catalog.
The reply explains each choice and discloses commission. The job summary records
the evidence, catalog date, caption and reply. No news or seller copy is posted.

One direct search trend or at least two relevant headlines qualify. The planner
weighs freshness, search volume, corroboration and recent use. It skips a day if
there is no eligible fit or the account already posted a daily caption. If all
feeds fail, it reports an error. It never fills a missing slot with an unrelated
link. Live runs and probes use the latest 100 account posts to avoid repeating
a caption within 14 days and to favor less recently featured categories.

The reviewed links come from the Taiwan [Shopee product offers](https://affiliate.shopee.tw/offer/product_offer)
export tagged `THEARDThreads`. A separate daily Codex task on the local computer
uses signed-in Chrome before the scheduled run. For each reviewed ID, it checks
the offer page's 社群媒體 row (including shared percentage cells that span that row)
and the matching marketplace page's 商品數量 or explicit sold-out status. Sales counts,
seller copy and promotion eligibility cannot establish stock. No purchase is needed.

Feed a UTF-8 JSON batch on stdin to
`python -m affiliate.daily_offers --sync --allow-unverified-stock`.
The expected shape is `{"checked_at":"YYYY-MM-DDTHH:MM:SS+08:00","items":[["ID","in","2.5%"]]}`.
Stock accepts "in", "out", "unknown" or a nonnegative integer. Unknown rates are null.
The tool merges newer observations on the same Taipei date. Rates and inventory are
kept in ignored `preview/shopee-YYYY-MM-DD.json` and `preview/shopee-latest.csv`.
Only the date and two ordered ID lists go to the `SHOPEE_DAILY_OFFERS` Actions
secret via GitHub CLI. Within each category the workflow first picks from
`eligible` (confirmed in stock with positive commission, today or yesterday
for delayed cron runs). The optional `pending` list covers unknown stock only
when a positive social commission was checked on the current Taipei day.
Omit `--allow-unverified-stock` to disable this fallback. Each group is sorted
by commission. A known stockout or delisting blocks an item until a confirmed
restock. Missing and zero commissions never qualify. The reply discloses
commission and directs readers to check the product page for pending stock.
The workflow skips publication if four relevant items cannot be matched.

After reviewing changes, disable unavailable
items (`active: false`) and run `python affiliate/refresh_catalog.py PATH_TO_CSV`
with a complete new export of active products. Commit only the updated
`data/affiliate-catalog.json`. Keep raw exports outside the repository.
Edit `scripts/affiliate_scenes.py` to extend topic patterns, hooks or needs.

Set `THREADS_EXPECTED_USERNAME` to the intended account and store the tester token
in the `THREADS_ACCESS_TOKEN` repository secret. The daily flow requires
`threads_basic`, `threads_content_publish`, and `threads_manage_replies`.

* Run with `dry_run=true` for a preview using live feeds without contacting Threads.
  Locally, run `python -m scripts.trend_post` from the project root.
  Additionally enable `probe_reply` in the workflow
  to verify the account, expiry, scopes and an unpublished reply container on a
  recent post. Probe mode never calls the publication endpoint.
* Set the Actions variable `THREADS_AUTO_PUBLISH=true` to enable scheduled runs.
  Set it to `false` to pause. Renew the token before the expiry shown in the logs.
* Use `threads-connect.yml` with `action=check-daily` for a read-only check of
  the expected account, permissions and whether today's daily caption is live.
  This check does not create a post or reply container.
* If a parent was published and the reply failed, inspect the original post
  and add only the missing reply. The daily workflow checks recent posts for
  a matching template on the same Taipei date before posting again.

## 活動票務

- 首頁活動專區：`https://xieyaozhong.github.io/theard/#activities`
- AI Prompt Lab：`https://xieyaozhong.github.io/theard/workshop/`
- 公開抽票：`https://xieyaozhong.github.io/theard/draw/`
- 活動後台：`https://xieyaozhong.github.io/theard/admin/`
- 電子票與驗票：領票後由抽票頁開啟；驗票頁只查詢狀態，不會直接核銷。

票務前端仍由 GitHub Pages 提供，但活動、場次、一次性抽取碼、票券狀態與稽核紀錄都透過 `site/api.js` 連到 Cloudflare Worker + D1 共用資料服務。首頁活動專區也透過唯讀公開端點同步後台已發布／開放中的場次與剩餘票數，不會公開抽取碼、驗證 token、票號或參加者資料。`localStorage` 只保存使用者最近領取的票券畫面，不能作為後台票庫或核銷依據。

後台需要部署環境中的 `THEARD_ADMIN_KEY`。管理員輸入後，金鑰只保留在目前分頁的記憶體，重新整理或鎖定後即清除；不寫入 Git、公開前端或瀏覽器儲存空間。D1 邏輯綁定記錄於 `.openai/hosting.json`；正式密鑰由部署平台管理。

每個一次性抽取碼只對應一張指定場次的入場票；前台向共用資料服務完成原子領取後才播放揭曉動畫。後台以相同資料庫顯示場次、剩餘票、已領票與核銷狀態，因此不同裝置看到的是同一份資料。

場次另外具有可編輯的顯示名稱；場次碼、日期與既有票券識別維持不變。當活動旗下所有票券都已從 `ACTIVE` 完成核銷或撤銷後，後台可永久刪除整個活動。刪除會移除場次、票券、抽取碼、驗證碼、發行重試內容與一般稽核資料，只把 `used_at` 已成立的票券轉成後台可查詢／匯出的核銷快照；活動代碼僅保留為不可見墓碑，避免舊代碼被誤重建。

為確保免費層 D1 也能在單一交易內完成整批發行，每批上限為 25 張；大量活動可連續分批發行並合併匯出。

## AI Prompt Lab

`site/workshop/` 是可以直接用於實體課程的瀏覽器工作台，不替參加者呼叫任何 AI，也不需要共用 API 金鑰。參加者先用提示詞組合器與限制輪盤建立同一份測試 prompt，複製到自己的 AI 工具生成，再把 2–3 份原始輸出貼回做匿名盲測、共同評分、投票與結構拆解。

工作台包含課程階段導航、講師計時器、提示詞完整度、互動任務輪盤、限制輪盤、跨 AI 輸出收集、盲測評分、團隊投票、Prompt Bingo、成果匯出與課後覆盤。頁面同時解釋模型家族／架構、訓練目標、系統指令、上下文／工具與取樣設定如何造成不同輸出，但不臆測任何產品未公開的內部資訊。

草稿與計時偏好可選擇只保存在目前裝置；貼回的 AI 輸出、投票與評分只留在當前分頁記憶體，不上傳到伺服器。現場仍應提醒參加者不要貼入個資、機密或受保護資料。

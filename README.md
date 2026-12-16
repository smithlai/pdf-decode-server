# PDF Decode — 讓 AI 助理讀取加密的銀行帳單 PDF，而不洩漏密碼

**目的**：讓 AI 助理（本專案以 **Muse** 實測，下稱 Muse）可以讀取郵件中的銀行帳單 PDF，而不必知道 PDF 密碼。

**重點**：銀行寄來的帳單 PDF 都有開啟密碼。與其把密碼交給 AI 助理，不如在自己的 NAS 上跑這個小服務：Muse 只送出加密的 PDF，NAS 用**只存在本機的密碼**在記憶體內解開、遮蔽個資，再把純文字（Markdown）回傳。密碼不離開 NAS，帳單內容也不留在 NAS。

**為什麼不用現成的？** 網路上有不少 PDF 解密的線上工具，甚至有現成的 API，但它們的前提都是：**你得把自己的密碼，連同整份帳單，一起交給對方的伺服器**。帳單裡有身分證字號、卡號、地址與消費明細，這正是不想外流的東西。本專案把解密留在自己家裡的 NAS，對外只送出已遮蔽個資的純文字。

## 軟體特色

- **密碼不外流**：密碼只存在 NAS 的檔案裡。可放多組密碼，服務自動逐一嘗試，並回報是哪一組成功，Muse 不接觸任何密碼。
- **安全遮罩**：內容離開 NAS 之前，自動遮蔽中華民國身分證字號、信用卡號（只留末四碼）、帳號、地址、電話、email、網址。遮罩後**再檢查一次**，若仍發現漏網的身分證或完整卡號，就**拒絕回傳任何內容**（fail-closed）。姓名無法可靠辨識，不會遮罩（見下方限制）。
- **不落地**：原始 PDF、解密後的 PDF、未遮罩的內容都只在記憶體內，處理完即丟棄，NAS 不保存任何帳單資料。
- **轉成 Markdown**：保留頁面順序與表格，讓 AI 助理直接讀；不做各銀行的交易 parser，交易解析由 Muse 負責。
- **私人存取**：只能透過 Tailscale 私人網路（HTTPS）連入，需要 API key，並以 ACL 限制只有指定裝置能連。
- **輕量**：一個 256MB 記憶體上限的容器加一個 Tailscale 容器，非 root、唯讀檔案系統，2GB RAM 的 NAS 即可。

> 想直接照步驟部署？請看 **[docs/QUICKSTART.md](docs/QUICKSTART.md)（懶人包）**。授權：[MIT](LICENSE)。回報安全問題：[SECURITY.md](SECURITY.md)。

## ⚠️ 使用前請先讀：目前的驗證程度與限制

- **只對 Muse 實測過可行。** Muse 是作者自己使用的 AI 助理。本專案只用 HTTP multipart 與 JSON，理論上任何能發 HTTPS 請求的 AI 助理或腳本都能用，但**除了 Muse 之外都沒有實測**；換呼叫端時，API key 的保管、密碼對應的累積方式、錯誤重試策略可能需要自己調整。
- **只用真實帳單驗證過國泰與玉山**（其餘 `bank` 值只是標籤，沒有針對該行版面實測）。只支援文字層 PDF；掃描檔不做 OCR，會回 `markdown_conversion_failed`。
- **安全遮罩是規則式、盡力而為（best-effort），不是合規工具**，不保證抓到所有個資。**姓名不會遮罩**。身分證遮罩**只採中華民國身分證／居留證規格**（含檢查碼），其他國家的證號不支援。請自行評估是否能接受，並在把 Markdown 交給任何外部服務（含 LLM）前檢視結果。
- **沒有密碼管理介面。** 新增、停用、修改密碼只能 SSH 進 NAS，用 `vi` 編輯 `secrets/passwords/` 底下的檔案（見〈密碼設定〉）。沒有網頁或 API 可以編輯，這是刻意的：密碼不經過網路。
- 設計規模是**單人自用**：一次只處理一份 PDF，沒有多使用者、沒有帳號系統，只有一把共用 API key。
- 部署步驟只在 ASUSTOR AS3102T（ADM 4.3.4）上驗證過；其他 NAS 或一般 Linux 主機應該能用 Docker Compose 跑，但需要自行調整。

## 架構

```
Muse ──https://<MagicDNS 全名>──▶ [tailscale sidecar: tailscale serve :443]
                                         │ (compose 內部網路)
                                         ▼
                                  [api 容器 :8080，不 publish 埠]
```

- API 容器：非 root、read-only rootfs、`/tmp` 為 64MB tmpfs、`cap_drop: ALL`、256MB／1 CPU 上限。
- Tailscale sidecar：userspace networking（不需 TUN／NET_ADMIN）；`tailscale serve`（**不是 funnel**）在 MagicDNS 全名上提供公開信任的 HTTPS。
- 一次只處理一份 PDF；上傳上限 5MB、頁數上限 40、Markdown 上限 400,000 字元、請求逾時 60 秒；超限一律回結構化錯誤，不截斷。
- 轉換只用文字層抽取（pdfplumber），**沒有** ML 版面分析或 OCR 模型；映像為 `python:3.12-slim` 加少量套件。

## 實測結果（2026-12，AS3102T／ADM 4.3.4）
| 項目 | 結果 |
|---|---|
| Docker | App Central 的 Docker CE 27.1.1、Compose v2.29.1 可用；`admin` 不在 docker 群組，docker 指令需 `sudo` |
| Tailscale App | App Central **沒有** Tailscale → 使用 Docker sidecar |
| `tailscale serve` 與憑證 | sidecar（userspace）可套用 serve 設定，並以 ACME（dns-01）取得 MagicDNS 全名的公開信任憑證 |
| 從 tailnet 內連線 | `https://<全名>` 憑證受信任；無 key 401 |
| `http://`、以 IP 連入 | 拿不到服務 |
| 公網（不在 tailnet） | 全名解析不到、IP 逾時 |
| 端到端 | 合成加密 PDF 經 HTTPS 解密、遮罩、轉 Markdown 成功 |

## 目錄結構

```
app/        config, middleware(驗證＋大小閘門), profiles(密碼檔掃描), decrypt, convert(PDF→MD), redact(遮罩＋二次掃描), healthcheck, main
tests/      自動化測試＋合成 PDF 產生器 (synthetic.py)
config/     tailscale-serve.json, tailscale-acl.example.json
scripts/    gen_api_key.py（PC 用）, export_openapi.py
docs/       openapi.json
secrets/    （不進 Git）api_key 與 passwords/ 目錄（一個檔案 = 一組密碼）
Dockerfile, docker-compose.yml, .env.example, tailscale.env.example
```

## 第三方套件

| 套件 | 版本 | 授權 | 用途 |
|---|---|---|---|
| fastapi | 0.168.1 | MIT | Web 框架、OpenAPI |
| uvicorn | 0.57.0 | BSD-3 | ASGI 伺服器 |
| python-multipart | 0.0.34 | Apache-2.0 | multipart 上傳 |
| pikepdf | 10.18.4 | MPL-2.0 | PDF 解密（qpdf） |
| pdfplumber | 0.11.11 | MIT | 文字層／表格抽取 |
| pdfminer.six | 20260107 | MIT | pdfplumber 底層 |
| reportlab（僅測試） | 5.1.3 | BSD | 產生合成 PDF |
| pytest／httpx（僅測試） | 9.2.0／0.29.0 | MIT／BSD | 測試 |
| tailscale/tailscale（映像） | stable | BSD-3 | 私人網路與 HTTPS |

## 本機開發與測試（PC）

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```
測試涵蓋：授權（含未驗證呼叫 `/health` 回 401）與限速、錯誤密碼、檔案過大、頁數／Markdown 超限、解密、遮罩與二次掃描 fail-closed、頁碼標記與表格列關係、metadata／註解／連結 URL／圖片不進 Markdown、暫存檔清理、log 不含敏感資料、多密碼情境（見下）。合成 PDF 需要本機有中文字型（見 `tests/synthetic.py` 的 `_FONT_CANDIDATES`）。

## 在 AS3102T（ADM 4.3）部署

### 前置條件
- App Central 已安裝 Docker CE；啟用 SSH（設定 → 服務 → 終端機）並以金鑰登入 `admin`。
- NAS 的 `python` 是 Python 2：**不要**在 NAS 上跑本專案的 Python 腳本；產生 key 用 `openssl`。
- Tailscale 管理後台：啟用 **MagicDNS** 與 **HTTPS Certificates**（DNS 頁面）。

### 步驟
1. 把專案複製到 NAS（排除 `.venv`、`secrets`、`*.pdf`），例如 `/volume1/Docker/pdf-decode`（ADM 共用資料夾名稱是大寫 `Docker`）。
2. 設定（皆為 `admin` 擁有）：
   ```sh
   cd /volume1/Docker/pdf-decode
   id admin                                   # uid/gid → .env 的 APP_UID/APP_GID（本機為 999/999）
   cp .env.example .env
   mkdir -p secrets/passwords && chmod 700 secrets secrets/passwords
   ( umask 077; openssl rand -base64 48 | tr '+/' '-_' | tr -d '=\n' > secrets/api_key )
   vi secrets/passwords/pw_01                 # 只寫密碼本身；存檔後 chmod 600
   cp tailscale.env.example tailscale.env && chmod 600 tailscale.env   # 用 vi 貼入 TS_AUTHKEY
   ```
   - 密碼與 key **請用 `vi` 寫入**，不要用 `echo`／`printf` 帶在指令列（會進 shell history 與 process 清單）。
   - `tailscale.env` 的 auth key：到 Tailscale 後台產生「一次性、短效（1 天）、Tags = `tag:pdfdecode`」的 key。
3. 啟動：`sudo docker compose up -d --build`
4. 取得 MagicDNS 全名：`sudo docker compose exec tailscale tailscale status --json | grep -i dnsname`（形如 `nas-pdfdecode.<tailnet>.ts.net`）。

### 從舊版（profiles.json）升級
```sh
mkdir -p secrets/passwords && chmod 700 secrets/passwords
mv secrets/pw_* secrets/passwords/        # 舊的密碼檔搬進 passwords/
rm -f config/profiles.json                # 不再使用
sudo docker compose up -d --build api
```

### 啟動／停止／更新／log
```sh
sudo docker compose up -d --build   # 啟動或更新程式（重新 build）
sudo docker compose down            # 停止（Tailscale state volume 保留，不需重新授權）
sudo docker compose logs -f api     # 稽核 log（僅時間、bank、月份、sha256、結果、耗時）
```

### 密碼設定：一個檔案 = 一組密碼
`secrets/passwords/` 唯讀掛載進容器，**每個請求都會重新掃描**：
- `pw_01`、`pw_02`…（`pw_` 開頭，其後英數、`_`、`-`）：一組密碼，**檔名就是 `password_profile_id`**（與密碼內容無關）。
- `pw_03.off`：停用，絕不嘗試。改檔名即可啟用／停用。
- 空檔、不可讀、過大（>256 位元組）、符號連結、檔名不符的檔案：不會當作密碼，只計入 `/health` 的 `password_file_anomalies`（不洩漏內容）。`.` 開頭的隱藏檔略過。
- 不需要任何「銀行 → 密碼」對應表，也不需要 `profiles.json`。同一家銀行可有多組密碼（例如台新 `pw_01`、`pw_02`）。

**新增一組密碼**（不需改程式、重建映像）：
```sh
vi secrets/passwords/pw_04 && chmod 600 secrets/passwords/pw_04
# 立即生效；要保險可 sudo docker compose restart api
```

**對應關係由 Muse 累積**：Muse 依銀行／寄件者／產品或主旨／月份記錄「上次是哪個 `password_profile_id` 成功」，下次送件時帶 `preferred_password_profile_id`。NAS 先試該組；未指定、不存在、已停用或解密失敗時，逐一試其他已啟用的密碼檔（每組最多一次，密碼值相同者只在記憶體內去重試一次，**沒有更小的次數上限**）。成功回應的 `password_profile_id` 是**實際成功**的那一組，Muse 用它更新對應。全部失敗回 `wrong_password`。

### API key 輪替
1. `( umask 077; openssl rand -base64 48 | tr '+/' '-_' | tr -d '=\n' > secrets/api_key.new )`
2. `mv secrets/api_key.new secrets/api_key && sudo docker compose restart api`
3. 經 Muse 的安全輸入流程更新 Muse 端的 key（不貼聊天）。

### Tailscale ACL（只有 Muse 可連）
tailnet 內有其他裝置，**不能只靠「同一個 tailnet」當存取控制**。把 `config/tailscale-acl.example.json` 的規則合併進 policy：NAS 容器帶 `tag:pdfdecode`，Muse 裝置帶 `tag:muse`，只允許 `tag:muse → tag:pdfdecode:443`。

**順序很重要（避免把 Muse 鎖在外面）：**
1. **先**到 Machines 頁面，對 `muse` 選 *Edit ACL tags* 加上 `tag:muse`。Muse 以使用者核准的裝置身分加入，預設**沒有** tag；沒有 tag 時 `tag:muse` 規則對它無效。加 tag 會把裝置改為 tag 身分、移除使用者身分，通常也會停用 key expiry（對常駐服務反而有利，不會因金鑰到期而斷線）。
2. 再移除預設的 allow-all（`{"src":["*"],"dst":["*"],"ip":["*"]}`），否則上面的限制不會生效。
3. 維運裝置（自己的 PC）若也要連，另外明確加：`{"src":["autogroup:member"],"dst":["tag:pdfdecode"],"ip":["tcp:443"]}`；並保留自己裝置之間的互通規則，避免鎖住自己。
4. 驗證：Muse 仍能呼叫；其他裝置（未列入規則者）連不到。

### 驗證清單
- [x] `tailscale serve` 套用成功，取得公開信任憑證。
- [x] tailnet 內 `https://<全名>` 憑證受信任；無 key 401。
- [x] `http://<全名>`、以 IP 連入拿不到服務；公網（不在 tailnet）解析不到／連不上。
- [x] 合成加密 PDF 上傳成功。
- [x] 處理後容器內 `/tmp` 為空（實測：處理多份後 `ls -la /tmp` 無任何檔案）。
- [x] 記憶體（實測，處理數份合成帳單後的快照）：api 約 43MiB／256MiB、tailscale 約 15MiB／128MiB；真實大檔的峰值未測，有上限保護（5MB、40 頁、單次只處理一份）。
- [x] 密碼選擇行為實測：`/health` 無 key 401、有 key 回數量；`preferred_password_profile_id` 正確或不存在（`pw_99`）皆成功並回傳實際的 `pw_01`。
- [ ] `muse` 已有 `tag:muse`；ACL 收緊後，非 Muse／非自己的裝置連不到 NAS 服務。
- [ ] 路由器沒有任何 port forwarding；`docker compose ps` 顯示 api 沒有 publish 埠。

## curl 測試（key 不進 shell history）

`/health` 也需要驗證。把 header 寫進權限 600 的檔案，再用 `-H @檔案`（key 不會出現在指令列或 `ps`）：
```sh
( umask 077; printf 'Authorization: Bearer %s\n' "$(cat secrets/api_key)" > ~/.pdfdecode_hdr )
H=nas-pdfdecode.<tailnet>.ts.net
curl -H @$HOME/.pdfdecode_hdr https://$H/health
```
在 PC 產生合成加密 PDF（密碼只是測試用，需先寫入 NAS 的 `secrets/passwords/pw_xx`）：
```powershell
.venv\Scripts\python -m tests.synthetic "TestPassw0rd" synthetic.pdf
```
上傳：
```sh
curl -H @$HOME/.pdfdecode_hdr \
  -F "file=@synthetic.pdf;type=application/pdf" \
  -F bank=cathay -F statement_month=2026-11 -F source_message_id=demo-1 \
  -F preferred_password_profile_id=pw_01 \
  https://$H/v1/statements/extract
```

## API 摘要（完整見 `docs/openapi.json`，以 `PYTHONPATH=. python scripts/export_openapi.py` 重新產生）

所有端點（含 `/health`）都需要 `Authorization: Bearer <key>`；未驗證一律 401，且失敗會限速。

`GET /health` → `{"status":"ok","version":"1.0.0","enabled_password_profiles":4,"password_file_anomalies":0}`（只有數量）

`POST /v1/statements/extract`（multipart）
- 欄位：`file`（必填）、`bank`（cathay／taishin／fubon／sinopac／ctbc／esun／unknown）、`statement_month`（YYYY-MM）、`source_message_id`、選填 `preferred_password_profile_id`。
- 成功：
  ```json
  {"error":null,"bank":"cathay","statement_month":"2026-11","source_message_id":"demo-1",
   "file_sha256":"…","password_profile_id":"pw_01","page_count":1,
   "markdown":"<!-- page: 1 -->\n…",
   "redactions":{"national_id":1,"card_number":1,"address":1,"phone":1,"email":0,"account":0,"other":0},
   "warnings":["tables_not_detected:page=1"]}
  ```
- `markdown`：每頁以 `<!-- page: N -->` 開頭；文字與表格依垂直位置交錯；有框線的表格輸出為 Markdown 表格，其餘保留原始文字行（並以 `tables_not_detected:page=N` 警告）。只含頁面上**可見的文字**：PDF metadata、註解、嵌入檔案、超連結 URL、圖片（含條碼／QR 圖）都不輸出；可見 URL 文字會被移除並計入 `redactions.other`；連結文字本身保留。
- **成敗與密碼結果只看 `error` 與 `password_profile_id`**（沒有 `ok` 欄位）：

  | `error` | `password_profile_id` | 意義 |
  |---|---|---|
  | `null` | `"pw_01"` | 成功，該組密碼解開 |
  | `null` | `null` | 成功，此 PDF 不需要開啟密碼（包含只有權限限制者） |
  | 代碼字串 | — | 失敗；全部已啟用密碼都失敗、NAS 沒有任何可用密碼檔，都是 `wrong_password`；PDF 損毀是 `pdf_parse_failed` |

- warnings：`tables_not_detected:page=N`、`unmapped_glyphs_removed:page=N:count=K`、`page_empty:page=N`、`page_failed:page=N`。
  - `tables_not_detected`：多數銀行帳單的明細是靠對齊排版、沒有框線，轉換工具無法可靠辨識為表格，因此保留原始文字行（每筆交易通常是一行）。這是工具限制，不是錯誤。
  - `unmapped_glyphs_removed`：PDF 的字型缺少 Unicode 對照表時，轉換工具會輸出 `(cid:數字)`；服務已將這些殘留移除並以此警告標示個數（被移除的字元無法還原，通常是符號或空白）。
- 遮罩（Markdown 離開 NAS 前完成，`redactions` 只回各類次數）：身分證字號（中華民國身分證／居留證格式，**並通過檢查碼**；黏在條碼等字串裡的也會遮罩，格式相似但檢查碼不合法者視為一般文字）、卡號（只留末四碼 `****-****-****-1234`）、帳號（「帳號／帳戶」後的數字）、地址（縣市＋區＋路＋號＋樓）、手機／市話、email、URL（計入 `other`）；密碼若出現在文字中也會被取代。遮罩後**再掃描一次**：若仍偵測到合法身分證字號或完整卡號，回 `redaction_failed` 且**不回傳任何內容**（fail-closed）。**姓名無法可靠偵測，不會遮罩。**
- 錯誤：HTTP 狀態碼＋`{"error":"wrong_password"}`。`error` 是固定的代碼字串，不含任何動態內容（因此不可能夾帶密碼或個資）。成功時 `error` 固定存在且為 `null`。

| `error` 代碼 | HTTP | Muse 建議處理 |
|---|---|---|
| unauthorized | 401 | 不重試，請使用者檢查 key |
| rate_limited | 429 | 依 Retry-After 稍後再試 |
| file_too_large | 413 | 不重試，略過並回報 |
| content_too_large | 413 | 不重試（頁數或轉換後內容超過上限），回報該份 |
| unsupported_file | 415 | 不重試（不是 PDF） |
| bad_request | 400 | 不重試，修正參數 |
| wrong_password | 422 | 不重試；全部已啟用密碼都失敗（或 NAS 沒有任何可用密碼檔），請使用者新增或確認密碼檔 |
| pdf_parse_failed | 422 | 不重試，回報該份 |
| markdown_conversion_failed | 422 | 不重試（多半是掃描檔；本服務不做 OCR），回報該份 |
| redaction_failed | 422 | 不重試，回報該份（請使用者檢查，勿放寬遮罩） |
| busy | 503 | 稍後重試（有限次數） |
| timeout | 504 | 重試最多 1–2 次 |
| internal_error | 500 | 重試最多 1–2 次，仍失敗請使用者檢查 |

## Muse 串接

需要的資訊：
1. NAS 裝置 `nas-pdfdecode` 的 **MagicDNS 全名**（形如 `nas-pdfdecode.<tailnet>.ts.net`，以 Tailscale 管理介面顯示為準；不是 IP、不是短名），一律 `https://`，且**固定使用同一個全名**。
2. 確認憑證已就緒（上方驗證清單）。
3. API key：使用者經 Muse 的安全輸入流程交付，不貼聊天。key 在 NAS 的 `secrets/api_key`。

核准：Muse 的裝置要先加入 tailnet 並經核准，且需要有 `tag:muse`（見上方 ACL 章節的順序）；首次連到該 MagicDNS 全名時需由使用者核准一次。

呼叫方式：
- 逐份：一次送一份，收到回應再送下一份；以回應的 `file_sha256` 去重，批次可中斷，續傳時跳過已完成者。歷史帳單按需補處理。
- 對應：Muse 記住「銀行／寄件者／產品或主旨／月份 → `password_profile_id`」，下次帶 `preferred_password_profile_id`；每次以回應中實際成功的 id 更新。
- Muse 收到遮罩後 Markdown 後，自行解析交易（含民國年轉換、退款正負號）、保存索引與去重；NAS 不保存 Markdown 或索引。
- 失敗時依 `error` 代碼決定重試或請使用者檢查；不要無限重試。

## 安全檢查清單
- [ ] 沒有 port forwarding；api 容器沒有 publish 埠；只有 `tailscale serve`（非 funnel）。
- [ ] `secrets/`、`tailscale.env` 權限 700／600，不在 Git 與映像內（`.dockerignore`、`.gitignore` 已排除）。
- [ ] ACL 已移除 allow-all，只允許 `tag:muse → tag:pdfdecode:443`（及明確列出的維運裝置）。
- [ ] 驗證失敗限速（預設 60 秒內 5 次即 429；限速依來源 IP，經 sidecar 時來源相同，屬可接受的取捨）。
- [ ] log 無密碼／key／明細／完整卡號（測試已驗證）；log 不記 `password_profile_id` 與任何請求提示。
- [ ] multipart 解析可能把 >1MB 的**加密**上傳暫存在容器 tmpfs `/tmp`（隨機檔名、請求結束即刪、容器重啟即清空）；解密後的 PDF 與 Markdown 全程只在記憶體。
- [ ] AS3102T 已停產、ADM 4.3 為最後主要版本：不要把 ADM 管理介面暴露到公網。

## 備份
只備份程式碼、`config/*.example.*`、`docker-compose.yml`、`.env.example`。**不要**備份 `secrets/`、`tailscale.env`（NAS 本來就沒有帳單內容）。

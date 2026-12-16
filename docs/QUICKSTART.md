# 懶人包：從零部署到 Muse 串接

> 給「照著做就好」的人。背景與 API 細節見 [README](../README.md)。
> 路徑與名稱以尖括號標示的（例如 `<tailnet>`）請換成自己的值。
> ⚠️ 目前只對 Muse（AI 助理）實測過；密碼只能 SSH 進 NAS 用 `vi` 編輯（沒有管理介面）；遮罩是盡力而為、不遮罩姓名、身分證只採中華民國規格。完整限制見 [README](../README.md) 開頭。

**完成後的樣子**：Muse 把加密帳單 PDF 經 Tailscale 私人網路送到 NAS，NAS 解密、遮罩、轉成 Markdown 回傳，不留任何帳單內容。

| 單元 | 在哪做 | 大約時間 |
|---|---|---|
| 1. Tailscale 後台 | 瀏覽器 | 10 分鐘 |
| 2. NAS 準備 | ADM 網頁 | 5 分鐘 |
| 3. 部署服務 | NAS 的 SSH | 10 分鐘（首次 build 較久） |
| 4. 放入帳單密碼 | NAS 的 SSH | 2 分鐘 |
| 5. 串接 Muse | Tailscale 後台＋Muse | 10 分鐘 |
| 6. 日常維運 | NAS 的 SSH | 視需要 |

---

## 1. Tailscale 後台（<https://login.tailscale.com/admin>）

### 1-1 啟用 MagicDNS 與 HTTPS 憑證
**DNS** 頁面：確認 MagicDNS 為 Enabled；往下找到 **HTTPS Certificates** 按 **Enable HTTPS**。
記下頁面上方的 tailnet 名稱（形如 `tailXXXX.ts.net`）。

### 1-2 設定 ACL（Access controls → 編輯 policy）
目標：**只有 Muse 與自己的裝置能連 NAS 的 443**。

1. 加入 tag 擁有者與規則（與既有內容合併，不要整份覆蓋）：
   ```
   "tagOwners": {
     "tag:pdfdecode": ["autogroup:admin"],
     "tag:muse":      ["autogroup:admin"],
   },
   "acls": [
     {"action": "accept", "src": ["tag:muse"], "dst": ["tag:pdfdecode:443"]},
   ],
   ```
2. 把預設的 allow-all（`{"src":["*"],"dst":["*"],"ip":["*"]}`）**註解掉**，改成這兩條，避免鎖住自己：
   ```
   {"src": ["autogroup:member"], "dst": ["autogroup:member"], "ip": ["*"]},
   {"src": ["autogroup:member"], "dst": ["tag:pdfdecode"], "ip": ["tcp:443"]},
   ```
3. **順序很重要**：先在 Machines 頁面把 Muse 裝置加上 `tag:muse`（見第 5 單元），**再**移除 allow-all，否則 Muse 會被鎖在外面。

### 1-3 產生 NAS 用的 auth key
**Settings → Keys → Generate auth key**：

| 欄位 | 設定 | 為什麼 |
|---|---|---|
| Reusable | 關 | 一把 key 只能註冊一台裝置，外洩也只能被用一次 |
| Expiration | **1 天** | auth key 是「把裝置加入你的 tailnet」的憑證；效期越短，萬一外洩被濫用的時間窗越小。它只在**第一次註冊**時用到，之後 NAS 靠自己保存的裝置金鑰連線，不再需要這把 key |
| Ephemeral | 關 | 開了的話，NAS 離線後節點會被自動刪除 |
| Tags | `tag:pdfdecode` | 讓 NAS 帶標籤，ACL 才能只對它開放；帶標籤的裝置也預設不會過期失聯 |

key 只顯示一次，直接複製，**不要貼進任何對話或文件**。

---

## 2. NAS 準備（ASUSTOR ADM 4.3）

1. **App Central** 安裝 **Docker CE**（Docker 27.x、Compose v2 已驗證可用）。
2. **設定 → 服務 → 終端機**：啟用 SSH。
3. 用金鑰登入（比密碼安全，也方便自動化）：
   ```powershell
   ssh-keygen -t ed25519 -f $env:USERPROFILE\.ssh\id_ed25519_nas -C "nas"
   type $env:USERPROFILE\.ssh\id_ed25519_nas.pub | ssh admin@<NAS 區網 IP> "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"
   ```
4. 確認 Docker：`sudo docker ps`（ADM 上 `admin` 沒有 docker 權限，**docker 指令一律加 `sudo`**，而且 ADM 沒有 docker 群組可加）。

---

## 3. 部署服務

在 PC 把專案傳到 NAS（排除機密與暫存）：
```sh
tar --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache --exclude='*.pdf' --exclude=secrets --exclude=tailscale.env --exclude=.env -czf - . \
  | ssh admin@<NAS IP> 'mkdir -p /volume1/Docker/pdf-decode && cd /volume1/Docker/pdf-decode && tar xzf -'
```
（ADM 的共用資料夾名稱是大寫 `Docker`。）

在 NAS（SSH）：
```sh
cd /volume1/Docker/pdf-decode
id admin                                  # 記下 uid／gid（本機是 999／999）
cp .env.example .env
sed -i 's/^APP_UID=.*/APP_UID=999/; s/^APP_GID=.*/APP_GID=999/' .env     # 換成上一行看到的值
mkdir -p secrets/passwords && chmod 700 secrets secrets/passwords

# 產生 API key（不會印出）。NAS 的 python 是 2.x，所以用 openssl
( umask 077; openssl rand -base64 48 | tr '+/' '-_' | tr -d '=\n' > secrets/api_key )

# Tailscale auth key：用 vi 貼入一行 TS_AUTHKEY=tskey-auth-...
cp tailscale.env.example tailscale.env && chmod 600 tailscale.env && vi tailscale.env

sudo docker compose up -d --build         # 首次 build 約數分鐘
sudo docker compose ps                    # api 顯示 healthy
sudo docker compose logs tailscale | tail -20   # 看到 "got cert" 代表憑證取得成功
```
取得 MagicDNS 全名（之後都用它，**不要用 IP 或短名**）：
```sh
sudo docker compose exec tailscale tailscale status --json | grep -i dnsname
# 形如 nas-pdfdecode.<tailnet>.ts.net
```

> auth key 用完即失效。要養成習慣：註冊成功後可把 `tailscale.env` 清空（保留空檔，compose 需要它存在）：`( umask 077; : > tailscale.env )`。只有 Tailscale 的 state volume 遺失、要重新註冊時才需要新 key。

### 驗證（從 tailnet 內的裝置，例如裝了 Tailscale 的 PC）
```sh
curl -i https://<全名>/health          # 預期 401（沒帶 key，代表連線、憑證、驗證層都通）
curl -i http://<全名>/health           # 預期連不上
```
公網（不在 tailnet）應解析不到全名。

> 這一步是**選用**的：只有想在自己的 PC 上手動 `curl` 時，PC 才需要安裝 Tailscale 並登入同一個 tailnet。沒有裝的話可以跳過，改成 ① 看上面的 `logs tailscale` 出現 `got cert`，② 請 Muse 呼叫一次 `/health` 回 401，同樣能確認連線、憑證、驗證層都通。**一定要在 tailnet 內的只有 Muse。**

### 註冊成功的樣子
NAS 啟動後，回到 Tailscale 後台 **Machines** 頁面，應該看到 `nas-pdfdecode` 帶 `tag:pdfdecode`、`Expiry disabled`、狀態 `Connected`。Muse 加入並加 tag 之後，會再多一列 `muse`（`tag:muse`）：

![Machines 頁面：nas-pdfdecode 與 muse（IP、帳號、本機名稱已遮蔽）](images/tailscale-machines.png)

看不到 `nas-pdfdecode`，請見第 7 節疑難排解。

---

## 4. 放入帳單密碼

**一個檔案 = 一組密碼**，放在 `secrets/passwords/`，檔名就是代號：
```sh
cd /volume1/Docker/pdf-decode
# 輸入時畫面不會顯示；輸入密碼 → Enter → Ctrl+D
( umask 077; stty -echo; cat > secrets/passwords/pw_01; stty echo )
ls -l secrets/passwords/        # 確認權限 -rw-------（不要把內容印出來）
```
- 有幾組不同密碼就建幾個：`pw_01`、`pw_02`…（`pw_` 開頭，其後英數、`_`、`-`）。
- 停用一組：改名成 `pw_02.off`；啟用：改回來。
- 立即生效，不用重啟、不用重建。
- 不需要任何「銀行對應密碼」的表：Muse 會記住哪家用哪組，並在請求時帶 `preferred_password_profile_id`；不對時 NAS 會自動試全部。

---

## 5. 串接 Muse

1. **Muse 加入 tailnet**：在 Tailscale 的 Machines 頁面核准裝置 `muse`。
2. **加 tag**：該裝置選單 → **Edit ACL tags** → `tag:muse`（沒有 tag，第 1-2 節的規則對它無效）。
3. **完成第 1-2 節的 ACL 收緊**，並請 Muse 呼叫一次 `https://<全名>/health`，回 **401** 就代表 ACL、HTTPS、驗證層都通。
4. **交付 API key**：在 NAS 用 `cat secrets/api_key` 顯示，**只貼進 Muse 的安全輸入欄位**，不貼聊天。
5. Muse **第一次連到該全名時**，使用者核准一次。
6. 告訴 Muse 規格：全名、`POST /v1/statements/extract`（multipart：`file`、`bank`、`statement_month`、`source_message_id`、選填 `preferred_password_profile_id`）、回應只看 `error` 與 `password_profile_id`。完整規格在 [openapi.json](openapi.json)（伺服器不對外提供，需手動給 Muse）。

回應判讀：

| `error` | `password_profile_id` | 意義 |
|---|---|---|
| `null` | `"pw_01"` | 成功，該組密碼解開 |
| `null` | `null` | 成功，PDF 不需要密碼 |
| 代碼字串 | — | 失敗，依代碼處理（見 README 的錯誤表） |

---

## 6. 日常維運

| 想做的事 | 做法 |
|---|---|
| 新增／停用一組密碼 | 第 4 節，立即生效 |
| 看 log | `sudo docker compose logs -f api`（只有時間、銀行、月份、sha256、結果、耗時） |
| 輪替 API key | `( umask 077; openssl rand -base64 48 \| tr '+/' '-_' \| tr -d '=\n' > secrets/api_key.new )` → `mv secrets/api_key.new secrets/api_key` → `sudo docker compose restart api` → 經 Muse 的安全輸入流程更新 key |
| 更新程式 | 重新傳檔（第 3 節的 tar 指令）→ `sudo docker compose up -d --build api` |
| 停止／啟動 | `sudo docker compose down`／`up -d`（Tailscale 狀態保留，不需重新授權） |
| 本機跑測試 | `python -m venv .venv` → `.venv\Scripts\python -m pip install -r requirements-dev.txt` → `.venv\Scripts\python -m pytest -q` |

---

## 7. 疑難排解（我們實際踩過的）

| 現象 | 原因與解法 |
|---|---|
| `env file .../tailscale.env not found` | compose 會檢查所有服務的檔案，即使只啟動 `api`。先建空檔：`( umask 077; : > tailscale.env )` |
| `permission denied ... docker.sock` | ADM 上 docker 需要 `sudo`，且沒有 docker 群組可加 |
| NAS 上跑 `python x.py` 出現 SyntaxError | NAS 的 `python` 是 2.x。本專案不在 NAS 上跑 Python（服務在容器內用 3.12） |
| 容器讀不到 `secrets/` 的檔案 | `.env` 的 `APP_UID`／`APP_GID` 要等於 `id admin` 的值，且檔案權限 600、擁有者是該使用者 |
| vi 刪不掉行尾字元 | ADM 的 vi 是 busybox 版。密碼改用第 4 節的 `cat` 方式輸入 |
| 儲存 ACL 時語法錯誤 | 規則必須放在對應陣列的方括號**裡面**；尾端逗號可以有 |
| Machines 頁面沒有 `nas-pdfdecode`，或 `logs tailscale` 沒有 `got cert` | 依序檢查：① `tailscale.env` 的 `TS_AUTHKEY` 是否完整、是否已過期（1 天）或已被用過 → 重新產生一把再 `sudo docker compose up -d`；② 產生 key 時有沒有勾 `tag:pdfdecode`，且 ACL 的 `tagOwners` 有這個 tag；③ DNS 頁面的 **HTTPS Certificates** 是否已 Enable；④ `sudo docker compose logs tailscale` 看錯誤訊息 |
| 移除 allow-all 後 Muse 連不上 | Muse 沒有 `tag:muse`（Machines 頁面確認）。先加 tag，再收緊 |
| 以全名連線 401、以短名／IP 沒反應 | 正常。服務只在全名上提供 HTTPS；短名、IP、http:// 都拿不到內容 |
| 轉換結果有 `tables_not_detected` | 正常。多數銀行帳單沒有表格框線，已保留文字行 |
| 轉換結果有 `unmapped_glyphs_removed` | PDF 字型缺少 Unicode 對照，`(cid:N)` 殘留已移除；被移除的字元無法還原 |
| `redaction_failed` | 遮罩後二次掃描仍偵測到合法身分證或完整卡號，已拒絕回傳。請勿放寬遮罩，回報給維護者 |

---

## 8. 收尾與安全

- [ ] `secrets/`、`tailscale.env`、`.env` 都不在 Git 與備份裡（`.gitignore` 已排除）。
- [ ] NAS 沒有任何 port forwarding；`sudo docker compose ps` 的 api 沒有 publish 埠。
- [ ] ACL 已移除 allow-all。
- [ ] 不再需要遠端協助時，刪掉 NAS `~/.ssh/authorized_keys` 裡該協助者的金鑰行。
- [ ] 不要把 ADM 管理介面暴露到公網（AS3102T 已停產，ADM 4.3 是最後主要版本）。

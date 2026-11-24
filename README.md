# iService 訂餐自動發射器 — 專案維護手冊

**專案名稱**：iService Lunch Shooter (11/24 Route 66自助B(單主) 12:00)
**工作目錄**：`C:\work\iec_lunch`
**維護對象**：DSH + Hermes Agent（共同維護）
**最後更新**：2026/11/20
**版本**：v2.0 (維護版)

---

## 1. 專案概覽

### 1.1 目標

在 **2026/11/20 20:00:00**（伺服器時間，前二個工作日閘門）發射 iService 訂餐請求，預訂 **2026/11/24 12:00** 的 **Route 66自助B(單主)** 餐盒（rid=179575）。

### 1.2 關鍵時間點 (Asia/Taipei)

| 階段 | 時刻 | 動作 |
|------|------|------|
| B 全自動登入 | 19:45:00 | DPAPI 解密 → UserLogin API → token + 時鐘檢查 |
| A 開啟瀏覽器 | 19:50:00 | 開 Chrome 持久設定檔，注入 token，載入 11/24 頁面 |
| 最終檢查 | 19:59:15 | 重測時鐘 + 最終 token/rid 驗證 |
| 發射 | 20:00:00 | 併發 15 發 POST (tp:2)，每 0.2 秒一發，橫跨開放瞬間 |

### 1.3 非目標（不在此專案範圍內）

- ❌ 不實作 Windows 工作排程器（Task Scheduler）自動觸發，除非用戶明確授權
- ❌ 不預訂其他日期、其他店家或其他時段
- ❌ 不印出或外流 token、密碼、DPAPI 憑證檔、Chrome 持久設定檔
- ❌ 不修改 iService 伺服器端程式

### 1.4 設計原則

1. **人工雙擊觸發**：正式發射需由人工雙擊 `.cmd` 啟動器，禁止未經授權的自動排程。
2. **螢幕即時可見**：所有階段皆在螢幕顯示詳細日誌，Hermes Agent 可透過螢幕輸出判斷進度。
3. **失敗安全**：閘門未開放前的點擊伺服器皆回「尚未開放」，不會誤下單；重複點擊是安全的。
4. **可維護性**：所有組態（rid、日期、時段、發射時刻）集中於腳本頂端常數，易於調整。

---

## 2. 系統架構

### 2.1 元件圖

```
+----------------+      HTTPS POST (UserLogin)      +----------------------+
|  credentials.  |  DPAPI 解密 (CurrentUser scope)  |  iService PWA Server |
|  dpapi.json    | ──────────────────────────────►  | app.inventec.com     |
| (uid + pwd)    |                                  | /iServicePWA.asmx/   |
+----------------+      UserLogin                   |   ?UserLogin         |
                                                   +----------------------+
                                                           ▲
                                                           │ token
                                                           │
+----------------+      HTTPS POST (doRouteBook tp:1)  +----------------------+
|   auth.py      |  ◄────────────────────────────────  |   ?doRouteBook tp:1  |
| (login,status, |      menu query (read-only)         |   (menu HTML)        |
|  clock,etc.)   |                                     +----------------------+
+----------------+
                                                           ▲
                                                           │ localStorage 注入
                                                           │
+----------------+      Playwright (Chrome)           +----------------------+
| archive\shooter_1124.py| ─────────────────────────────────► |  Chrome (headless=F) |
|                |  inject token → open page → fire   |  persistent profile  |
|                |  concurrent burst (15×200ms)       |  .pw-profile_1124/   |
+----------------+      tp:2 POST                     +----------------------+
                                                           │
                                                           │ server response
                                                           │ (訂餐成功 / 尚未開放 / ...)
                                                           ▼
+----------------+      results saved               +----------------------+
| shooter_1124   | ◄─────────────────────────────── |  browser JS capture  |
| _result.json   |      (outcome, per-shot seq/     |  window.__shooterBurst |
| shooter_1124   |       fired_ms/done_ms/msg)      +----------------------+
| _log           |
+----------------+
```

### 2.2 資料流

1. **憑證層**：`config\credentials.dpapi.json` → DPAPI `CryptUnprotectData` → `(uid, pwd)`（僅本機使用者可解密）
2. **認證層**：`auth.api_login()` → `POST /UserLogin` → 取得 `token` → 寫入 `config\local_storage.json`
3. **驗證層**：`auth.token_status()` → `POST /doRouteBook tp:1` → 伺服器回應 `Valid` 欄位
4. **瀏覽器層**：Playwright 開啟 Chrome，將 token 注入 `localStorage`，載入 `RouteBook.html?dt=2026-11-24`
5. **發射層**：頁面內 JS 發出 15 發並發 `POST /doRouteBook tp:2`，每發帶序號 `seq`，回應依序號對回
6. **記錄層**：`data\logs\shooter_1124.log`（附加式日誌）、`data\results\shooter_1124_result.json`（結構化結果）

### 2.3 API 規格摘要

| 端點 | 方法 | tp | 參數 | 用途 |
|------|------|----|------|------|
| `UserLogin` | POST | — | `eid, pass, device, co, IsOnce, version` | 登入取得 token |
| `doRouteBook` | POST | 1 | `eid, token, device, para="<dt>YYYY/MM/DD</dt>"` | 唯讀查詢菜單（驗證 token 有效性） |
| `doRouteBook` | POST | 2 | `eid, token, device, para="<dt>YYYY/MM/DD</dt><rid>N</rid>"` | 實際訂餐 |

---

## 3. 環境需求

### 3.1 軟體需求

| 項目 | 版本/路徑 | 說明 |
|------|-----------|------|
| Windows | 10 / 11 | 主機作業系統 |
| Python | 3.12(`.python-version` 鎖定) | 透過 `uv` 管理 |
| uv | `%LOCALAPPDATA%\hermes\bin\uv.exe (或 PATH 上的 uv)` | Python 套件與專案環境管理 |
| Playwright | **1.65.2(確切鎖定)** | 瀏覽器自動化;由 `pyproject.toml` + `uv.lock` 固定 |
| Chrome (channel=chrome) | 系統安裝 | 持久設定檔模式 |
| Node.js (Playwright 內建) | `Playwright 套件自帶 driver` | Playwright 驅動程式 |

### 3.2 環境變數（由 `.cmd` 啟動器設定）

| 變數 | 值 | 用途 |
|------|-----|------|
| *(已移除)* | — | v2.6 起改用**系統 uv 預設快取** `%LOCALAPPDATA%\uv\cache`（Python 直譯器在 `%APPDATA%\uv\python`），專案內不再維護 `.uv-cache\`/`.uv-python\`/`.tmp\` |
| `PLAYWRIGHT_BROWSERS_PATH` | `%LOCALAPPDATA%\ms-playwright` | 瀏覽器二進位檔路徑 |
| `PYTHONUTF8` | `1` | Python UTF-8 模式 |
| `PYTHONIOENCODING` | `utf-8` | stdin/stdout 編碼 |
| `PYTHONUNBUFFERED` | `1` | 禁用緩衝，日誌即時顯示 |

> **v2.7 鎖定環境**：執行環境由 `pyproject.toml` + `uv.lock` 管理（`playwright==1.65.2`、Python 3.12）；`uv run` 會自動將 `.venv\` 同步至鎖定狀態（`.venv\` 已 gitignore）。IDE（Pylance）選取 `.venv\Scripts\python.exe` 即可解析 import（倉庫已附 `.vscode\settings.json` 自動指向）。

### 3.3 網路需求

- 可存取 `https://app.inventec.com/iservice/iServicePWA.asmx/`
- TLS 1.2+（Python urllib / Node / Chrome 均可；.NET schannel 不適用）

### 3.4 權限需求

- 本機 Windows 使用者（DPAPI CurrentUser 綁定，目前為 IEC840864）
- 能夠建立子程序（Playwright 需 spawn node.exe）
- 能夠寫入 `C:\work\iec_lunch\` 下的日誌與結果檔

---

## 4. 一次性設定（新機器上線標準作業）

### 4.1 建立加密憑證

```powershell
cd C:\work\iec_lunch
pwsh -File .\set_credentials.ps1
```

- 畫面會提示輸入 iService 密碼（不顯示於螢幕）
- 密碼以 **Windows DPAPI (CurrentUser scope)** 加密，存成 `config\credentials.dpapi.json`
- 檔案 ACL 設為僅 owner 可讀取
- **此步驟只需執行一次**，重設密碼時再跑一次即可

### 4.2 驗證登入（不訂餐）

```powershell
uv run src\auth.py login     # 自動用 DPAPI 憑證登入，儲存 token 至 config\local_storage.json
uv run src\auth.py status    # 驗證現有 token 是否仍有效
```

預期輸出：
```
[OK] 登入成功 uid=IEC840864 token_len=30 耗時=0.35s token有效=True
```

### 4.3 驗證目標 rid（11/24 Route 66自助B(單主) 12:00）

```powershell
uv run src\check_next_week.py
```

預期在 `data\results\next_week_check.json` 中看到：
- 2026/11/24 → `Route 66自助B(單主)` → 12:00 → rid `179575` → `blue` (enabled)

### 4.4 時鐘校準（建議但非強制）

```powershell
uv run src\auth.py clock
```

若本地時鐘與伺服器差異超過 2 秒，建議以系統管理員身分執行：
```powershell
sc config w32time start= auto
net start w32time
```
然後至「設定 → 時間與語言 → 立即同步」。

---

## 5. 日常操作（Hermes Agent 執行流程）

### 5.1 批次訂餐（book_week.py）— 日常最常用

一般情況不需要跑 20:00 的搶單發射器，只要在**閘門開放後**執行批次腳本即可。

**目前規劃（`TARGETS`）**

| 日期 | 店家 | 時段 | 開放時刻 |
|------|------|------|---------|
| 2026/11/24 | Route 66自助B(單主) | 12:00 | 11/20 20:00 |
| 2026/11/25 | Route 66麵食 | 12:00 | 11/23 20:00 |
| 2026/11/26 | D1F 特餐 | 12:00 | 11/24 20:00 |
| 2026/11/27 | Route 66自助B(單主) | 12:00 | 11/25 20:00 |

**用法**

```powershell
.\run_book_week.cmd --gates        # 只看各筆的開放時刻與倒數
.\run_book_week.cmd --dry-run      # 規劃：檢查菜單 + 對照目前訂餐, 不送出
.\run_book_week.cmd --due          # 只處理「閘門已開」的項目
.\run_book_week.cmd                # 嘗試處理全部（未開的會回報等待）
.\run_book_week.cmd --watch        # 掛著等到下一個 20:00 自動訂
.\run_book_week.cmd --watch --max-wait-min 30   # 最多等 30 分鐘, 超過就放棄
```

**行為**（每筆獨立處理）

1. 讀菜單（`tp:1`）取得 `(店家, 時段) → rid`，必須是 `blue`/enabled
2. 讀目前訂餐（`tp:0`）
   - 已符合 → **SKIP**（不送出任何請求）
   - 同一天訂了別的餐 → **先取消（`tp:3`）再重訂（`tp:2`）**
   - 該日無訂餐 → 直接訂（`tp:2`）
3. 重新讀 `tp:0` 確認該列存在

**閘門規則**：餐點於**前二個工作日 20:00** 開放（週六日不計）。
注意菜單按鈕可能提早顯示 `blue`，但實際訂購會被擋，伺服器回
`YYYY/MM/DD的餐點還未開放預訂。謝謝 !`。腳本會把這種情況標為 `WAIT`，不算失敗。

`--watch` 會在開放前 **1 秒**起跑，並在 20 秒內重試；提早送出的請求只會被拒絕，不會誤訂。

**結束代碼**：`0` = 全部達成；`2` = 仍有項目等待閘門（正常，屆時再跑 `--due`）。

### 5.2 搶單發射器（三種模式）— 已封存（11/24 任務已完成，啟動器與腳本移至 archive\）

| 模式 | 指令 | 說述 |
|------|------|------|
| 演練 | `.\archive\run_shooter_1124.cmd --check-now` | 立即驗證登入、開頁、rid、時鐘，**不訂餐**。可隨時執行。 |
| 試跑 | `.\archive\run_shooter_1124.cmd --dry-run` | 完整流程，但在發射前 5 秒停止。**不訂餐**。 |
| 正式 | `.\archive\run_shooter_1124.cmd` | 19:45 登入 → 19:50 開頁 → 20:00:00 發射。**會訂餐**。整個流程 **零人工操作**（DPAPI 自動重登）。 |

### 5.3 正式發射時程（2026/11/20）

| 時刻 | 螢幕預期輸出 | Hermes Agent 觀察點 |
|------|-------------|-------------------|
| 19:45 | `[B] 登入成功 uid=IEC840864 token_len=30 伺服器驗證=True` | 確認登入與 token 有效 |
| 19:45 | `[時鐘] 本地比伺服器 快/慢 X.XXXs` | 確認時鐘偏差在容許範圍 |
| 19:50 | `[A] token 狀態: valid=True ... relogin=True/False` | 若 token 已過期，會自動透過 DPAPI 憑證重新登入，無需人工輸入密碼 |
| 19:50–19:59 | `倒數 MM:SS rid=179575 token=正確 現在 HH:MM:SS` | 確認倒數正常更新 |
| 19:59:15 | `[OK] 最終檢查: token 正常` / `[OK] 目標按鈕: rid=179575` | 確認發射前狀態正常 |
| 20:00:00 | `>>> 發射 <<<` | 發射開始 |
| 20:00:00–20:00:03 | `[發射] #01 發送 t+  110ms 回應 t+  130ms '訂餐成功!'` | 逐發結果，帶序號 |
| 結束 | 結果總結框 + `data\results\shooter_1124_result.json` | 確認 outcome |

> **全自動登入（階段 A）**：不再需要人工在 Chrome 視窗輸入密碼。若頁面 token 已過期，程式會自動透過 `config\credentials.dpapi.json`（DPAPI）重新呼叫 `UserLogin` API 取得新 token 並注入。整個流程 **19:45 → 20:00:00 完全零人工操作**。

### 5.4 Hermes Agent 執行檢查清單

- [ ] 工作目錄設定為 `C:\work\iec_lunch`
- [ ] `config\credentials.dpapi.json` 已存在（勿讀取內容）
- [ ] 執行 `.\archive\run_shooter_1124.cmd --check-now` 進行演練
- [ ] 演練通過後，於 19:40 前後執行 `.\archive\run_shooter_1124.cmd` 正式發射
- [ ] 觀察螢幕輸出，記錄各階段時間點
- [ ] 發射完成後，檢查 `data\results\shooter_1124_result.json` 的 `outcome` 欄位
- [ ] 將日誌與結果檔回報給用戶

---

## 6. 維護作業

### 6.1 Token 刷新

Token 約 **50–90 分鐘** 失效。維護方式：

```powershell
# 強制重新登入並儲存新 token
uv run src\auth.py login

# 僅檢查現有 token 是否仍有效
uv run src\auth.py status
```

- `auth.py login` 會從 `config\credentials.dpapi.json` DPAPI 解密密碼，呼叫 `UserLogin`，寫入新 token 至 `config\local_storage.json`
- shooter 的 B 階段與倒數期間的 heartbeat 也會自動處理 token 過期，無需人工干預

### 6.2 訂餐記錄確認（預訂餐點內容）

發射只是「送出請求」，**真正的結果要看「預訂餐點內容」這張表**。這是本專案唯一的權威來源。

**資料來源**：`RouteMealDt.html` 頁面載入時呼叫 `doRouteBook { para:"", tp:0 }`，
回傳的 `htm2` 即渲染為「預訂餐點內容」表格。

| 日期 | 餐點 | 取餐 |
|------|------|------|
| 11/19 | D1F 特餐<br>12:00 | `V`（已取餐） |
| 11/24 | Route 66自助B(單主)<br>12:00 | 🗑`ClearBook('2026/11/24')`（訂餐有效、可取消） |

>`V` = 該餐已取用（不再可取消）；垃圾桶圖示 = 訂餐仍有效，點擊可取消。

**三種查法**（全部唯讀，不會動到訂餐）：

```powershell
uv run archive\verify_1124.py      # 確認目標那一筆（11/24 Route 66自助B(單主) 12:00）
uv run src\scan_booked.py      # 列出目前所有訂餐記錄
```

網頁版：`https://app.inventec.com/iServicePWA/RouteMealDt.html?rid=<員工編號>`

**輸出範例**：

```
=== 預訂餐點內容 (4 筆) ===
  日期      餐點                        取餐      狀態
  ----------------------------------------------------------
  11/19   D1F 特餐                    12:00   已取餐
  11/20   Route 66素食                12:00   已取餐
  11/23   Route 66麵食                12:00   可取消
  11/24   Route 66自助B(單主)          12:00   可取消  <== 目標

[OK] 找到預訂記錄: 11/24  Route 66自助B(單主)  12:00
```

**維護時機**：

| 時機 | 動作 | 判準 |
|------|------|------|
| 發射後立即 | shooter 已自動覆核（總結框的「訂餐記錄」一行） | 出現該列即成功 |
| 每日收單前 | `uv run src\scan_booked.py` | 隔日餐點是否在表內 |
| 取餐日當天 | 再次確認該列仍在，且時段正確 | 避免被系統清掉 |
| 發現缺漏 | 檢查 `data\logs\shooter_1124.log` 與 `data\results\shooter_1124_result.json` 的 `confirm` 欄位 | 必要時重跑發射 |

**判定優先序**（`verify_booking()`）：

1. `tp:0` 記錄表出現 (日期, 店家, 時段) → **已訂餐**（主要依據）
2. `tp:1` 菜單該 rid 為 `Black`/disabled → 已訂餐（輔助）
3. 兩者皆無 → 未訂餐

> ⚠️ **`tp:5 GetRouteQR`（展示授權碼 QR）只是個人帳號的授權條碼，與是否訂餐無關**，
> 不可作為訂餐依據。
>
> ⚠️ 本專案所有查詢腳本皆為**唯讀**。取消訂餐只能由本人於網頁點垃圾桶圖示
> （或 `ClearBook` → `tp:3`），腳本不會代為取消。

### 6.3 rid 驗證（每週）

下週菜單公布後，需重新驗證目標 rid：

```powershell
uv run src\check_next_week.py
```

檢查 `data\results\next_week_check.json`：
- 目標日期（例如 11/24）是否有 `Route 66自助B(單主)` 12:00
- 對應 rid 是否為 `blue`（enabled）
- 若 rid 變更，需更新 `archive\shooter_1124.py` 中的 `RID_SENTINEL` 常數

### 6.4 時鐘校準

```powershell
uv run src\auth.py clock
```

- 若偏差超過 2 秒，建議啟用 `w32time` 自動同步
- shooter 會自動以 HTTP `Date` header 量測並補償，殘留誤差約 ±1 秒

### 6.5 日誌管理

| 檔案 | 說明 | 維護動作 |
|------|------|----------|
| `data\logs\shooter_1124.log` | 附加式執行日誌，含毫秒時間戳 | 定期檢查大小，必要時封存或清空 |
| `data\results\shooter_1124_result.json` | 最近一次的結構化結果 | 每次執行後覆寫，保留最近一次 |
| `data\results\my_bookings.json` | `src\scan_booked.py` 輸出的訂餐記錄快照 | 每次查詢覆寫 |
| `data\results\verify_1124.json` | `verify_1124.py` 的比對結果 | 每次查詢覆寫 |

---

## 7. 疑難排解

### 7.1 常見錯誤與處理

| 症狀 | 可能原因 | 處理方式 |
|------|---------|---------|
| `[X] 登入失敗` | DPAPI 憑證錯誤或密碼變更 | 重新執行 `set_credentials.ps1` 重設密碼 |
| `[!] 找不到目標按鈕` | 頁面結構變更或 rid 不對 | 重新執行 `check_next_week.py` 驗證 rid，更新 `RID_SENTINEL` |
| `PermissionError` launching node.exe | `uv run` 建立隔離環境，被沙箱封鎖 | 改用 `.cmd` 啟動器（與系統 uv 共用預設快取 `%LOCALAPPDATA%\uv\cache`） |
| 時鐘偏差 > 2 秒 | 本地時鐘漂移 | 執行 `auth.py clock` 檢查，考慮啟用 `w32time` |
| `[X] token 無效，未發射` | Token 過期且自動重登失敗 | 檢查網路連線，重新執行 `auth.py login` |
| `[X] 取不到按鈕參數` | 目標按鈕 disabled 或不存在 | 確認該時段是否已開放或已額滿 |

### 7.2 診斷指令

```powershell
# 檢查憑證檔存在與路徑
uv run src\auth.py where

# 檢查 token 有效性
uv run src\auth.py status

# 檢查時鐘偏差
uv run src\auth.py clock

# 探測下週菜單（驗證 rid）
uv run src\check_next_week.py
```

### 7.3 緊急程序

1. **發射失敗**：檢查 `data\logs\shooter_1124.log` 最後幾行，確認失敗階段（登入/開頁/發射）
2. **token 疑似外洩**：立即刪除 `config\credentials.dpapi.json` 並重新建立新憑證
3. **Chrome 視窗卡住**：關閉所有 Chrome 程序，刪除 `.pw-profile_1124/` 後重新執行演練

---

## 8. 安全與合規

### 8.1 絕對禁止事項（Hermes Agent 必須遵守）

| 規則 | 說明 |
|------|------|
| ❌ 不印出 token | 日誌僅顯示 `token_len` 與 validity 旗標，絕不印出 token 字串 |
| ❌ 不讀取憑證檔 | `config\credentials.dpapi.json` 不得被 Hermes Agent 讀取、複製或傳輸 |
| ❌ 不分享瀏覽器設定檔 | `.pw-profile_1124/` 包含登入狀態，不得外流 |
| ❌ 不自行實作排程器 | 正式發射僅透過人工雙擊 `.cmd` 觸發，禁止未經授權的 Task Scheduler |
| ❌ 不更改目標 | 此專案鎖定 11/24 Route 66自助B(單主) 12:00 rid=179575，不得擅自改為其他店家/日期/時段 |

### 8.2 檔案安全等級

| 檔案 | 安全等級 | 說明 |
|------|---------|------|
| `config\credentials.dpapi.json` | 🔴 絕密 | DPAPI 加密密碼，僅本機使用者可解，勿外流 |
| `config\local_storage.json` | 🔴 絕密 | 包含 token，約 1 小時失效，勿外流 |
| `.pw-profile_1124/` | 🔴 絕密 | Chrome 持久設定檔，包含登入 cookie，勿外流 |
| `data\logs\shooter_1124.log` | 🟡 內部 | 含執行日誌，**不含 token 值**，可回報給用戶 |
| `data\results\shooter_1124_result.json` | 🟡 內部 | 含結果與 rid，可回報給用戶 |
| `data\results\next_week_check.json` | 🟢 公開 | 僅 tp:1 唯讀查詢結果，無敏感資訊 |

---

## 9. 版本歷史

| 版本 | 日期 | 變更內容 | 作者 |
|------|------|---------|------|
| v1.0 | 2026/11/18 | 初版：11/20 Route 66限量隱藏版餐盒 12:00 發射器 | lead |
| v1.1 | 2026/11/19 | 新增詳細螢幕日誌、併發發射、編號對回 | lead |
| v2.0 | 2026/11/20 | 改為 11/24 Route 66自助B(單主) 12:00；建立維護版 README 與 SKILL.md | lead |
| v2.1 | 2026/11/20 | 時鐘量測修正（誤判 `ok` 導致補償失效，改以 `drift_ms` 判準）；階段 A 改全自動重登 | lead |
| v2.2 | 2026/11/21 | **修正成功判定**：`tp:2` 成功為 `msg=""`；新增 `tp:0` 訂餐記錄表覆核；新增 `verify_1124.py` / `scan_booked.py`；釐清 `tp:5` 為個人授權碼非訂餐依據；§6.2 納入「預訂餐點內容」維護流程 | lead |
| v2.3 | 2026/11/21 | 新增 `book_week.py` 批次訂餐（閘門計算、`--watch` 到點自動訂、切換時先取消後重訂）；`auth._post` 加入 5xx 重試；修正 `uid`/`eid` 參數錯用導致的 HTTP 500 | lead |
| v2.7 | 2026/11/24 | 鎖定執行環境：`pyproject.toml` + `uv.lock` 釘選 **playwright==1.65.2**；移除腳本 PEP 723 metadata 改用專案 `.venv`；新增 `.python-version`（3.12）與 `.vscode\settings.json`（Pylance 解析 import） | lead |
| v2.6 | 2026/11/24 | 啟動器改用**系統安裝的 uv**（uv 0.13.9）與其預設快取，移除專案內 .uv-cache\/.uv-python\/.tmp\ 覆寫，磁碟佔用歸零 | lead |
| v2.5 | 2026/11/24 | 專案架構重組：src\ / tests\ / tools\ / data\ / config\ / archive\；11/24 任務腳本（shooter_1124 / switch_1124 / verify_1124）與其啟動器移入 archive\；憑證移入 config\；啟動器改為 %~dp0 相對路徑 + %LOCALAPPDATA% 備援 | lead |
| v2.4 | 2026/11/23 | 導入 git 版控（`.gitignore` 封鎖機密、`.gitattributes` 強制 `.cmd`/`.ps1` 為 CRLF）；README 新增 §10 版本控制 | lead |

---

## 10. 版本控制（git）

本專案以 git 管理，儲存庫根目錄即 `C:\work\iec_lunch`，主要分支 `main`。

### 10.1 受版控的檔案

| 類別 | 檔案 |
|------|------|
| 核心程式 | `src\auth.py`、`book_week.py`、`shooter_1120.py`、`archive\shooter_1124.py`、`archive\switch_1124.py` |
| 查詢工具 | `verify_1124.py`、`scan_booked.py`、`check_next_week.py`、`check_my_bookings.py` |
| 測試 | `tests\test_book_week.py` |
| 啟動器 | `run_shooter.cmd`、`archive\run_shooter_1124.cmd`、`run_book_week.cmd` |
| 一次性設定 | `set_credentials.ps1`（**建立**憑證的腳本，非憑證本身） |
| 文件 | `README.md`、`archive\README_1120.md`、`SKILL.md` |
| 設定 | `.gitignore`、`.gitattributes`、`.vscode\settings.json` |
| 鎖定環境 | `pyproject.toml`、`uv.lock`、`.python-version` |

### 10.2 絕對不進版控的檔案（機密）

| 檔案 | 原因 |
|------|------|
| `config\credentials.dpapi.json` | DPAPI 加密後的帳密 |
| `config\local_storage.json` | 目前 token |
| `config\storage_state.json` | Playwright 儲存的登入狀態（含 token） |
| `.pw-profile/`、`.pw-profile_1124/` | Chrome 持久設定檔（含 cookie） |

同時排除：`.uv-cache/`、`.uv-python/`、`.tmp/`、`__pycache__/`、`*.log`、
`*_result.json`、各式頁面 dump 與 vendor 資產、探索期的一次性 probe 腳本。

**驗證指令**（隨時可自我檢查是否誤洩）：

```powershell
git check-ignore -v config\credentials.dpapi.json config\local_storage.json config\storage_state.json
git log --all --name-only --pretty=format: | Select-String 'credentials\.dpapi|local_storage|storage_state'
```

第一行必須印出忽略規則；第二行必須**無輸出**（代表歷史中從未出現機密）。

### 10.3 換行符號（重要）

`.gitattributes` 規定：

```
*.cmd / *.bat / *.ps1   -> eol=crlf
*.py / *.md / *.json    -> eol=lf
```

**`cmd.exe` 無法正確解析只有 LF 的 `.cmd` 檔**（會把中文與參數切碎成無法辨識的指令）。
因此 `.cmd` 一律以 CRLF 簽出，不要手動改成 LF。

檢查現況：

```powershell
git ls-files --eol -- '*.cmd' '*.ps1'    # w/crlf 才是正確的
```

若發現 `w/lf`，重新簽出即可修正：

```powershell
git rm --cached -r . ; git reset --hard
```

### 10.4 日常指令

```powershell
git status                  # 看有哪些變更
git diff                    # 看內容差異
git add -A                  # 全部加入（機密會被 .gitignore 擋掉）
git commit -m "說明"        # 提交
git log --oneline -10       # 最近 10 筆
```

提交訊息慣例：`<類型>: <說明>`，類型如 `feat`（新功能）、`fix`（修正）、
`docs`（文件）、`chore`（雜項）。例如：

```
fix: 修正時鐘量測誤判 ok 導致補償失效
feat: 新增 book_week.py 批次訂餐與閘門計算
docs: README 納入「預訂餐點內容」維護流程
```

### 10.5 還原與回溯

```powershell
git restore <檔案>              # 丟棄單一檔案的未提交變更
git restore --staged <檔案>     # 取消暫存
git checkout <commit> -- <檔案> # 取回某個版本
git revert <commit>             # 產生一個反向 commit（安全，不改歷史）
```

### 10.6 在新機器取用

```powershell
git clone <repo> C:\work\iec_lunch
cd C:\work\iec_lunch
pwsh -File .\set_credentials.ps1    # 必須重跑：DPAPI 憑證無法跨機器/跨使用者
uv run src\auth.py login                # 驗證登入
uv run tests\test_book_week.py            # 離線自我測試
```

> 憑證與 token **不在 repo 內**，所以新機器一定要重新執行 `set_credentials.ps1`。

---

## 11. 附錄

### 11.1 檔案清單

| 檔案 | 用途 |
|------|-----|
| `README.md` | 本維護手冊 |
| `SKILL.md` | Hermes Agent 技能說明 |
| `set_credentials.ps1` | 建立 DPAPI 加密憑證（一次性） |
| `pyproject.toml` | 專案依賴定義（鎖定 playwright==1.65.2） |
| `uv.lock` | 鎖定檔（確切版本重現環境） |
| `.python-version` | 鎖定 Python 3.12 |
| `.venv\` | uv 建立的專案虛擬環境（可隨時刪除重建，gitignored） |
| `config\credentials.dpapi.json` | 加密後的帳密（🔴 勿外流） |
| `src\auth.py` | DPAPI 解密、UserLogin 登入、token 狀態、時鐘量測 |
| `archive\shooter_1124.py` | 編排器：登入、開頁、發射、結果記錄 |
| `archive\run_shooter_1124.cmd` | 啟動器：設定環境變數並執行 Python 編排器 |
| `src\check_next_week.py` | tp:1 唯讀探測下週菜單，驗證 rid |
| `src\book_week.py` | 批次訂餐（多日期/店家/時段），含閘門計算與 `--watch` |
| `run_book_week.cmd` | 批次訂餐啟動器 |
| `archive\switch_1124.py` | 單日切換餐點（先取消再重訂） |
| `verify_1124.py` | 唯讀確認目標訂餐（tp:0 記錄表 + tp:1 菜單） |
| `src\scan_booked.py` | 唯讀列出目前所有訂餐記錄（tp:0） |
| `data\logs\shooter_1124.log` | 執行日誌（附加式） |
| `data\results\shooter_1124_result.json` | 最近一次結果（結構化，含 `confirm` 覆核欄位） |
| `data\results\next_week_check.json` | 下週菜單探測結果 |
| `data\results\my_bookings.json` | 訂餐記錄快照（`scan_booked.py` 產出） |
| `data\results\verify_1124.json` | 訂餐確認結果（`verify_1124.py` 產出） |
| `.pw-profile_1124/` | Chrome 持久設定檔（🔴 勿外流） |
| `data\results\.shooter_state_1124.json` | 執行鎖定狀態（防止重複啟動） |

### 11.2 結果代碼

> **重要（成功判定）**：`doRouteBook tp:2` 的成功表示法**不是**訊息含「訂餐成功」，而是
> **回應 `msg` 為空字串 `""`**。依據 `public.js`：
> ```js
> } else if (rgJson.tp === 2) {
>     if (retJson[0].msg === "") { showAlert("訂餐成功!"); showDayMeals(); }
> ```
> 任何**非空**的 `msg` 都是拒絕原因（如「請於前二個工作日…後預訂」「已過訂餐時間」）。
> 2026-11-20 20:53 的實測即為 15 發全回 `msg=""`，確實完成訂餐。
> 發射後程式會再以 `tp:1` 反查伺服器狀態（已訂的時段為 `class="button Black" disabled`），
> 以**伺服器實際狀態**為最終判定。

| 代碼 | 意義 | 是否需要後續動作 |
|------|------|-----------------|
| `SUCCESS` | 訂餐成功（`msg=""` 且伺服器狀態顯示 `Black/disabled`） | 無 |
| `NEVER_OPENED` | 15 次都在開放前（`msg` 皆為尚未開放） | 檢查閘門時刻是否正確 |
| `TOO_LATE` | 已過訂餐截止時間 | 無法再訂 |
| `SOLD_OUT` | 額滿 / 售完 | 無法再訂 |
| `REJECTED` | 伺服器拒絕（`msg` 非空且非上述原因） | 檢查 `fire_attempts` 各次回應訊息 |
| `NO_CONFIRMATION` | 有送出但無回應 | 網路問題，可重試 |
| `NO_TOKEN` | token 無效，未發射 | 重新 `auth.py login` |
| `NO_PARA` | 取不到按鈕參數 | 驗證 rid 與頁面結構 |

### 11.3 訂餐後查詢與確認（速查）

操作流程、維護時機與判定準則見 **§6.2 訂餐記錄確認**，此處僅列速查表。

| 用途 | 方式 |
|------|------|
| 網頁查詢（本人） | `https://app.inventec.com/iServicePWA/RouteMealDt.html?rid=<員工編號>` |
| 訂餐頁（看時段狀態） | `https://app.inventec.com/iServicePWA/RouteBook.html?dt=2026-11-24` |
| 程式化確認（目標餐點） | `uv run archive\verify_1124.py`（tp:0 記錄表 + tp:1 菜單，唯讀） |
| 程式化列出全部訂餐 | `uv run src\scan_booked.py`（tp:0，唯讀） |

資料來源：`doRouteBook { para:"", tp:0 }` → `htm2` ＝「預訂餐點內容」（日期／餐點／取餐）。

按鈕 class 判讀（tp:1 菜單）：

| class | 意義 |
|-------|------|
| `button blue` | 可預訂 |
| `button Gray` + disabled | 該時段未開放／不供應此餐點 |
| `button Black` + disabled | **你已預訂**該時段 |

> ⚠️ **`tp:5 GetRouteQR`（展示授權碼 QR）只是個人帳號的授權條碼，與是否訂餐無關**，
> 不可作為訂餐依據。

### 11.4 關鍵常數（archive\shooter_1124.py）

```python
SHOP = "Route 66自助B(單主)"
SLOT = "12:00"
RID_SENTINEL = 179575
DT_API = "2026/11/24"
DT_URL = "2026-11-24"
BURST_N = 15
BURST_INTERVAL_MS = 200
LEAD_MS = 1000          # 提前 1 秒起跑
T_B_LOGIN = 19:45:00
T_A_BROWSER = 19:50:00
T_FINAL = 19:59:15
T_FIRE = 20:00:00
```

調整目標時，請同步更新 `SKILL.md` 中的 `Prerequisites` 與 `README.md` 中的目標表。

---

## 12. 聯絡與責任歸屬

- **專案負責人**：lead（DSH root agent）
- **執行代理**：Hermes Agent（透過 `SKILL.md` 觸發）
- **憑證擁有者**：本機 Windows 使用者（DPAPI 綁定，目前為 IEC840864）
- **異常回報**：發射失敗時，請附上 `data\logs\shooter_1124.log` 尾段與 `data\results\shooter_1124_result.json`

---

> 本文件為專案單一事實來源（Single Source of Truth）。任何對腳本、環境或操作流程的變更，都應同步更新本 README 與 `SKILL.md`。



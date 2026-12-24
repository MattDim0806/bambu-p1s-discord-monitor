# Bambu P1S Discord Monitor

**繁體中文** | [English](README.en.md)

在區域網路內監看拓竹（Bambu Lab）3D 印表機，把列印狀態、鏡頭截圖與溫度送到你的 Discord 頻道。程式會在本機分析鏡頭畫面，疑似「炒麵」（列印失敗、線材亂纏）時發出警報，並附上暫停按鈕，由你決定要不要暫停。

- **完全在區域網路運作**：直接連線到印表機，不經過拓竹雲端，也不需要拓竹帳號。
- **炒麵偵測在你的電腦上執行**：鏡頭畫面不會上傳到任何 AI 服務，只會傳到你指定的 Discord 頻道。
- **不會自己動手**：程式只會對印表機送出「暫停」與「繼續」，而且只有在你按下按鈕或輸入指令時才會送出。

<p align="center">
  <img src="docs/images/alert.webp" width="640" alt="Discord 上的炒麵警報：顯示列印進度、溫度、分數，以及標出可疑位置的鏡頭畫面，下方有暫停列印與忽略按鈕"><br>
  <em>P1S 列印中實際收到的警報</em>
</p>

> 本專案與拓竹（Bambu Lab）無關，也未經其認可。

---

## 目錄

- [功能介紹](#功能介紹)
- [支援的機型](#支援的機型)
- [運作方式](#運作方式)
- [環境需求](#環境需求)
- [安裝與設定](#安裝與設定)
- [日常使用](#日常使用)
- [開機自動啟動](#開機自動啟動)
- [調整設定](#調整設定)
- [資料與檔案位置](#資料與檔案位置)
- [疑難排解](#疑難排解)
- [限制與注意事項](#限制與注意事項)
- [開發](#開發)
- [來源與授權](#來源與授權)

---

## 功能介紹

### 1. 列印事件通知

列印狀態改變時，機器人會在頻道發一則通知，並附上當下的鏡頭畫面。

| 通知 | 何時發送 | 內容 | 是否提及你 |
|---|---|---|---|
| 🟢 開始列印 | 開始新的列印 | 檔名、預估剩餘時間 | 否 |
| 👀 已接手監控進行中的列印 | 程式啟動時，印表機已經在列印 | 檔名、預估剩餘時間 | 否（若該列印已暫停則會提及） |
| ⏸️ 列印已暫停 | 列印被暫停（不論是誰暫停的） | 進度、層數、溫度 | 是 |
| ▶️ 列印已繼續 | 從暫停恢復 | 進度、層數、溫度 | 否 |
| ✅ 列印完成 | 列印結束 | 總耗時 | 是 |
| ❌ 列印失敗或已取消 | 列印失敗或被取消 | 進度、溫度、錯誤碼 | 是 |
| ❔ 列印已結束，結果不明 | 程式斷線期間列印結束，無法判斷結果 | 檔名 | 是 |

程式短暫斷線後重新連上時，會比對印表機的完整狀態，補發斷線期間錯過的完成或失敗通知。

### 2. 定時截圖與溫度

列印中每隔一段時間（預設 15 分鐘）傳一張鏡頭畫面，附上：

- 列印進度百分比、目前層數 / 總層數
- 預估剩餘時間
- 噴嘴與熱床的目前溫度 / 目標溫度

閒置時不會傳。印表機連線或鏡頭異常時也會暫停傳送，避免傳出過時的資訊。

<p align="center">
  <img src="docs/images/snapshot.webp" width="640" alt="Discord 上的定時截圖：顯示檔名、進度、層數、剩餘時間、噴嘴與熱床溫度，以及鏡頭畫面"><br>
  <em>P1S 列印中的定時截圖</em>
</p>

### 3. 炒麵偵測

- 列印中每 10 秒分析一張鏡頭畫面，使用 [Obico](https://github.com/TheSpaghettiDetective/obico-server) 開源的失敗偵測模型（ONNX 格式）。
- 只用 CPU 執行，不需要顯示卡。
- 不是單張畫面有可疑就警報，而是參考 Obico 的公式，比較短期與長期的平均分數。只有可疑程度持續升高才會發出警報，減少誤報。
- 警報訊息會提及你，列出當時的分數與門檻（例如「分數 0.42（門檻 0.38）」），並附上**標出可疑位置的照片**與兩個按鈕：
  - **暫停列印**：送出暫停指令，並回報印表機是否真的已暫停。
  - **忽略**：接下來 30 分鐘內（可調整）不再為這次列印發警報。
- 沒有按任何按鈕的話，若情況持續，每 10 分鐘會再提醒一次。
- 觸發警報的原始畫面會存在電腦裡（預設保留 14 天），方便日後檢查或調整靈敏度。
- 畫面太暗（例如機箱燈沒開）時會暫停偵測並通知你。

### 4. 遠端暫停與繼續

- 暫停可以用警報上的按鈕，或隨時輸入 `/pause`。
- 繼續請輸入 `/resume`。**會直接送出，不會再次確認**，請先用 `/snapshot` 看過畫面，確定可以安全繼續。只有列印處於暫停時才會送出。
- 只有 `.env` 中列出的 Discord 使用者可以使用，其他人按了會被拒絕。
- 送出後，程式會等印表機回報狀態，再告訴你結果。以暫停為例：

  | 回覆 | 意思 |
  |---|---|
  | ✅ 已暫停列印 | 印表機已確認暫停 |
  | ℹ️ 列印原本就已暫停 | 不需要再暫停 |
  | ⚠️ 暫停未確認，請到印表機上處理 | 指令已送出，但印表機沒有回報已暫停 |
  | ⚠️ 目前無法確認印表機狀態，沒有送出暫停 | 程式與印表機的連線不正常，為了安全沒有送出 |
  | ⚠️ 此警報已過期 | 按鈕屬於已經結束的列印，不會暫停新的列印 |
  | ⚠️ 目前沒有進行中的列印 | 沒有東西可以暫停 |

- 程式重新啟動後，舊警報訊息上的按鈕仍然可以使用。

### 5. 監控自我檢查

監控程式本身出問題時也會通知你：異常時發送「🚨 監控異常」，恢復時發送「✅ 監控已恢復」。

| 狀況 | 何時通知 |
|---|---|
| 與印表機的連線中斷 | 列印中持續超過 2 分鐘 |
| 已連線，但超過 60 秒沒有收到任何狀態回報 | 再持續 2 分鐘後 |
| 鏡頭沒有畫面 | 列印中持續超過 2 分鐘 |
| 存取碼錯誤 | 立即 |
| 炒麵偵測無法執行或模型未安裝 | 立即 |
| 畫面太暗，偵測暫停 | 立即 |

閒置時的斷線（例如晚上關掉印表機）不會通知，以免洗版。新的列印開始時，若仍有尚未恢復的異常，會再通知一次。

### 6. Discord 指令

| 指令 | 功能 |
|---|---|
| `/status` | 目前狀態、進度、溫度，以及各項監控是否正常 |
| `/snapshot` | 立即傳一張鏡頭畫面 |
| `/pause` | 暫停目前的列印 |
| `/resume` | 繼續已暫停的列印 |
| `/interval 分鐘` | 調整列印中傳送截圖的間隔（1～240 分鐘） |
| `/settings` | 查看所有設定的目前值與可調範圍 |
| `/set 項目 數值` | 修改一項設定，例如警報分數門檻 |
| `/language` | 切換機器人的語言：繁體中文或 English |

用指令修改的設定會立即生效，並寫回 `config.toml`，重新啟動後仍然保留。IP、存取碼與 token 不能從 Discord 查看或修改。

所有指令都只有 `.env` 中列出的使用者可以使用，其他人會收到只有自己看得到的拒絕訊息。

### 7. 安全與隱私

- 存取碼與 Discord token 只存在本機的 `.env` 檔，不會出現在記錄檔、錯誤訊息或 Git 裡。
- 與印表機的連線使用 TLS，並用拓竹的 CA 憑證與印表機序號**驗證印表機身分**，不會關閉憑證驗證。
- 對外連線只有 Discord，以及第一次安裝模型時從 GitHub 下載模型檔（下載後會核對 SHA-256）。
- 鏡頭可能拍到機門外的房間，建議使用只有你看得到的私人頻道。

---

## 支援的機型

各機型都使用相同的 MQTT 協定回報狀態，但**鏡頭的傳送方式不同**。這個程式目前只支援 A1 與 P1 系列使用的鏡頭協定（TLS 6000 埠，逐張傳送 JPEG）。

| 機型 | 狀態通知與暫停 | 截圖與炒麵偵測 | 備註 |
|---|---|---|---|
| **P1S** | ✅ 支援 | ✅ 支援 | 開發與測試使用的機型 |
| P1P | 應可使用 | 應可使用 | 未實機測試 |
| A1、A1 mini | 應可使用 | 應可使用 | 未實機測試 |
| X1 系列、P2S | 應可使用 | ❌ 不支援 | 鏡頭使用 RTSPS（322 埠），需要另外實作 |
| H2D、H2S | 應可使用 | ❌ 不支援 | 同上，且 RTSPS 預設為關閉 |
| X2D | 未知 | 未知 | 尚無資料 |

「應可使用」是依據協定文件推測，沒有實機驗證。如果你用其他機型測試過，歡迎開 Issue 回報結果。

---

## 運作方式

```
                 區域網路
 ┌────────────┐  MQTT (TLS 8883)：狀態、溫度、暫停/繼續 ┌───────────────────┐
 │  拓竹印表機  │ ◀────────────────────────────────────▶ │                   │
 │            │  鏡頭 (TLS 6000)：JPEG 畫面               │  你的 Windows 電腦  │
 │            │ ─────────────────────────────────────▶ │  （本程式）          │
 └────────────┘                                        │  ・事件判斷         │
                                                       │  ・炒麵偵測（CPU）   │
                                                       └─────────┬─────────┘
                                                                 │ 網際網路
                                                                 ▼
                                                       ┌───────────────────┐
                                                       │  你的 Discord 頻道  │
                                                       └───────────────────┘
```

程式必須在一台**能透過網路連到印表機、而且列印時保持開機**的電腦上執行。

### 人不在家，或不在同一個區域網路，可以用嗎？

**人在外面沒問題。** 只有執行程式的那台電腦需要連得到印表機。你可以在任何地方用手機上的 Discord 收通知、下指令。

**執行程式的電腦和印表機不在同一個網路時**，需要用 WireGuard 或 Tailscale 這類 VPN，讓電腦連得到印表機 IP 的 8883 與 6000 埠。原理上可行，但尚未實測。**請不要把印表機的連接埠直接開放到網際網路。**

**不支援完全只靠拓竹雲端、沒有任何區域網路連線的用法。** 雲端的鏡頭畫面使用沒有公開文件的私有協定，因此無法截圖，也無法做炒麵偵測。

---

## 環境需求

| 項目 | 需求 |
|---|---|
| 作業系統 | **Windows 10 / 11**（列印中防止睡眠與自動啟動腳本使用 Windows 功能，目前不支援 macOS / Linux） |
| Python | **3.12 以上** |
| 硬碟空間 | 約 1 GB（Python 套件約數百 MB，偵測模型約 202 MB） |
| 網路 | 電腦與印表機在同一個區域網路，電腦可以連上 Discord |
| 印表機 | 已連上 Wi-Fi，可以在螢幕上查看 IP 與存取碼 |
| Discord | 一個你有「管理伺服器」權限的伺服器（可以自己建一個） |

---

## 安裝與設定

以下步驟都在 **PowerShell** 中執行。

### 步驟 1：安裝 Python 與 Git

如果還沒安裝，可以用 Windows 內建的 winget：

```powershell
winget install Python.Python.3.12
```

```powershell
winget install Git.Git
```

或到 [python.org](https://www.python.org/downloads/) 下載安裝程式，安裝時記得勾選 **Add python.exe to PATH**。

安裝後**關閉並重新開啟 PowerShell**，確認版本：

```powershell
python --version
```

應顯示 `Python 3.12` 或更新的版本。

### 步驟 2：下載專案

```powershell
git clone https://github.com/MattDim0806/bambu-p1s-discord-monitor.git
```

```powershell
cd bambu-p1s-discord-monitor
```

不想安裝 Git 的話，也可以在 GitHub 頁面按 **Code → Download ZIP**，解壓縮後用 `cd` 進入該資料夾。

### 步驟 3：建立虛擬環境並安裝套件

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -e .
```

```powershell
Copy-Item .env.example .env
```

之後所有指令都用 `.venv\Scripts\python` 執行，不需要「啟用」虛擬環境。

`.env` 會存放密碼性質的資料。它已經被 `.gitignore` 排除，不會被提交到 Git。請不要把內容分享或貼到任何地方。

### 步驟 4：填寫印表機資料

用記事本或任何文字編輯器打開 `.env`，填入下面三項：

| 欄位 | 在哪裡找 | 範例格式 |
|---|---|---|
| `PRINTER_IP` | 印表機螢幕 → 設定 → 網路（WLAN） | `192.168.1.50` |
| `PRINTER_ACCESS_CODE` | 同一頁的「存取碼」（Access Code） | 8 個字元 |
| `PRINTER_SERIAL` | 印表機螢幕 → 設定 → 裝置，或 Bambu Studio 的裝置頁 | 15 個字元左右的英數字 |

建議在路由器幫印表機設定固定 IP，否則 IP 變了程式就連不上。

填完可以先測試印表機與鏡頭（Discord 還沒設定沒關係）：

```powershell
.venv\Scripts\python -m p1s_monitor check
```

「印表機狀態」與「鏡頭」兩項應顯示 `[通過]`，鏡頭畫面會存到 `data\check.jpg`。

### 步驟 5：建立 Discord 機器人

1. 到 [Discord Developer Portal](https://discord.com/developers/applications)，按右上角 **New Application**，取一個名字（例如 `Printer Bot`）。
2. 左側選單點 **Bot**：
   - 按 **Reset Token** → 確認 → **Copy**，貼到 `.env` 的 `DISCORD_TOKEN=` 後面。
   - token 大約 70 個字元，中間有兩個點（`.`）。**只會顯示這一次**，沒複製到就再按一次 Reset Token。
   - 這個頁面上的 Privileged Gateway Intents **都不需要開啟**。
3. 左側選單點 **OAuth2 → URL Generator**：
   - Scopes 勾選 **`bot`** 與 **`applications.commands`**。
   - Bot Permissions 勾選 **View Channels**、**Send Messages**、**Attach Files**。
4. 複製頁面最下方產生的網址，用瀏覽器打開，選擇你的伺服器並按「授權」。

> ⚠️ **常見錯誤**：General Information 頁的 Application ID、Public Key，以及 OAuth2 頁的 Client Secret **都不是** token。token 只在 **Bot** 頁取得。

### 步驟 6：建立頻道並取得 ID

1. 建議在伺服器中建立一個**私人頻道**（例如 `#printer`），因為鏡頭可能拍到你的房間。
2. 私人頻道需要把機器人加進去：頻道設定 → **權限** → **新增成員或身分組** → 選擇機器人 → 允許 **檢視頻道**、**傳送訊息**、**附加檔案** → 儲存。
3. 開啟 Discord 的開發者模式：**使用者設定 → 進階 → 開發者模式**。這只會讓右鍵選單多出「複製 ID」。
4. 在頻道上按右鍵 → **複製頻道 ID**，貼到 `.env` 的 `DISCORD_CHANNEL_ID`。
5. 在自己的名字上按右鍵 → **複製使用者 ID**，貼到 `.env` 的 `DISCORD_ALLOWED_USER_IDS`。
   - 多人使用時以逗號分隔，例如 `111111111111111111,222222222222222222`。
   - **第一位**是警報時會被提及的人。
   - 只有列在這裡的人可以使用指令與按鈕。

頻道 ID 與使用者 ID 都是 17～20 位的純數字。

### 步驟 7：下載炒麵偵測模型

```powershell
.venv\Scripts\python -m p1s_monitor install-model
```

程式會顯示來源網址與檔案大小（約 202 MB），輸入 `y` 才會下載。下載完成後會核對 SHA-256，不符就會刪除並回報錯誤。

不想使用炒麵偵測的話可以跳過這一步，其他功能照常運作。但每次啟動時頻道會收到「炒麵偵測未啟用」的通知，`/status` 也會顯示這一項。

### 步驟 8：最後檢查

```powershell
.venv\Scripts\python -m p1s_monitor check
```

四項都應該顯示 `[通過]`：

```
[通過] 印表機狀態：IDLE，進度 0%，噴嘴 23/0°C，熱床 20/0°C
[通過] 鏡頭：已存到 ...\data\check.jpg（105 KB）
[通過] 炒麵偵測模型：可以載入
[通過] Discord：已登入，可看到頻道 #printer
```

`check` 只會讀取資料，不會控制印表機。有任何一項失敗，請看[疑難排解](#疑難排解)。

### 步驟 9：開始監控

```powershell
.venv\Scripts\python -m p1s_monitor run
```

到 Discord 頻道輸入 `/status` 試試看。第一次啟動時，斜線指令可能要等一兩分鐘才會出現在選單中，也可以按 `Ctrl+R` 重新整理 Discord。

在 PowerShell 視窗按 `Ctrl+C` 可停止監控。

---

## 日常使用

| 指令 | 功能 |
|---|---|
| `.venv\Scripts\python -m p1s_monitor run` | 開始監控，按 `Ctrl+C` 停止 |
| `.venv\Scripts\python -m p1s_monitor check` | 測試各項連線，只讀取，不控制印表機 |
| `.venv\Scripts\python -m p1s_monitor install-model` | 下載或重新下載炒麵偵測模型 |
| `.venv\Scripts\python -m p1s_monitor detect 照片.jpg` | 用一張照片測試炒麵偵測，結果會標示在 `data\detect_照片.jpg` |

同一時間只能執行一個監控程式。重複啟動時，第二個會直接結束，不會重複發通知。

**建議的使用習慣：**

- 列印時開著機箱燈，畫面太暗會無法偵測。
- 列印開始後的前 30 張畫面（約 5 分鐘）不會發炒麵警報，第一層請自己確認。
- 收到警報時，先看照片再決定要不要暫停。

---

## 開機自動啟動

讓程式在你登入 Windows 時自動在背景執行（沒有視窗）。先加上 `-WhatIf` 預覽會建立什麼：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 -WhatIf
```

確認沒問題後正式安裝：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

取消自動啟動：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
```

背景執行時沒有視窗，所有訊息都寫在 `data\logs\monitor.log`。取消自動啟動不會停止正在執行的程式，需要的話請到工作管理員結束 `pythonw.exe`，或登出再登入。

---

## 調整設定

有幾種方式：

- **在 Discord 用 `/set`**：立即生效，並寫回 `config.toml`。
- **語言用 `/language` 切換**：通知、按鈕、回覆與指令說明都會改變。已經送出的訊息不會變。命令列與記錄檔目前只有繁體中文。
- **直接編輯 `config.toml`**：沒有這個檔案時，先執行 `Copy-Item config.example.toml config.toml`。存檔後重新啟動程式才會生效。如果還沒重新啟動就用了 `/set`，檔案裡的其他修改也會一起生效。

| 設定 | Discord 中的名稱 | 預設值 | Discord 可調範圍 | 說明 |
|---|---|---|---|---|
| `snapshot_interval_min` | 截圖間隔 | `15` | 1～240 | 列印中每隔幾分鐘傳一張截圖 |
| `alarm_threshold` | 警報分數門檻 | `0.38` | 0.2～0.75 | 分數達到這個值才可能發出炒麵警報。誤報太多時調高（例如 `0.45`），漏報時調低 |
| `sensitivity` | 偵測靈敏度 | `1.0` | 0.1～3 | 分數會乘上這個數字，越大越敏感。通常只要調整分數門檻就好 |
| `realert_min` | 警報再提醒間隔 | `10` | 1～240 | 警報沒有回應時，隔幾分鐘再提醒 |
| `ignore_min` | 忽略後安靜時間 | `30` | 1～1440 | 按下「忽略」後安靜幾分鐘 |
| `retention_days` | 警報圖片保留 | `14` | 1～365（整數） | 警報圖片保留幾天，超過的會自動刪除 |
| `dark_threshold` | 畫面過暗門檻 | `25` | 1～100 | 畫面平均亮度（0～255）低於此值時視為過暗 |
| `language` | 用 `/language` 切換 | `"zh-TW"` | `"zh-TW"`、`"en"` | 機器人在 Discord 使用的語言 |

沒有 `config.toml` 時會使用預設值，第一次在 Discord 修改設定時會自動建立。這個檔案只留在你的電腦，不會進入 Git，更新程式也不會動到它。

### 更新程式

```powershell
git pull
```

```powershell
.venv\Scripts\python -m pip install -e .
```

更新後請重新啟動程式。

如果 `git pull` 顯示 `config.toml` 的修改會被覆蓋，表示你裝的是這個檔案還在 Git 裡的早期版本。只需要處理這一次，先把設定搬開，更新後再搬回來：

```powershell
Copy-Item config.toml config.backup.toml
git checkout -- config.toml
git pull
Move-Item -Force config.backup.toml config.toml
```

---

## 資料與檔案位置

| 路徑 | 內容 |
|---|---|
| `.env` | 印表機與 Discord 的機密資料 |
| `config.toml` | 你的設定，沒有時使用預設值 |
| `config.example.toml` | 預設設定的範例 |
| `data\logs\monitor.log` | 執行記錄（自動輪替，最多保留約 20 MB） |
| `data\alerts\` | 觸發警報的原始畫面，檔名最後的數字是當時的分數 |
| `data\models\failure.onnx` | 炒麵偵測模型 |
| `data\check.jpg` | `check` 最後一次擷取的鏡頭畫面 |

`.env`、`config.toml` 與 `data\` 都不會被提交到 Git。

---

## 疑難排解

| 狀況 | 可能原因與處理 |
|---|---|
| `check` 顯示印表機連線失敗 | 確認 IP 正確、印表機已開機，電腦與印表機在同一個網段。存取碼若曾在印表機上重新產生，請更新 `.env` |
| 顯示憑證或序號驗證失敗 | `PRINTER_SERIAL` 填錯，或該 IP 不是你的印表機。程式不會關閉憑證驗證 |
| 鏡頭失敗，但印表機狀態通過 | 確認機型支援（見[支援的機型](#支援的機型)），並重新啟動印表機後再試 |
| Discord 登入失敗 | `DISCORD_TOKEN` 填錯。正確的 token 約 70 個字元、中間有兩個點，只能在 **Bot** 頁取得 |
| Discord「看不到頻道」 | 機器人還沒加入伺服器（重做步驟 5 的第 3～4 點），或私人頻道沒有給機器人權限（步驟 6 的第 2 點），或頻道 ID 複製錯 |
| 斜線指令沒有出現 | 等一兩分鐘，或按 `Ctrl+R` 重新整理 Discord。邀請時要勾選 `applications.commands` |
| 按了按鈕沒反應或被拒絕 | 你的使用者 ID 不在 `DISCORD_ALLOWED_USER_IDS` 裡 |
| 一直顯示畫面過暗 | 打開機箱燈，或調低 `dark_threshold` |
| 誤報太多 / 漏報 | 用 `/set` 調整「警報分數門檻」，並到 `data\alerts\` 查看觸發警報的畫面 |
| 暫停顯示「未確認」 | 請直接到印表機上處理。部分韌體需要在印表機上開啟開發者模式才接受區域網路的控制指令，但開啟後無法使用拓竹雲端與手機 App，請自行評估 |
| 背景執行時不知道發生什麼事 | 看 `data\logs\monitor.log` |

---

## 限制與注意事項

- **炒麵偵測會有誤報與漏報**，不能取代人看顧，也不會自動暫停。
- 以下功能還沒有在實機上完整確認：辨識真正的炒麵、`/resume`、斷線與恢復通知、開機自動啟動。建議先用不重要的列印試用。
- 每次列印開始後的前 30 張畫面（約 5 分鐘）不會發炒麵警報。
- 電腦關機、睡眠或網路中斷時無法通知。列印中程式會防止 Windows 自動睡眠，但無法阻止手動睡眠或關機。
- 閒置時印表機離線不會通知，只有列印中斷線超過 2 分鐘才會通知。
- 部分韌體不回報列印開始時間。這種情況下，程式關閉期間若重印同一個檔案，可能會被視為同一次列印。
- P1 系列鏡頭每秒約只有 0.5～1 張畫面，這是印表機本身的限制。對每 10 秒分析一次的炒麵偵測沒有影響。

---

## 開發

安裝開發用套件並執行測試：

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
```

```powershell
.venv\Scripts\python -m pytest -q
```

測試不需要真的印表機或 Discord。印表機與鏡頭用本機的假伺服器（含自簽 TLS 憑證）模擬。

| 模組 | 負責 |
|---|---|
| `printer.py`、`state.py` | MQTT 連線、合併印表機回報的差異欄位、送出暫停與繼續 |
| `camera.py`、`tls.py` | 鏡頭串流與 TLS 憑證驗證 |
| `events.py` | 從狀態變化判斷開始、暫停、完成、失敗等事件 |
| `detector.py`、`alarm.py` | 炒麵偵測模型與警報公式 |
| `health.py` | 監控本身的異常判斷 |
| `control.py` | 暫停、繼續與結果確認 |
| `config.py` | 讀取設定，以及從 Discord 修改設定 |
| `i18n.py` | 英文翻譯與語言切換 |
| `bot.py`、`messages.py` | Discord 機器人、指令、按鈕與通知內容 |
| `app.py` | 組裝各部分、背景工作與記錄 |
| `check.py` | `check` 指令 |

設計文件在 `docs/superpowers/specs/`。

---

## 來源與授權

- 炒麵偵測模型、警報公式與參數來自 [Obico Server](https://github.com/TheSpaghettiDetective/obico-server)（AGPL-3.0）。模型檔不包含在這個 repo 中，會在執行 `install-model` 時從 Obico 的 GitHub Releases 下載。
- 印表機區域網路協定的說明與拓竹 CA 憑證來自 [OpenBambuAPI](https://github.com/Doridian/OpenBambuAPI)。
- 本專案以 [GNU Affero General Public License v3.0](LICENSE) 授權。

Bambu Lab 與拓竹是其所有者的商標。本專案為非官方的社群作品。

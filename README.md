# P1S Discord 監控機器人

在區域網路內監看 Bambu Lab P1S，將列印狀態、截圖與溫度送到 Discord；疑似炒麵時發出警報，由你按按鈕決定是否暫停。

## 安裝

需要 Windows 與 Python 3.12，在專案資料夾執行：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .
Copy-Item .env.example .env
```

接著用文字編輯器填寫 `.env`。這個檔案含有密碼性質的資料，不要分享或貼到任何地方。

## 印表機設定

- `PRINTER_IP`、`PRINTER_ACCESS_CODE`：印表機螢幕的網路（WLAN）設定頁。
- `PRINTER_SERIAL`：印表機螢幕的裝置資訊頁，或 Bambu Studio 的裝置頁。
- 建議在路由器固定印表機的 IP。

## 建立 Discord 機器人

1. 到 [Discord Developer Portal](https://discord.com/developers/applications) 按 **New Application**，取個名字。
2. 在 **Bot** 頁按 **Reset Token**，把 token 填入 `.env` 的 `DISCORD_TOKEN`。不需要開啟任何 Privileged Intents。
3. 在 **OAuth2 → URL Generator** 勾選 `bot` 與 `applications.commands`；權限勾選 **View Channels**、**Send Messages**、**Attach Files**。
4. 打開產生的網址，把機器人加入你的伺服器。
5. 在 Discord 的 **使用者設定 → 進階** 開啟 **開發者模式**，再以右鍵複製 ID：
   - 在頻道上按右鍵複製，填入 `DISCORD_CHANNEL_ID`。
   - 在自己的名字上按右鍵複製，填入 `DISCORD_ALLOWED_USER_IDS`。多人以逗號分隔，第一位是警報時會被提及的人。

鏡頭可能拍到門外的房間，建議使用私人頻道。

## 使用

| 指令 | 功能 |
|---|---|
| `.venv\Scripts\python -m p1s_monitor check` | 測試各項連線，只讀取，不控制印表機 |
| `.venv\Scripts\python -m p1s_monitor install-model` | 下載炒麵偵測模型（約 202 MB） |
| `.venv\Scripts\python -m p1s_monitor detect 照片.jpg` | 用一張照片測試炒麵偵測 |
| `.venv\Scripts\python -m p1s_monitor run` | 開始監控，按 `Ctrl+C` 停止 |

Discord 指令：`/status` 查看狀態、`/snapshot` 立即截圖、`/pause` 暫停列印。

要在登入 Windows 時自動啟動（加上 `-WhatIf` 可先預覽）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

取消自動啟動：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
```

## 調整

編輯 `config.toml` 後重新啟動。誤報太多時調低 `sensitivity`（例如 0.8），漏報時調高（例如 1.2）。觸發警報的原圖存在 `data/alerts`，檔名最後的數字是分數。執行記錄在 `data/logs`。

## 限制

- 每次列印開始分析後的前 30 張（約 5 分鐘）不會發炒麵警報，第一層請自己看。
- 偵測會有誤報與漏報，不能取代人看顧，也不會自動暫停。
- 畫面過暗時偵測會暫停並通知，列印時請開著機箱燈。
- 電腦關機、睡眠或網路中斷時無法通知。列印中程式會阻止自動睡眠，但擋不住手動睡眠。
- 按暫停後顯示「暫停未確認」時，請先到印表機處理。可能需要在印表機開啟開發者模式，開啟後無法使用 Bambu 雲端與手機 App。
- 你的韌體若不回報開始時間，程式關閉期間若同一個檔案重印，會被視為同一次列印。

## 來源與授權

炒麵偵測模型、警報公式與參數來自 [Obico 伺服器](https://github.com/TheSpaghettiDetective/obico-server)（AGPL-3.0）。印表機協定與 CA 憑證來自 [OpenBambuAPI](https://github.com/Doridian/OpenBambuAPI)。本專案供個人使用；若要公開程式或提供他人使用，請先確認 AGPL-3.0 的義務。

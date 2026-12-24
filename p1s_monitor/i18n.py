"""機器人在 Discord 使用的語言。

程式中的文字以繁體中文撰寫，並直接當成翻譯的索引：tr("已暫停列印")。
"""

from __future__ import annotations

DEFAULT_LANGUAGE = "zh-TW"
LANGUAGES = {"zh-TW": "繁體中文", "en": "English"}

ENGLISH = {
    # 列印事件與狀態
    "🟢 **開始列印**": "🟢 **Print started**",
    "👀 **已接手監控進行中的列印**": "👀 **Now monitoring a print already in progress**",
    "👀 **已接手監控，列印目前已暫停**": "👀 **Now monitoring a print that is currently paused**",
    "⏸️ **列印已暫停**": "⏸️ **Print paused**",
    "▶️ **列印已繼續**": "▶️ **Print resumed**",
    "✅ **列印完成**": "✅ **Print finished**",
    "❌ **列印失敗或已取消**": "❌ **Print failed or cancelled**",
    "❔ **列印已結束，結果不明**": "❔ **Print ended, result unknown**",
    "閒置": "Idle",
    "準備中": "Preparing",
    "切片中": "Slicing",
    "列印中": "Printing",
    "已暫停": "Paused",
    "已完成": "Finished",
    "失敗或已取消": "Failed or cancelled",
    "未命名": "Untitled",
    "{hours} 小時 {minutes} 分": "{hours} h {minutes} min",
    "{minutes} 分": "{minutes} min",
    "{percent}% ・ 第 {layer}/{total} 層": "{percent}% · Layer {layer}/{total}",
    "{progress} ・ 剩餘 {left}": "{progress} · {left} left",
    "{name} ・ {progress}": "{name} · {progress}",
    "噴嘴 {nozzle:.0f}/{nozzle_target:.0f}°C ・ 熱床 {bed:.0f}/{bed_target:.0f}°C": (
        "Nozzle {nozzle:.0f}/{nozzle_target:.0f}°C · Bed {bed:.0f}/{bed_target:.0f}°C"
    ),
    "預估剩餘 {left}": "Estimated time left: {left}",
    "監控時間 {time}": "Monitored for {time}",
    "總耗時 {time}": "Total time: {time}",
    "錯誤碼 {code:08X}": "Error code {code:08X}",
    "目前無法取得畫面": "No camera image available",
    "⚠️ 非即時畫面，拍攝於 {time}": "⚠️ Not a live image, taken at {time}",
    "📷 目前畫面": "📷 Current image",
    "尚未收到印表機狀態": "No status received from the printer yet",
    "⚠️ 以上是最後收到的狀態，可能已過時": "⚠️ This is the last known status and may be out of date",
    "（延遲送達，發生於 {time}）": "(Delivered late, happened at {time})",
    # 炒麵警報
    "⚠️ **疑似炒麵**": "⚠️ **Possible spaghetti**",
    "分數 {score:.2f}（門檻 {threshold:g}）": "Score {score:.2f} (threshold {threshold:g})",
    "暫停列印": "Pause print",
    "忽略": "Ignore",
    "🔕 已忽略，暫時不再提醒這次列印的炒麵警報": "🔕 Ignored. Spaghetti alerts for this print are silenced for now",
    # 監控異常
    "✅ **監控已恢復**：{component}": "✅ **Monitoring recovered**: {component}",
    "🚨 **監控異常**：{component}": "🚨 **Monitoring problem**: {component}",
    "{name}：{state}": "{name}: {state}",
    "印表機連線": "Printer connection",
    "鏡頭": "Camera",
    "炒麵偵測": "Spaghetti detection",
    "畫面亮度": "Image brightness",
    "正常": "OK",
    "尚未連線": "Not connected yet",
    "尚未收到畫面": "No image received yet",
    "沒有收到畫面": "No image received",
    "連線中斷": "Disconnected",
    "存取碼錯誤，請更新 .env 後重新啟動": "Wrong access code. Update .env and restart the program",
    "已連線，等待印表機回報狀態": "Connected, waiting for the printer to report its status",
    "已連線，但沒有收到狀態": "Connected, but no status received",
    "畫面過暗，炒麵偵測暫停": "The image is too dark, so spaghetti detection has stopped",
    "炒麵偵測已停止：{error}": "Spaghetti detection has stopped: {error}",
    "炒麵偵測未啟用，請執行 python -m p1s_monitor install-model": (
        "Spaghetti detection is not enabled. Run python -m p1s_monitor install-model"
    ),
    # 暫停與繼續
    "已暫停列印": "Print paused",
    "列印原本就已暫停": "The print was already paused",
    "暫停未確認，請到印表機上處理": "Pause not confirmed. Please check the printer",
    "此警報已過期": "This alert has expired",
    "目前沒有進行中的列印": "There is no print in progress",
    "目前無法確認印表機狀態，沒有送出暫停，請到印表機上處理": (
        "The printer's status cannot be verified, so no pause was sent. Please check the printer"
    ),
    "已繼續列印": "Print resumed",
    "列印目前沒有暫停": "The print is not paused",
    "已送出繼續，但印表機沒有確認，請到印表機上查看": (
        "Resume was sent, but the printer has not confirmed it. Please check the printer"
    ),
    "目前無法確認印表機狀態，沒有送出繼續，請到印表機上處理": (
        "The printer's status cannot be verified, so no resume was sent. Please check the printer"
    ),
    # 設定
    "⚙️ **目前設定**": "⚙️ **Current settings**",
    "{label}：**{value}**（{low:g}～{high:g}）": "{label}: **{value}** ({low:g}–{high:g})",
    "語言：**{language}**": "Language: **{language}**",
    "用 `/set` 或 `/language` 修改，立即生效。": (
        "Use `/set` or `/language` to make changes. They take effect immediately."
    ),
    "截圖間隔": "Snapshot interval",
    "警報分數門檻": "Alert threshold",
    "偵測靈敏度": "Detection sensitivity",
    "警報再提醒間隔": "Alert reminder interval",
    "忽略後安靜時間": "Silence after Ignore",
    "警報圖片保留": "Alert image retention",
    "畫面過暗門檻": "Dark image threshold",
    "分鐘": "min",
    "天": "days",
    "✅ {label}已改為 **{value}**": "✅ {label} changed to **{value}**",
    "✅ 語言已改為 **{language}**。指令說明若沒有更新，請按 Ctrl+R 重新整理 Discord。": (
        "✅ Language changed to **{language}**. If the command descriptions have not changed, "
        "press Ctrl+R to reload Discord."
    ),
    "⚠️ 沒有變更設定：{reason}": "⚠️ Settings not changed: {reason}",
    "不認得的設定：{key}": "Unknown setting: {key}",
    "不支援的語言：{code}": "Unsupported language: {code}",
    "{label}必須介於 {low:g}～{high:g}": "{label} must be between {low:g} and {high:g}",
    "{label}必須是整數": "{label} must be a whole number",
    "無法修改 config.toml，請直接編輯檔案": "config.toml could not be changed. Please edit the file yourself",
    "config.toml 不是 UTF-8 編碼": "config.toml is not saved as UTF-8",
    "無法寫入 config.toml：{reason}": "Could not write config.toml: {reason}",
    "config.toml 格式錯誤：{reason}": "config.toml is not valid: {reason}",
    "config.toml 有不認得的設定：{key}": "config.toml contains an unknown setting: {key}",
    "config.toml 的 {key} 必須是大於 0 的整數": "{key} in config.toml must be a whole number greater than 0",
    "config.toml 的 {key} 必須是大於 0 的數字": "{key} in config.toml must be a number greater than 0",
    "config.toml 的 language 必須是 {codes}": "language in config.toml must be one of: {codes}",
    # 指令
    "你沒有使用這個機器人的權限": "You are not allowed to use this bot",
    "查看列印狀態、溫度與監控是否正常": "Show print status, temperatures and monitoring health",
    "立即傳送鏡頭畫面": "Post a camera image now",
    "暫停目前的列印": "Pause the current print",
    "繼續已暫停的列印": "Resume a paused print (sent immediately)",
    "調整列印中傳送截圖的間隔": "Change how often snapshots are posted while printing",
    "每隔幾分鐘傳送一次（1～240）": "Minutes between snapshots (1–240)",
    "查看所有設定的目前值": "Show the current value of every setting",
    "修改一項設定，立即生效": "Change one setting, effective immediately",
    "項目": "setting",
    "數值": "value",
    "要修改的設定": "The setting to change",
    "新的數值，可用範圍請看 /settings": "The new value. See /settings for the allowed range",
}

_language = DEFAULT_LANGUAGE


def set_language(code: str) -> None:
    global _language
    if code not in LANGUAGES:
        raise ValueError(code)
    _language = code


def tr(text: str, **values: object) -> str:
    """翻成目前的語言並填入數值；沒有翻譯的文字照原樣傳回。"""
    if _language == "en":
        text = ENGLISH.get(text, text)
    return text.format(**values) if values else text

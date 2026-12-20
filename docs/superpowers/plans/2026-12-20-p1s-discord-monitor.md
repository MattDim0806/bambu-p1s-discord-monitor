# P1S Discord 監控機器人 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在區域網路內監看 P1S，把列印事件、截圖、溫度和疑似炒麵警報送到 Discord，並能由使用者按鈕暫停。

**Architecture:** 單一 Python 程序。MQTT 與鏡頭各用一條背景執行緒，Discord 與排程在 asyncio 主迴圈，模型分析用 `asyncio.to_thread`。事件、警報、健康狀態等判斷都是不碰網路的純邏輯，時間由外部傳入以便測試。

**Tech Stack:** Python 3.12、paho-mqtt 2.x、discord.py 2.7.x、onnxruntime、opencv-python-headless 4.x、numpy、python-dotenv；測試用 pytest、pytest-asyncio、cryptography。

**Spec:** [2026-12-20-p1s-discord-monitor-design.md](../specs/2026-12-20-p1s-discord-monitor-design.md)

## Global Constraints

- Python 3.12；虛擬環境在 `.venv`，指令一律用 `.venv/Scripts/python`。
- 相依版本：`paho-mqtt>=2.1,<3`、`discord.py>=2.7,<3`、`onnxruntime>=1.20,<2`、`opencv-python-headless>=4.10,<5`、`numpy>=2,<3`、`python-dotenv>=1,<2`。
- 使用者看到的文字一律繁體中文。
- 不自動暫停或停止列印；程式中唯一會改變印表機動作的指令是 `print.pause`。
- 存取碼與 Discord token 只存在 `.env`，不得出現在記錄檔、`repr`、錯誤訊息或 Git。
- 不得關閉 TLS 憑證驗證。實機驗證失敗時停下來回報。
- 完整狀態（`pushall`）要求間隔至少 300 秒。
- 截圖超過 30 秒須標明拍攝時間。
- 自動測試不得連線到印表機、Discord 或網際網路。
- Git 只在本機提交，不推送；提交訊息不加署名行。

## Review Focus

1. 同時啟動兩份（自動啟動加手動執行）：第二份應說明已在執行並結束，不重複通知。→ Task 10
2. 登入 Windows 時網路還沒連上：程式應持續重試，不應結束。→ Task 10
3. 連按兩次暫停，或按鈕與 `/pause` 同時使用：只送出一次暫停指令，兩邊都得到結果。→ Task 8
4. 檔名為空、極長，或含 Markdown 與 `@everyone`：訊息仍能送出，且不會提及其他人。→ Task 7
5. 斷電造成狀態檔損壞：程式應能啟動，保留壞檔並改用預設狀態。→ Task 6

## 檔案結構

| 檔案 | 職責 |
|---|---|
| `p1s_monitor/config.py` | 讀取與檢查設定 |
| `p1s_monitor/state.py` | 合併 MQTT 回報，產生 `PrinterStatus` |
| `p1s_monitor/tls.py`、`bambu_ca.pem` | 驗證 Bambu 憑證與序號 |
| `p1s_monitor/printer.py` | MQTT 連線與暫停指令 |
| `p1s_monitor/camera.py` | 鏡頭協定與最新畫面 |
| `p1s_monitor/events.py` | 判斷列印事件與列印編號 |
| `p1s_monitor/alarm.py` | 炒麵分數累積與提醒間隔 |
| `p1s_monitor/detector.py` | 模型下載、推論、畫框、暗度判斷 |
| `p1s_monitor/store.py` | 狀態檔與警報圖片保存 |
| `p1s_monitor/messages.py` | 將事件轉成通知內容 |
| `p1s_monitor/control.py` | 暫停流程與確認 |
| `p1s_monitor/health.py` | 監控異常與恢復判斷 |
| `p1s_monitor/bot.py` | Discord 收發、按鈕、指令 |
| `p1s_monitor/app.py`、`__main__.py` | 組裝、排程、命令列 |
| `scripts/install_autostart.ps1` | Windows 登入自動啟動 |

---

### Task 1: 專案骨架與設定

**Files:** Create `pyproject.toml`、`.gitignore`、`.env.example`、`config.toml`、`p1s_monitor/__init__.py`、`p1s_monitor/config.py`；Test `tests/test_config.py`

**Interfaces — Produces:**
```python
class ConfigError(Exception): ...
@dataclass(frozen=True)
class Secrets:   # access_code 與 discord_token 用 field(repr=False)
    printer_ip: str; printer_serial: str; access_code: str
    discord_token: str; channel_id: int; allowed_user_ids: tuple[int, ...]
@dataclass(frozen=True)
class Settings:
    snapshot_interval_min: float = 15; sensitivity: float = 1.0
    realert_min: float = 10; ignore_min: float = 30
    retention_days: int = 14; dark_threshold: float = 25
@dataclass(frozen=True)
class Config: secrets: Secrets; settings: Settings; data_dir: Path
def load_config(root: Path, require_discord: bool = True) -> Config
```
`.env` 的鍵：`PRINTER_IP`、`PRINTER_SERIAL`、`PRINTER_ACCESS_CODE`、`DISCORD_TOKEN`、`DISCORD_CHANNEL_ID`、`DISCORD_ALLOWED_USER_IDS`（逗號分隔，第一位是被提及的人）。`data_dir` 為 `root/"data"`。

- [ ] **Step 1:** `git init`；`.gitignore` 排除 `.env`、`.venv/`、`data/`、`__pycache__/`、`.pytest_cache/`。建立 `.venv` 並安裝相依套件與開發套件（`pip install -e .[dev]`）。
- [ ] **Step 2: 寫失敗測試**（以 `tmp_path` 建立 `.env` 與 `config.toml`）
  - `test_loads_values`：ID `"1,2"` 變成 `(1, 2)`；沒有 `config.toml` 時 `settings == Settings()`。
  - `test_lists_every_missing_key`：只給 `PRINTER_IP` 時，`ConfigError` 訊息包含其餘五個鍵。
  - `test_check_without_discord`：`require_discord=False` 時三個 `DISCORD_*` 可省略。
  - `test_rejects_bad_values`：非數字頻道 ID、`sensitivity = 0`、未知設定鍵各自引發 `ConfigError`，訊息含鍵名。
  - `test_repr_hides_secrets`：`repr(config)` 不含存取碼與 token。
- [ ] **Step 3:** 執行 `.venv/Scripts/python -m pytest tests/test_config.py -v`，預期 FAIL（找不到模組）。
- [ ] **Step 4:** 實作 `load_config`，用 `dotenv_values` 與 `tomllib`；不寫入 `os.environ`。
- [ ] **Step 5:** 重跑測試，預期 PASS。
- [ ] **Step 6:** 以 `git status --short` 確認沒有 `.env`，提交 `feat: add project skeleton and config`（含 `docs/`）。

### Task 2: 印表機狀態與 MQTT

**Files:** Create `p1s_monitor/state.py`、`tls.py`、`bambu_ca.pem`、`printer.py`；Test `tests/test_state.py`、`tests/test_tls.py`、`tests/test_printer.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True)
class PrinterStatus:
    gcode_state: str; job_name: str; start_time: str
    percent: int; layer: int; total_layers: int; remaining_min: int
    nozzle: float; nozzle_target: float; bed: float; bed_target: float
    print_error: int
class StateMerger:
    def apply(self, report: dict) -> PrinterStatus | None   # 尚無 gcode_state 時回傳 None
def make_context(serial: str, ca_path: Path = BAMBU_CA) -> ssl.SSLContext
class Link(Enum): CONNECTED; DISCONNECTED; AUTH_FAILED
class PushallThrottle:
    def __init__(self, clock: Callable[[], float], min_interval: float = 300)
    def delay(self) -> float; def mark(self) -> None
class PrinterClient:
    def __init__(self, secrets: Secrets, context: ssl.SSLContext,
                 on_status: Callable[[PrinterStatus], None], on_link: Callable[[Link], None])
    def start(self) -> None; def stop(self) -> None
    def send_pause(self) -> bool          # 未連線時回傳 False
```
欄位來源：`gcode_state`、`subtask_name`（空白時改用 `gcode_file`）、`gcode_start_time`、`mc_percent`、`layer_num`、`total_layer_num`、`mc_remaining_time`、`nozzle_temper`、`nozzle_target_temper`、`bed_temper`、`bed_target_temper`、`print_error`。

- [ ] **Step 1: 寫失敗測試**
  - `test_delta_keeps_old_fields`：完整狀態後只送 `{"print": {"mc_percent": 43}}`，溫度與檔名不變、`percent == 43`。
  - `test_nested_dicts_merge_lists_replace`、`test_none_until_state_known`、`test_ignores_non_status_reports`（`info`、`system` 回報不改變狀態）。
  - `test_numeric_strings_and_bad_values`：`"42"` 轉為 42；無法解析時保留前值，不拋例外。
  - `test_tls_accepts_matching_serial`、`test_tls_rejects_wrong_serial`、`test_tls_rejects_unknown_ca`：以 `cryptography` 產生只有 CN 的測試憑證，在 127.0.0.1 起 TLS 伺服器；後兩者引發 `ssl.SSLCertVerificationError`。
  - `test_pushall_throttle`：`mark()` 後 100 秒 `delay() == 200`，301 秒後為 0。
  - `test_pause_payload`（替換 paho client）：主題 `device/{serial}/request`、QoS 1、`print.command == "pause"`、`param == ""`；斷線時回傳 `False` 且不排入佇列。
  - `test_auth_failure_reported`：登入遭拒時 `on_link(Link.AUTH_FAILED)`。
  - `test_malformed_json_is_ignored`。
- [ ] **Step 2:** 執行三個測試檔，預期 FAIL。
- [ ] **Step 3:** 從 OpenBambuAPI `examples/ca_cert.pem` 取得公開 CA，存成 `bambu_ca.pem`。`make_context` 回傳 `SSLContext` 子類別：`CERT_REQUIRED`、`check_hostname=True`，覆寫 `wrap_socket`，一律以序號作為 `server_hostname`（paho 預設會傳入 IP）。
- [ ] **Step 4:** 實作 `StateMerger` 與 `PrinterClient`：使用者 `bblp`、埠 8883、keepalive 30、`reconnect_delay_set(2, 60)`。每次連上後訂閱 `device/{serial}/report`，並依 `PushallThrottle` 立即或延後要求 `pushall`（`version: 1, push_target: 1`）。
- [ ] **Step 5:** 重跑測試，預期 PASS；提交 `feat: add printer MQTT client`。

### Task 3: 鏡頭

**Files:** Create `p1s_monitor/camera.py`；Test `tests/test_camera.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True)
class Frame: jpeg: bytes; taken_at: float       # time.time()
class FrameError(Exception): ...
def build_auth_packet(access_code: str) -> bytes
def read_frame(recv: Callable[[int], bytes]) -> bytes
class CameraClient:
    def __init__(self, ip: str, access_code: str, context: ssl.SSLContext, port: int = 6000)
    def start(self) -> None; def stop(self) -> None
    @property
    def latest(self) -> Frame | None
```

- [ ] **Step 1: 寫失敗測試**
  - `test_auth_packet_layout`：長度 80；前 16 位元組為 `<IIII` 的 `0x40, 0x3000, 0, 0`；16 起為補零到 32 的 `bblp`，48 起為補零到 32 的存取碼。
  - `test_reads_chunked_frame`：`recv` 每次最多回傳 7 位元組，仍得到完整 JPEG。
  - `test_rejects_bad_frames`：缺少 `FFD8`、缺少 `FFD9`、大小為 0、大小超過 2 MiB，各引發 `FrameError`。
  - `test_closed_connection`：`recv` 回傳 `b""` 時引發 `ConnectionError`。
  - `test_reconnects`：本機 TLS 測試伺服器送一張後斷線，再接受第二次連線；`latest` 更新為第二張。
- [ ] **Step 2:** 執行測試，預期 FAIL。
- [ ] **Step 3:** 實作。socket 逾時 30 秒；失敗後等待 2、4、8…最多 60 秒，收到有效畫面後重設；`FrameError` 視為需要重新連線，因為串流已無法對齊。
- [ ] **Step 4:** 重跑測試，預期 PASS；提交 `feat: add camera client`。

### Task 4: `check` 指令與實機唯讀驗證（關卡）

**Files:** Create `p1s_monitor/check.py`、`p1s_monitor/__main__.py`；Test `tests/test_check.py`

**Interfaces — Consumes:** Task 1–3。**Produces:**
```python
@dataclass(frozen=True)
class CheckResult: name: str; ok: bool; detail: str
def check_printer(cfg: Config, timeout: float = 20) -> CheckResult
def check_camera(cfg: Config, timeout: float = 20) -> CheckResult   # 圖存到 data/check.jpg
def main(argv: list[str] | None = None) -> int
```

- [ ] **Step 1: 寫失敗測試**：`test_check_reports_each_item`（MQTT 失敗時仍測鏡頭，結束碼 1）、`test_check_never_pauses`（假的 `PrinterClient` 記錄到的暫停次數為 0）、`test_output_hides_secrets`。
- [ ] **Step 2:** 執行，預期 FAIL；實作 `check` 子命令（此階段用 `require_discord=False`）；重跑，預期 PASS；提交 `feat: add read-only connectivity check`。
- [ ] **Step 3: 請使用者**依 `.env.example` 填入印表機 IP、序號、存取碼。不要請對方把值貼在對話中。
- [ ] **Step 4:** 執行 `.venv/Scripts/python -m p1s_monitor check`。預期兩項通過，並顯示目前狀態與溫度；查看 `data/check.jpg`，確認是印表機畫面。
- [ ] **Step 5: 關卡。** 任一項失敗就停止後續任務，依錯誤排查並回報。憑證驗證失敗時不得放寬，由使用者決定。把實際回報的 `gcode_state`、`gcode_start_time` 是否有值記入 `tests/fixtures/status_sample.json`，移除序號、IP、檔名與帳號資訊後提交。

### Task 5: 列印事件

**Files:** Create `p1s_monitor/events.py`；Test `tests/test_events.py`

**Interfaces — Consumes:** `PrinterStatus`。**Produces:**
```python
class EventKind(Enum): STARTED; ADOPTED; PAUSED; RESUMED; FINISHED; FAILED; LOST
@dataclass(frozen=True)
class Job: id: str; name: str; start_time: str; began_at: float; last_state: str; adopted: bool = False
@dataclass(frozen=True)
class Event: kind: EventKind; job: Job; status: PrinterStatus
class JobTracker:
    def __init__(self, job: Job | None, clock: Callable[[], float], new_id: Callable[[], str])
    job: Job | None                       # 沒有進行中的列印時為 None
    def update(self, status: PrinterStatus) -> list[Event]
def is_printing(status: PrinterStatus) -> bool      # RUNNING
def should_analyze(status: PrinterStatus) -> bool   # RUNNING 且 layer >= 1
```

規則：
- 進行中狀態為 `RUNNING`、`PAUSE`。`PREPARE`、`SLICING` 不發事件，因為此時檔名可能仍是上一件的。
- 啟動後第一筆狀態就在進行中：發 `ADOPTED`；若與保存的列印相同則沿用編號，否則使用新編號。
- 「相同」：檔名相同，且兩邊的 `start_time` 都有值（非空白、非 `"0"`）時也相同。任一檔名為空白時，視為無法確認。
- 執行中檔名或開始時間由空白變為有值時，補進原列印，不視為新列印。
- 進行中直接變成另一件：先對舊列印發 `LOST`，再對新列印發 `STARTED`。
- 有列印紀錄卻變成 `IDLE`，或保存的列印與第一筆結束狀態不同：發 `LOST`，訊息為「列印已結束，結果不明」。

- [ ] **Step 1: 寫失敗測試**，每列一個測試，比對事件種類清單：

| 情境 | 預期 |
|---|---|
| `IDLE→PREPARE→RUNNING→RUNNING→FINISH→FINISH` | `STARTED, FINISHED` |
| `RUNNING→PAUSE→RUNNING`（已開始後） | `PAUSED, RESUMED` |
| `PAUSE→FAILED` | `FAILED` |
| `PREPARE→FAILED`，沒有經過 `RUNNING` | `FAILED` |
| 第一筆為 `RUNNING`，沒有保存 | `ADOPTED` |
| 保存 A，第一筆為 A `RUNNING` | `ADOPTED`，編號不變 |
| 保存 A，第一筆為 A `FINISH` | `FINISHED`，編號不變 |
| 保存 A，第一筆為 `IDLE` | `LOST` |
| 保存 A，第一筆為 B `RUNNING` | `LOST, ADOPTED`，編號不同 |
| A `RUNNING` → B `RUNNING` | `LOST, STARTED` |
| `FINISH`（A）→ `RUNNING`（同檔名 A 再印一次） | `STARTED`，編號不同 |
| 第一筆為 `FINISH`，沒有保存 | 無事件 |

- [ ] **Step 2:** 執行，預期 FAIL；實作；重跑，預期 PASS；提交 `feat: add print event tracking`。

### Task 6: 炒麵警報判斷與資料保存

**Files:** Create `p1s_monitor/alarm.py`、`p1s_monitor/store.py`；Test `tests/test_alarm.py`、`tests/test_store.py`

**Interfaces — Consumes:** `Job`。**Produces:**
```python
@dataclass(frozen=True)
class Baseline: long_mean: float = 0.02; frames: int = 7200
class AlarmEvaluator:
    def __init__(self, sensitivity: float, baseline: Baseline)
    baseline: Baseline
    def new_job(self) -> None            # 重設短期數值，保留 baseline
    def update(self, confidences: list[float]) -> tuple[float, bool]   # (調整後分數, 是否可疑)
class AlertPolicy:
    def __init__(self, realert_s: float, ignore_s: float, clock: Callable[[], float])
    def should_alert(self, job_id: str, failing: bool) -> bool         # 回傳 True 時記錄提醒時間
    def ignore(self, job_id: str) -> None
@dataclass(frozen=True)
class Saved: job: Job | None = None; baseline: Baseline = Baseline()
class Store:
    def __init__(self, data_dir: Path)
    def load(self) -> Saved; def save(self, saved: Saved) -> None
    def save_alert(self, job_id: str, jpeg: bytes, score: float, at: float) -> Path
    def purge_alerts(self, retention_days: int, now: float) -> int
```

計算方式（參考 Obico `backend/lib/prediction.py`，AGPL-3.0，檔頭註明來源）：
```python
p = sum(confidences); n += 1; life += 1
ewm = p * (2 / 13) + ewm * (1 - 2 / 13)
short += (p - short) / (310 if 310 <= n else n + 1)
long += (p - long) / (7200 if 7200 <= life else life + 1)
score = (ewm - long) * sensitivity
failing = n >= 30 and score >= 0.38 and (score > 0.78 or score > (short - long) * 3.8)
```

`Baseline` 的預設值不可改為 0：基準若從零開始，第一次使用就持續失敗時會跟著升高，永遠不發警報。`ewm`、`short`、`n` 每次列印從 0 開始；`life` 即 `baseline.frames`。

- [ ] **Step 1: 寫失敗測試**
  - `test_failure_from_first_frame_alarms`：全新 `Baseline()`，從第一張起持續 `[0.9, 0.9]`，第 30 張變為可疑。
  - `test_clean_print_never_alarms`：1000 張空白結果均不可疑。
  - `test_first_29_frames_are_safe`：每張 `[0.9, 0.9]`，前 29 張均為 `False`。
  - `test_sustained_failure_alarms`：100 張空白後送 `[0.9, 0.9]`，12 張內變為可疑。
  - `test_single_spike_is_ignored`：100 張空白、一張 `[0.9]`、再 20 張空白，均不可疑。
  - `test_sensitivity_scales_score`、`test_new_job_keeps_baseline`。
  - `test_alert_policy`：第一次可疑提醒；9 分 59 秒不提醒；10 分鐘再提醒；`ignore` 後 29 分 59 秒不提醒、30 分鐘後提醒；換列印編號立即可提醒；不可疑時不提醒。
  - `test_store_round_trip`、`test_purge_only_old_alerts`（只刪 `data/alerts` 內超過 14 天的檔案）。
  - `test_corrupt_state_recovers`：`state.json` 為截斷的 JSON 或錯誤型別時，`load() == Saved()`，原檔改名為 `state.corrupt.json`。
- [ ] **Step 2:** 執行，預期 FAIL；實作。`save` 先寫暫存檔再 `os.replace`。重跑，預期 PASS；提交 `feat: add failure alarm logic and storage`。

### Task 7: 辨識模型與通知內容

**Files:** Create `p1s_monitor/detector.py`、`p1s_monitor/messages.py`；Modify `__main__.py`；Test `tests/test_detector.py`、`tests/test_messages.py`

**Interfaces — Consumes:** `Event`、`PrinterStatus`、`Frame`。**Produces:**
```python
@dataclass(frozen=True)
class Detection: confidence: float; x1: int; y1: int; x2: int; y2: int
def decode_outputs(boxes: np.ndarray, confs: np.ndarray, width: int, height: int,
                   min_conf: float = 0.08, nms: float = 0.45) -> list[Detection]
class Detector:
    def __init__(self, model_path: Path)
    def detect(self, jpeg: bytes) -> list[Detection]
def is_dark(jpeg: bytes, threshold: float) -> bool            # 灰階平均低於門檻
def draw(jpeg: bytes, detections: list[Detection], min_conf: float = 0.2) -> bytes
def install_model(data_dir: Path, confirm: Callable[[str], bool]) -> Path

@dataclass(frozen=True)
class Notice:
    text: str; mention: bool; important: bool; created_at: float
    jpeg: bytes | None = None; alert_job_id: str | None = None
def event_notice(event: Event, frame: Frame | None, now: float) -> Notice
def periodic_notice(status: PrinterStatus, frame: Frame | None, now: float) -> Notice
def alert_notice(job_id: str, status: PrinterStatus, jpeg: bytes, now: float) -> Notice
def status_text(status: PrinterStatus | None, health: dict[str, str], now: float) -> str
```
模型：`https://github.com/TheSpaghettiDetective/obico-server/releases/download/ml-models-2026-11-23/model-weights-5a6b1be1fa.onnx`，202223918 位元組，SHA-256 `0a6ebd8e30dbf6a450c50f9c0a5406f04ba7eb1c99fd5996e888c78bb383b9aa`，存為 `data/models/failure.onnx`。

- [ ] **Step 1: 寫失敗測試（辨識）**
  - `test_decode_scales_and_filters`：`boxes` 形狀 `(1, 3, 1, 4)`、值為 0–1 的 `x1,y1,x2,y2`，`confs` 形狀 `(1, 3, 1)`；在 1280×720 換算正確，0.07 的框被排除。
  - `test_decode_merges_overlaps`、`test_decode_empty`。
  - `test_is_dark`：全黑為真，中灰為假。`test_draw_returns_jpeg`。
  - `test_install_requires_consent`（拒絕時不連網）、`test_install_rejects_bad_hash`（不留下 `failure.onnx`）；下載來源以假函式替代。
- [ ] **Step 2: 寫失敗測試（訊息）**
  - `test_mentions`：`PAUSED`、`FINISHED`、`FAILED`、`LOST`、炒麵警報為 `True`；`STARTED`、`ADOPTED`、`RESUMED`、定時截圖為 `False`。
  - `test_event_contains_fields`：開始通知含檔名與預估剩餘時間；完成通知含總耗時（由 `job.began_at` 計算）；接手的列印改寫「監控時間」，因為真正的開始時間不明。
  - `test_periodic_contains_fields`：包含 `42%`、`87/210`、噴嘴與熱床的目前／目標溫度、剩餘時間；不含機箱溫度；`important` 為 `False`。
  - `test_error_code_shown`：`print_error` 非 0 時以 8 位十六進位顯示。
  - `test_old_frame_is_labelled`：31 秒前的圖標示拍攝時間；沒有畫面時寫「目前無法取得畫面」。
  - `test_hostile_names`：空白顯示「未命名」；500 字檔名的 `text` 不超過 1900 字；`**a**@everyone` 的 Markdown 已跳脫。
- [ ] **Step 3:** 執行，預期 FAIL。實作：前處理為縮放至模型輸入尺寸、BGR 轉 RGB、除以 255、NCHW float32；輸出 0 為框、輸出 1 為信心值；使用 `CPUExecutionProvider`。下載先寫 `.part`，雜湊相符才改名。
- [ ] **Step 4:** 加入子命令 `install-model`（顯示來源與大小，輸入 `y` 才下載）與 `detect <圖片>`（列出信心值、耗時，輸出畫框圖到 `data/`）。重跑測試，預期 PASS；提交 `feat: add detector and notices`。
- [ ] **Step 5:** 取得使用者同意後執行 `install-model`，再對 `data/check.jpg` 執行 `detect`。預期能載入並完成，單張低於 2 秒；超過則回報，再決定是否改用 GPU。

### Task 8: 暫停流程與健康狀態

**Files:** Create `p1s_monitor/control.py`、`p1s_monitor/health.py`；Modify `messages.py`；Test `tests/test_control.py`、`tests/test_health.py`

**Interfaces — Consumes:** `PrinterClient.send_pause`、`PrinterStatus`。**Produces:**
```python
class PauseResult(Enum): PAUSED; ALREADY_PAUSED; UNCONFIRMED; EXPIRED; NOT_PRINTING; OFFLINE
class PauseController:
    def __init__(self, send: Callable[[], bool], timeout: float = 15)
    def on_status(self, status: PrinterStatus, job_id: str | None) -> None   # 在主迴圈呼叫
    async def pause(self, job_id: str | None) -> PauseResult   # None 代表目前列印（/pause）
PAUSE_TEXT: dict[PauseResult, str]
@dataclass(frozen=True)
class HealthChange: component: str; ok: bool; detail: str
class HealthMonitor:
    def __init__(self, clock: Callable[[], float], grace_s: float = 120)
    def set(self, component: str, ok: bool, detail: str = "", immediate: bool = False) -> None
    def poll(self, job_active: bool) -> list[HealthChange]
    def summary(self) -> dict[str, str]
def health_notice(change: HealthChange, now: float) -> Notice   # 位於 messages.py
```
元件名稱：`印表機連線`、`鏡頭`、`炒麵偵測`、`畫面亮度`。`PAUSE_TEXT` 固定文字：`EXPIRED` 為「此警報已過期」；`UNCONFIRMED` 為「暫停未確認，請到印表機上處理」；`PAUSED` 為「已暫停列印」。

- [ ] **Step 1: 寫失敗測試**
  - `test_pause_confirmed`、`test_pause_unconfirmed_after_timeout`、`test_old_job_expired`（不送指令）、`test_not_printing`、`test_offline`、`test_already_paused`（不送指令）。
  - `test_concurrent_pause_sends_once`：同時呼叫兩次，`send` 只執行一次，兩者皆為 `PAUSED`。
  - `test_finish_while_waiting`：等待中列印結束，結果為 `NOT_PRINTING`。
  - `test_grace_period`：列印中斷線 119 秒不通知，120 秒通知一次，恢復時通知一次；未滿 120 秒就恢復則完全不通知。
  - `test_idle_disconnect_is_silent`：沒有列印時不通知。
  - `test_health_notice`：異常時 `mention` 為 `True`，恢復時為 `False`；兩者 `important` 皆為 `True`，文字含元件名稱。
  - `test_immediate_failures`：`immediate=True`（驗證失敗、模型失敗、過暗）立即通知一次；驗證失敗在未列印時也通知。
- [ ] **Step 2:** 執行，預期 FAIL；實作；重跑，預期 PASS；提交 `feat: add pause control and health monitor`。

### Task 9: Discord 機器人

**Files:** Create `p1s_monitor/bot.py`；Modify `check.py`；Test `tests/test_bot.py`、`tests/test_check.py`

**Interfaces — Consumes:** `Notice`、`PauseController`、`PAUSE_TEXT`、`Secrets`。**Produces:**
```python
class BotActions(Protocol):
    async def pause(self, job_id: str | None) -> PauseResult: ...
    def ignore(self, job_id: str) -> bool: ...          # 非目前列印時回傳 False
    def status(self) -> Notice: ...
    def snapshot(self) -> Notice: ...
class Outbox:
    def __init__(self, deliver: Callable[[Notice], Awaitable[None]],
                 clock: Callable[[], float], snapshot_ttl_s: float)
    def put(self, notice: Notice) -> None
    async def run(self) -> None
class MonitorBot(discord.Client):
    def __init__(self, secrets: Secrets, actions: BotActions)
    async def deliver(self, notice: Notice) -> None
def check_discord(cfg: Config, timeout: float = 20) -> CheckResult
```

- [ ] **Step 1: 寫失敗測試**（以假的 interaction 與 channel）
  - `test_unauthorised_user_rejected`：指令與按鈕都只回覆無權限的私密訊息，`actions` 沒有被呼叫。
  - `test_pause_button_defers_then_reports`：先 `defer`，再以 `PAUSE_TEXT` 回覆；顯示成功只發生在 `PauseResult.PAUSED`。
  - `test_expired_ignore`：回覆「此警報已過期」。
  - `test_custom_ids`：`p1s:pause:<job_id>` 與 `p1s:ignore:<job_id>` 可還原出編號。
  - `test_delivery_mentions_first_user_only`：`AllowedMentions` 只允許第一位使用者，`everyone` 與 `roles` 為 `False`。
  - `test_outbox_retries_important`：前兩次失敗、第三次成功，順序不變。
  - `test_outbox_drops_stale_snapshot`：超過 TTL 的非重要通知丟棄，不阻擋後面的重要通知。
  - `test_outbox_survives_permanent_error`：HTTP 400 記錄後略過，不會永遠卡住。
- [ ] **Step 2:** 執行，預期 FAIL。實作：只用 `Intents.default()`；按鈕用 `discord.ui.DynamicItem`，重啟後仍有效；指令同步到頻道所在伺服器；重試間隔 2 到 60 秒。重要通知只保存在記憶體，程式重啟後不補發。
- [ ] **Step 3:** `check` 加入模型與 Discord 兩項（設定未填時標示「尚未設定」）。Discord 檢查只確認能登入並看到頻道，不發訊息。重跑測試，預期 PASS；提交 `feat: add discord bot`。

### Task 10: 組裝與執行

**Files:** Create `p1s_monitor/app.py`；Modify `__main__.py`；Test `tests/test_app.py`

**Interfaces — Consumes:** 前述所有介面。**Produces:**
```python
class AlreadyRunning(Exception): ...
class InstanceLock:
    def __init__(self, path: Path)         # msvcrt 檔案鎖；進入時引發 AlreadyRunning
def setup_logging(data_dir: Path, secrets: Secrets) -> None
async def retry_forever(start: Callable[[], Awaitable[None]], retryable: tuple[type[Exception], ...],
                        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None
class Monitor(BotActions):
    def __init__(self, cfg: Config, printer, camera, detector, store: Store,
                 outbox: Outbox, clock: Callable[[], float])
    def handle_status(self, status: PrinterStatus) -> None
    async def analyze_once(self) -> None
    def tick(self) -> None
async def run(cfg: Config) -> None
```

行為：
- 背景執行緒一律以 `loop.call_soon_threadsafe` 交給主迴圈。
- 每 10 秒執行 `analyze_once`：只在 `should_analyze` 為真、鏡頭畫面在 30 秒內，且不是上次分析過的同一張時執行。過暗則略過並回報 `畫面亮度`。
- 發警報時存下原圖與分數，並送出畫框圖。
- `tick` 每秒執行：定時截圖、健康檢查、每日清理警報圖。錯過多次定時截圖時只補一張。
- 列印進行中以 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` 阻止睡眠，結束時解除；固定在主執行緒呼叫。
- 列印事件發生時立即保存狀態；長期基準每 5 分鐘保存一次。

- [ ] **Step 1: 寫失敗測試**（使用假的印表機、鏡頭、偵測器與時鐘）
  - `test_full_print_sequence`：一次 31 分鐘的列印依序得到開始、兩次定時截圖、完成；沒有重複。
  - `test_no_snapshot_when_paused`、`test_clock_jump_sends_one_snapshot`（跳過 2 小時只送一張）。
  - `test_no_analysis_outside_printing`、`test_stale_or_repeated_frame_not_analyzed`。
  - `test_alert_flow`：持續可疑時送一次警報並保存原圖；`ignore` 後 30 分鐘內不再送。
  - `test_detector_failure_keeps_monitoring`：偵測器拋例外後通知「炒麵偵測已停止」，後續完成事件照常送出。
  - `test_missing_model_is_reported`：沒有模型仍可啟動，並通知炒麵偵測未啟用。
  - `test_restart_keeps_job_id`：用同一個 `Store` 重建 `Monitor`，編號不變。
  - `test_second_instance_refused`、`test_start_retries_when_offline`（前兩次引發連線錯誤，第三次成功）、`test_bad_token_does_not_retry`。
  - `test_logs_redact_secrets`：含 token 與存取碼的例外寫入後，記錄檔中找不到兩者。
- [ ] **Step 2:** 執行，預期 FAIL；實作。記錄檔為 `data/logs/monitor.log`，單檔 5 MB、保留 3 份。
- [ ] **Step 3:** 執行完整測試 `.venv/Scripts/python -m pytest -q`，預期全部 PASS；提交 `feat: assemble monitor app`。

### Task 11: 說明文件、自動啟動與實機驗收

**Files:** Create `README.md`、`scripts/install_autostart.ps1`、`scripts/uninstall_autostart.ps1`

- [ ] **Step 1:** 撰寫 `README.md`：安裝、取得印表機資料、建立 Discord 機器人（權限範圍 `bot` 與 `applications.commands`；權限為查看頻道、傳送訊息、附加檔案）、各指令、調整靈敏度、已知限制、Obico 來源與 AGPL-3.0 說明。
- [ ] **Step 2:** 撰寫自動啟動腳本：建立目前使用者的登入工作 `P1S Discord Monitor`，以 `.venv/Scripts/pythonw.exe -m p1s_monitor run` 執行，工作目錄為專案根目錄，失敗後每分鐘重試、不限執行時間。支援 `-WhatIf`；以 `-WhatIf` 執行，預期只列出內容而不建立工作。提交 `docs: add setup guide and autostart scripts`。
- [ ] **Step 3: 請使用者**建立機器人並自行填入 `DISCORD_*`。執行 `check`，預期四項全部通過。
- [ ] **Step 4:** 執行 `run`，在 Discord 確認 `/status` 與 `/snapshot`。
- [ ] **Step 5:** 以使用者提供的正常與炒麵照片執行 `detect`，記錄分數。需要下載公開圖片時先徵得同意。
- [ ] **Step 6:** 監看一次完整列印：確認開始、定時截圖、完成各項通知無重複或遺漏，且沒有炒麵誤報。途中中斷鏡頭與 MQTT 連線超過 2 分鐘再恢復，確認異常與恢復通知。
- [ ] **Step 7: 暫停測試，需使用者當場同意且人在印表機旁。** 用可報廢的列印按下暫停，確認 Discord 結果與印表機一致。若未確認，檢查開發者模式；是否開啟由使用者決定。
- [ ] **Step 8:** 使用者要自動啟動時才執行安裝腳本。

未完成的驗收項目要逐項回報，不得以自動測試通過代替。

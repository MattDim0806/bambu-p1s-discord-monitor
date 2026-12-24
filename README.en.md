# Bambu P1S Discord Monitor

[繁體中文](README.md) | **English**

Watches a Bambu Lab 3D printer over your local network and posts print status, camera snapshots and temperatures to your Discord channel. Camera frames are analysed on your own computer; when a print looks like it is turning into "spaghetti" (a failed print with tangled filament), the bot raises an alert with a pause button and lets you decide what to do.

- **Local network only**: connects directly to the printer. No Bambu cloud, no Bambu account.
- **Failure detection runs on your computer**: camera frames are not uploaded to any AI service. They only go to the Discord channel you choose.
- **Never acts on its own**: the only commands sent to the printer are "pause" and "resume", and only when you press the button or use the command.

<p align="center">
  <img src="docs/images/alert.webp" width="640" alt="A spaghetti alert in Discord showing print progress, temperatures, the score, and a camera image with the suspicious area marked, with Pause print and Ignore buttons below"><br>
  <em>A real alert received during a P1S print (bot language set to Traditional Chinese)</em>
</p>

> **Language**: the bot starts in Traditional Chinese. **Type `/language` in Discord and choose English** to switch its messages, buttons and command descriptions, or set `language = "en"` in `config.toml`. Command-line output, log files and `config.toml` comments are still in Traditional Chinese only.

> This project is not affiliated with or endorsed by Bambu Lab.

---

## Contents

- [Features](#features)
- [Supported printers](#supported-printers)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Setup](#setup)
- [Daily use](#daily-use)
- [Start automatically](#start-automatically)
- [Settings](#settings)
- [Files and data](#files-and-data)
- [Troubleshooting](#troubleshooting)
- [Limitations](#limitations)
- [Development](#development)
- [Credits and license](#credits-and-license)

---

## Features

### 1. Print event notifications

The bot posts a message with the current camera image whenever the print state changes.

| Notification | When | Contents | Mentions you |
|---|---|---|---|
| 🟢 Print started | A new print begins | File name, estimated time left | No |
| 👀 Now monitoring a print already in progress | The program starts while a print is already running | File name, estimated time left | No (yes if that print is paused) |
| ⏸️ Print paused | The print is paused, by anyone | Progress, layer, temperatures | Yes |
| ▶️ Print resumed | The print continues after a pause | Progress, layer, temperatures | No |
| ✅ Print finished | The print completes | Total time | Yes |
| ❌ Print failed or cancelled | The print fails or is cancelled | Progress, temperatures, error code | Yes |
| ❔ Print ended, result unknown | The print ended while the program was disconnected and the result cannot be determined | File name | Yes |

After a short disconnection, the program compares the printer's full state and sends any finished or failed notification it missed.

### 2. Periodic snapshots and temperatures

While printing, the bot posts a camera image at a fixed interval (15 minutes by default) with:

- Progress percentage and current / total layers
- Estimated time left
- Current / target nozzle and bed temperatures

Nothing is sent while the printer is idle. Periodic snapshots also stop when the printer status can no longer be trusted, so that stale information does not look like everything is fine.

<p align="center">
  <img src="docs/images/snapshot.webp" width="640" alt="A periodic snapshot in Discord showing the file name, progress, layer, time left, nozzle and bed temperatures, and the camera image"><br>
  <em>A periodic snapshot during a P1S print (bot language set to Traditional Chinese)</em>
</p>

### 3. Spaghetti detection

- Analyses one camera frame every 10 seconds using the open-source failure detection model from [Obico](https://github.com/TheSpaghettiDetective/obico-server) (ONNX format).
- Runs on the CPU only. It takes about 0.07 seconds per frame on the developer's computer; no graphics card needed.
- A single suspicious frame does not trigger an alert. Following Obico's formula, short-term and long-term average scores are compared, which reduces false alarms.
- The alert mentions you, shows the score and the threshold (for example `Score 0.42 (threshold 0.38)`), and includes a **photo with the suspicious areas marked** and two buttons:
  - **Pause print**: sends the pause command and reports whether the printer really paused.
  - **Ignore**: silences alerts for this print for 30 minutes (adjustable).
- If you do nothing and the problem continues, you are reminded every 10 minutes.
- The original frame behind each alert is saved on your computer (kept for 14 days by default) so you can review it or tune the sensitivity.
- If the image is too dark (for example, the chamber light is off), detection stops and tells you, instead of pretending everything is fine.

### 4. Remote pause and resume

- To pause, use the button on an alert or type `/pause` at any time.
- To continue, type `/resume`. **It is sent right away without asking again**, so check the image with `/snapshot` first and make sure it is safe to continue. It is only sent when the print is paused.
- Only the Discord users listed in `.env` can use it. Everyone else is refused.
- After sending a command, the program waits for the printer to report its state and then tells you the result. For pause:

  | Reply | Meaning |
  |---|---|
  | ✅ Print paused | The printer confirmed the pause |
  | ℹ️ The print was already paused | The print was already paused |
  | ⚠️ Pause not confirmed. Please check the printer | The command was sent, but the printer did not report a pause. Go to the printer |
  | ⚠️ The printer's status cannot be verified, so no pause was sent | The connection to the printer is not healthy, so nothing was sent |
  | ⚠️ This alert has expired | The button belongs to a print that has ended. It will not pause a newer print |
  | ⚠️ There is no print in progress | There is no print to pause |

- Buttons on old alerts keep working after the program restarts.

### 5. Self-monitoring

You should know when the monitor itself has a problem. It posts "🚨 Monitoring problem" and later "✅ Monitoring recovered".

| Problem | When you are notified |
|---|---|
| Connection to the printer lost | After 2 minutes, while printing |
| Connected, but no status report for more than 60 seconds | After a further 2 minutes |
| No camera image | After 2 minutes, while printing |
| Wrong access code | Immediately |
| Spaghetti detection not working, or model not installed | Immediately |
| Image too dark, detection stopped | Immediately |

Disconnections while idle (for example, switching the printer off at night) are not reported. If a problem is still present when a new print starts, you are notified again.

### 6. Discord commands

| Command | What it does |
|---|---|
| `/status` | Current state, progress, temperatures, and whether each part of the monitor is healthy |
| `/snapshot` | Posts a camera image right away |
| `/pause` | Pauses the current print |
| `/resume` | Continues a paused print |
| `/interval minutes` | Changes the time between snapshots while printing (1–240 minutes) |
| `/settings` | Lists every setting with its current value and allowed range |
| `/set setting value` | Changes one setting, for example the alert threshold |
| `/language` | Switches the bot between Traditional Chinese and English |

Changes made with commands take effect immediately and are written back to `config.toml`, so they survive a restart. The IP, access code and token cannot be viewed or changed from Discord.

All commands are limited to the users listed in `.env`. Anyone else gets a refusal that only they can see.

### 7. Security and privacy

- The access code and Discord token are stored only in your local `.env` file. They do not appear in logs, error messages or Git.
- The connection to the printer uses TLS and **verifies the printer's identity** with Bambu Lab's CA certificate and the printer's serial number. Certificate checks are never turned off.
- The only outside connections are to Discord, and to GitHub when you download the model (its SHA-256 is checked).
- The camera may see the room through the printer door. A private channel that only you can see is recommended.

---

## Supported printers

Bambu Lab printers report their status over the same MQTT protocol, but **the camera works differently between models**. This program currently supports only the camera protocol used by the A1 and P1 series (TLS port 6000, one JPEG at a time).

| Model | Status and pause | Snapshots and spaghetti detection | Notes |
|---|---|---|---|
| **P1S** | ✅ Supported | ✅ Supported | The model used for development. See below for what has been verified |
| P1P | Should work | Should work | Not tested |
| A1, A1 mini | Should work | Should work | Not tested |
| X1 series, P2S | Should work | ❌ Not supported | Camera uses RTSPS (port 322), which is not implemented |
| H2D, H2S | Should work | ❌ Not supported | Same as above, and RTSPS is off by default |
| X2D | Unknown | Unknown | No information yet |

"Should work" is based on protocol documentation, not on real testing. If you try another model, please open an issue and share the result.

### Verification status

| Item | Automated tests | Real P1S |
|---|---|---|
| Reading status and temperatures, capturing camera images | ✅ | ✅ |
| Discord login, `/status`, `/snapshot` | ✅ | ✅ |
| Loading the detection model, analysis speed | ✅ | ✅ |
| Recognising start, pause, resume and finish | ✅ | ✅ |
| Periodic snapshots while printing | ✅ | ✅ |
| Sending a spaghetti alert | ✅ (simulated scores) | ✅ Alerts are delivered, but false alarms happen: the black grid infill of a normal print was mistaken for spaghetti (score 0.42) |
| Recognising real spaghetti | None | Not verified |
| Remote pause | ✅ (simulated printer) | ✅ |
| Remote resume (`/resume`) | ✅ (simulated printer) | Not verified |
| Changing settings from Discord | ✅ | ✅ (snapshot interval) |
| Disconnect and recovery notifications | ✅ | Not verified |
| Automatic start | None | Not verified |

Try it on an unimportant print first, then decide how much to rely on it.

---

## How it works

```
                      Local network
 +-----------+  MQTT (TLS 8883): status, pause, resume        +--------------------+
 |  Bambu    | <--------------------------------------------> |  Your Windows PC   |
 |  printer  |  Camera (TLS 6000): JPEG frames                |  (this program)    |
 |           | ---------------------------------------------> |  - event tracking  |
 +-----------+                                                |  - detection (CPU) |
                                                              +---------+----------+
                                                                        | Internet
                                                                        v
                                                              +--------------------+
                                                              |  Your Discord      |
                                                              |  channel           |
                                                              +--------------------+
```

The program must run on a computer that **can reach the printer over the network and stays on while you print**.

### Can I use it away from home?

**Yes, if the computer running the program stays on the printer's network.** Only that computer needs to reach the printer. You can receive notifications and use the commands from anywhere through Discord on your phone.

**If the computer is on a different network than the printer**, you need a VPN such as WireGuard or Tailscale so that the computer can reach the printer's IP on ports 8883 and 6000. This should work but has not been tested. **Do not forward the printer's ports to the Internet.**

**Using only the Bambu cloud, without any local connection, is not supported.** The cloud camera stream uses a proprietary protocol with no public documentation, so snapshots and spaghetti detection would not be possible.

---

## Requirements

| Item | Requirement |
|---|---|
| Operating system | **Windows 10 / 11**. Keeping the PC awake and starting automatically rely on Windows features. macOS and Linux are not supported yet |
| Python | **3.12 or later** |
| Disk space | About 1 GB (Python packages, plus about 202 MB for the model) |
| Network | The computer can reach the printer and Discord |
| Printer | Connected to Wi-Fi, with the IP and access code visible on its screen |
| Discord | A server where you have the "Manage Server" permission (you can create your own) |

---

## Setup

Run all commands in **PowerShell**.

### Step 1: Install Python and Git

If you do not have them yet, use winget, which comes with Windows:

```powershell
winget install Python.Python.3.12
```

```powershell
winget install Git.Git
```

Or download Python from [python.org](https://www.python.org/downloads/) and tick **Add python.exe to PATH** in the installer.

**Close and reopen PowerShell**, then check the version:

```powershell
python --version
```

It should show `Python 3.12` or later.

### Step 2: Download the project

```powershell
git clone https://github.com/MattDim0806/bambu-p1s-discord-monitor.git
```

```powershell
cd bambu-p1s-discord-monitor
```

Without Git, use **Code → Download ZIP** on the GitHub page, extract it, and `cd` into the folder.

### Step 3: Create a virtual environment and install packages

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -e .
```

```powershell
Copy-Item .env.example .env
```

All later commands use `.venv\Scripts\python`, so you do not need to activate the environment.

`.env` holds password-like data. It is excluded by `.gitignore` and will not be committed. Do not share or paste its contents anywhere.

### Step 4: Fill in the printer details

Open `.env` in any text editor and fill in these three values:

| Key | Where to find it | Example |
|---|---|---|
| `PRINTER_IP` | Printer screen → Settings → Network (WLAN) | `192.168.1.50` |
| `PRINTER_ACCESS_CODE` | "Access Code" on the same page | 8 characters |
| `PRINTER_SERIAL` | Printer screen → Settings → Device, or the device page in Bambu Studio | About 15 letters and digits |

Give the printer a fixed IP in your router if you can. Otherwise the program loses the printer when its IP changes.

You can already test the printer and camera (Discord does not need to be ready yet):

```powershell
.venv\Scripts\python -m p1s_monitor check
```

The lines for the printer (`印表機狀態`) and camera (`鏡頭`) should start with `[通過]` (passed). The camera image is saved to `data\check.jpg`.

### Step 5: Create the Discord bot

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications), click **New Application** and choose a name (for example `Printer Bot`).
2. Open **Bot** in the left menu:
   - Click **Reset Token**, confirm, then **Copy**. Paste it after `DISCORD_TOKEN=` in `.env`.
   - The token is about 70 characters long and contains two dots (`.`). It is **shown only once**. If you miss it, click Reset Token again.
   - You do **not** need to enable any Privileged Gateway Intents.
3. Open **OAuth2 → URL Generator** in the left menu:
   - Under Scopes, tick **`bot`** and **`applications.commands`**.
   - Under Bot Permissions, tick **View Channels**, **Send Messages** and **Attach Files**.
4. Copy the URL at the bottom of the page, open it in a browser, choose your server and authorise the bot.

> ⚠️ **Common mistake**: the Application ID and Public Key on the General Information page and the Client Secret on the OAuth2 page are **not** the token. The token is only on the **Bot** page.

### Step 6: Create a channel and get the IDs

1. A **private channel** (for example `#printer`) is recommended, because the camera may show your room.
2. Add the bot to the private channel: Edit Channel → **Permissions** → **Add members or roles** → choose the bot → allow **View Channel**, **Send Messages** and **Attach Files** → save.
3. Turn on Discord's Developer Mode under **User Settings → Advanced**. It only adds "Copy ID" to right-click menus.
4. Right-click the channel → **Copy Channel ID**, and paste it into `DISCORD_CHANNEL_ID` in `.env`.
5. Right-click your own name → **Copy User ID**, and paste it into `DISCORD_ALLOWED_USER_IDS`.
   - Separate several users with commas, for example `111111111111111111,222222222222222222`.
   - The **first** user is the one mentioned in alerts.
   - Only the users listed here can use the commands and buttons.

Channel and user IDs are plain numbers of 17 to 20 digits.

### Step 7: Download the detection model

```powershell
.venv\Scripts\python -m p1s_monitor install-model
```

The program shows the source URL and size (about 202 MB) and downloads only after you type `y`. It then checks the SHA-256; if it does not match, the file is deleted and an error is shown.

You can skip this step if you do not want spaghetti detection. Everything else still works, but the bot reports that detection is not enabled each time it starts.

### Step 8: Final check

```powershell
.venv\Scripts\python -m p1s_monitor check
```

All four lines (printer, camera, detection model, Discord) should start with `[通過]`:

```
[通過] 印表機狀態：IDLE，進度 0%，噴嘴 23/0°C，熱床 20/0°C
[通過] 鏡頭：已存到 ...\data\check.jpg（105 KB）
[通過] 炒麵偵測模型：可以載入
[通過] Discord：已登入，可看到頻道 #printer
```

`check` only reads data and never controls the printer. If a line starts with `[失敗]` (failed), see [Troubleshooting](#troubleshooting).

### Step 9: Start monitoring

```powershell
.venv\Scripts\python -m p1s_monitor run
```

Type `/status` in your Discord channel to try it. To switch the bot to English, type `/language`. The slash commands may take a minute or two to appear the first time; pressing `Ctrl+R` in Discord can help.

Press `Ctrl+C` in the PowerShell window to stop.

---

## Daily use

| Command | What it does |
|---|---|
| `.venv\Scripts\python -m p1s_monitor run` | Starts monitoring. `Ctrl+C` stops it |
| `.venv\Scripts\python -m p1s_monitor check` | Tests all connections. Read-only |
| `.venv\Scripts\python -m p1s_monitor install-model` | Downloads the detection model |
| `.venv\Scripts\python -m p1s_monitor detect photo.jpg` | Tests detection on one photo. The marked result is saved to `data\detect_photo.jpg` |

Only one monitor can run at a time. A second one exits at once, so you never get duplicate notifications.

**Tips:**

- Keep the chamber light on while printing. Detection cannot work on a dark image.
- No spaghetti alerts are sent for the first 30 frames (about 5 minutes) of a print. Check the first layer yourself.
- When you get an alert, look at the photo before deciding to pause.

---

## Start automatically

Runs the program in the background, without a window, when you log in to Windows. Use `-WhatIf` first to preview what will be created:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1 -WhatIf
```

Then install it:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

To remove it:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
```

There is no window when running in the background, so all messages go to `data\logs\monitor.log`. Removing the automatic start does not stop a program that is already running. End `pythonw.exe` in Task Manager, or log out and back in.

---

## Settings

There are several ways to change settings:

- **`/set` in Discord**: takes effect immediately and is written back to `config.toml`.
- **`/language` in Discord**: changes the language of notifications, buttons, replies and command descriptions. Messages already sent do not change.
- **Editing `config.toml`**: if the file does not exist, run `Copy-Item config.example.toml config.toml` first. Changes take effect after you restart the program. If you use `/set` before restarting, your other edits in the file take effect too.

| Setting | Name in Discord | Default | Range in Discord | Description |
|---|---|---|---|---|
| `snapshot_interval_min` | Snapshot interval | `15` | 1–240 | Minutes between snapshots while printing |
| `alarm_threshold` | Alert threshold | `0.38` | 0.2–0.75 | The score must reach this value before a spaghetti alert is possible. Raise it (for example `0.45`) if you get too many false alarms, lower it if failures are missed |
| `sensitivity` | Detection sensitivity | `1.0` | 0.1–3 | The score is multiplied by this number. Higher is more sensitive. Usually adjusting the threshold is enough |
| `realert_min` | Alert reminder interval | `10` | 1–240 | Minutes before reminding you again about an unanswered alert |
| `ignore_min` | Silence after Ignore | `30` | 1–1440 | Minutes of silence after pressing "Ignore" |
| `retention_days` | Alert image retention | `14` | 1–365 (whole number) | Days to keep alert images. Older ones are deleted automatically |
| `dark_threshold` | Dark image threshold | `25` | 1–100 | The image counts as too dark when its average brightness (0–255) is below this value |
| `language` | Use `/language` | `"zh-TW"` | `"zh-TW"`, `"en"` | The language the bot uses in Discord |

Without `config.toml` the defaults are used, and the file is created the first time you change a setting in Discord. It stays on your computer, is not part of Git, and is not touched by updates.

### Updating

```powershell
git pull
```

```powershell
.venv\Scripts\python -m pip install -e .
```

Restart the program afterwards.

If `git pull` says that your changes to `config.toml` would be overwritten, you installed an early version in which this file was still part of Git. You only need to do this once: move your settings aside, update, then move them back:

```powershell
Copy-Item config.toml config.backup.toml
git checkout -- config.toml
git pull
Move-Item -Force config.backup.toml config.toml
```

---

## Files and data

| Path | Contents |
|---|---|
| `.env` | Secrets for the printer and Discord |
| `config.toml` | Your settings. The defaults are used if it does not exist |
| `config.example.toml` | Example containing the default settings |
| `data\logs\monitor.log` | Log file, rotated automatically (about 20 MB at most) |
| `data\alerts\` | Original frames behind each alert. The number at the end of the file name is the score |
| `data\models\failure.onnx` | Detection model |
| `data\check.jpg` | Last image captured by `check` |

`.env`, `config.toml` and `data\` are never committed to Git.

---

## Troubleshooting

| Problem | Possible cause and fix |
|---|---|
| `check` cannot connect to the printer | Check the IP, that the printer is on, and that the computer can reach it. If the access code was regenerated on the printer, update `.env` |
| Certificate or serial number check fails | `PRINTER_SERIAL` is wrong, or the IP is not your printer. The program never turns off certificate checks |
| The camera fails but the printer status passes | Check that your model is [supported](#supported-printers), then restart the printer and try again |
| Discord login fails | `DISCORD_TOKEN` is wrong. The right token is about 70 characters with two dots, and is only on the **Bot** page |
| Discord: `看不到頻道` (cannot see the channel) | The bot has not joined the server (step 5, items 3–4), it has no permission in the private channel (step 6, item 2), or the channel ID is wrong |
| Slash commands do not appear | Wait a minute or two, or press `Ctrl+R` in Discord. `applications.commands` must be ticked when inviting the bot |
| A button or command is refused | Your user ID is not in `DISCORD_ALLOWED_USER_IDS` |
| The image is always reported as too dark | Turn on the chamber light, or lower `dark_threshold` |
| Too many false alarms, or missed failures | Adjust the alert threshold with `/set` and review the frames in `data\alerts\` |
| Pause is reported as "not confirmed" | Go to the printer. Some firmware versions may accept control commands over the local network only with Developer Mode enabled on the printer. This can affect Bambu cloud and mobile app features, so check Bambu Lab's documentation first |
| You cannot tell what the background program is doing | Read `data\logs\monitor.log` |

---

## Limitations

- **Spaghetti detection produces false alarms and misses.** It does not replace a person watching the printer, and it never pauses automatically.
- No spaghetti alerts are sent for the first 30 frames (about 5 minutes) of a print.
- No notifications are possible while the computer is off, asleep or offline. The program stops Windows from going to sleep by itself during a print, but cannot prevent you from putting it to sleep or shutting it down.
- Some firmware versions do not report when a print started. If the same file is printed again while the program is not running, it may be treated as the same print.
- P1 series cameras deliver only about 0.5 to 1 frame per second. This is a limit of the printer and does not affect detection, which analyses one frame every 10 seconds.

---

## Development

Install the development packages and run the tests:

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
```

```powershell
.venv\Scripts\python -m pytest -q
```

The tests do not need a real printer or Discord. The printer and camera are simulated by local servers with self-signed TLS certificates.

| Module | Responsibility |
|---|---|
| `printer.py`, `state.py` | MQTT connection, merging partial status reports, sending pause and resume |
| `camera.py`, `tls.py` | Camera stream and TLS certificate checks |
| `events.py` | Recognising start, pause, finish, failure and so on from status changes |
| `detector.py`, `alarm.py` | Detection model and alert formula |
| `health.py` | Detecting problems in the monitor itself |
| `control.py` | Pause, resume and confirmation |
| `config.py` | Reading settings, and changing them from Discord |
| `i18n.py` | English translations and language switching |
| `bot.py`, `messages.py` | Discord bot, commands, buttons and message text |
| `app.py` | Putting everything together, background tasks and logging |
| `check.py` | The `check` command |

Design documents (in Traditional Chinese) are in `docs/superpowers/specs/`.

---

## Credits and license

- The detection model, alert formula and parameters come from [Obico Server](https://github.com/TheSpaghettiDetective/obico-server) (AGPL-3.0). The model file is not included in this repository; `install-model` downloads it from Obico's GitHub Releases.
- The local network protocol documentation and Bambu Lab CA certificate come from [OpenBambuAPI](https://github.com/Doridian/OpenBambuAPI).
- This project is licensed under the [GNU Affero General Public License v3.0](LICENSE).

Bambu Lab is a trademark of its owner. This is an unofficial community project.

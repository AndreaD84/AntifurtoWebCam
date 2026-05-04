# Antifurto WebCam — documentation

Motion-triggered webcam clips delivered to a private Telegram group, with arm/disarm and optional manual recording. This document describes how the pieces fit together and the runtime flows.

---

## Purpose

- **Armed (`/on`)**: the camera runs; when motion is detected, the app records a short segment (pre-roll + post-roll) and sends it to the configured Telegram chat.
- **Disarmed (`/off`)**: the camera stops; no motion clips are produced.
- **`/clip`**: records a fixed-length clip on demand (starts the camera temporarily if the alarm was disarmed).

---

## Modules

| Module | Role |
|--------|------|
| `main.py` | Wires settings, camera, asyncio queue, `BotState`, Telegram `Application`, and the long-running `consumer_loop`. Handles clip encoding/sending. |
| `bot.py` | Telegram command handlers (`/on`, `/off`, `/status`, `/sysinfo`, `/clip`) and shared `BotState`. |
| `config.py` | Loads `.env` into a frozen `Settings` dataclass. |
| `camera.py` | `CameraProducer`: background thread reads OpenCV frames and enqueues the latest frame onto an `asyncio.Queue` (size 1: keeps only the newest frame when the consumer is slow). |
| `motion.py` | `MotionDetector`: grayscale blur + frame difference + contour area threshold. |
| `recorder.py` | Writes MP4 with OpenCV; optional `ffmpeg` transcode to H.264 for Telegram. |
| `sysinfo.py` | Builds the text report for `/sysinfo` (Linux-oriented: loadavg, `/proc/meminfo`, thermal zone). |

---

## Configuration

Environment variables are documented in `.env.example`. Important ones:

| Variable | Meaning |
|----------|---------|
| `BOT_TOKEN` | Telegram bot token (required). |
| `ALLOWED_CHAT_ID` | Numeric Telegram chat id for the private group. If `0`, clips are **not** sent (logged warning). Command gating: if non-zero, only that chat may use commands; if `0`, **any** chat may invoke commands (use a non-zero id in production). |
| `CAMERA_INDEX`, `FRAME_*`, `TARGET_FPS` | Capture device and frame format. |
| `PRE_MOTION_SECONDS`, `POST_MOTION_SECONDS` | Rolling buffer length before trigger and frames recorded after trigger. |
| `MOTION_MIN_AREA`, `MOTION_THRESHOLD` | Sensitivity of motion detection. |
| `COOLDOWN_SECONDS` | Minimum time after a motion clip before another trigger. |
| `MANUAL_CLIP_SECONDS` | Duration for `/clip` (with `TARGET_FPS` determines frame count). |
| `VIDEO_DIR` | Where temporary MP4 files are written before send. |

---

## Runtime architecture

The app uses **one asyncio event loop** in the main thread plus **one daemon thread** for the camera when it is started.

```mermaid
flowchart LR
  subgraph main_thread["Main thread (asyncio)"]
    TG[Telegram polling]
    CL[consumer_loop]
    PE[_process_event tasks]
  end
  subgraph cam_thread["Thread: CameraProducer._run"]
    CV[OpenCV VideoCapture]
  end
  CV -->|call_soon_threadsafe| Q[(asyncio.Queue maxsize=1)]
  Q --> CL
  TG -->|updates state / clip request| CL
  CL -->|motion or manual frames| PE
  PE -->|send_video / send_document| TG
```

- **Queue items** are `(monotonic_timestamp, frame)` or `(timestamp, None)`. A **`None` frame** is a sentinel: camera stopped or disarmed path uses it to reset motion/manual state in the consumer.

---

## Startup flow

1. `load_settings()` reads `.env` (requires `BOT_TOKEN`).
2. An `asyncio.Queue(maxsize=1)` is created.
3. `CameraProducer` is constructed but **not** started; `BotState` gets `on_armed` / `on_disarmed` callbacks that start/stop the camera and enqueue a sentinel on disarm.
4. `build_application` registers command handlers; `state.cam` and `state.queue` are assigned for `/clip`.
5. The Telegram application is **initialized**, **started**, and **polling** begins (`allowed_updates=["message"]`).
6. `consumer_loop` runs as a separate asyncio task, blocking on `queue.get()`.
7. The process waits on `asyncio.Event().wait()` until **Ctrl+C** (or kill), then cancels the consumer, stops the camera, and shuts down Telegram cleanly.

Until **`/on`**, the camera thread is idle, so the queue normally receives nothing (no frames).

---

## Arm / disarm flow

### `/on` (arm)

1. Handler checks `_allowed` (chat id vs `ALLOWED_CHAT_ID` when set).
2. Sets `state.armed = True`.
3. If previously disarmed, awaits **`on_armed`**: `CameraProducer.start()` opens the device and begins pushing frames to the queue.
4. Sends a confirmation message to the chat.

### `/off` (disarm)

1. Same `_allowed` check.
2. Sets `state.armed = False`.
3. If previously armed, awaits **`on_disarmed`**: `CameraProducer.stop()`; then enqueues **`(ts, None)`** so `consumer_loop` clears buffers, cancels in-progress manual collection if any, and resets the motion detector.

---

## Motion clip flow (armed)

```mermaid
sequenceDiagram
  participant Cam as Camera thread
  participant Q as Queue
  participant C as consumer_loop
  participant D as MotionDetector
  participant P as _process_event

  Cam->>Q: put (ts, frame)
  Q->>C: get
  C->>D: detect(frame)
  alt motion and cooldown elapsed
    C->>C: copy pre_buffer + record post_n frames
    C->>P: create_task(clip)
    P->>P: write_clip, transcode, send_video
  end
```

1. While **armed**, each real frame is appended to a **fixed-size `pre_buffer`** (`deque`, maxlen = pre-roll frame count).
2. If not already **recording**, `MotionDetector.detect(frame)` runs. On **True** and after **cooldown**, the consumer copies `pre_buffer` into `pre_snapshot`, then collects **`post_n`** frames into `post_frames`.
3. When post-roll finishes, **`cooldown_until`** is set; a task **`_process_event`** is spawned with `caption="Motion detected"`.
4. While **disarmed**, incoming frames still drain from the queue if the camera was left running briefly, but the consumer **discards** motion logic (clears buffers and resets the detector) until armed again.

---

## Manual `/clip` flow

1. Under **`manual_clip_lock`**, if another clip is not in progress, the handler sets `manual_clip_collect = n` frames (`manual_clip_seconds * target_fps`).
2. If **disarmed**, it sets `manual_clip_temp_cam = True` and **`cam.start()`** so frames flow without fully arming the alarm.
3. If **armed**, the camera is already running; `manual_clip_temp_cam = False`.
4. The handler sends “Recording…” and **`await manual_clip_done_event.wait()`**.
5. **`consumer_loop`** sees `manual_clip_collect > 0`: for each frame, it appends to `manual_clip_buffer` and decrements the counter. When it hits zero, it sets **`manual_clip_ok = True`**, signals the event, and starts **`_finish_manual_clip`** (which calls `_process_event` with caption `Manual clip`, then **stops the camera** if it was started only for this clip and the user is still disarmed, and sends another sentinel).

If the camera stops mid-collection (e.g. **`/off`**), a sentinel clears collection and the waiter gets **`manual_clip_ok == False`** → user sees the cancellation message.

---

## Clip send pipeline (`_process_event`)

1. If `allowed_chat_id == 0`, return without sending.
2. **`write_clip`**: async wrapper around OpenCV `VideoWriter` (MP4) in `VIDEO_DIR`.
3. **`ensure_telegram_compatible`**: if `ffmpeg` is on `PATH`, transcode to H.264 / yuv420p for better Telegram compatibility; else use the original file.
4. Try **`send_video`**; on failure, **`send_document`** with a note in the caption.
5. Delete the original (and transcoded) files on disk when done.

Errors are logged; the user may see no message if sending fails after a successful write (failure is logged in `_process_event`).

---

## Telegram commands

| Command | Behavior |
|---------|----------|
| `/on` | Arm; start camera on transition from disarmed. |
| `/off` | Disarm; stop camera and reset consumer state via sentinel. |
| `/status` | Reply armed or disarmed. |
| `/sysinfo` | Host metrics text (best effort on Linux). |
| `/clip` | Record `MANUAL_CLIP_SECONDS` at `TARGET_FPS`; send clip; may start/stop camera if disarmed. |

---

## Motion detection (summary)

`MotionDetector` converts the frame to grayscale, applies Gaussian blur, computes absolute difference from the **previous** frame, thresholds and dilates, then returns **True** if **any contour** has area ≥ `MOTION_MIN_AREA`. The first frame after reset never triggers motion (`False`). **`reset()`** clears the reference frame (used after disarm, sentinel handling, and end of a clip).

---

## Shutdown

On interrupt, `main` cancels **`consumer_loop`**, stops the camera, stops Telegram polling, and shuts down the application. Pending asyncio tasks from `_process_event` are not explicitly awaited in `finally` (they may be cut short when the process exits).

---

## Related files

- **`README.md`**: install and run instructions for Windows and Raspberry Pi.
- **`systemd/antifurto.service`**: example unit for running on Linux boot.

For implementation details, see **docstrings** in the Python source files.

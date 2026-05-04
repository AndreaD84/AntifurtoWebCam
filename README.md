# Antifurto WebCam (Python, async)

Motion detection + Telegram bot: arm/disarm from a group, receive ~10 s clips (3 s pre-roll + 7 s post-roll) when motion is detected.

## Windows (development)

1. Install Python 3.12+ and check **Add to PATH** (3.14 works; avoid pinning `numpy` so pip can use wheels).
2. Create and activate a virtual environment:
   ```powershell
   cd path\to\AntifurtoWebCam
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set `BOT_TOKEN` (from [@BotFather](https://t.me/BotFather)).
5. Run `python main.py`. Add the bot to your private group; put that group’s numeric id into `ALLOWED_CHAT_ID` in `.env` (groups are usually negative), restart.
6. Use `/on`, `/off`, `/status` in the group.

## Telegram bot token (manual)

1. Open [@BotFather](https://t.me/BotFather), create a bot with `/newbot`, copy the token into `.env` as `BOT_TOKEN=...`.
2. Create a private group, add the bot, optionally make it admin.
3. Set `ALLOWED_CHAT_ID` to your group’s numeric id (usually a negative number). Obtain it with a method you trust (for example Telegram Desktop’s group details, or an external id bot), not from this project’s bot.

## Raspberry Pi 4

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip libatlas-base-dev ffmpeg v4l-utils
cd ~/AntifurtoWebCam
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env: BOT_TOKEN, ALLOWED_CHAT_ID, CAMERA_INDEX if needed
python main.py
```

Check camera: `v4l2-ctl --list-devices`. Add user to `video` group if needed: `sudo usermod -aG video $USER` (re-login).

## systemd (auto-start)

Adjust paths/user in `systemd/antifurto.service` if your home directory is not `/home/pi/AntifurtoWebCam`.

```bash
sudo cp systemd/antifurto.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now antifurto
sudo journalctl -u antifurto -f
```

## Troubleshooting

- Try `CAMERA_INDEX=1` if the wrong device opens.
- Lower `MOTION_MIN_AREA` for higher sensitivity.
- Set `COOLDOWN_SECONDS=5` for a balanced retrigger delay (use `0` for every event).
- If OpenCV cannot open the camera on Windows, try `CAMERA_INDEX=0` with no other app using the webcam.

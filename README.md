# CustomPresence

Desktop Discord Rich Presence application built with PySide6.

## Requirements

- Python 3.10+
- Discord Desktop
- Discord SDK bridge library bundled with the application

## Run from source

```bash
python -m pip install -r requirements.txt
python main.py
```

## Image hosting

CustomPresence does not contain a shared ImgBB key. Open **Настройки > Image Hosting**, enter your own ImgBB API key, test the connection and save it. The key is stored locally in Qt `QSettings`.

Image hosting can be disabled without removing the saved key.

## Discord SDK

The application looks for `libdiscord_bridge.so` on Linux or `discord_bridge.dll` on Windows next to the executable, next to `main.py`, or in the working directory. An explicit path can be provided with `CUSTOMPRESENCE_BRIDGE_PATH`.

Do not place personal credentials or local settings in the source tree.

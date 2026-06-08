# Forza Spotify Link

**Forza Spotify Link** is a real-time bridge that connects your local Spotify player to *Forza Horizon 4*, *Forza Horizon 5*, or any modern Forza game using the game's official **UDP Data Out** telemetry stream.

It features a **custom on-screen HUD overlay** designed to look exactly like the in-game Forza radio popup. It only displays when you are driving in **freeroam** and hides during races, paused menus, or loading screens. It also includes an optional **Speed-Based Volume Scaling** module and **Auto-Ducking** to adjust Spotify's volume level dynamically based on your driving speed and state.

---

## Features

1. **In-game Radio HUD Overlay**: A transparent, click-through overlay that floats over the game, displaying song titles and artists when songs change on Spotify.
2. **Freeroam Detection**: Tracks `IsRaceOn` and `RacePosition` parameters from telemetry to show overlays **only in freeroam** (hiding them during events).
3. **Speed-Based Volume Scaling**: Automatically increases Spotify's volume as you drive faster to compensate for engine/wind noise (fully adjustable).
4. **Auto-Ducking**: Automatically lowers Spotify volume to a preset level (e.g., 15%) when paused, in loading screens, or inside official race events.
5. **Interactive Web Dashboard**: An alternative layout (`http://localhost:5000`) showing digital speed gauges, gear ratios, RPM shift-lights, and settings.
6. **Controller & Media Compatibility**: Fully compatible with media keys, controllers, Amazon Music, YouTube Music, and any music players that integrate with Windows System Media Transport Controls (SMTC).

---

## Standalone Quick Start (No Python Required)

1. Download the latest `ForzaSpotifyLink.exe` from the **[Releases](../../releases)** tab on GitHub.
2. Double-click `ForzaSpotifyLink.exe` to run it.
3. Open your web browser and go to the configuration dashboard:
   ```
   http://localhost:5000
   ```
4. Configure your preferred station name, theme color, volume scaling settings, and HUD screen position (left or right side).
5. Launch the game and start driving! The floating overlay will slide in whenever you skip or change tracks on Spotify while driving in freeroam.

---

## Game Telemetry Configuration

To enable the app to listen to Forza's telemetry:

1. Open your Forza Horizon game.
2. Navigate to **Settings > HUD and Gameplay**.
3. Scroll to the bottom and configure these settings:
   - **Data Out**: `ON`
   - **Data Out IP Address**: `127.0.0.1` (localhost)
   - **Data Out IP Port**: `5400`
   - **Packet Format**: `Car Dash`
4. Set your in-game **Music Volume to 0** in audio settings (keep a radio station selected in-game so that "Skill Songs" still trigger!).

### Microsoft Store / Game Pass Loopback Exemption
If you are playing the Microsoft Store or Game Pass version on the same PC as this app, Windows isolates UWP apps from sending packets to localhost. You must allow a loopback exception.

Open **PowerShell as Administrator** and execute:
```powershell
CheckNetIsolation.exe LoopbackExempt -a -n="Microsoft.62447772D66C6_8wekyb3d8bbwe"
```

---

## Developer Setup (Running from Source)

If you want to run from source or build/modify the code:

### Requirements
* **OS**: Windows 10 / 11
* **Python**: 3.10+

### Installation & Launch
1. Clone the repository.
2. Open PowerShell or Command Prompt in the repository folder and install dependencies:
   ```bash
   pip install flask pycaw winsdk psutil Pillow
   ```
3. Run the main server application:
   ```bash
   python app.py
   ```
4. Open your browser and navigate to the config dashboard at `http://localhost:5000`.

### Packaging Your Own Binary
To compile the standalone `.exe` yourself:
1. Install PyInstaller:
   ```bash
   pip install pyinstaller
   ```
2. Build the binary using:
   ```bash
   python -m PyInstaller --noconsole --onefile --name "ForzaSpotifyLink" --add-data "templates;templates" --add-data "static;static" app.py
   ```
3. The compiled executable will be located in the `dist/` folder.

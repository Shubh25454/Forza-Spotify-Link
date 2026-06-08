# -*- coding: utf-8 -*-
"""
Forza Spotify Link - Main Server
Orchestrates UDP telemetry listening, winsdk media session tracking,
process volume management, and serves the web dashboard / API.
"""

import os
import sys
import json
import time
import socket
import struct
import queue
import asyncio
import threading
import logging
from flask import Flask, render_template, jsonify, request, Response

# Import PyCaw for process volume controls
try:
    from pycaw.pycaw import AudioUtilities
    HAS_PYCAW = True
except Exception:
    HAS_PYCAW = False

# Disable Flask default console request logging for a cleaner terminal
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

# Shared Thread-Safe State
shared_state = {
    'track': 'No Track Playing',
    'artist': 'Unknown Artist',
    'album': '',
    'is_race_on': 0,
    'race_position': 0,
    'gear': 0,
    'speed_mph': 0.0,
    'rpm': 0.0,
    'max_rpm': 8000.0,
    'telemetry_active': False,
    'config': {
        'station_name': 'Horizon Pulse',
        'accent_color': '#ff007f',
        'udp_port': 5400,
        'process_name': 'spotify.exe',
        'enable_speed_volume': False,
        'min_volume': 0.3,
        'max_volume': 1.0,
        'min_speed': 0.0,
        'max_speed': 150.0,
        'enable_auto_duck': True,
        'duck_volume': 0.15,
        'enable_auto_pause': False,
        'hud_side': 'left'
    }
}

# IPC Queue for Tkinter Overlay
overlay_queue = queue.Queue()

# Cache for the latest album art bytes to supply test-overlay preview requests
latest_album_art_bytes = None

# Config File Paths
if getattr(sys, 'frozen', False):
    # Running as a bundled executable: store config next to the executable
    base_dir = os.path.dirname(sys.executable)
else:
    # Running in standard python environment: store config next to app.py
    base_dir = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(base_dir, "config.json")

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                saved = json.load(f)
                # Deep merge with defaults to avoid missing keys
                for k, v in saved.items():
                    if k in shared_state['config']:
                        shared_state['config'][k] = v
            print("Loaded configuration from config.json")
        except Exception as e:
            print(f"Error loading config.json: {e}")

def save_config():
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(shared_state['config'], f, indent=4)
    except Exception as e:
        print(f"Error saving config.json: {e}")

# --- Volume Controller (pycaw) ---
class VolumeController:
    def __init__(self):
        self.last_volume = -1.0
        self.last_update_time = 0.0
        self.cached_session = None
        
    def set_volume(self, process_name, volume_level):
        if not HAS_PYCAW:
            return
            
        now = time.time()
        # Rate limit volume changes to 2Hz to prevent Windows Audio service spikes
        if now - self.last_update_time < 0.5:
            return
            
        if abs(volume_level - self.last_volume) < 0.01:
            return
            
        try:
            # Try utilizing the cached session directly
            if self.cached_session:
                try:
                    if self.cached_session.Process and self.cached_session.Process.name().lower() == process_name.lower():
                        volume = self.cached_session.SimpleAudioVolume
                        volume.SetMasterVolume(volume_level, None)
                        self.last_volume = volume_level
                        self.last_update_time = now
                        return
                except Exception:
                    self.cached_session = None # Cache invalidated, scan again
                    
            # Fallback to scanning active audio sessions
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                if session.Process and session.Process.name().lower() == process_name.lower():
                    self.cached_session = session
                    volume = session.SimpleAudioVolume
                    volume.SetMasterVolume(volume_level, None)
                    self.last_volume = volume_level
                    self.last_update_time = now
                    break
        except Exception:
            pass

volume_controller = VolumeController()

# --- Media Session Controller (winsdk) ---
class MediaMonitor(threading.Thread):
    def __init__(self, evt_queue):
        super().__init__(daemon=True)
        self.queue = evt_queue
        self.last_title = ""
        self.last_artist = ""
        self.last_play_state = None
        self.last_position = 0.0
        
    def run(self):
        # Create dedicated asyncio event loop for Windows Runtime COM interfaces
        asyncio.run(self.monitor_loop())
        
    async def get_thumbnail_bytes(self, thumb_ref):
        if not thumb_ref:
            return None
        try:
            from winsdk.windows.storage.streams import InputStreamOptions, DataReader, Buffer
            stream = await thumb_ref.open_read_async()
            size = stream.size
            if size == 0:
                return None
            buffer = Buffer(size)
            await stream.read_async(buffer, size, InputStreamOptions.READ_AHEAD)
            
            data = bytearray(buffer.length)
            reader = DataReader.from_buffer(buffer)
            reader.read_bytes(data)
            return bytes(data)
        except Exception:
            return None
        
    async def monitor_loop(self):
        global latest_album_art_bytes
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
        
        print("Winsdk Media Monitor thread started")
        
        while True:
            try:
                sessions_manager = await MediaManager.request_async()
                sessions_list = sessions_manager.get_sessions()
                
                session = None
                # Scan all active sessions to target Spotify specifically
                for s in sessions_list:
                    appid = s.source_app_user_model_id.lower()
                    if "spotify" in appid:
                        session = s
                        break
                
                # Fallback to general active session if Spotify not specifically found
                if not session:
                    session = sessions_manager.get_current_session()
                    
                if session:
                    props = await session.try_get_media_properties_async()
                    
                    # Also try to grab playback status (playing/paused)
                    playback_info = session.get_playback_info()
                    play_state = playback_info.playback_status if playback_info else None
                    
                    # Detect position rewind/restart
                    try:
                        timeline = session.get_timeline_properties() if hasattr(session, 'get_timeline_properties') else None
                        position = timeline.position.total_seconds() if (timeline and timeline.position) else 0.0
                    except Exception:
                        position = 0.0
                        
                    position_rewound = False
                    if position < self.last_position - 1.5:
                        position_rewound = True
                    self.last_position = position
                    
                    if props:
                        title = props.title
                        artist = props.artist
                        
                        # Detect change in track, playback status, or rewind
                        track_changed = (title != self.last_title or artist != self.last_artist)
                        state_changed = (play_state != self.last_play_state)
                        
                        if track_changed or state_changed or position_rewound:
                            self.last_title = title
                            self.last_artist = artist
                            self.last_play_state = play_state
                            
                            shared_state['track'] = title
                            shared_state['artist'] = artist
                            shared_state['album'] = props.album_title
                            
                            # Asynchronously read album art thumbnail
                            album_art_bytes = await self.get_thumbnail_bytes(props.thumbnail) if props.thumbnail else None
                            
                            latest_album_art_bytes = album_art_bytes
                            
                            # Put event in queue for overlay
                            self.queue.put({
                                "type": "track_change",
                                "title": title,
                                "artist": artist,
                                "album_art": album_art_bytes,
                                "force": False
                            })
                else:
                    if self.last_title != "No Track Playing":
                        self.last_title = "No Track Playing"
                        self.last_artist = "Unknown Artist"
                        self.last_play_state = None
                        
                        shared_state['track'] = "No Track Playing"
                        shared_state['artist'] = "Unknown Artist"
                        shared_state['album'] = ""
                        
                        latest_album_art_bytes = None
                        
                        self.queue.put({
                            "type": "track_change",
                            "title": "No Track Playing",
                            "artist": "Unknown Artist",
                            "album_art": None,
                            "force": False
                        })
            except Exception as e:
                # Silently catch winsdk startup anomalies if media players aren't active
                pass
                
            await asyncio.sleep(0.25)

    @staticmethod
    async def control_playback(action):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
        try:
            sessions_manager = await MediaManager.request_async()
            sessions_list = sessions_manager.get_sessions()
            
            session = None
            for s in sessions_list:
                if "spotify" in s.source_app_user_model_id.lower():
                    session = s
                    break
                    
            if not session:
                session = sessions_manager.get_current_session()
                
            if session:
                if action == "play":
                    await session.try_play_async()
                elif action == "pause":
                    await session.try_pause_async()
                elif action == "next":
                    await session.try_skip_next_async()
                elif action == "prev":
                    await session.try_skip_previous_async()
                return True
        except Exception as e:
            print(f"Media playback command error: {e}")
        return False

# --- UDP Telemetry Listener (Forza) ---
class TelemetryListener(threading.Thread):
    def __init__(self, evt_queue):
        super().__init__(daemon=True)
        self.queue = evt_queue
        self.running = True
        
    def run(self):
        # Bind socket based on config port
        port = shared_state['config']['udp_port']
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        try:
            sock.bind(("0.0.0.0", port))
            print(f"UDP Telemetry Listener bound to port {port}")
        except Exception as e:
            print(f"Error binding UDP socket to port {port}: {e}")
            return
            
        sock.settimeout(0.5) # 500ms heartbeat
        
        while self.running:
            try:
                data, addr = sock.recvfrom(1024)
                
                # Minimum size for Sled format is 232, Car Dash is 311/324/331
                if len(data) < 232:
                    continue
                    
                # Unpack core telemetry
                # Format mappings (Little-Endian '<')
                is_race_on = struct.unpack('<i', data[0:4])[0]
                rpm = struct.unpack('<f', data[16:20])[0]
                max_rpm = struct.unpack('<f', data[8:12])[0]
                
                # Speed vector mapping (floats 32, 36, 40)
                vx = struct.unpack('<f', data[32:36])[0]
                vy = struct.unpack('<f', data[36:40])[0]
                vz = struct.unpack('<f', data[40:44])[0]
                
                speed_mps = (vx**2 + vy**2 + vz**2)**0.5
                speed_mph = speed_mps * 2.23694
                speed_kmh = speed_mps * 3.6
                
                # Dash variables (Car Dash format only, len >= 311)
                if len(data) >= 311:
                    race_position = data[305]
                    gear = data[310]
                else:
                    race_position = 0
                    gear = 0
                    
                # Update status
                shared_state['is_race_on'] = is_race_on
                shared_state['rpm'] = rpm
                shared_state['max_rpm'] = max_rpm
                shared_state['speed_mph'] = speed_mph
                shared_state['speed_kmh'] = speed_kmh
                shared_state['race_position'] = race_position
                shared_state['gear'] = gear
                
                was_active = shared_state['telemetry_active']
                shared_state['telemetry_active'] = True
                
                # Put telemetry details in queue
                self.queue.put({
                    "type": "telemetry_update",
                    "is_race_on": is_race_on,
                    "race_position": race_position,
                    "speed_mph": speed_mph,
                    "rpm": rpm,
                    "gear": gear,
                    "active": True
                })
                
                # Apply Volume Automation
                self.process_volume_automation(speed_mph, is_race_on, race_position, active=True)
                
            except socket.timeout:
                # Telemetry lost (game paused, loading, or closed)
                if shared_state['telemetry_active']:
                    shared_state['telemetry_active'] = False
                    shared_state['is_race_on'] = 0
                    shared_state['race_position'] = 0
                    shared_state['speed_mph'] = 0.0
                    shared_state['rpm'] = 0.0
                    
                    self.queue.put({
                        "type": "telemetry_update",
                        "is_race_on": 0,
                        "race_position": 0,
                        "speed_mph": 0.0,
                        "rpm": 0.0,
                        "gear": 0,
                        "active": False
                    })
                    
                    # Apply menu volume ducking
                    self.process_volume_automation(0.0, 0, 0, active=False)
                    
            except Exception as e:
                print(f"Telemetry loop error: {e}")
                time.sleep(0.1)

    def process_volume_automation(self, speed_mph, is_race_on, race_position, active):
        config = shared_state['config']
        process_name = config['process_name']
        
        # 1. Menu Auto-Duck or Menu Auto-Pause
        in_freeroam = active and is_race_on == 1 and race_position == 0
        
        if not in_freeroam:
            # Menu, loading screen, paused, or currently racing in an event
            if config['enable_auto_duck']:
                volume_controller.set_volume(process_name, config['duck_volume'])
            elif config['enable_auto_pause'] and not active:
                # Pause Spotify (using winrt control) if we completely lose telemetry
                asyncio.run(MediaMonitor.control_playback("pause"))
            return
            
        # 2. Driving Speed-Based Volume Scaling
        if config['enable_speed_volume']:
            min_v = config['min_volume']
            max_v = config['max_volume']
            min_s = config['min_speed']
            max_s = config['max_speed']
            
            if speed_mph <= min_s:
                target_volume = min_v
            elif speed_mph >= max_s:
                target_volume = max_v
            else:
                fraction = (speed_mph - min_s) / (max_s - min_s)
                target_volume = min_v + fraction * (max_v - min_v)
                
            volume_controller.set_volume(process_name, target_volume)
        else:
            # Restore normal max volume if speed scaling is disabled
            volume_controller.set_volume(process_name, 1.0)

# --- Flask Server ---
if getattr(sys, 'frozen', False):
    bundle_dir = sys._MEIPASS
else:
    bundle_dir = os.path.dirname(os.path.abspath(__file__))

flask_app = Flask(
    __name__, 
    static_folder=os.path.join(bundle_dir, 'static'), 
    template_folder=os.path.join(bundle_dir, 'templates')
)

@flask_app.route('/')
def home():
    return render_template('index.html')

@flask_app.route('/api/state')
def get_state():
    return jsonify(shared_state)

@flask_app.route('/api/config', methods=['GET', 'POST'])
def handle_config():
    if request.method == 'POST':
        data = request.json
        for k, v in data.items():
            if k in shared_state['config']:
                shared_state['config'][k] = v
                
        save_config()
        
        # Send config update to overlay
        overlay_queue.put({
            "type": "config_change",
            "station_name": shared_state['config']['station_name'],
            "accent_color": shared_state['config']['accent_color'],
            "hud_side": shared_state['config']['hud_side']
        })
        return jsonify({"status": "success", "config": shared_state['config']})
    else:
        return jsonify(shared_state['config'])

@flask_app.route('/api/test-overlay', methods=['POST'])
def test_overlay():
    global latest_album_art_bytes
    # Force a mock track change event to display overlay for testing
    overlay_queue.put({
        "type": "track_change",
        "title": request.json.get("title", "SPEED DEMON"),
        "artist": request.json.get("artist", "THE RACING BANDITS"),
        "album_art": latest_album_art_bytes,
        "force": True # Bypasses freeroam verification
    })
    return jsonify({"status": "event_queued"})

@flask_app.route('/api/media-control', methods=['POST'])
def media_control():
    action = request.json.get("action", "")
    success = asyncio.run(MediaMonitor.control_playback(action))
    
    if success and action in ["next", "prev", "play"]:
        # Spawn a brief delayed thread to wait for Spotify state to update
        # and then dispatch a forced track change event to slide the overlay in
        def delayed_force_show():
            time.sleep(0.35)
            global latest_album_art_bytes
            overlay_queue.put({
                "type": "track_change",
                "title": shared_state['track'],
                "artist": shared_state['artist'],
                "album_art": latest_album_art_bytes,
                "force": True
            })
        threading.Thread(target=delayed_force_show, daemon=True).start()
        
    return jsonify({"success": success})

# SSE Endpoint for 30Hz dashboard streaming
@flask_app.route('/stream')
def stream_events():
    def event_stream():
        while True:
            # Package state JSON
            data = {
                'track': shared_state['track'],
                'artist': shared_state['artist'],
                'album': shared_state['album'],
                'is_race_on': shared_state['is_race_on'],
                'race_position': shared_state['race_position'],
                'gear': shared_state['gear'],
                'speed_mph': shared_state['speed_mph'],
                'rpm': shared_state['rpm'],
                'max_rpm': shared_state['max_rpm'],
                'telemetry_active': shared_state['telemetry_active']
            }
            yield f"data: {json.dumps(data)}\n\n"
            time.sleep(0.04) # 25Hz streaming rate (40ms interval)
    return Response(event_stream(), mimetype="text/event-stream")

# Start all threads
def init_app():
    load_config()
    
    # 1. Start winsdk media session observer
    media_thread = MediaMonitor(overlay_queue)
    media_thread.start()
    
    # 2. Start UDP telemetry listener
    telemetry_thread = TelemetryListener(overlay_queue)
    telemetry_thread.start()
    
    # 3. Start Flask web server in daemon thread
    flask_thread = threading.Thread(
        target=lambda: flask_app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False),
        daemon=True
    )
    flask_thread.start()
    
    print("\n-----------------------------------------------------")
    print(" Forza Spotify Link Core Started!")
    print(" Web Dashboard: http://localhost:5000")
    print(" Telemetry Port: UDP 5400")
    print("-----------------------------------------------------\n")

if __name__ == "__main__":
    from overlay import OverlayWindow
    
    init_app()
    
    # Run the Tkinter overlay on the main process thread (blocking)
    overlay = OverlayWindow(overlay_queue, shared_state['config'])
    overlay.start()

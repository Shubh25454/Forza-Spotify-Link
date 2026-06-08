// --- DOM Elements ---
const telemetryPill = document.getElementById('status-telemetry');
const telemetryText = telemetryPill.querySelector('.status-text');
const speedText = document.getElementById('hud-speed');
const gearText = document.getElementById('hud-gear');
const rpmText = document.getElementById('hud-rpm-value');
const rpmBar = document.getElementById('hud-rpm-bar');
const redlineAlert = document.getElementById('redline-flash');

const songTitleText = document.getElementById('song-title');
const songArtistText = document.getElementById('song-artist');
const playBtn = document.querySelector('.btn-play');
const pauseBtn = document.querySelector('.btn-pause');

// Config Form Fields
const stationNameInput = document.getElementById('station_name');
const processNameInput = document.getElementById('process_name');
const enableSpeedVolCheckbox = document.getElementById('enable_speed_volume');
const enableAutoDuckCheckbox = document.getElementById('enable_auto_duck');
const enableAutoPauseCheckbox = document.getElementById('enable_auto_pause');

const minVolSlider = document.getElementById('min_volume');
const maxVolSlider = document.getElementById('max_volume');
const minSpeedSlider = document.getElementById('min_speed');
const maxSpeedSlider = document.getElementById('max_speed');
const duckVolSlider = document.getElementById('duck_volume');

// Config Label Displays
const volLimitsText = document.getElementById('vol-limits-text');
const speedRangeText = document.getElementById('speed-range-text');
const duckVolText = document.getElementById('duck-vol-text');

let currentAccent = "#ff007f"; // Track current accent color

// --- Initialize Page & Load Config ---
document.addEventListener('DOMContentLoaded', () => {
    loadConfig();
    setupEventListeners();
    startEventStream();
});

// Fetch current configuration from Flask API
function loadConfig() {
    fetch('/api/config')
        .getJsonOrError()
        .then(config => {
            // Set fields
            stationNameInput.value = config.station_name;
            processNameInput.value = config.process_name;
            enableSpeedVolCheckbox.checked = config.enable_speed_volume;
            enableAutoDuckCheckbox.checked = config.enable_auto_duck;
            enableAutoPauseCheckbox.checked = config.enable_auto_pause;
            
            minVolSlider.value = config.min_volume;
            maxVolSlider.value = config.max_volume;
            minSpeedSlider.value = config.min_speed;
            maxSpeedSlider.value = config.max_speed;
            duckVolSlider.value = config.duck_volume;
            
            // Set visual accent theme
            setThemeAccent(config.accent_color, false);
            
            // Set HUD Screen Side
            document.getElementById('hud_side').value = config.hud_side || 'left';
            
            // Trigger UI updates
            updateSliderLabels();
            toggleSliderGroups();
        })
        .catch(err => console.error("Error loading config:", err));
}

// Helper to handle promise errors cleanly
Promise.prototype.getJsonOrError = function() {
    return this.then(res => {
        if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
        return res.json();
    });
};

function setupEventListeners() {
    // Dynamic text label updates for sliders
    minVolSlider.addEventListener('input', updateSliderLabels);
    maxVolSlider.addEventListener('input', updateSliderLabels);
    minSpeedSlider.addEventListener('input', updateSliderLabels);
    maxSpeedSlider.addEventListener('input', updateSliderLabels);
    duckVolSlider.addEventListener('input', updateSliderLabels);
    
    // Group disable styling when toggles are turned off
    enableSpeedVolCheckbox.addEventListener('change', toggleSliderGroups);
    enableAutoDuckCheckbox.addEventListener('change', toggleSliderGroups);
    
    // Auto-save when HUD Screen Side option changes
    document.getElementById('hud_side').addEventListener('change', saveConfiguration);
}

function updateSliderLabels() {
    const minVol = Math.round(minVolSlider.value * 100);
    const maxVol = Math.round(maxVolSlider.value * 100);
    volLimitsText.textContent = `${minVol}% - ${maxVol}%`;
    
    const minSpeed = minSpeedSlider.value;
    const maxSpeed = maxSpeedSlider.value;
    speedRangeText.textContent = `${minSpeed} - ${maxSpeed} MPH`;
    
    const duckVol = Math.round(duckVolSlider.value * 100);
    duckVolText.textContent = `${duckVol}%`;
}

function toggleSliderGroups() {
    const speedGroup = document.getElementById('speed-volume-settings');
    if (enableSpeedVolCheckbox.checked) {
        speedGroup.classList.remove('disabled');
    } else {
        speedGroup.classList.add('disabled');
    }
    
    const duckGroup = document.getElementById('auto-duck-settings');
    if (enableAutoDuckCheckbox.checked) {
        duckGroup.classList.remove('disabled');
    } else {
        duckGroup.classList.add('disabled');
    }
}

// Update accent color theme across stylesheet variables
function setThemeAccent(hexColor, sendUpdate = true) {
    currentAccent = hexColor;
    
    // Update CSS Custom Properties
    document.documentElement.style.setProperty('--accent', hexColor);
    
    // Compute a softer transparent glow version for shadows
    // Hex to RGB
    const r = parseInt(hexColor.slice(1, 3), 16);
    const g = parseInt(hexColor.slice(3, 5), 16);
    const b = parseInt(hexColor.slice(5, 7), 16);
    document.documentElement.style.setProperty('--accent-glow', `rgba(${r}, ${g}, ${b}, 0.35)`);
    
    // Toggle active class on color selector buttons
    document.querySelectorAll('.color-dot').forEach(dot => {
        // Normalize colors to compare hex values
        const isMatch = rgbToHex(dot.style.backgroundColor) === hexColor.toLowerCase();
        dot.classList.toggle('active', isMatch);
    });
    
    if (sendUpdate) {
        // Proactively update color config on server
        saveConfiguration();
    }
}

function rgbToHex(rgbStr) {
    const rgb = rgbStr.match(/\d+/g);
    if (!rgb) return "";
    return "#" + ((1 << 24) + (parseInt(rgb[0]) << 16) + (parseInt(rgb[1]) << 8) + parseInt(rgb[2])).toString(16).slice(1);
}

// --- Save Config via API ---
function saveConfiguration() {
    const data = {
        station_name: stationNameInput.value,
        process_name: processNameInput.value,
        enable_speed_volume: enableSpeedVolCheckbox.checked,
        enable_auto_duck: enableAutoDuckCheckbox.checked,
        enable_auto_pause: enableAutoPauseCheckbox.checked,
        min_volume: parseFloat(minVolSlider.value),
        max_volume: parseFloat(maxVolSlider.value),
        min_speed: parseInt(minSpeedSlider.value),
        max_speed: parseInt(maxSpeedSlider.value),
        duck_volume: parseFloat(duckVolSlider.value),
        accent_color: currentAccent,
        hud_side: document.getElementById('hud_side').value
    };
    
    fetch('/api/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .getJsonOrError()
    .then(res => {
        console.log("Configuration saved successfully", res);
    })
    .catch(err => {
        alert("Failed to save settings: " + err.message);
    });
}

// --- Media & HUD Interaction API ---
function sendMediaControl(action) {
    fetch('/api/media-control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: action })
    });
}

function triggerHUDTest() {
    fetch('/api/test-overlay', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            title: songTitleText.textContent,
            artist: songArtistText.textContent
        })
    });
}

// --- Real-time SSE Stream ---
function startEventStream() {
    const sse = new EventSource('/stream');
    
    sse.onmessage = (event) => {
        const data = JSON.parse(event.data);
        
        // 1. Update Telemetry connection status
        if (data.telemetry_active) {
            telemetryPill.classList.remove('disconnected');
            telemetryPill.classList.add('active');
            telemetryText.textContent = "ONLINE";
        } else {
            telemetryPill.classList.remove('active');
            telemetryPill.classList.add('disconnected');
            telemetryText.textContent = "OFFLINE";
        }
        
        // 2. Update Speedometer
        const speed = Math.round(data.speed_mph);
        speedText.textContent = speed;
        
        // 3. Update Gear (0 = Neutral, 15 = Reverse, otherwise 1-10)
        let gear = data.gear;
        if (gear === 0) {
            gearText.textContent = "N";
        } else if (gear === 15) {
            gearText.textContent = "R";
        } else {
            gearText.textContent = gear;
        }
        
        // 4. Update Tachometer (RPM progress bar & redline flasher)
        const rpm = Math.round(data.rpm);
        const maxRpm = Math.round(data.max_rpm) || 8000;
        rpmText.textContent = rpm;
        
        const rpmPercent = Math.min(100, Math.max(0, (rpm / maxRpm) * 100));
        rpmBar.style.width = `${rpmPercent}%`;
        
        // Trigger glowing shifts warnings at 90%+ RPM
        const isRedline = rpmPercent >= 90;
        redlineAlert.style.display = isRedline ? "block" : "none";
        rpmBar.classList.toggle('redline-flash', isRedline);
        
        // 5. Update Spotify info
        const title = data.track || "NO TRACK PLAYING";
        const artist = data.artist || "UNKNOWN ARTIST";
        
        songTitleText.textContent = title;
        songArtistText.textContent = artist;
        
        // Toggle play/pause buttons state visually
        if (title !== "NO TRACK PLAYING") {
            playBtn.style.display = "none";
            pauseBtn.style.display = "flex";
        } else {
            playBtn.style.display = "flex";
            pauseBtn.style.display = "none";
        }
    };
    
    sse.onerror = (err) => {
        console.warn("Event stream error, reconnecting...", err);
        // Browser handles EventSource reconnection automatically
    };
}

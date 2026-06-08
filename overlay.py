# -*- coding: utf-8 -*-
"""
Forza Spotify Link - HUD Overlay
Implements a transparent, click-through, always-on-top floating notification
that mimics the Forza Horizon in-game radio station HUD using a canvas layout.
Features high-performance canvas item translating to eliminate visual lag.
"""

import tkinter as tk
from tkinter import font
import ctypes
import os
import queue
from PIL import Image, ImageTk, ImageDraw, ImageFont
from io import BytesIO

class OverlayWindow:
    def __init__(self, event_queue, config):
        self.queue = event_queue
        self.config = config
        
        # Enable high DPI awareness on Windows to prevent blurry text and geometry mismatch
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2) # PROCESS_PER_MONITOR_DPI_AWARE
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
                
        # Query DPI scale factor
        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88) # 88 = LOGPIXELSX
            ctypes.windll.user32.ReleaseDC(0, hdc)
            self.scale = dpi / 96.0
        except Exception:
            self.scale = 1.0
            
        # Initialize Tkinter
        self.root = tk.Tk()
        self.root.title("Forza Spotify HUD")
        
        # Dimensions (slighly taller for the vertically stacked layout)
        self.width = int(420 * self.scale)
        self.height = int(240 * self.scale)
        
        # Default positioning parameters
        self.screen_width = self.root.winfo_screenwidth()
        self.screen_height = self.root.winfo_screenheight()
        
        # Configure configuration variables
        self.accent_color = self.config.get("accent_color", "#ff007f")
        self.hud_side = self.config.get("hud_side", "left").lower()
        self.art_size = int(80 * self.scale)
        
        # Calculate stationary window dimensions and coordinates
        self.update_window_position()
        
        # Cache for station logo to avoid laggy recreation at 60 FPS
        self.station_logo_image = None
        self.station_logo_image_name = None
        self.station_logo_image_color = None
        
        # Window settings: borderless, always-on-top, toolwindow (no taskbar icon)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        
        # Transparency Color Key setup (makes #000001 completely transparent in Windows)
        self.root.wm_attributes("-transparentcolor", "#000001")
        self.root.configure(bg="#000001")
        
        # Setup UI Canvas and Fonts
        self.setup_ui()
        
        # Make window click-through using Windows APIs via ctypes
        self.make_click_through()
        
        # Animation and state variables
        self.is_visible = False
        self.is_previewing = False
        self.hide_job = None
        
        # Telemetry state tracking
        self.is_race_on = 0
        self.race_position = 0
        self.telemetry_active = False
        
        # Song Meta States
        self.current_title = "NO TRACK PLAYING"
        self.current_artist = "UNKNOWN ARTIST"
        
        # Initial Render
        self.render_hud()
        
        # Start queue polling loop
        self.root.after(50, self.check_queue)
        
    def update_window_position(self):
        """Places the window at a fixed screen location and adjusts slide-in direction."""
        self.margin_x = int(40 * self.scale)
        
        if self.hud_side == "left":
            # Float higher on the left side to clear the mini-map (typically 280px margin)
            self.margin_y = int(280 * self.scale)
            self.target_x = self.margin_x
        else:
            # Standard right-side HUD float
            self.margin_y = int(120 * self.scale)
            self.target_x = self.screen_width - self.width - self.margin_x
            
        self.y = self.screen_height - self.height - self.margin_y
        
        # Fix the window coordinates permanently on the screen
        self.root.geometry(f"{self.width}x{self.height}+{self.target_x}+{self.y}")
        
        # Set canvas translate offset based on direction
        if not getattr(self, 'is_visible', False):
            self.offset_x = -self.width if self.hud_side == "left" else self.width

    def add_rounded_corners(self, pil_img, radius):
        mask = Image.new("L", pil_img.size, 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle([0, 0, pil_img.size[0] - 1, pil_img.size[1] - 1], radius, fill=255)
        
        output = Image.new("RGBA", pil_img.size, (0, 0, 0, 0))
        output.paste(pil_img, (0, 0), mask=mask)
        
        # Draw a subtle 1px semi-transparent white outline on the rounded edges
        draw_output = ImageDraw.Draw(output)
        draw_output.rounded_rectangle([0, 0, pil_img.size[0] - 1, pil_img.size[1] - 1], radius, outline=(255, 255, 255, 38), width=1)
        return output

    def set_opacity(self, alpha_val):
        """Sets the layered window alpha transparency using native Windows APIs."""
        try:
            hwnd = self.root.winfo_id()
            # LWA_COLORKEY = 0x1, LWA_ALPHA = 0x2 (Combined = 3)
            # Color key 0x010000 corresponds to RGB(0, 0, 1) / #000001
            ctypes.windll.user32.SetLayeredWindowAttributes(hwnd, 0x010000, int(alpha_val * 255), 3)
        except Exception as e:
            print(f"Error setting opacity: {e}", flush=True)

    def get_placeholder_art(self):
        # Create a beautiful dark grey placeholder image with a CD/vinyl grooves look
        img = Image.new("RGBA", (self.art_size, self.art_size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        # Draw base rounded background (sleek dark sleeve)
        radius = int(8 * self.scale)
        draw.rounded_rectangle([0, 0, self.art_size - 1, self.art_size - 1], radius, fill="#1c1917") # stone-800
        
        # Draw a vinyl/CD circle in the center
        center = self.art_size // 2
        vinyl_radius = int(26 * self.scale)
        draw.ellipse(
            [center - vinyl_radius, center - vinyl_radius, center + vinyl_radius, center + vinyl_radius],
            fill="#09090b", # zinc-950
            outline="#27272a", # zinc-800
            width=1
        )
        
        # Draw concentric vinyl grooves
        for r_offset in [6, 12, 18]:
            r = vinyl_radius - int(r_offset * self.scale)
            if r > 5:
                draw.ellipse(
                    [center - r, center - r, center + r, center + r],
                    outline="#1c1917", # stone-800
                    width=1
                )
                
        # Draw center label (accent color)
        inner_label_r = int(8 * self.scale)
        draw.ellipse(
            [center - inner_label_r, center - inner_label_r, center + inner_label_r, center + inner_label_r],
            fill=self.accent_color
        )
        
        # Draw center spindle hole (dark center)
        spindle_r = int(2 * self.scale)
        draw.ellipse(
            [center - spindle_r, center - spindle_r, center + spindle_r, center + spindle_r],
            fill="#09090b"
        )
        
        # Round the placeholder itself for styling consistency
        return ImageTk.PhotoImage(self.add_rounded_corners(img, radius))

    def get_station_logo_image(self, name):
        """Generates a bold stylized logo with a thick black stroke outline using Pillow."""
        font_family = "Impact" if "Impact" in font.families() else ("Bahnschrift" if "Bahnschrift" in font.families() else "Arial")
        font_size = int(26 * self.scale)
        
        try:
            pil_font = ImageFont.truetype(f"{font_family.lower()}.ttf", font_size)
        except Exception:
            try:
                pil_font = ImageFont.truetype("impact.ttf", font_size)
            except Exception:
                pil_font = ImageFont.load_default()
        
        text = name.upper()
        
        try:
            bbox = pil_font.getbbox(text)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
        except Exception:
            tw, th = pil_font.getsize(text)
            
        stroke_width = max(2, int(4 * self.scale))
        img_w = tw + stroke_width * 2 + 10
        img_h = th + stroke_width * 2 + 10
        
        img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        draw.text(
            (stroke_width + 2, stroke_width),
            text,
            font=pil_font,
            fill=self.accent_color,
            stroke_width=stroke_width,
            stroke_fill="#000000"
        )
        
        return ImageTk.PhotoImage(img)

    def draw_rounded_rect(self, canvas, x1, y1, x2, y2, r, color):
        """Draws a rounded solid rectangle on the Canvas."""
        d = r * 2
        canvas.create_oval(x1, y1, x1 + d, y1 + d, fill=color, outline=color)
        canvas.create_oval(x2 - d, y1, x2, y1 + d, fill=color, outline=color)
        canvas.create_oval(x1, y2 - d, x1 + d, y2, fill=color, outline=color)
        canvas.create_oval(x2 - d, y2 - d, x2, y2, fill=color, outline=color)
        canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=color, outline=color)
        canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=color, outline=color)

    def setup_ui(self):
        # Create transparent canvas
        self.canvas = tk.Canvas(
            self.root,
            width=self.width,
            height=self.height,
            bg="#000001",
            highlightthickness=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        # Setup fonts
        font_family = "Bahnschrift" if "Bahnschrift" in font.families() else "Arial"
        self.horizon_font = font.Font(family=font_family, size=9, weight="bold")
        self.title_font = font.Font(family=font_family, size=13, weight="bold")
        self.artist_font = font.Font(family=font_family, size=11, weight="normal")
        
        # Load default vinyl art
        self.placeholder_image = self.get_placeholder_art()

    def render_hud(self):
        """Redraws HUD visual elements shifted by self.offset_x inside the stationary canvas."""
        self.canvas.delete("all")
        
        # All elements start at the same horizontal margin for the vertical stack
        x_start = int(15 * self.scale) + self.offset_x
        
        # 1. Draw "HORIZON" label
        self.canvas.create_text(
            x_start, int(8 * self.scale),
            text="HORIZON",
            font=self.horizon_font,
            fill="#ffffff",
            anchor=tk.NW
        )
        
        # 2. Draw outlined custom Station Logo
        station_name = self.config.get("station_name", "SPOTIFY RADIO")
        if (self.station_logo_image is None or 
            getattr(self, 'station_logo_image_name', None) != station_name or 
            getattr(self, 'station_logo_image_color', None) != self.accent_color):
            self.station_logo_image = self.get_station_logo_image(station_name)
            self.station_logo_image_name = station_name
            self.station_logo_image_color = self.accent_color
            
        self.canvas.create_image(x_start - int(4 * self.scale), int(18 * self.scale), image=self.station_logo_image, anchor=tk.NW)
        
        # 3. Draw Rounded Album Art (between the logo and song details)
        art_image = getattr(self, 'active_art_image', self.placeholder_image)
        self.canvas.create_image(x_start, int(58 * self.scale), image=art_image, anchor=tk.NW)
        
        # 4. Draw Song Title Box
        title_text = self.current_title
        if len(title_text) > 30:
            title_text = title_text[:27] + "..."
            
        tw_title = self.title_font.measure(title_text)
        th_title = self.title_font.metrics("linespace")
        
        box_r = int(5 * self.scale)
        pad_x = int(12 * self.scale)
        pad_y = int(5 * self.scale)
        
        bx1 = x_start
        by1 = int(146 * self.scale)
        bx2 = bx1 + tw_title + pad_x * 2
        by2 = by1 + th_title + pad_y * 2
        
        self.draw_rounded_rect(self.canvas, bx1, by1, bx2, by2, box_r, "#4b5563") # slate-600
        
        # Title text (yellow)
        self.canvas.create_text(
            bx1 + pad_x, by1 + pad_y,
            text=title_text,
            font=self.title_font,
            fill="#eef20f",
            anchor=tk.NW
        )
        
        # 5. Draw Artist Name Box
        artist_text = self.current_artist
        if len(artist_text) > 40:
            artist_text = artist_text[:37] + "..."
            
        tw_artist = self.artist_font.measure(artist_text)
        th_artist = self.artist_font.metrics("linespace")
        
        ax1 = x_start
        ay1 = by2 + int(6 * self.scale)
        ax2 = ax1 + tw_artist + pad_x * 2
        ay2 = ay1 + th_artist + pad_y * 2
        
        self.draw_rounded_rect(self.canvas, ax1, ay1, ax2, ay2, box_r, "#4b5563") # slate-600
        
        # Artist text (white)
        self.canvas.create_text(
            ax1 + pad_x, ay1 + pad_y,
            text=artist_text,
            font=self.artist_font,
            fill="#ffffff",
            anchor=tk.NW
        )

    def make_click_through(self):
        self.root.update()
        hwnd = self.root.winfo_id()
        
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_LAYERED = 0x00080000
        
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TRANSPARENT | WS_EX_LAYERED)
        
        # Explicitly set alpha to 0 initially, preserving color key transparency (0x010000)
        ctypes.windll.user32.SetLayeredWindowAttributes(hwnd, 0x010000, 0, 3)
        
        # Refresh window styles
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020
        ctypes.windll.user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
        )
        
    def check_queue(self):
        try:
            while True:
                event = self.queue.get_nowait()
                print(f"[Overlay] Received event: {event}", flush=True)
                try:
                    self.handle_event(event)
                except Exception as e:
                    print(f"Error handling overlay event: {e}", flush=True)
                self.queue.task_done()
        except queue.Empty:
            pass
            
        self.root.after(50, self.check_queue)
        
    def handle_event(self, event):
        evt_type = event.get("type")
        
        if evt_type == "config_change":
            self.accent_color = event.get("accent_color", "#ff007f")
            new_side = event.get("hud_side", "left").lower()
            
            # Update local configuration dict values
            if "station_name" in event:
                self.config["station_name"] = event["station_name"]
            if "hud_side" in event:
                self.config["hud_side"] = event["hud_side"]
            
            # Reposition static window coordinates if the side is toggled
            if new_side != self.hud_side:
                self.hud_side = new_side
                self.update_window_position()
                
            self.placeholder_image = self.get_placeholder_art()
            self.render_hud()
            
        elif evt_type == "telemetry_update":
            self.is_race_on = event.get("is_race_on", 0)
            self.race_position = event.get("race_position", 0)
            self.telemetry_active = event.get("active", False)
            
            in_freeroam = self.is_race_on == 1 and self.race_position == 0
            
            if not self.is_previewing:
                if self.is_visible and not in_freeroam:
                    self.trigger_slide_out(instant=True)
                
        elif evt_type == "track_change":
            title = event.get("title") or "NO TRACK PLAYING"
            artist = event.get("artist") or "UNKNOWN ARTIST"
            
            self.current_title = title
            self.current_artist = artist
            
            force = event.get("force", False)
            if force:
                self.is_previewing = True
            else:
                self.is_previewing = False
            
            art_bytes = event.get("album_art")
            if art_bytes:
                try:
                    pil_img = Image.open(BytesIO(art_bytes))
                    pil_img = pil_img.resize((self.art_size, self.art_size), Image.Resampling.LANCZOS)
                    pil_img = self.add_rounded_corners(pil_img, int(8 * self.scale))
                    self.active_art_image = ImageTk.PhotoImage(pil_img)
                except Exception as e:
                    print(f"Error loading album art: {e}")
                    if hasattr(self, 'active_art_image'):
                        delattr(self, 'active_art_image')
            else:
                if not force:
                    if hasattr(self, 'active_art_image'):
                        delattr(self, 'active_art_image')
            
            self.render_hud()
            
            in_freeroam = self.is_race_on == 1 and self.race_position == 0
            
            if title == "NO TRACK PLAYING":
                self.trigger_slide_out(instant=False)
            elif in_freeroam or force:
                self.trigger_slide_in()
                
    def trigger_slide_in(self):
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
            self.hide_job = None
            
        self.is_visible = True
        
        # Reset canvas offset based on HUD screen side
        self.offset_x = -self.width if self.hud_side == "left" else self.width
        self.set_opacity(0.95) 
        self.animate_slide_in()
        
    def animate_slide_in(self):
        arrived = False
        if self.hud_side == "left":
            if self.offset_x < 0:
                step = max(3, int(abs(self.offset_x) / 4))
                self.offset_x += step
                if self.offset_x >= 0:
                    self.offset_x = 0
                    arrived = True
            else:
                arrived = True
        else: # right
            if self.offset_x > 0:
                step = max(3, int(self.offset_x / 4))
                self.offset_x -= step
                if self.offset_x <= 0:
                    self.offset_x = 0
                    arrived = True
            else:
                arrived = True
                
        self.render_hud()
        
        if not arrived:
            self.root.after(16, self.animate_slide_in) # 60 FPS (approx 16ms refresh)
        else:
            self.hide_job = self.root.after(6000, self.trigger_slide_out)
            
    def trigger_slide_out(self, instant=False):
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
            self.hide_job = None
            
        if instant:
            self.offset_x = -self.width if self.hud_side == "left" else self.width
            self.set_opacity(0.0)
            self.render_hud()
            self.is_visible = False
            self.is_previewing = False
        else:
            self.animate_slide_out()
            
    def animate_slide_out(self):
        finished = False
        if self.hud_side == "left":
            target_offset = -self.width
            if self.offset_x > target_offset:
                distance = abs(self.offset_x - target_offset)
                step = max(3, int(distance / 5))
                self.offset_x -= step
                if self.offset_x <= target_offset:
                    self.offset_x = target_offset
                    finished = True
            else:
                finished = True
        else: # right
            target_offset = self.width
            if self.offset_x < target_offset:
                distance = abs(target_offset - self.offset_x)
                step = max(3, int(distance / 5))
                self.offset_x += step
                if self.offset_x >= target_offset:
                    self.offset_x = target_offset
                    finished = True
            else:
                finished = True
                
        self.render_hud()
        
        if not finished:
            self.root.after(16, self.animate_slide_out) # 60 FPS refresh
        else:
            self.set_opacity(0.0)
            self.is_visible = False
            self.is_previewing = False
            
    def start(self):
        self.root.mainloop()

# For direct local testing
if __name__ == "__main__":
    import time
    import threading
    
    q = queue.Queue()
    conf = {"station_name": "Block Party", "accent_color": "#ff007f", "hud_side": "left"}
    overlay = OverlayWindow(q, conf)
    
    # Mock event sender thread
    def send_mock_events():
        time.sleep(2)
        print("Sending mock track change...")
        q.put({
            "type": "track_change",
            "title": "Pop Pop (feat. KZ)",
            "artist": "Von Boch, Sparrow & Barbossa",
            "album_art": None,
            "force": True # Bypass freeroam check for test
        })
        
    threading.Thread(target=send_mock_events, daemon=True).start()
    overlay.start()

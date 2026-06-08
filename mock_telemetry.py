# -*- coding: utf-8 -*-
"""
Forza Spotify Link - Mock Telemetry Simulator
Simulates a car driving in Forza Horizon by packing and sending
UDP telemetry data packets to localhost on port 5400.
"""

import socket
import struct
import time
import math

UDP_IP = "127.0.0.1"
UDP_PORT = 5400

print(f"Forza Simulation Tool started.")
print(f"Broadcasting mock telemetry packets to {UDP_IP}:{UDP_PORT}...")
print("Press Ctrl+C to stop simulation.\n")

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

# Simulation parameters
is_race_on = 1
max_rpm = 8000.0
idle_rpm = 1000.0
current_rpm = idle_rpm
speed_mph = 0.0
gear = 1
race_position = 0 # 0 = Freeroam!

timestamp_ms = 0
start_time = time.time()

# Simple physics model for simulation
accel_rate = 1.2
decel_rate = 1.5
gear_ratios = [0, 3.5, 2.5, 1.8, 1.4, 1.1, 0.9, 0.7] # Gears 1 to 7
max_gear = 7

try:
    while True:
        elapsed = time.time() - start_time
        timestamp_ms = int(elapsed * 1000) & 0xFFFFFFFF
        
        # Simulate an acceleration and deceleration loop (cycles every 30 seconds)
        cycle = elapsed % 30
        
        if cycle < 18:
            # Accelerating phase
            throttle = 1.0
            braking = 0.0
            
            if gear == 0:
                gear = 1
            
            # Simple automatic gear shifting logic based on RPM
            if current_rpm > 7200 and gear < max_gear:
                print(f"[Shift] Up to gear {gear + 1}")
                gear += 1
                current_rpm = 4000.0 # Drop RPM on shift
                time.sleep(0.15) # Simulated clutch shift lag
                continue
                
            # Speed increases based on throttle and current gear ratio
            speed_mph += (throttle * accel_rate * (1.5 / gear_ratios[gear]))
            # Calculate RPM from speed and gear ratio
            target_rpm = idle_rpm + (speed_mph * gear_ratios[gear] * 40.0)
            current_rpm = min(max_rpm - 200, target_rpm)
            
        elif cycle < 24:
            # Coasting / Braking phase
            throttle = 0.0
            braking = 0.8
            
            # Speed decreases
            speed_mph = max(0.0, speed_mph - (braking * decel_rate))
            
            # Gear downshifts as speed drops
            if speed_mph < 20.0 and gear > 1:
                gear = 1
            elif speed_mph < 40.0 and gear > 2:
                gear = 2
            elif speed_mph < 70.0 and gear > 3:
                gear = 3
            elif speed_mph < 100.0 and gear > 4:
                gear = 4
                
            target_rpm = idle_rpm + (speed_mph * gear_ratios[gear] * 40.0)
            current_rpm = max(idle_rpm, target_rpm)
            
        else:
            # Stationary / Idle phase
            throttle = 0.0
            braking = 1.0
            speed_mph = 0.0
            gear = 0 # Neutral
            current_rpm = idle_rpm + (math.sin(elapsed * 4) * 50) # Idle flutter
            
        # Convert speed in MPH back to m/s vector components for the packet
        # speed_mps = speed_mph / 2.23694
        # We'll just put all velocity in the Forward vector (vz)
        vz = speed_mph / 2.23694
        vx = 0.0
        vy = 0.0
        
        # Create byte buffer of 311 bytes (enough to cover RacePosition and Gear)
        buf = bytearray(311)
        
        # Pack fields into buffer at specific offsets
        struct.pack_into('<i', buf, 0, is_race_on)       # IsRaceOn (int32)
        struct.pack_into('<I', buf, 4, timestamp_ms)     # TimestampMS (uint32)
        struct.pack_into('<f', buf, 8, max_rpm)          # EngineMaxRpm (float32)
        struct.pack_into('<f', buf, 12, idle_rpm)        # EngineIdleRpm (float32)
        struct.pack_into('<f', buf, 16, current_rpm)     # CurrentEngineRpm (float32)
        
        struct.pack_into('<f', buf, 32, vx)              # VelocityX (float32)
        struct.pack_into('<f', buf, 36, vy)              # VelocityY (float32)
        struct.pack_into('<f', buf, 40, vz)              # VelocityZ (float32)
        
        buf[305] = race_position                          # RacePosition (uint8)
        buf[310] = gear                                   # Gear (uint8)
        
        # Send to server
        sock.sendto(buf, (UDP_IP, UDP_PORT))
        
        # Output info in console
        print(f"Simulating: Speed={speed_mph:.1f} MPH | Gear={gear if gear > 0 else 'N'} | RPM={current_rpm:.0f} | Freeroam", end="\r")
        
        # Send packets at 60Hz (matches real game rate)
        time.sleep(1.0 / 60.0)

except KeyboardInterrupt:
    print("\nSimulation stopped.")

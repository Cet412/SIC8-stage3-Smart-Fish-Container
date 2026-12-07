#!/usr/bin/env python3
"""
SIC8 Data Logger — Raw MQTT → CSV
Subscribe topic, collect raw readings per 2 sec, append to CSV per session.
Manual session control: input session_id at start, Ctrl+C to stop.
"""

import paho.mqtt.client as mqtt
import json
import csv
import os
import sys
import signal
from datetime import datetime
from pathlib import Path

# ===== CONFIG =====
BROKER = "broker.emqx.io"
BASE   = "sic8/namakamu/a7x92"
DATA_TOPIC = f"{BASE}/data"
LOGS_DIR = "logs"

# ===== GLOBALS =====
mqtt_client = None
csv_file = None
csv_writer = None
session_id = None
running = True
message_count = 0

def setup_csv(session_date, sid):
    """Create logs dir and CSV file with header."""
    Path(LOGS_DIR).mkdir(exist_ok=True)
    csv_path = os.path.join(LOGS_DIR, f"{session_date}.csv")
    
    # Header: timestamp | session_id | temp | rh | mq_ratio | mq_ppm | status | label
    file_exists = os.path.exists(csv_path)
    f = open(csv_path, "a", newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=[
        "timestamp", "session_id", "temp", "rh", "mq_ratio", "mq_ppm", "status", "label"
    ])
    if not file_exists:
        writer.writeheader()
    return f, writer, csv_path

def on_connect(client, userdata, flags, rc, properties=None):
    """MQTT connect callback."""
    if rc == 0:
        print(f"[✓] Connected to {BROKER}")
        client.subscribe(DATA_TOPIC)
        print(f"[✓] Subscribed to {DATA_TOPIC}")
    else:
        print(f"[✗] Connection failed: code {rc}")

def on_disconnect(client, userdata, rc, properties=None):
    """MQTT disconnect callback."""
    if rc != 0:
        print(f"[!] Unexpected disconnect: code {rc}")

def on_message(client, userdata, msg):
    """MQTT message callback. Parse JSON & write to CSV."""
    global message_count, csv_writer, csv_file
    
    try:
        payload = msg.payload.decode("utf-8", errors="ignore")
        data = json.loads(payload)
        
        # Normalize fields
        row = {
            "timestamp": data.get("timestamp", ""),
            "session_id": data.get("session_id", session_id),
            "temp": data.get("temp", ""),
            "rh": data.get("rh", ""),
            "mq_ratio": data.get("mq_ratio", ""),
            "mq_ppm": data.get("mq_ppm", ""),
            "status": data.get("status", ""),
            "label": ""  # Empty for manual annotation
        }
        
        # Write to CSV
        csv_writer.writerow(row)
        csv_file.flush()
        
        message_count += 1
        if message_count % 15 == 0:  # Log every 30 sec (15 × 2 sec)
            temp_str = f"{row['temp']:.1f}°C" if row['temp'] else "N/A"
            rh_str = f"{row['rh']:.1f}%" if row['rh'] else "N/A"
            print(f"[✓] {message_count:5d} | {row['timestamp']} | {temp_str:>7} | {rh_str:>6} | {row['status']}")
    
    except json.JSONDecodeError:
        print(f"[!] Invalid JSON: {payload[:50]}")
    except Exception as e:
        print(f"[!] Error processing message: {e}")

def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully."""
    global running
    print("\n[!] Stop signal received...")
    running = False
    if mqtt_client:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()

def main():
    """Main logger loop."""
    global mqtt_client, csv_file, csv_writer, session_id
    
    print("=" * 70)
    print("SIC8 Data Logger — MQTT to CSV")
    print("=" * 70)
    
    # Input session ID
    session_id = input("\n[?] Enter session ID (e.g., SIC8-001): ").strip()
    if not session_id:
        print("[✗] Session ID required")
        return
    
    # Setup signal handler
    signal.signal(signal.SIGINT, signal_handler)
    
    # Setup CSV
    session_date = datetime.now().strftime("%Y-%m-%d")
    csv_file, csv_writer, csv_path = setup_csv(session_date, session_id)
    print(f"\n[✓] CSV file: {csv_path}")
    
    # Setup MQTT
    try:
        mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except TypeError:
        mqtt_client = mqtt.Client()
    
    mqtt_client.on_connect = on_connect
    mqtt_client.on_disconnect = on_disconnect
    mqtt_client.on_message = on_message
    
    try:
        print(f"[...] Connecting to {BROKER}...")
        mqtt_client.connect(BROKER, 1883, 60)
        mqtt_client.loop_start()
    except Exception as e:
        print(f"[✗] Connection error: {e}")
        csv_file.close()
        return
    
    print(f"\n[✓] Listening for data (session: {session_id})...")
    print("[*] Press Ctrl+C to stop\n")
    print("ID     | Timestamp                | Temp    | RH    | Status")
    print("-" * 70)
    
    # Keep running until Ctrl+C
    try:
        while running:
            pass  # mqtt_client.loop_start() runs in background
    except KeyboardInterrupt:
        pass
    finally:
        print(f"\n[✓] Session stopped. Total messages: {message_count}")
        csv_file.close()
        print(f"[✓] Data saved to {csv_path}")

if __name__ == "__main__":
    main()

# ===== DASHBOARD DISABLED =====
# Dashboard monitoring sementara disable. Gunakan logger.py untuk collect data raw.
# Untuk reactive monitoring, uncomment semua section di bawah.

"""
import streamlit as st
import paho.mqtt.client as mqtt
import pandas as pd
import plotly.graph_objects as go
import json, os, threading, time
from datetime import datetime
from collections import deque

# ===== KONFIG (samakan BASE dengan firmware) =====
BROKER = "broker.emqx.io"
BASE   = "sic8/namakamu/a7x92"     # <project>/<owner>/<device>
CSV    = "sic8_data.csv"
STALE  = 15                        # detik tanpa data = dianggap basi

st.set_page_config(page_title="SIC8 Monitor", layout="wide")
"""

@st.cache_resource
def mqtt_start():
    store = {"lock": threading.Lock(), "data": deque(maxlen=1000),
             "broker": False, "device": False, "last": None}

    if os.path.exists(CSV):
        try:
            store["data"].extend(pd.read_csv(CSV).to_dict("records"))
        except Exception:
            pass

    def on_connect(c, u, f, rc, *a):
        store["broker"] = (rc == 0)
        c.subscribe(f"{BASE}/#")          # data + status sekaligus

    def on_disconnect(c, u, *a):
        store["broker"] = False
        store["device"] = False

    def on_message(c, u, msg):
        payload = msg.payload.decode(errors="ignore")
        if msg.topic.endswith("/status"):
            store["device"] = (payload == "online")
            return
        try:
            d = json.loads(payload)
        except Exception:
            return
        d["waktu"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with store["lock"]:
            store["data"].append(d)
            store["last"] = datetime.now()
            store["device"] = True
        pd.DataFrame([d]).to_csv(CSV, mode="a",
                                 header=not os.path.exists(CSV), index=False)

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
    except AttributeError:
        client = mqtt.Client()
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    try:
        client.connect(BROKER, 1883, 60)
        client.loop_start()
    except Exception as e:
        store["error"] = str(e)
    return store

store = mqtt_start()
with store["lock"]:
    df = pd.DataFrame(list(store["data"]))
    last_msg = store["last"]

st.title("SIC8 Fish Container — Live MQTT")

if "error" in store:
    st.error(f"Gagal connect broker: {store['error']}")

age = (datetime.now() - last_msg).total_seconds() if last_msg else None
fresh = age is not None and age <= STALE

c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
c1.metric("Broker", "Connected" if store["broker"] else "Offline")
c2.metric("Device", "Online" if (store["device"] and fresh) else "Offline")
c3.metric("Update terakhir", f"{age:.0f} s lalu" if age is not None else "—")
if c4.button("Refresh"):
    st.rerun()

if last_msg is not None and not fresh:
    st.warning(f"Tidak ada data baru selama {age:.0f} detik. Cek daya atau WiFi ESP32.")

if df.empty:
    st.warning("Menunggu data dari ESP32... pastikan BASE sama dan ESP32 online.")
else:
    df["waktu"] = pd.to_datetime(df["waktu"])
    last = df.iloc[-1]

    st.subheader("Kondisi Terkini")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Suhu", f"{last['temp']:.1f} °C" if pd.notna(last["temp"]) else "N/A")
    k2.metric("Kelembapan", f"{last['rh']:.1f} %" if pd.notna(last["rh"]) else "N/A")
    k3.metric("Status", str(last["status"]).upper())
    k4.metric("Total Data", len(df))

    raw = last.get("level", 0)
    lvl = int(raw) if pd.notna(raw) else 0
    if lvl == 2:
        st.error("DANGER — suhu melewati batas bahaya")
    elif lvl == 1:
        st.warning("WARNING — suhu di luar rentang aman")
    else:
        st.success("NORMAL — kondisi aman")

    st.subheader("Tren Data")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["waktu"], y=df["temp"], name="Suhu (°C)",
                             line=dict(color="tomato", width=2)))
    fig.add_trace(go.Scatter(x=df["waktu"], y=df["rh"], name="RH (%)",
                             line=dict(color="royalblue", width=2), yaxis="y2"))
    fig.update_layout(
        height=420, template="plotly_white", hovermode="x unified",
        yaxis=dict(title="Suhu (°C)"),
        yaxis2=dict(title="RH (%)", overlaying="y", side="right", range=[0, 100]),
        legend=dict(orientation="h", y=1.1),
    )
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Data mentah (30 terakhir)"):
        st.dataframe(df.tail(30).iloc[::-1], use_container_width=True, hide_index=True)

    st.download_button("Download CSV", df.to_csv(index=False),
                       file_name="sic8_data.csv", mime="text/csv")

time.sleep(3)
st.rerun()
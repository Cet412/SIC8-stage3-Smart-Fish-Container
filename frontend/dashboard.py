#data collection and visualization for Smart Fish Container (SIC8) project

import streamlit as st
import paho.mqtt.client as mqtt
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import json, os, threading, time
from datetime import datetime
from collections import deque

# ===== KONFIG (samakan BASE dengan firmware) =====
BROKER = "broker.emqx.io"
BASE   = "sic8/naufalallamtaqi"     # <project>/<owner>/<device>
CSV    = "sic8_data.csv"
STALE  = 15                        # detik tanpa data = dianggap basi

st.set_page_config(page_title="SIC8 Monitor", layout="wide")


@st.cache_resource
def mqtt_start():
    store = {"lock": threading.Lock(), "data": deque(maxlen=3000),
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
    for col in ["temp", "rh", "mq_ratio", "mq_ppm"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    last = df.iloc[-1]

    st.subheader("Kondisi Terkini")
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Suhu", f"{last['temp']:.1f} °C" if pd.notna(last.get("temp")) else "N/A")
    k2.metric("Kelembapan", f"{last['rh']:.0f} %" if pd.notna(last.get("rh")) else "N/A")
    k3.metric("MQ ratio", f"{last['mq_ratio']:.2f}" if pd.notna(last.get("mq_ratio")) else "N/A")
    k4.metric("MQ ppm", f"{last['mq_ppm']:.4f}" if pd.notna(last.get("mq_ppm")) else "N/A")
    k5.metric("Status MQ", str(last.get("mq_state", "N/A")).upper())
    k6.metric("Total Data", len(df))

    raw = last.get("level", 0)
    lvl = int(raw) if pd.notna(raw) else 0
    if lvl == 2:
        st.error("Level firmware: 2 (tinggi)")
    elif lvl == 1:
        st.warning("Level firmware: 1 (sedang)")
    else:
        st.success("Level firmware: 0 (rendah)")

    st.subheader("Tren Data")
    opt1, opt2 = st.columns(2)
    hide_warmup = opt1.checkbox("Sembunyikan data warmup MQ", value=True)
    window = opt2.selectbox("Rentang tampil", ["Semua", "30 menit terakhir", "10 menit terakhir"], index=0)

    plot = df.copy()
    # buang glitch DHT (temp ~0, rh 0)
    if "temp" in plot.columns and "rh" in plot.columns:
        glitch = (plot["temp"] < 5) | (plot["rh"] < 5)
        plot.loc[glitch, ["temp", "rh"]] = None
    if hide_warmup and "mq_state" in plot.columns:
        plot = plot[plot["mq_state"] != "warmup"]
    if window != "Semua":
        minutes = 30 if window.startswith("30") else 10
        plot = plot[plot["waktu"] >= plot["waktu"].max() - pd.Timedelta(minutes=minutes)]

    has_mq = "mq_ratio" in plot.columns and "mq_ppm" in plot.columns
    rows = 3 if has_mq else 1
    titles = ["Suhu dan RH"]
    if has_mq:
        titles += ["MQ ratio (Rs/R0)", "MQ ppm"]

    fig = make_subplots(
        rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.07,
        subplot_titles=titles,
        specs=[[{"secondary_y": True}]] + [[{}]] * (rows - 1),
    )
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["temp"], name="Suhu (°C)",
                             line=dict(color="tomato", width=2)), row=1, col=1, secondary_y=False)
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["rh"], name="RH (%)",
                             line=dict(color="royalblue", width=2)), row=1, col=1, secondary_y=True)
    fig.update_yaxes(title_text="Suhu (°C)", row=1, col=1, secondary_y=False)
    fig.update_yaxes(title_text="RH (%)", row=1, col=1, secondary_y=True)

    if has_mq:
        fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["mq_ratio"], name="MQ ratio",
                                 line=dict(color="seagreen", width=2)), row=2, col=1)
        fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["mq_ppm"], name="MQ ppm",
                                 line=dict(color="darkorange", width=2)), row=3, col=1)
        fig.update_yaxes(title_text="ratio", row=2, col=1)
        fig.update_yaxes(title_text="ppm", row=3, col=1)

    fig.update_layout(
        height=300 * rows + 120, template="plotly_white", hovermode="x unified",
        legend=dict(orientation="h", y=1.08),
    )
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Data mentah (30 terakhir)"):
        st.dataframe(df.tail(30).iloc[::-1], use_container_width=True, hide_index=True)

    st.download_button("Download CSV", df.to_csv(index=False),
                       file_name="sic8_data.csv", mime="text/csv")

time.sleep(3)
st.rerun()
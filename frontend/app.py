"""
SIC8 Stage 3 - Smart Fish Container
Dashboard monitoring + hasil prediksi model (edge AI di ESP32).

Mode:
  - Live MQTT        : membaca data dan prediksi yang dikirim ESP32.
  - Simulasi (replay): memutar ulang data asli dari replay_demo.csv
                       (jalan tanpa MQTT, untuk demo dan video).

Jalankan:  streamlit run app.py
Butuh   :  pip install "streamlit>=1.37" paho-mqtt plotly pandas
"""
import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

# ===== KONFIG (samakan BASE dengan firmware) =====
BROKER = "broker.emqx.io"
BASE = "sic8/naufalallamtaqi"
HERE = Path(__file__).parent
LIVE_CSV = HERE / "sic8_live_log.csv"      # log baru, terpisah dari sic8_data.csv lama
REPLAY_CSV = HERE / "replay_demo.csv"
STALE = 15                                  # detik tanpa data = dianggap basi
MAX_STORE = 5000

CLASS_INFO = {
    "empty": ("KOSONG", "#6b7280", "Tidak ada ikan terdeteksi di kontainer"),
    "fresh": ("SEGAR", "#16a34a", "Kadar gas rendah, ikan dinilai masih segar"),
    "stale": ("TIDAK SEGAR", "#dc2626", "Kadar gas tinggi dan naik, ikan dinilai tidak segar"),
    "collecting": ("MENGUMPULKAN DATA", "#d97706", "Menunggu jendela data penuh atau sensor warmup"),
}
CLASS_ORDER = ["empty", "fresh", "stale"]

st.set_page_config(page_title="SIC8 Smart Fish Container", layout="wide")


def stretch(fn, *args, **kwargs):
    """Lebar penuh, kompatibel dengan Streamlit lama dan baru."""
    try:
        return fn(*args, width="stretch", **kwargs)
    except TypeError:
        return fn(*args, use_container_width=True, **kwargs)


# ---------------------------------------------------------------
# Sumber data
# ---------------------------------------------------------------
@st.cache_resource
def mqtt_start():
    import paho.mqtt.client as mqtt

    store = {"lock": threading.Lock(), "data": deque(maxlen=MAX_STORE),
             "broker": False, "device": False, "last": None}

    if LIVE_CSV.exists():
        try:
            old = pd.read_csv(LIVE_CSV, on_bad_lines="skip").tail(MAX_STORE)
            store["data"].extend(old.to_dict("records"))
        except Exception:
            pass

    def on_connect(c, u, f, rc, *a):
        store["broker"] = (rc == 0)
        c.subscribe(f"{BASE}/#")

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
        pd.DataFrame([d]).to_csv(LIVE_CSV, mode="a",
                                 header=not LIVE_CSV.exists(), index=False)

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


@st.cache_data
def load_replay(path: str) -> pd.DataFrame:
    return pd.read_csv(path)


def prep(df: pd.DataFrame) -> pd.DataFrame:
    """Samakan tipe kolom dan pastikan semua kolom yang dipakai ada."""
    df = df.copy()
    for col in ["temp", "rh", "mq_ratio", "mq_ppm", "conf"]:
        if col not in df.columns:
            df[col] = float("nan")
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["mq_state", "pred", "label_true"]:
        if col not in df.columns:
            df[col] = None
    df["waktu"] = pd.to_datetime(df["waktu"])
    # buang glitch DHT (suhu ~0, RH 0) hanya untuk tampilan
    glitch = (df["temp"] < 5) | (df["rh"] < 5)
    df.loc[glitch, ["temp", "rh"]] = float("nan")
    return df


def break_gaps(df: pd.DataFrame, max_gap_s: float = 10.0) -> pd.DataFrame:
    """Sisipkan baris kosong di tiap jeda panjang supaya garis grafik terputus."""
    if len(df) < 2:
        return df
    gap = df["waktu"].diff().dt.total_seconds() > max_gap_s
    if not gap.any():
        return df
    filler = pd.DataFrame({"waktu": df.loc[gap, "waktu"] - pd.Timedelta(seconds=1)})
    return pd.concat([df, filler]).sort_values("waktu", kind="stable").reset_index(drop=True)


# ---------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------
st.sidebar.title("SIC8 Fish Container")
mode = st.sidebar.radio("Sumber data", ["Live MQTT", "Simulasi (replay)"], key="mode")
points = st.sidebar.slider("Jumlah titik di grafik", 100, 2000, 600, step=100)

if mode == "Simulasi (replay)":
    speed = st.sidebar.slider("Kecepatan (baris per detik)", 1, 60, 8)
    paused = st.sidebar.checkbox("Pause", value=False)
    if "sim_idx" not in st.session_state:
        st.session_state.sim_idx = 1
    jump = st.sidebar.selectbox(
        "Lompat ke",
        ["(tidak)", "Awal", "Ikan segar (16:47)", "Ikan lama (19:25)"],
        key="jump",
    )
    if st.sidebar.button("Mulai ulang"):
        st.session_state.sim_idx = 1
    if jump != "(tidak)" and st.session_state.get("last_jump") != jump:
        rep = load_replay(str(REPLAY_CSV))
        times = pd.to_datetime(rep["waktu"])
        target = {"Awal": None, "Ikan segar (16:47)": "2026-12-10 16:47:00",
                  "Ikan lama (19:25)": "2026-12-10 19:25:00"}[jump]
        st.session_state.sim_idx = 1 if target is None else int((times < pd.Timestamp(target)).sum())
        st.session_state.last_jump = jump
    if jump == "(tidak)":
        st.session_state.last_jump = None
    refresh = 1.0
else:
    refresh = 2.0


# ---------------------------------------------------------------
# Tampilan utama
# ---------------------------------------------------------------
def render():
    st.title("Smart Fish Container: Deteksi Kesegaran Ikan")

    if mode == "Live MQTT":
        store = mqtt_start()
        with store["lock"]:
            raw = pd.DataFrame(list(store["data"]))
            last_msg = store["last"]
        age = (datetime.now() - last_msg).total_seconds() if last_msg else None
        fresh = age is not None and age <= STALE

        c1, c2, c3 = st.columns(3)
        c1.metric("Broker", "Connected" if store["broker"] else "Offline")
        c2.metric("Device", "Online" if (store["device"] and fresh) else "Offline")
        c3.metric("Update terakhir", f"{age:.0f} s lalu" if age is not None else "-")
        if "error" in store:
            st.error(f"Gagal connect broker: {store['error']}")
        if last_msg is not None and not fresh:
            st.warning(f"Tidak ada data baru selama {age:.0f} detik. Cek daya atau WiFi ESP32.")
        if raw.empty:
            st.info("Menunggu data dari ESP32. Pastikan BASE sama dengan firmware dan ESP32 online.")
            return
        df = prep(raw)
        sim = False
    else:
        rep = load_replay(str(REPLAY_CSV))
        if not paused:
            st.session_state.sim_idx = min(
                len(rep), st.session_state.sim_idx + int(speed * refresh))
        idx = st.session_state.sim_idx
        st.caption(
            f"MODE SIMULASI: memutar ulang data asli yang sudah direkam ({idx}/{len(rep)} baris). "
            "Bukan data live."
        )
        st.progress(idx / len(rep))
        df = prep(rep.iloc[:idx])
        sim = True

    last = df.iloc[-1]
    pred = last["pred"] if isinstance(last["pred"], str) and last["pred"] in CLASS_INFO else None

    # ---- kartu prediksi ----
    if pred is None:
        name, color, desc = "BELUM ADA PREDIKSI", "#6b7280", "Pesan dari ESP32 belum memuat hasil prediksi"
    else:
        name, color, desc = CLASS_INFO[pred]
    conf_txt = ""
    if pred in CLASS_ORDER and pd.notna(last["conf"]) and last["conf"] > 0:
        conf_txt = f"Keyakinan model: {last['conf'] * 100:.0f}% (porsi pohon yang memilih kelas ini)"
    st.markdown(
        f"""
        <div style="background:{color};padding:18px 24px;border-radius:12px;color:white;">
          <div style="font-size:14px;opacity:.9;">Hasil prediksi model</div>
          <div style="font-size:40px;font-weight:700;line-height:1.1;">{name}</div>
          <div style="font-size:15px;opacity:.95;margin-top:4px;">{desc}</div>
          <div style="font-size:13px;opacity:.9;margin-top:6px;">{conf_txt}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---- pembanding label asli (hanya mode simulasi) ----
    if sim and df["label_true"].notna().any():
        both = df[df["label_true"].notna() & df["pred"].isin(CLASS_ORDER)]
        acc_txt = f"{(both['label_true'] == both['pred']).mean() * 100:.1f}% dari {len(both)} baris berlabel" if len(both) else "-"
        lt = last["label_true"] if isinstance(last["label_true"], str) else "(tidak berlabel)"
        st.caption(
            f"Label asli baris ini: {lt}  |  kecocokan prediksi dengan label sejauh ini: {acc_txt}. "
            "Catatan: model ini dilatih dari data yang sama, jadi angka ini bukan ukuran performa "
            "(lihat hasil di laporan)."
        )

    # ---- metrik ----
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Suhu", f"{last['temp']:.1f} °C" if pd.notna(last["temp"]) else "N/A")
    k2.metric("Kelembapan", f"{last['rh']:.0f} %" if pd.notna(last["rh"]) else "N/A")
    k3.metric("MQ ratio", f"{last['mq_ratio']:.2f}" if pd.notna(last["mq_ratio"]) else "N/A")
    k4.metric("MQ ppm", f"{last['mq_ppm']:.3f}" if pd.notna(last["mq_ppm"]) else "N/A")
    k5.metric("Status MQ", str(last["mq_state"]).upper() if last["mq_state"] else "N/A")
    k6.metric("Total data", len(df))

    # ---- grafik ----
    st.subheader("Grafik historis")
    plot = break_gaps(df.tail(points))
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
        subplot_titles=("MQ ppm (skala log) dan prediksi", "MQ ratio (Rs/R0)", "Suhu dan RH"),
        specs=[[{}], [{}], [{"secondary_y": True}]],
    )
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["mq_ppm"], mode="lines", name="ppm",
                             line=dict(color="#9ca3af", width=1), showlegend=False), row=1, col=1)
    for cls in CLASS_ORDER:
        sub = plot[plot["pred"] == cls]
        if len(sub):
            fig.add_trace(go.Scatter(x=sub["waktu"], y=sub["mq_ppm"], mode="markers",
                                     name=CLASS_INFO[cls][0],
                                     marker=dict(color=CLASS_INFO[cls][1], size=5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["mq_ratio"], mode="lines", name="MQ ratio",
                             line=dict(color="#0891b2", width=2)), row=2, col=1)
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["temp"], mode="lines", name="Suhu (°C)",
                             line=dict(color="tomato", width=2)), row=3, col=1, secondary_y=False)
    fig.add_trace(go.Scatter(x=plot["waktu"], y=plot["rh"], mode="lines", name="RH (%)",
                             line=dict(color="royalblue", width=2)), row=3, col=1, secondary_y=True)
    fig.update_yaxes(type="log", title_text="ppm", row=1, col=1)
    fig.update_yaxes(title_text="ratio", row=2, col=1)
    fig.update_yaxes(title_text="°C", row=3, col=1, secondary_y=False)
    fig.update_yaxes(title_text="RH %", row=3, col=1, secondary_y=True)
    fig.update_layout(height=820, template="plotly_white", hovermode="x unified",
                      legend=dict(orientation="h", y=1.07), margin=dict(t=90))
    stretch(st.plotly_chart, fig)

    # ---- riwayat perubahan prediksi ----
    valid = df[df["pred"].isin(CLASS_INFO)].copy()
    if len(valid):
        change = valid["pred"].ne(valid["pred"].shift())
        ev = valid[change][["waktu", "pred"]].tail(10).iloc[::-1].copy()
        ev["status"] = ev["pred"].map(lambda p: CLASS_INFO[p][0])
        with st.expander("Riwayat perubahan prediksi (10 terakhir)", expanded=True):
            stretch(st.dataframe, ev[["waktu", "status"]], hide_index=True)

    with st.expander("Data mentah (30 terakhir)"):
        stretch(st.dataframe, df.tail(30).iloc[::-1], hide_index=True)
    st.download_button("Download CSV", df.to_csv(index=False),
                       file_name="sic8_dashboard_export.csv", mime="text/csv")


if hasattr(st, "fragment"):
    st.fragment(run_every=refresh)(render)()
else:  # Streamlit lama: pakai rerun biasa
    render()
    time.sleep(refresh)
    st.rerun()
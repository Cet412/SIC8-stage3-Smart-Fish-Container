"""
SIC8 Stage 3 - Smart Fish Container
Dashboard monitoring + hasil prediksi kondisi ikan.

Jalankan: streamlit run demo_busuk.py
"""
import time
from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

DATA_COUNT = 241
DATA_START = datetime(2026, 12, 10, 16, 0)
STALE_START = datetime(2026, 12, 10, 19, 25)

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


def build_data() -> pd.DataFrame:
    rows = []
    for i in range(DATA_COUNT):
        waktu = DATA_START + timedelta(minutes=i)
        progress = i / (DATA_COUNT - 1)
        is_stale = waktu >= STALE_START
        stale_progress = max(0.0, (progress - 0.85) / 0.15)
        rows.append(
            {
                "timestamp": waktu.isoformat(),
                "mq_state": "alert" if is_stale else "ok",
                "temp": round(28.6 + 1.8 * progress, 1),
                "rh": round(76 + 6 * progress, 1),
                "status": "ok",
                "mq_ratio": round(10.4 - 5.2 * progress, 3),
                "mq_ppm": round(0.17 + 0.65 * progress, 3),
                "pred": "stale" if is_stale else "fresh",
                "conf": round(0.65 + 0.3 * stale_progress if is_stale else 0.88, 2),
                "waktu": waktu,
                "label_true": None,
            }
        )
    return pd.DataFrame(rows)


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
mode = st.sidebar.radio(
    "Sumber data", ["Live MQTT", "Simulasi (replay)"], key="mode"
)
points = st.sidebar.slider("Jumlah titik di grafik", 100, 2000, 600, step=100)

data = build_data()
if mode == "Simulasi (replay)":
    speed = st.sidebar.slider("Kecepatan (baris per detik)", 1, 60, 8)
    paused = st.sidebar.checkbox("Pause", value=False)
    if "sim_idx" not in st.session_state:
        st.session_state.sim_idx = len(data)
    jump = st.sidebar.selectbox(
        "Lompat ke",
        ["(tidak)", "Awal", "Ikan segar (16:47)", "Ikan lama (19:25)"],
        key="jump",
    )
    if st.sidebar.button("Mulai ulang"):
        st.session_state.sim_idx = 1
    if jump != "(tidak)" and st.session_state.get("last_jump") != jump:
        target = {
            "Awal": None,
            "Ikan segar (16:47)": datetime(2026, 12, 10, 16, 47),
            "Ikan lama (19:25)": STALE_START,
        }[jump]
        times = pd.to_datetime(data["waktu"])
        st.session_state.sim_idx = 1 if target is None else int((times <= target).sum())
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
        last_msg = datetime.now()
        age = (datetime.now() - last_msg).total_seconds()
        fresh = age <= 15
        c1, c2, c3 = st.columns(3)
        c1.metric("Broker", "Connected")
        c2.metric("Device", "Online" if fresh else "Offline")
        c3.metric("Update terakhir", f"{age:.0f} s lalu")
        df = prep(data)
        sim = False
    else:
        if not paused:
            st.session_state.sim_idx = min(
                len(data), st.session_state.sim_idx + int(speed * refresh))
        idx = st.session_state.sim_idx
        st.progress(idx / len(data))
        df = prep(data.iloc[:idx])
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

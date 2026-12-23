"""Streamlit paneli. Veritabanını yalnızca okur, ağa dokunmaz."""

import os
import sqlite3
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DB = Path(os.environ.get("NOC_DB", "veri/ag.db")).resolve()
DEMO = DB.name == "demo.db"
DURUM = {
    "acik": "🟢 Çalışıyor",
    "kapali": "🔴 Port kapalı",
    "zaman_asimi": "🔴 Cevap yok",
    "hata": "🔴 Ulaşılamıyor",
}
SEVIYE = {"kritik": "🔴 Kritik", "uyari": "🟠 Uyarı", "bilgi": "🔵 Bilgi"}
SAAT_DILIMI = time.localtime().tm_gmtoff


def oku(sorgu: str, *degerler) -> pd.DataFrame:
    baglanti = sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        return pd.read_sql_query(sorgu, baglanti, params=degerler)
    finally:
        baglanti.close()


def saate_cevir(sutun: pd.Series) -> pd.Series:
    return pd.to_datetime(sutun + SAAT_DILIMI, unit="s")


@st.fragment(run_every=None if DEMO else 10)
def panel() -> None:
    son = oku("SELECT * FROM olcum WHERE id IN (SELECT MAX(id) FROM olcum GROUP BY ad) ORDER BY ad")
    if son.empty:
        st.info("Henüz ölçüm yok. İzlemeyi başlat: python main.py")
        return
    son_olcum = son["zaman"].max()
    son = son[son["zaman"] == son_olcum]  # ayardan çıkarılan servisler görünmesin
    gun = son_olcum - 24 * 3600
    cihaz = oku("SELECT * FROM cihaz ORDER BY son_gorulme DESC, ip")
    olay = oku("SELECT * FROM olay WHERE zaman >= ? ORDER BY id DESC", gun)

    aralik = float(oku("SELECT deger FROM ayar WHERE anahtar = 'aralik_sn'")["deger"].iloc[0])
    gecen = time.time() - son_olcum
    if not DEMO and gecen > max(3 * aralik, 30):
        st.warning(f"Son ölçüm {gecen / 60:.0f} dakika önce. İzleme durmuş olabilir.")

    calisan = int((son["durum"] == "acik").sum())
    simdiki = int((cihaz["son_gorulme"] == son_olcum).sum())
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Çalışan servis", f"{calisan} / {len(son)}")
    k2.metric("Ağda görülen cihaz", simdiki)
    k3.metric("Kritik olay (24 saat)", int((olay["seviye"] == "kritik").sum()))
    k4.metric("Son ölçüm", saate_cevir(pd.Series([son_olcum]))[0].strftime("%H:%M:%S"))

    sol, sag = st.columns(2)
    with sol:
        st.subheader("Servisler")
        st.dataframe(
            pd.DataFrame({
                "Servis": son["ad"],
                "Durum": son["durum"].map(DURUM),
                "Gecikme (ms)": son["gecikme_ms"],
                "Adres": son["adres"] + ":" + son["port"].astype(str),
            }),
            hide_index=True, width="stretch",
            column_config={"Gecikme (ms)": st.column_config.NumberColumn(format="%.1f")},
        )
    with sag:
        st.subheader("Gecikme")
        adlar = son["ad"].tolist()
        ilk = adlar.index("Web sitesi HTTPS") if DEMO else 0
        ad = st.selectbox("Servis", adlar, index=ilk)
        olcum = oku("SELECT zaman, durum, gecikme_ms FROM olcum WHERE ad = ? AND zaman >= ? ORDER BY id", ad, gun)
        olcum["Saat"] = saate_cevir(olcum["zaman"])
        st.altair_chart(
            alt.Chart(olcum).mark_line(strokeWidth=2, color="#2a78d6").encode(
                x=alt.X("Saat:T", title=None, axis=alt.Axis(format="%H:%M", grid=False)),
                y=alt.Y("gecikme_ms:Q", title="ms", scale=alt.Scale(zero=True)),
                tooltip=[
                    alt.Tooltip("Saat:T", format="%H:%M"),
                    alt.Tooltip("gecikme_ms:Q", title="Gecikme (ms)", format=".1f"),
                ],
            ).properties(height=240),
            width="stretch",
        )
        cevapsiz = int((olcum["durum"] != "acik").sum())
        if cevapsiz:
            st.caption(f"Çizginin koptuğu yerlerde servis cevap vermedi ({cevapsiz} ölçüm).")

    st.subheader("Olaylar")
    if olay.empty:
        st.caption("Son 24 saatte olay yok.")
    else:
        st.table(  # dataframe uzun mesajları kesiyor, table alt satıra geçiriyor
            pd.DataFrame({
                "Saat": saate_cevir(olay["zaman"]).dt.strftime("%d.%m %H:%M"),
                "Seviye": olay["seviye"].map(SEVIYE),
                "Ne oldu?": olay["mesaj"],
            }).head(50).set_index("Saat")
        )

    st.subheader("Cihazlar")
    st.dataframe(
        pd.DataFrame({
            "IP": cihaz["ip"],
            "MAC": cihaz["mac"],
            "MAC türü": [
                "Rastgele" if int(mac[:2], 16) & 2 else "Üretici" for mac in cihaz["mac"]
            ],
            "İlk görülme": saate_cevir(cihaz["ilk_gorulme"]),
            "Son görülme": saate_cevir(cihaz["son_gorulme"]),
        }),
        hide_index=True, width="stretch",
        column_config={
            s: st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")
            for s in ("İlk görülme", "Son görülme")
        },
    )


st.set_page_config(page_title="Ağ İzleme Paneli", page_icon="📡", layout="wide")
st.title("Ağ İzleme Paneli")
if DEMO:
    st.info("Demo: buradaki cihazlar, ölçümler ve olaylar uydurmadır. Gerçek bir ağ taranmadı.")
if DB.exists():
    panel()
else:
    st.info("Henüz veri yok. İzlemeyi başlat: python main.py")

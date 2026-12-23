"""Önemli olayları Telegram'a yollar. Anahtarlar yalnızca .env dosyasından okunur."""

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import certifi

from noc.store import Depo

SIMGE = {"kritik": "🔴", "uyari": "🟠", "bilgi": "🟢"}


def env_yukle(yol: str = ".env") -> None:
    dosya = Path(yol)
    if not dosya.exists():
        return
    for satir in dosya.read_text(encoding="utf-8").splitlines():
        anahtar, esittir, deger = satir.partition("=")
        if esittir and not satir.lstrip().startswith("#"):
            os.environ.setdefault(anahtar.strip(), deger.strip().strip("\"'"))


def telegram_hazir() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def _tls() -> ssl.SSLContext:
    # python.org'un macOS kurulumu sertifika listesiyle gelmez; sistemdekine certifi'ninkini ekle.
    baglam = ssl.create_default_context()
    baglam.load_verify_locations(certifi.where())
    return baglam


def telegram_gonder(metin: str) -> bool:
    adres = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage"
    veri = json.dumps({"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": metin}).encode()
    istek = urllib.request.Request(adres, veri, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(istek, timeout=10, context=_tls()) as cevap:
            return cevap.status == 200
    except (OSError, ValueError) as hata:
        # Adresin içinde anahtar var; hatanın kendisini değil yalnızca türünü yaz.
        kod = hata.code if isinstance(hata, urllib.error.HTTPError) else type(hata).__name__
        print(f"  Telegram'a gönderilemedi ({kod}), sonraki turda yeniden denenecek")
        return False


def bekleyenleri_gonder(depo: Depo, baslangic: float) -> None:
    """İnternet kesikken gönderilemeyen uyarılar, bağlantı gelince sırayla gider."""
    if not telegram_hazir():
        return
    for olay_id, zaman, seviye, mesaj in depo.bildirilecekler(baslangic, time.time()):
        saat = datetime.fromtimestamp(zaman).strftime("%H:%M")
        if not telegram_gonder(f"{SIMGE[seviye]} {saat} {mesaj}"):
            return
        depo.bildirildi(olay_id)

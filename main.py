"""Ağ İzleme Paneli: komut satırı girişi."""

import argparse
import os
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from noc.arp import ag_gecidi_bul, agi_uyandir, arp_oku
from noc.cycle import turu_isle
from noc.demo import demo_uret
from noc.diagnose import teshis_et
from noc.notify import bekleyenleri_gonder, env_yukle, telegram_hazir
from noc.probe import olc
from noc.store import Depo

KOK = Path(__file__).resolve().parent
GERCEK_DB = KOK / "veri" / "ag.db"
DEMO_DB = KOK / "veri" / "demo.db"


def ayar_oku(yol: Path) -> dict:
    if not yol.exists():
        sys.exit(f"{yol.name} yok. Önce: cp config.example.toml config.toml")
    try:
        ayar = tomllib.loads(yol.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as hata:
        sys.exit(f"{yol.name} okunamadı: {hata}")
    hedefler = ayar.get("hedef", [])
    if not hedefler:
        sys.exit(f"{yol.name} içinde en az bir [[hedef]] olmalı")
    for hedef in hedefler:
        eksik = {"ad", "adres", "port", "tur"} - hedef.keys()
        if eksik:
            sys.exit(f"{yol.name}: hedefte eksik alan: {', '.join(sorted(eksik))}")
        if hedef["tur"] not in ("tcp", "dns"):
            sys.exit(f"{yol.name}: {hedef['ad']} için tur 'tcp' ya da 'dns' olmalı")
    if len({h["ad"] for h in hedefler}) != len(hedefler):
        sys.exit(f"{yol.name}: her hedefin adı farklı olmalı")
    return ayar


def bir_tur(depo: Depo, ayar: dict, tara: bool) -> None:
    gecit = ag_gecidi_bul()
    if tara and gecit:
        agi_uyandir(gecit)
    zaman = time.time()
    with ThreadPoolExecutor(max_workers=16) as havuz:  # yavaş bir hedef diğerlerini bekletmesin
        olcumler = list(
            havuz.map(lambda h: olc(h, gecit, ayar.get("zaman_asimi_sn", 2)), ayar["hedef"])
        )
    arp_tablosu = arp_oku()
    if not arp_tablosu:
        print("  ARP tablosu boş, cihazlar izlenemiyor. macOS'ta Sistem Ayarları > Gizlilik ve "
              "Güvenlik > Yerel Ağ bölümünde Python'a izin ver; Linux'ta net-tools paketini kur.")
    olaylar = turu_isle(depo, zaman, arp_tablosu, gecit, olcumler, teshis_et)

    calisan = sum(o.gecikme_ms is not None for o in olcumler)
    saat = datetime.fromtimestamp(zaman).strftime("%H:%M:%S")
    print(f"{saat}  {len(arp_tablosu)} cihaz, {calisan}/{len(olcumler)} servis çalışıyor")
    for olay in olaylar:
        print(f"  [{olay.seviye}] {olay.mesaj}")


def izle(ayar: dict, bir_kez: bool, tara: bool) -> None:
    aralik = ayar.get("aralik_sn", 60)
    depo = Depo(GERCEK_DB)
    with depo.db:
        depo.ayar_yaz("aralik_sn", str(aralik))
    env_yukle(str(KOK / ".env"))
    print(f"Telegram: {'açık' if telegram_hazir() else 'kapalı (.env doldurulmamış)'}")
    baslangic = time.time()
    try:
        while True:
            tur_basi = time.monotonic()
            try:
                bir_tur(depo, ayar, tara)
            except (OSError, subprocess.SubprocessError, ValueError) as hata:
                print(f"  Bu tur atlandı: {hata}")  # izleme tek hatada durmasın
            bekleyenleri_gonder(depo, baslangic)
            if bir_kez:
                return
            time.sleep(max(0, aralik - (time.monotonic() - tur_basi)))
    except KeyboardInterrupt:
        print("\nİzleme durduruldu.")
    finally:
        depo.kapat()


def panel_ac(db: Path) -> None:
    ortam = os.environ | {"NOC_DB": str(db)}
    try:
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", "dashboard.py"], cwd=KOK, env=ortam
        )
    except KeyboardInterrupt:
        pass


def main() -> None:
    p = argparse.ArgumentParser(description="Yerel ağı izler, anormal durumda uyarır.")
    p.add_argument("--demo", action="store_true", help="uydurma veriyle paneli aç, ağa dokunma")
    p.add_argument("--panel", action="store_true", help="toplanan gerçek veriyle paneli aç")
    p.add_argument("--bir-kez", action="store_true", help="tek ölçüm yap ve çık")
    p.add_argument("--tara", action="store_true",
                   help="yerel ağdaki sessiz cihazları da bul (yalnızca izinli olduğun ağda)")
    p.add_argument("--config", type=Path, default=KOK / "config.toml", help="ayar dosyası")
    a = p.parse_args()
    if a.demo:
        demo_uret(DEMO_DB)
        panel_ac(DEMO_DB)
    elif a.panel:
        if not GERCEK_DB.exists():
            sys.exit("Henüz veri yok. Önce: python main.py")
        panel_ac(GERCEK_DB)
    else:
        izle(ayar_oku(a.config), a.bir_kez, a.tara)


if __name__ == "__main__":
    main()

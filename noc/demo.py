"""Ağa hiç dokunmadan, üç saatlik uydurma bir ofis ağı kaydı üretir."""

import random
import time
from pathlib import Path

from noc.cycle import turu_isle
from noc.probe import ACIK, ZAMAN_ASIMI, Olcum
from noc.store import Depo

GECIT = "192.168.10.1"
DAKIKA = 180
# 00:00:5e:00:53:xx, belgelerde örnek olarak kullanılmak üzere ayrılmış MAC aralığıdır.
CIHAZLAR = {f"192.168.10.{n}": f"00:00:5e:00:53:{n:02x}" for n in (1, 10, 11, 20, 31, 32, 33)}
SERVISLER = [  # ad, adres, port, olağan gecikme (ms)
    ("Modem arayüzü", GECIT, 80, 3),
    ("Dosya sunucusu SSH", "192.168.10.10", 22, 2),
    ("Şirket içi DNS", "192.168.10.11", 53, 5),
    ("Muhasebe RDP", "192.168.10.20", 3389, 4),
    ("Web sitesi HTTPS", "www.example.com", 443, 28),
]


def demo_uret(yol: str | Path) -> None:
    yol = Path(yol)
    yol.unlink(missing_ok=True)
    depo = Depo(yol)
    depo.ayar_yaz("aralik_sn", "60")
    rastgele = random.Random(42)  # her çalıştırmada aynı senaryo
    baslangic = time.time() - (DAKIKA - 1) * 60
    arp = dict(CIHAZLAR)

    for dakika in range(DAKIKA):
        if dakika == 40:  # tanınmayan cihaz bağlanır
            arp["192.168.10.77"] = "00:00:5e:00:53:77"
        if dakika == 60:  # telefon: rastgele MAC
            arp["192.168.10.78"] = "02:00:5e:00:53:78"
        if dakika == 120:  # DHCP bir cihaza yeni IP verir
            arp["192.168.10.45"] = arp.pop("192.168.10.33")
        if dakika == 160:  # ağ geçidinin yerine başka bir cihaz geçer
            arp[GECIT] = "00:00:5e:00:53:77"

        olcumler = []
        for ad, adres, port, olagan in SERVISLER:
            durum = ACIK
            gecikme = max(0.5, rastgele.gauss(olagan, olagan * 0.15))
            if ad == "Dosya sunucusu SSH" and 80 <= dakika < 92:
                durum, gecikme = ZAMAN_ASIMI, None
            if ad == "Web sitesi HTTPS" and 135 <= dakika < 150:
                gecikme = rastgele.gauss(240, 25)
            olcumler.append(Olcum(ad, adres, port, durum, gecikme))
        turu_isle(depo, baslangic + dakika * 60, arp, GECIT, olcumler)
    depo.kapat()

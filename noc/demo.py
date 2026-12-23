"""Ağa hiç dokunmadan, üç saatlik uydurma bir ofis ağı kaydı üretir."""

import random
import time
from pathlib import Path

from noc.cycle import turu_isle
from noc.diagnose import Kontrol, Teshis, teshis_koy
from noc.probe import ACIK, ZAMAN_ASIMI, Olcum
from noc.store import Depo

GECIT = "192.168.10.1"
DAKIKA = 180
# İlk 3 bayt gerçek üretici kodudur, gerisi uydurmadır.
CIHAZLAR = {
    GECIT: "00:0a:eb:00:00:01",
    "192.168.10.10": "00:11:32:00:00:10",
    "192.168.10.11": "b8:27:eb:00:00:11",
    "192.168.10.20": "00:15:5d:00:00:20",
    "192.168.10.31": "3c:07:54:00:00:31",
    "192.168.10.32": "00:1b:21:00:00:32",
    "192.168.10.33": "00:1b:21:00:00:33",
}
YABANCI = "f0:9f:c2:00:00:77"
SERVISLER = [  # ad, adres, port, olağan gecikme (ms)
    ("Modem arayüzü", GECIT, 80, 3),
    ("Dosya sunucusu SSH", "192.168.10.10", 22, 2),
    ("Şirket içi DNS", "192.168.10.11", 53, 5),
    ("Muhasebe RDP", "192.168.10.20", 3389, 4),
    ("Web sitesi HTTPS", "www.example.com", 443, 28),
]


def demo_teshis(olcumler: list[Olcum], gecit_ip: str | None, calisanlar: list[Olcum]) -> list[Teshis]:
    # Senaryoda ağ sağlam, yalnızca sunucu kapalı. Kararı gerçek kural verir.
    kontrol = Kontrol(gecit_var=True, gecit=True, internet=True, dns=True, dis_dns=True)
    return [teshis_koy(olcum, kontrol, ayakta=False) for olcum in olcumler]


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
            arp["192.168.10.77"] = YABANCI
        if dakika == 60:  # telefon: rastgele MAC
            arp["192.168.10.78"] = "02:00:5e:00:53:78"
        if dakika == 120:  # DHCP bir cihaza yeni IP verir
            arp["192.168.10.45"] = arp.pop("192.168.10.33")
        if dakika == 160:  # ağ geçidinin yerine başka bir cihaz geçer
            arp[GECIT] = YABANCI

        olcumler = []
        for ad, adres, port, olagan in SERVISLER:
            durum = ACIK
            gecikme = max(0.5, rastgele.gauss(olagan, olagan * 0.15))
            if ad == "Dosya sunucusu SSH" and 75 <= dakika < 111:
                durum, gecikme = ZAMAN_ASIMI, None
            if ad == "Web sitesi HTTPS" and 135 <= dakika < 150:
                gecikme = rastgele.gauss(240, 25)
            olcumler.append(Olcum(ad, adres, port, durum, gecikme))
        turu_isle(depo, baslangic + dakika * 60, arp, GECIT, olcumler, demo_teshis)
    depo.kapat()

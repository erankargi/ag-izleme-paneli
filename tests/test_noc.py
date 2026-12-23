import socket
import struct
import threading
import urllib.error

import pytest

from noc import notify
from noc.arp import agi_uyandir, arp_coz, rastgele_mac_mi
from noc.cycle import turu_isle
from noc.demo import demo_uret
from noc.probe import ACIK, HATA, KAPALI, ZAMAN_ASIMI, Olcum, dns_cevabi_gecerli, dns_olc, tcp_olc
from noc.rules import arp_kurallari, servis_kurallari
from noc.store import Depo

GECIT, GMAC = "10.0.0.1", "00:00:5e:00:53:01"
A, B = "00:00:5e:00:53:0a", "00:00:5e:00:53:0b"


def turler(olaylar):
    return [o.tur for o in olaylar]


# --- ARP ---

def test_arp_ciktisi_macos_ve_linux():
    cikti = (
        "? (10.0.0.1) at 0:0:5e:0:53:1 on en0 ifscope [ethernet]\n"
        "? (10.0.0.5) at (incomplete) on en0 ifscope [ethernet]\n"
        "? (10.0.0.10) at 00:00:5e:00:53:0a [ether] on eth0\n"
        "? (10.0.0.255) at ff:ff:ff:ff:ff:ff on en0 ifscope [ethernet]\n"
        "? (224.0.0.251) at 1:0:5e:0:0:fb on en0 ifscope permanent [ethernet]\n"
    )
    assert arp_coz(cikti) == {"10.0.0.1": GMAC, "10.0.0.10": A}


def test_rastgele_mac():
    assert rastgele_mac_mi("02:00:5e:00:53:01")
    assert not rastgele_mac_mi(GMAC)


def test_yerel_olmayan_ag_taranmaz():
    with pytest.raises(ValueError):
        agi_uyandir("8.8.8.8")


def test_ilk_tarama_alarm_uretmez():
    assert arp_kurallari({}, {GECIT: GMAC, "10.0.0.10": A}, GECIT, None) == []


def test_yeni_cihaz_ve_rastgele_mac_seviyesi():
    olaylar = arp_kurallari(
        {GMAC: GECIT}, {GECIT: GMAC, "10.0.0.10": A, "10.0.0.11": "02:00:5e:00:53:01"}, GECIT, GMAC
    )
    assert [(o.tur, o.seviye) for o in olaylar] == [("YENI_CIHAZ", "uyari"), ("YENI_CIHAZ", "bilgi")]


def test_ip_degisimi_ve_iki_ipli_cihaz():
    assert turler(arp_kurallari({A: "10.0.0.10"}, {"10.0.0.20": A}, GECIT, None)) == ["IP_DEGISTI"]
    # Aynı cihazın ikinci bir IP'si olması değişim değildir.
    assert arp_kurallari({A: "10.0.0.10"}, {"10.0.0.20": A, "10.0.0.10": A}, GECIT, None) == []


def test_gecit_mac_degisimi_kritik():
    olaylar = arp_kurallari({GMAC: GECIT, A: "10.0.0.10"}, {GECIT: A, "10.0.0.10": A}, GECIT, GMAC)
    assert [(o.tur, o.seviye) for o in olaylar] == [("GECIT_MAC_DEGISTI", "kritik")]


# --- Servis kuralları ---

def olay_akisi(gecmis):
    """Ölçümler sırayla geldiğinde üretilen bütün olaylar."""
    return [t for i in range(1, len(gecmis) + 1) for t in turler(servis_kurallari("x", gecmis[:i]))]


def test_tek_takilma_alarm_uretmez():
    assert olay_akisi([(ACIK, 5.0)] * 5 + [(ZAMAN_ASIMI, None)] * 2 + [(ACIK, 5.0)] * 5) == []


def test_dusme_ve_duzelme_birer_kez_bildirilir():
    akis = [(ACIK, 5.0)] * 5 + [(ZAMAN_ASIMI, None)] * 8 + [(ACIK, 5.0)] * 5
    assert olay_akisi(akis) == ["SERVIS_DUSTU", "SERVIS_DUZELDI"]


def test_gecikme_bir_kez_bildirilir():
    assert olay_akisi([(ACIK, 20.0)] * 12 + [(ACIK, 200.0)] * 8) == ["GECIKME_YUKSEK"]


def test_kucuk_gecikme_farki_onemsenmez():
    assert olay_akisi([(ACIK, 2.0)] * 12 + [(ACIK, 9.0)] * 8) == []


# --- Ölçüm: yalnızca bu bilgisayardaki soketlerle ---

def test_tcp_acik_ve_kapali():
    with socket.create_server(("127.0.0.1", 0)) as sunucu:
        port = sunucu.getsockname()[1]
        durum, gecikme = tcp_olc("127.0.0.1", port, 1)
        assert durum == ACIK and gecikme > 0
    assert tcp_olc("127.0.0.1", port, 1) == (KAPALI, None)


@pytest.mark.parametrize("bayrak, beklenen", [(0x8180, ACIK), (0x8182, HATA)])  # başarılı, SERVFAIL
def test_dns_cevabi(bayrak, beklenen):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sunucu:
        sunucu.bind(("127.0.0.1", 0))

        def cevapla():
            sorgu, kimden = sunucu.recvfrom(512)
            sunucu.sendto(sorgu[:2] + struct.pack("!H", bayrak) + sorgu[4:], kimden)

        is_parcacigi = threading.Thread(target=cevapla)
        is_parcacigi.start()
        durum, _ = dns_olc("127.0.0.1", sunucu.getsockname()[1], 2)
        is_parcacigi.join()
    assert durum == beklenen


def test_baskasinin_dns_cevabi_reddedilir():
    assert not dns_cevabi_gecerli(struct.pack("!6H", 7, 0x8180, 1, 1, 0, 0), kimlik=8)


# --- Uçtan uca ---

def test_demo_butun_olaylari_birer_kez_uretir(tmp_path):
    yol = tmp_path / "demo.db"
    demo_uret(yol)
    depo = Depo(yol)
    assert [t for (t,) in depo.db.execute("SELECT tur FROM olay ORDER BY id")] == [
        "YENI_CIHAZ", "YENI_CIHAZ", "SERVIS_DUSTU", "SERVIS_DUZELDI",
        "IP_DEGISTI", "GECIKME_YUKSEK", "GECIT_MAC_DEGISTI",
    ]
    depo.kapat()


def test_gonderilemeyen_uyari_sonra_yeniden_denenir(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    depo = Depo(tmp_path / "ag.db")
    for zaman in (1, 2, 3):
        turu_isle(depo, zaman, {}, None, [Olcum("x", "a", 1, ZAMAN_ASIMI)])

    monkeypatch.setattr(notify, "telegram_gonder", lambda metin: False)
    notify.bekleyenleri_gonder(depo, 0)
    gidenler = []
    monkeypatch.setattr(notify, "telegram_gonder", lambda metin: gidenler.append(metin) or True)
    notify.bekleyenleri_gonder(depo, 0)
    notify.bekleyenleri_gonder(depo, 0)
    assert len(gidenler) == 1
    depo.kapat()


def test_telegram_hatasi_anahtari_yazdirmaz(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "gizli-anahtar")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")

    def reddet(istek, timeout):
        raise urllib.error.HTTPError(istek.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(notify.urllib.request, "urlopen", reddet)
    assert notify.telegram_gonder("deneme") is False
    cikti = capsys.readouterr().out
    assert "401" in cikti and "gizli-anahtar" not in cikti


def test_eski_ip_arp_tablosunda_kalsa_da_degisim_kacmaz(tmp_path):
    depo = Depo(tmp_path / "ag.db")
    tablolar = [{"10.0.0.10": A}, {"10.0.0.10": A, "10.0.0.20": A}, {"10.0.0.20": A}, {"10.0.0.20": A}]
    olaylar = [t for z, tablo in enumerate(tablolar) for t in turler(turu_isle(depo, z, tablo, None, []))]
    assert olaylar == ["IP_DEGISTI"]
    depo.kapat()

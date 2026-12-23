import socket
import struct
import threading
import urllib.error
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from noc import diagnose, notify
from noc.arp import agi_uyandir, arp_coz, rastgele_mac_mi
from noc.cycle import turu_isle
from noc.demo import demo_uret
from noc.diagnose import BILGISAYAR, DNS, INTERNET, SERVIS, Kontrol, Teshis, dis_hedef_mi, teshis_koy
from noc.diagnose import GECIT as MODEM
from noc.probe import ACIK, HATA, KAPALI, ZAMAN_ASIMI, Olcum, dns_cevabi_gecerli, dns_olc, tcp_olc
from noc.report import csv_yap, markdown_yap, rapor_hazirla
from noc.rules import arp_kurallari, izleme_kurali
from noc.store import Depo
from noc.vendor import uretici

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

def olay_akisi(gecmis, aralik=60):
    """Ölçümler sırayla geldiğinde üretilen bütün olaylar."""
    depo = Depo(":memory:")
    olaylar = []
    for i, (durum, ms) in enumerate(gecmis):
        olaylar += turu_isle(depo, i * aralik, {}, None, [Olcum("x", "a", 1, durum, ms)])
    depo.kapat()
    return olaylar


def test_tek_takilma_alarm_uretmez():
    assert olay_akisi([(ACIK, 5.0)] * 5 + [(ZAMAN_ASIMI, None)] * 2 + [(ACIK, 5.0)] * 5) == []


def test_dusme_ve_duzelme_birer_kez_bildirilir():
    akis = [(ACIK, 5.0)] * 5 + [(ZAMAN_ASIMI, None)] * 8 + [(ACIK, 5.0)] * 5
    olaylar = olay_akisi(akis)
    assert turler(olaylar) == ["SERVIS_DUSTU", "SERVIS_DUZELDI"]
    assert "kesinti: 8 dk" in olaylar[1].mesaj


def test_suren_kesinti_yarim_saatte_bir_hatirlatilir():
    # İlk uyarı 2. dakikada; hatırlatmalar 32. ve 62. dakikada.
    akis = [(ZAMAN_ASIMI, None)] * 70 + [(ACIK, 5.0)]
    olaylar = olay_akisi(akis)
    assert turler(olaylar) == ["SERVIS_DUSTU", "SERVIS_HALA_KAPALI", "SERVIS_HALA_KAPALI", "SERVIS_DUZELDI"]
    assert ["32 dk" in olaylar[1].mesaj, "1 sa 2 dk" in olaylar[2].mesaj] == [True, True]


def test_izlemenin_kapali_oldugu_sure_kesinti_sayilmaz():
    def isle(zamanlar_ve_durumlar):
        depo = Depo(":memory:")
        olaylar = []
        for zaman, durum in zamanlar_ve_durumlar:
            olaylar += turu_isle(depo, zaman, {}, None, [Olcum("x", "a", 1, durum)])
        depo.kapat()
        return olaylar

    # 5 dakikalık kesinti görülür, bilgisayar 15 saat kapanır, açılınca servis çalışıyordur.
    olaylar = isle([(i * 60, ZAMAN_ASIMI) for i in range(6)] + [(54000, ACIK)])
    assert turler(olaylar) == ["SERVIS_DUSTU", "IZLEME_DURDU", "SERVIS_DUZELDI"]
    assert "14 sa 55 dk" in olaylar[1].mesaj
    assert "en az 5 dk" in olaylar[2].mesaj
    # Boşluğun iki yanındaki hatalar "üst üste" sayılmaz.
    olaylar = isle([(0, ZAMAN_ASIMI), (60, ZAMAN_ASIMI), (54000, ZAMAN_ASIMI)])
    assert turler(olaylar) == ["IZLEME_DURDU"]


def test_kisa_gecikme_izleme_durdu_sayilmaz():
    assert izleme_kurali(None, 1000, 180) == []  # ilk çalıştırma
    assert izleme_kurali(1000, 1180, 180) == []
    assert turler(izleme_kurali(1000, 1181, 180)) == ["IZLEME_DURDU"]


def test_gecikme_bir_kez_bildirilir():
    assert turler(olay_akisi([(ACIK, 20.0)] * 12 + [(ACIK, 200.0)] * 8)) == ["GECIKME_YUKSEK"]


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
        "YENI_CIHAZ", "YENI_CIHAZ", "SERVIS_DUSTU", "SERVIS_HALA_KAPALI", "SERVIS_DUZELDI",
        "IP_DEGISTI", "GECIKME_YUKSEK", "GECIT_MAC_DEGISTI",
    ]
    depo.kapat()


def test_panel_hatasiz_acilir(tmp_path, monkeypatch):
    demo_uret(tmp_path / "demo.db")
    monkeypatch.setenv("NOC_DB", str(tmp_path / "demo.db"))
    panel = AppTest.from_file(Path(__file__).parent.parent / "dashboard.py", default_timeout=30).run()
    assert not panel.exception
    assert panel.metric[0].value == "5 / 5"


def test_gonderilemeyen_uyari_sonra_yeniden_denenir(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    depo = Depo(tmp_path / "ag.db")
    for zaman in range(0, 2400, 60):  # 32. dakikadaki hatırlatma artık bayat, gönderilmemeli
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

    def reddet(istek, timeout, context):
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


def test_uretici_bulma():
    assert uretici("b8:27:eb:01:02:03") == "Raspberry Pi Foundation"
    assert uretici("ba:27:eb:01:02:03") == "Rastgele MAC"
    assert uretici("fc:ff:ff:00:00:00") == "Bilinmiyor"


def test_rapor_kesintiyi_sayar_izleme_boslugunu_saymaz():
    depo = Depo(":memory:")
    # 10 iyi, 4 hatalı, 5 iyi, 1 hatalı (kesinti değil), sonra 2 saat kapalı, 5 iyi
    durumlar = [ACIK] * 10 + [ZAMAN_ASIMI] * 4 + [ACIK] * 5 + [ZAMAN_ASIMI] + [ACIK] * 5
    for i, durum in enumerate(durumlar):
        zaman = i * 60 + (7200 if i >= 20 else 0)
        turu_isle(depo, zaman, {}, None, [Olcum("SSH", "a", 22, durum, 10.0 if durum == ACIK else None)])
    rapor = rapor_hazirla(depo.db, 24 * 60 + 7200, 24, 60)
    s = rapor.servisler[0]
    assert (s.olcum, s.erisilebilirlik, s.kesinti, s.kesinti_sn, s.ort_ms) == (25, 80.0, 1, 240, 10.0)
    assert rapor.olculen_sn == 23 * 60
    assert csv_yap(rapor).decode("utf-8-sig").splitlines()[1] == "SSH;80,00;1;4 dk;10,0;10,0;25;23 dk"
    assert "| SSH | 80,00 | 1 | 4 dk |" in markdown_yap(rapor)
    depo.kapat()


def test_telegram_baglantisi_sertifika_listesini_kullanir(monkeypatch):
    # python.org'un macOS kurulumunda sistem listesi boş; certifi olmadan mesaj hiç gitmiyordu.
    monkeypatch.setenv("SSL_CERT_FILE", "/yok")
    monkeypatch.setenv("SSL_CERT_DIR", "/yok")
    baglam = notify._tls()
    assert baglam.verify_mode == notify.ssl.CERT_REQUIRED
    assert baglam.cert_store_stats()["x509_ca"] > 0


# --- Teşhis ---

SAGLAM = Kontrol(gecit_var=True, gecit=True, internet=True, dns=True, dis_dns=True)
AG_YOK = Kontrol(gecit_var=False, gecit=False, internet=False, dns=False, dis_dns=False)
MODEM_KAPALI = Kontrol(gecit_var=True, gecit=False, internet=False, dns=False, dis_dns=False)
HAT_KESIK = Kontrol(gecit_var=True, gecit=True, internet=False, dns=False, dis_dns=False)
DNS_BOZUK = Kontrol(gecit_var=True, gecit=True, internet=True, dns=False, dis_dns=True)


@pytest.mark.parametrize("adres, durum, kontrol, ayakta, yer, ipucu", [
    ("www.example.com", HATA, AG_YOK, None, BILGISAYAR, "Wi-Fi"),
    ("www.example.com", HATA, MODEM_KAPALI, None, MODEM, "modemde"),
    ("10.0.0.10", ZAMAN_ASIMI, MODEM_KAPALI, False, MODEM, "modemde"),
    ("www.example.com", HATA, HAT_KESIK, None, INTERNET, "internet hattında"),
    ("10.0.0.10", ZAMAN_ASIMI, HAT_KESIK, False, SERVIS, "Cihaz hiç cevap vermiyor"),
    ("www.example.com", HATA, DNS_BOZUK, None, DNS, "1.1.1.1"),
    ("8.8.8.8", ZAMAN_ASIMI, DNS_BOZUK, True, SERVIS, "servis düzgün cevap vermiyor"),
    ("yok.example.com", HATA, SAGLAM, None, SERVIS, "ad bulunamadı"),
    ("10.0.0.10", ZAMAN_ASIMI, SAGLAM, True, SERVIS, "Cihaz ayakta"),
    ("10.0.0.10", KAPALI, MODEM_KAPALI, None, SERVIS, "reddediyor"),
])
def test_teshis_ilk_bozuk_halkayi_bulur(adres, durum, kontrol, ayakta, yer, ipucu):
    teshis = teshis_koy(Olcum("X", adres, 443, durum), kontrol, ayakta)
    assert teshis.yer == yer
    assert ipucu in teshis.metin


@pytest.mark.parametrize("kontrol, yer", [(HAT_KESIK, INTERNET), (DNS_BOZUK, DNS), (SAGLAM, SERVIS)])
def test_dns_hedefi_ortak_nedene_baglanir(kontrol, yer):
    assert teshis_koy(Olcum("Modem DNS", GECIT, 53, HATA, tur="dns"), kontrol, True).yer == yer


def test_vpn_varken_bilgisayar_suclanmaz():
    vpn = Kontrol(gecit_var=False, gecit=True, internet=True, dns=True, dis_dns=True)
    assert teshis_koy(Olcum("X", "10.0.0.10", 22, ZAMAN_ASIMI), vpn, False).yer == SERVIS


@pytest.mark.parametrize("dusen, calisan, yer", [
    ("10.0.0.10", "10.0.0.11", SERVIS),  # yerel ağın kalanı sağlam
    (GECIT, "10.0.0.11", MODEM),
    ("www.example.com", "10.0.0.11", MODEM),
    ("www.example.com", GECIT, INTERNET),
    ("www.example.com", "example.org", SERVIS),  # başka bir site açılıyorsa hat sağlamdır
])
def test_calisan_hedefler_kanit_sayilir(dusen, calisan, yer):
    engelli = Kontrol(gecit_var=True, gecit=False, internet=False, dns=True, dis_dns=False, gecit_ip=GECIT)
    kontrol = diagnose.kanit_ekle(engelli, [Olcum("Y", calisan, 443, ACIK, 5.0)])
    assert teshis_koy(Olcum("X", dusen, 443, ZAMAN_ASIMI), kontrol, False).yer == yer


def test_ic_ve_dis_hedef_ayrilir():
    assert [dis_hedef_mi(a) for a in ("8.8.8.8", "www.example.com", "10.0.0.5", "nas.local", "nas")] \
        == [True, True, False, False, False]


@pytest.mark.parametrize("internet, ping, modem_portu, beklenen", [
    (ACIK, False, ZAMAN_ASIMI, True),  # modem ping'i engelliyor ama internet geçiyor
    (ZAMAN_ASIMI, False, KAPALI, True),  # portu kapalı ama cevap veriyor
    (ZAMAN_ASIMI, False, ZAMAN_ASIMI, False),
])
def test_ping_engelleyen_modem_bozuk_sayilmaz(monkeypatch, internet, ping, modem_portu, beklenen):
    monkeypatch.setattr(diagnose, "ping", lambda ip: ping)
    monkeypatch.setattr(diagnose, "tcp_olc", lambda ip, port, sure: (modem_portu if ip == GECIT else internet, None))
    monkeypatch.setattr(diagnose, "dns_olc", lambda *a: (ACIK, 1.0))
    assert diagnose.kontrol_et(GECIT).gecit is beklenen


def servis_turu(depo, dakika, durumlar, teshis_et):
    olcumler = [
        Olcum(ad, "10.0.0.10", 80, durum, 5.0 if durum == ACIK else None) for ad, durum in durumlar.items()
    ]
    return turu_isle(depo, dakika * 60, {GECIT: GMAC}, GECIT, olcumler, teshis_et)


def test_ortak_neden_tek_mesaj_olur(tmp_path):
    depo = Depo(tmp_path / "ag.db")
    cagri = []

    def sahte(dusenler, gecit, calisanlar):
        cagri.append(len(dusenler))
        return [Teshis(SERVIS if o.ad == "C" else MODEM, f"neden {o.ad}") for o in dusenler]

    akis = [servis_turu(depo, d, dict.fromkeys("ABC", KAPALI if d < 4 else ACIK), sahte) for d in range(1, 5)]
    depo.kapat()
    assert [turler(o) for o in akis] == [[], [], ["SERVIS_DUSTU"] * 2, ["SERVIS_DUZELDI"]]
    ortak, ayri = (o.mesaj for o in akis[2])
    assert ortak.startswith("2 servis birden") and "• A" in ortak and "• B" in ortak and ortak.endswith("neden A")
    assert ayri.startswith("C ") and ayri.endswith("neden C")
    assert akis[3][0].mesaj.startswith("3 servis yeniden")
    assert cagri == [3]  # teşhis her turda değil, yalnızca yeni arızada çalışır


def test_teshis_bozulsa_da_uyari_gider(tmp_path):
    def bozuk(dusenler, gecit, calisanlar):
        raise RuntimeError

    depo = Depo(tmp_path / "ag.db")
    olaylar = [servis_turu(depo, d, {"A": KAPALI}, bozuk) for d in range(1, 4)][-1]
    depo.kapat()
    assert turler(olaylar) == ["SERVIS_DUSTU"]

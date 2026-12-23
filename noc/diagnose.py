"""Servis düşünce sorunun nerede olduğunu bulur: bu bilgisayar, modem, internet, DNS ya da servis.

Sıra içeriden dışarıya doğrudur; ilk bozuk halka neden sayılır. Sonuç kesin değil, en olası nedendir.
"""

import ipaddress
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from noc.probe import ACIK, HATA, KAPALI, Olcum, dns_olc, tcp_olc

BILGISAYAR, GECIT, INTERNET, DNS, SERVIS = "bilgisayar", "gecit", "internet", "dns", "servis"
DIS_ADRESLER = ("1.1.1.1", "8.8.8.8")  # iki ayrı kurum: biri bozulsa internet kesik sayılmasın
SURE_SN = 2


@dataclass
class Kontrol:
    gecit_var: bool  # bilgisayarın bir ağ geçidi, yani ağ bağlantısı var mı?
    gecit: bool
    internet: bool
    dns: bool
    dis_dns: bool
    gecit_ip: str | None = None
    yerel: bool = False  # yerel ağdaki başka bir hedef aynı turda cevap verdi mi?


@dataclass
class Teshis:
    yer: str
    metin: str


def ping(ip: str) -> bool | None:
    """Cevap gelmemesi cihazın kapalı olduğunu kanıtlamaz; bazı cihazlar ping'i engeller."""
    sure = ["-t", str(SURE_SN)] if sys.platform == "darwin" else ["-W", str(SURE_SN)]
    try:
        return subprocess.run(["ping", "-c", "1", *sure, ip], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return None


def sistem_dns() -> str | None:
    try:
        metin = Path("/etc/resolv.conf").read_text(encoding="utf-8")
    except OSError:
        return None
    bulunan = re.search(r"^nameserver\s+(\d+\.\d+\.\d+\.\d+)\s*$", metin, re.MULTILINE)
    return bulunan.group(1) if bulunan else None


def _dns_calisiyor() -> bool:
    sunucu = sistem_dns()
    if sunucu:  # doğrudan sor: işletim sisteminin sakladığı eski cevap yanıltmasın
        return dns_olc(sunucu, 53, SURE_SN)[0] == ACIK
    try:
        socket.gethostbyname("example.com")
        return True
    except OSError:
        return False


def kontrol_et(gecit_ip: str | None) -> Kontrol:
    with ThreadPoolExecutor(max_workers=6) as havuz:
        gecit_ping = havuz.submit(ping, gecit_ip) if gecit_ip else None
        gecit_tcp = havuz.submit(tcp_olc, gecit_ip, 80, SURE_SN) if gecit_ip else None
        dis = [havuz.submit(tcp_olc, ip, 443, SURE_SN) for ip in DIS_ADRESLER]
        ic_dns = havuz.submit(_dns_calisiyor)
        dis_dns = havuz.submit(dns_olc, DIS_ADRESLER[0], 53, SURE_SN)
        internet = any(d.result()[0] == ACIK for d in dis)
        gecit = internet or bool(  # internet varsa geçit, ping'i engellese bile çalışıyordur
            gecit_ip and (gecit_ping.result() or gecit_tcp.result()[0] in (ACIK, KAPALI))
        )
        return Kontrol(gecit_ip is not None, gecit, internet, ic_dns.result(),
                       dis_dns.result()[0] == ACIK, gecit_ip)


def kanit_ekle(k: Kontrol, calisanlar: list[Olcum]) -> Kontrol:
    """Aynı turda cevap veren hedefler de kanıttır; güvenlik duvarı kontrolleri engelliyor olabilir."""
    dis = any(dis_hedef_mi(o.adres) for o in calisanlar)
    gecit = any(o.adres == k.gecit_ip for o in calisanlar)
    return replace(
        k, internet=k.internet or dis, gecit=k.gecit or dis or gecit,
        yerel=any(not dis_hedef_mi(o.adres) for o in calisanlar),
    )


def ip_mi(adres: str) -> bool:
    try:
        ipaddress.ip_address(adres)
        return True
    except ValueError:
        return False


def dis_hedef_mi(adres: str) -> bool:
    if ip_mi(adres):
        return ipaddress.ip_address(adres).is_global
    return "." in adres and not adres.endswith((".local", ".lan", ".home", ".internal"))


def _satir(*kontroller: tuple[str, bool]) -> str:
    return "  ".join(f"{'✅' if iyi else '❌'} {ad}" for ad, iyi in kontroller)


def teshis_koy(olcum: Olcum, k: Kontrol, ayakta: bool | None) -> Teshis:
    """Kontrollerin sonucundan nedeni seçer. Ağa dokunmaz.

    ayakta: hedefin ping cevabı; bilinmiyorsa None.
    """
    if olcum.durum == KAPALI:  # hedef "hayır" diye cevap verdi, yani ona ulaşan yol sağlam
        return Teshis(SERVIS, _satir(("Cihaz", True), (f"Port {olcum.port}", False)) + "\n"
                      "Cihaz ayakta, bağlantıyı reddediyor. Servis kapanmış olabilir; yeniden başlat.")
    dis_hedef = dis_hedef_mi(olcum.adres)
    if not k.gecit_var and not k.internet:  # VPN açıkken geçit görünmeyebilir ama internet çalışır
        return Teshis(BILGISAYAR, _satir(("Bu bilgisayarın ağ bağlantısı", False)) + "\n"
                      "Sorun büyük olasılıkla bu bilgisayarda. Wi-Fi'yi ya da kabloyu kontrol et.")
    # Yerel ağın kalanı çalışıyorsa düşen yerel cihazın suçu modemde değildir.
    yerel_ariza = k.yerel and not dis_hedef and olcum.adres != k.gecit_ip
    if not k.gecit and not yerel_ariza:
        return Teshis(GECIT, _satir(("Modem", False)) + "\n"
                      "Sorun büyük olasılıkla modemde. Elektriğini ve kablosunu kontrol et, yeniden başlat.")
    # DNS sunucusu dış adları internetsiz çözemez; yerelde olsa da neden hattır.
    if (dis_hedef or olcum.tur == "dns") and not k.internet and k.gecit:
        return Teshis(INTERNET, _satir(("Modem", True), ("İnternet", False)) + "\n"
                      "Sorun büyük olasılıkla internet hattında. Modemin internet ışığına bak, "
                      "yanmıyorsa servis sağlayıcıyı ara.")
    adla = not ip_mi(olcum.adres)
    if (adla or olcum.tur == "dns") and not k.dns:
        ek = "Dışarıdaki DNS (1.1.1.1) çalışıyor. " if k.dis_dns else ""
        return Teshis(DNS, _satir(("Modem", True), ("İnternet", k.internet), ("DNS", False)) + "\n"
                      f"Sorun büyük olasılıkla DNS'te. {ek}Modemin ya da bilgisayarın DNS ayarını kontrol et.")
    yol = [("Modem" if k.gecit else "Yerel ağ", True)] + ([("İnternet", True)] if dis_hedef else [])
    if adla and olcum.durum == HATA and ayakta is None:
        oneri = "Ağ sağlam ama bu ad bulunamadı. Ayardaki adresi kontrol et."
        return Teshis(SERVIS, _satir(*yol, ("Ad çözme", False)) + "\n" + oneri)
    if ayakta:
        oneri = "Cihaz ayakta ama servis düzgün cevap vermiyor. Servisi ve güvenlik duvarını kontrol et."
    else:
        oneri = "Cihaz hiç cevap vermiyor. Açık ve ağa bağlı mı, kontrol et."
    return Teshis(SERVIS, _satir(*yol, ("Cihaz", bool(ayakta))) + "\n" + oneri)


def teshis_et(olcumler: list[Olcum], gecit_ip: str | None, calisanlar: list[Olcum]) -> list[Teshis]:
    kontrol = kanit_ekle(kontrol_et(gecit_ip), calisanlar)

    def hedefe_sor(olcum: Olcum) -> bool | None:
        if not kontrol.dns and not ip_mi(olcum.adres):
            return None  # ad çözme zaten bozuk, boşuna bekleme
        try:
            return ping(socket.gethostbyname(olcum.adres))
        except OSError:
            return None

    with ThreadPoolExecutor(max_workers=16) as havuz:
        return [teshis_koy(o, kontrol, a) for o, a in zip(olcumler, havuz.map(hedefe_sor, olcumler))]

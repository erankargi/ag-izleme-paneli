"""Servislere bağlanmayı dener ve cevap süresini milisaniye olarak ölçer."""

import secrets
import socket
import struct
import time
from dataclasses import dataclass

ACIK = "acik"
KAPALI = "kapali"  # cihaz ayakta, port kapalı
ZAMAN_ASIMI = "zaman_asimi"  # hiç cevap yok
HATA = "hata"  # ad çözülemedi, yol yok, bozuk cevap


@dataclass
class Olcum:
    ad: str
    adres: str
    port: int
    durum: str
    gecikme_ms: float | None = None
    tur: str = "tcp"


def tcp_olc(ip: str, port: int, zaman_asimi: float) -> tuple[str, float | None]:
    """TCP üçlü el sıkışmasını (SYN, SYN-ACK, ACK) tamamlar ve süresini ölçer."""
    basla = time.perf_counter()
    try:
        with socket.create_connection((ip, port), timeout=zaman_asimi):
            return ACIK, (time.perf_counter() - basla) * 1000
    except ConnectionRefusedError:  # karşı taraf RST yolladı
        return KAPALI, None
    except TimeoutError:
        return ZAMAN_ASIMI, None
    except OSError:
        return HATA, None


def dns_sorgusu(kimlik: int, alan: str) -> bytes:
    """Bir alan adının IPv4 adresini (A kaydı) soran DNS paketini kurar."""
    baslik = struct.pack("!6H", kimlik, 0x0100, 1, 0, 0, 0)  # 0x0100: özyineleme iste
    ad = b"".join(bytes([len(p)]) + p.encode("ascii") for p in alan.split("."))
    return baslik + ad + b"\x00" + struct.pack("!2H", 1, 1)  # A kaydı, internet sınıfı


def dns_cevabi_gecerli(cevap: bytes, kimlik: int) -> bool:
    if len(cevap) < 12:
        return False
    gelen_kimlik, bayrak = struct.unpack("!2H", cevap[:4])
    cevap_mi = bool(bayrak & 0x8000)
    hata_kodu = bayrak & 0x000F
    return gelen_kimlik == kimlik and cevap_mi and hata_kodu == 0


def dns_olc(ip: str, port: int, zaman_asimi: float) -> tuple[str, float | None]:
    """UDP bağlantısız olduğu için portu değil, gerçek bir sorgunun cevabını ölçer."""
    kimlik = secrets.randbelow(65536)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as soket:
            soket.settimeout(zaman_asimi)
            soket.connect((ip, port))  # yalnızca bu adresten gelen cevabı kabul et
            basla = time.perf_counter()
            soket.send(dns_sorgusu(kimlik, "example.com"))
            cevap = soket.recv(4096)
            sure = (time.perf_counter() - basla) * 1000
    except ConnectionRefusedError:
        return KAPALI, None
    except TimeoutError:
        return ZAMAN_ASIMI, None
    except OSError:
        return HATA, None
    return (ACIK, sure) if dns_cevabi_gecerli(cevap, kimlik) else (HATA, None)


def olc(hedef: dict, gecit_ip: str | None, zaman_asimi: float) -> Olcum:
    adres, port = hedef["adres"], hedef["port"]
    if adres == "ag_gecidi":
        if gecit_ip is None:
            return Olcum(hedef["ad"], adres, port, HATA, tur=hedef["tur"])
        adres = gecit_ip
    try:
        ip = socket.gethostbyname(adres)  # ad çözme süresi gecikmeye karışmasın
    except OSError:
        return Olcum(hedef["ad"], adres, port, HATA, tur=hedef["tur"])
    olcer = dns_olc if hedef["tur"] == "dns" else tcp_olc
    durum, gecikme = olcer(ip, port, zaman_asimi)
    return Olcum(hedef["ad"], adres, port, durum, gecikme, hedef["tur"])

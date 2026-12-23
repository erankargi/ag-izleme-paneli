"""Yerel ağdaki cihazları işletim sisteminin ARP tablosundan okur."""

import ipaddress
import re
import socket
import subprocess
import sys
import time

# macOS ve Linux'ta `arp -an` satırı: ? (192.168.1.1) at 0:0:5e:0:53:1 on en0 ...
SATIR = re.compile(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-fA-F:]+) ")


def mac_duzelt(mac: str) -> str:
    """macOS baştaki sıfırları atar (1:0:5e). Karşılaştırmak için tek biçime getirir."""
    return ":".join(parca.zfill(2) for parca in mac.lower().split(":"))


def rastgele_mac_mi(mac: str) -> bool:
    """İlk baytın ikinci biti 1 ise adresi üretici değil yazılım vermiştir."""
    return bool(int(mac[:2], 16) & 0b10)


def grup_mac_mi(mac: str) -> bool:
    """İlk baytın son biti 1 ise adres tek cihaza değil gruba aittir (multicast, broadcast)."""
    return bool(int(mac[:2], 16) & 0b01)


def arp_coz(cikti: str) -> dict[str, str]:
    """`arp -an` çıktısını {ip: mac} sözlüğüne çevirir; cevapsız ve grup adreslerini atar."""
    tablo = {}
    for ip, mac in SATIR.findall(cikti):
        if mac.count(":") != 5:
            continue
        mac = mac_duzelt(mac)
        if not grup_mac_mi(mac):
            tablo[ip] = mac
    return tablo


def arp_oku() -> dict[str, str]:
    """Tablo okunamazsa boş döner; servis ölçümleri bundan etkilenmesin."""
    try:
        sonuc = subprocess.run(["arp", "-an"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return arp_coz(sonuc.stdout)


def ag_gecidi_bul() -> str | None:
    """Varsayılan ağ geçidinin (modem/router) IP adresini yönlendirme tablosundan okur."""
    if sys.platform == "darwin":
        komut, desen = ["route", "-n", "get", "default"], r"gateway: (\d+\.\d+\.\d+\.\d+)"
    else:
        komut, desen = ["ip", "route", "show", "default"], r"via (\d+\.\d+\.\d+\.\d+)"
    try:
        cikti = subprocess.run(komut, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    bulunan = re.search(desen, cikti)
    return bulunan.group(1) if bulunan else None


def agi_uyandir(gecit_ip: str) -> int:
    """Ağ geçidinin /24 ağındaki her adrese boş bir UDP paketi yollar.

    Paketin cevaplanması gerekmez: işletim sistemi paketi gönderebilmek için önce
    ARP ile "bu IP kimde?" diye sorar, böylece açık cihazlar ARP tablosuna girer.
    """
    ag = ipaddress.ip_network(f"{gecit_ip}/24", strict=False)
    if not ag.is_private:
        raise ValueError(f"{ag} özel bir yerel ağ değil, taranmadı")
    gonderilen = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as soket:
        for ip in ag.hosts():
            try:
                soket.sendto(b"", (str(ip), 9))  # 9: "discard" portu
                gonderilen += 1
            except OSError:
                pass  # o adrese yol yok; diğerlerine devam
            time.sleep(0.005)
    time.sleep(1)  # ARP cevaplarını bekle
    return gonderilen

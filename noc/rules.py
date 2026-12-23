"""Neyin anormal olduğuna karar veren kurallar. Ağa ve veritabanına dokunmaz."""

from dataclasses import dataclass
from statistics import median

from noc.arp import rastgele_mac_mi
from noc.probe import ACIK, HATA, KAPALI, ZAMAN_ASIMI

BILGI, UYARI, KRITIK = "bilgi", "uyari", "kritik"

ART_ARDA = 3  # tek seferlik takılma alarm üretmesin
EN_AZ_GECMIS = 10  # "normal" demek için gereken ölçüm sayısı
GECIKME_KATI = 3  # normalin kaç katı yavaşlık sayılır
GECIKME_EN_AZ_FARK_MS = 50  # 2 ms'nin 8 ms olması önemli değil

NEDEN = {KAPALI: "port kapalı", ZAMAN_ASIMI: "cevap yok", HATA: "ulaşılamıyor"}


@dataclass
class Olay:
    tur: str
    seviye: str
    mesaj: str


def arp_kurallari(
    bilinen: dict[str, str], simdi: dict[str, str], gecit_ip: str | None, gecit_mac: str | None
) -> list[Olay]:
    """bilinen: {mac: son ip}, simdi: {ip: mac}, gecit_mac: geçidin son görülen MAC'i."""
    olaylar = []
    yeni_gecit_mac = simdi.get(gecit_ip)
    if gecit_mac and yeni_gecit_mac and yeni_gecit_mac != gecit_mac:
        olaylar.append(Olay(
            "GECIT_MAC_DEGISTI", KRITIK,
            f"Ağ geçidinin ({gecit_ip}) MAC adresi değişti: {gecit_mac} -> {yeni_gecit_mac}. "
            "Modem değişmediyse ARP sahteciliği olabilir.",
        ))
    if not bilinen:
        return olaylar  # ilk tarama: herkes yeni, bunu başlangıç kabul et

    islenen = set()
    for ip, mac in simdi.items():
        if mac in islenen:
            continue
        islenen.add(mac)
        if mac not in bilinen:
            if rastgele_mac_mi(mac):
                olaylar.append(Olay(
                    "YENI_CIHAZ", BILGI,
                    f"Yeni cihaz: {ip} ({mac}). MAC rastgele üretilmiş, tanıdık bir telefon olabilir.",
                ))
            else:
                olaylar.append(Olay("YENI_CIHAZ", UYARI, f"Yeni cihaz: {ip} ({mac})"))
        elif simdi.get(bilinen[mac]) != mac:  # eski IP artık bu cihazda değil
            olaylar.append(Olay(
                "IP_DEGISTI", BILGI, f"{mac} adresli cihazın IP'si değişti: {bilinen[mac]} -> {ip}"
            ))
    return olaylar


def servis_kurallari(ad: str, gecmis: list[tuple[str, float | None]]) -> list[Olay]:
    """gecmis: eskiden yeniye (durum, gecikme_ms). Olay yalnızca durum değişince üretilir."""
    if len(gecmis) < ART_ARDA:
        return []
    calisiyor = [durum == ACIK for durum, _ in gecmis]
    son = calisiyor[-ART_ARDA:]
    onceki = calisiyor[:-ART_ARDA]

    if not any(son) and (not onceki or onceki[-1]):
        return [Olay("SERVIS_DUSTU", KRITIK, f"{ad} son {ART_ARDA} ölçümde çalışmıyor: {NEDEN[gecmis[-1][0]]}")]
    if calisiyor[-1] and len(calisiyor) > ART_ARDA and not any(calisiyor[-ART_ARDA - 1 : -1]):
        return [Olay("SERVIS_DUZELDI", BILGI, f"{ad} yeniden çalışıyor")]

    if all(son):
        normal_olcumler = [ms for durum, ms in gecmis[:-ART_ARDA] if durum == ACIK]
        if len(normal_olcumler) >= EN_AZ_GECMIS:
            normal = median(normal_olcumler)
            sinir = max(normal * GECIKME_KATI, normal + GECIKME_EN_AZ_FARK_MS)
            hepsi_yavas = all(ms > sinir for _, ms in gecmis[-ART_ARDA:])
            onceki_ms = gecmis[-ART_ARDA - 1][1]
            if hepsi_yavas and (onceki_ms is None or onceki_ms <= sinir):
                return [Olay(
                    "GECIKME_YUKSEK", UYARI,
                    f"{ad} yavaşladı: {gecmis[-1][1]:.0f} ms (normali {normal:.0f} ms)",
                )]
    return []

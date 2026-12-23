"""Neyin anormal olduğuna karar veren kurallar. Ağa ve veritabanına dokunmaz."""

from dataclasses import dataclass
from datetime import datetime
from statistics import median

from noc.arp import rastgele_mac_mi
from noc.probe import ACIK, HATA, KAPALI, ZAMAN_ASIMI
from noc.vendor import uretici

BILGI, UYARI, KRITIK = "bilgi", "uyari", "kritik"

ART_ARDA = 3  # tek seferlik takılma alarm üretmesin
HATIRLATMA_SN = 30 * 60  # süren kesinti yarım saatte bir hatırlatılır
EN_AZ_GECMIS = 10  # "normal" demek için gereken ölçüm sayısı
GECIKME_KATI = 3  # normalin kaç katı yavaşlık sayılır
GECIKME_EN_AZ_FARK_MS = 50  # 2 ms'nin 8 ms olması önemli değil

NEDEN = {KAPALI: "port kapalı", ZAMAN_ASIMI: "cevap yok", HATA: "ulaşılamıyor"}


def sure_yaz(saniye: float) -> str:
    dakika = round(saniye / 60)
    return f"{dakika // 60} sa {dakika % 60} dk" if dakika >= 60 else f"{dakika} dk"


def araliklar(zamanlar: list[float], bosluk: float) -> list[float]:
    """Ardışık ölçümler arası süreler. İzlemenin kapalı olduğu uzun boşluklar 0 sayılır."""
    return [b - a if b - a <= bosluk else 0 for a, b in zip(zamanlar, zamanlar[1:])]


def serilere_ayir(zamanlar: list[float], bosluk: float) -> list[list[float]]:
    """İzleme boşluğunun iki yanındaki ölçümler "üst üste" sayılmaz."""
    seriler: list[list[float]] = []
    for zaman in zamanlar:
        if seriler and zaman - seriler[-1][-1] <= bosluk:
            seriler[-1].append(zaman)
        else:
            seriler.append([zaman])
    return seriler


@dataclass
class Olay:
    tur: str
    seviye: str
    mesaj: str


def izleme_kurali(son_olcum: float | None, zaman: float, bosluk: float) -> list[Olay]:
    """İzleme bir süre kapalı kaldıysa, yeniden başlayınca bunu bildirir."""
    if son_olcum is None or zaman - son_olcum <= bosluk:
        return []
    bas, son = (datetime.fromtimestamp(z).strftime("%d.%m %H:%M") for z in (son_olcum, zaman))
    return [Olay("IZLEME_DURDU", UYARI,
                 f"İzleme {bas} ile {son} arasında çalışmadı ({sure_yaz(zaman - son_olcum)}). "
                 "Bu sürede ağda ne olduğu bilinmiyor.")]


def arp_kurallari(
    bilinen: dict[str, str], simdi: dict[str, str], gecit_ip: str | None, gecit_mac: str | None
) -> list[Olay]:
    """bilinen: {mac: son ip}, simdi: {ip: mac}, gecit_mac: geçidin son görülen MAC'i."""
    olaylar = []
    yeni_gecit_mac = simdi.get(gecit_ip)
    if gecit_mac and yeni_gecit_mac and yeni_gecit_mac != gecit_mac:
        olaylar.append(Olay(
            "GECIT_MAC_DEGISTI", KRITIK,
            f"Ağ geçidinin ({gecit_ip}) MAC adresi değişti: {gecit_mac} ({uretici(gecit_mac)}) -> "
            f"{yeni_gecit_mac} ({uretici(yeni_gecit_mac)}). "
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
                olaylar.append(Olay("YENI_CIHAZ", UYARI, f"Yeni cihaz: {ip} ({mac}, {uretici(mac)})"))
        elif simdi.get(bilinen[mac]) != mac:  # eski IP artık bu cihazda değil
            olaylar.append(Olay(
                "IP_DEGISTI", BILGI, f"{mac} adresli cihazın IP'si değişti: {bilinen[mac]} -> {ip}"
            ))
    return olaylar


def servis_kurallari(
    ad: str, gecmis: list[tuple[str, float | None]], hatalar: list[float], zaman: float, bosluk: float
) -> list[Olay]:
    """Olay yalnızca durum değişince ya da hatırlatma zamanı gelince üretilir.

    gecmis: eskiden yeniye (durum, gecikme_ms). hatalar: son kesintideki başarısız
    ölçümlerin zamanları; servis bu ölçümde düzeldiyse az önce biten kesintininkiler.
    bosluk: bundan uzun ara, izlemenin kapalı olduğu anlamına gelir.
    """
    durum = gecmis[-1][0]
    seriler = serilere_ayir(hatalar, bosluk)
    if durum != ACIK:
        seri = seriler[-1]
        if len(seri) == ART_ARDA:
            return [Olay("SERVIS_DUSTU", KRITIK, f"{ad} son {ART_ARDA} ölçümde çalışmıyor: {NEDEN[durum]}")]
        if len(seri) > ART_ARDA:
            ilk_uyari = seri[ART_ARDA - 1]
            simdiki, onceki = (int((z - ilk_uyari) // HATIRLATMA_SN) for z in (zaman, seri[-2]))
            if simdiki > onceki:
                return [Olay("SERVIS_HALA_KAPALI", KRITIK,
                             f"{ad} hâlâ çalışmıyor (kesinti: {sure_yaz(zaman - seri[0])})")]
        return []
    if any(len(seri) >= ART_ARDA for seri in seriler):
        sureler = araliklar(hatalar + [zaman], bosluk)
        en_az = "en az " if 0 in sureler else ""  # arada izleme kapalıydı, gerçek süre bilinmiyor
        return [Olay("SERVIS_DUZELDI", BILGI,
                     f"{ad} yeniden çalışıyor (kesinti: {en_az}{sure_yaz(sum(sureler))})")]

    if len(gecmis) > ART_ARDA and all(d == ACIK for d, _ in gecmis[-ART_ARDA:]):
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

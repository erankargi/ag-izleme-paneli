"""Bir ölçüm turunu işler. Gerçek izleme de demo da aynı yoldan geçer."""

from noc.probe import Olcum
from noc.rules import Olay, arp_kurallari, izleme_kurali, servis_kurallari
from noc.store import Depo


def turu_isle(
    depo: Depo, zaman: float, arp_tablosu: dict[str, str], gecit_ip: str | None, olcumler: list[Olcum]
) -> list[Olay]:
    # Geçidin MAC'i yalnızca aynı IP için kıyaslanır. İki ağ da aynı geçit IP'sini
    # kullanıyorsa ağ değiştirmek yine yanlış alarm üretir.
    gecit_anahtari = f"gecit_mac:{gecit_ip}"
    bosluk = 3 * float(depo.ayar_oku("aralik_sn") or 60)
    olaylar = izleme_kurali(depo.son_olcum(), zaman, bosluk)
    olaylar += arp_kurallari(
        depo.cihazlar(), arp_tablosu, gecit_ip, depo.ayar_oku(gecit_anahtari)
    )
    with depo.db:  # tur ya bütünüyle yazılır ya da hiç yazılmaz
        depo.cihazlari_yaz(zaman, arp_tablosu)
        if gecit_ip in arp_tablosu:
            depo.ayar_yaz(gecit_anahtari, arp_tablosu[gecit_ip])
        for olcum in olcumler:
            depo.olcum_yaz(zaman, olcum)
            olaylar += servis_kurallari(
                olcum.ad, depo.gecmis(olcum.ad), depo.hatalar(olcum.ad), zaman, bosluk
            )
        for olay in olaylar:
            depo.olay_yaz(zaman, olay)
    return olaylar

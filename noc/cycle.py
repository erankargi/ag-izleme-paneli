"""Bir ölçüm turunu işler. Gerçek izleme de demo da aynı yoldan geçer."""

from collections.abc import Callable

from noc.diagnose import SERVIS, Teshis
from noc.probe import ACIK, Olcum
from noc.rules import Olay, arp_kurallari, izleme_kurali, servis_kurallari
from noc.store import Depo

TeshisEt = Callable[[list[Olcum], str | None, list[Olcum]], list[Teshis]]
TOPLU_BASLIK = {
    "SERVIS_DUSTU": "servis birden çalışmıyor",
    "SERVIS_HALA_KAPALI": "servis hâlâ çalışmıyor",
    "SERVIS_DUZELDI": "servis yeniden çalışıyor",
}


def birlestir(olaylar: list[Olay]) -> Olay:
    """Aynı turda, aynı nedenle gelen servis olaylarını tek mesaj yapar."""
    ilk = olaylar[0]
    if len(olaylar) == 1:
        return ilk
    satirlar = [f"{len(olaylar)} {TOPLU_BASLIK[ilk.tur]}:"] + [f"• {o.mesaj}" for o in olaylar]
    return Olay(ilk.tur, ilk.seviye, "\n".join(satirlar))


def servis_olaylari(
    ciftler: list[tuple[Olcum, Olay]], gecit_ip: str | None, teshis_et: TeshisEt | None,
    calisanlar: list[Olcum],
) -> list[Olay]:
    """Düşen servislere teşhis ekler, birlikte olanları birleştirir."""
    dusenler = [olcum for olcum, olay in ciftler if olay.tur == "SERVIS_DUSTU"]
    teshisler = iter([])
    if dusenler and teshis_et:
        try:
            teshisler = iter(teshis_et(dusenler, gecit_ip, calisanlar))
        except Exception as hata:  # teşhis bozulsa bile asıl uyarı kaybolmasın
            print(f"  Teşhis yapılamadı: {type(hata).__name__}")
    gruplar: dict[tuple, list[Olay]] = {}
    ekler: dict[tuple, str] = {}
    for sira, (_, olay) in enumerate(ciftler):
        anahtar: tuple = (olay.tur,)
        if olay.tur == "SERVIS_DUSTU" and (teshis := next(teshisler, None)):
            # Modem gibi ortak bir neden tek mesajdır; servisin kendi arızası ayrı kalır.
            anahtar += (teshis.yer, sira if teshis.yer == SERVIS else None)
            ekler.setdefault(anahtar, "\n" + teshis.metin)
        elif olay.tur not in TOPLU_BASLIK or olay.tur == "SERVIS_DUSTU":
            anahtar += (sira,)
        gruplar.setdefault(anahtar, []).append(olay)
    sonuc = []
    for anahtar, grup in gruplar.items():
        olay = birlestir(grup)
        olay.mesaj += ekler.get(anahtar, "")
        sonuc.append(olay)
    return sonuc


def turu_isle(
    depo: Depo, zaman: float, arp_tablosu: dict[str, str], gecit_ip: str | None,
    olcumler: list[Olcum], teshis_et: TeshisEt | None = None,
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
        ciftler = []
        for olcum in olcumler:
            depo.olcum_yaz(zaman, olcum)
            ciftler += [(olcum, olay) for olay in servis_kurallari(
                olcum.ad, depo.gecmis(olcum.ad), depo.hatalar(olcum.ad), zaman, bosluk
            )]
        # Teşhis birkaç saniye sürebilir; bu sırada panel okumaya devam eder.
        olaylar += servis_olaylari(ciftler, gecit_ip, teshis_et, [o for o in olcumler if o.durum == ACIK])
        for olay in olaylar:
            depo.olay_yaz(zaman, olay)
    return olaylar

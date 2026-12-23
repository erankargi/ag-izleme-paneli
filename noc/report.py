"""Seçilen dönem için erişilebilirlik özetini hesaplar, CSV ve Markdown'a çevirir."""

import csv
import io
import math
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from noc.probe import ACIK
from noc.rules import ART_ARDA, araliklar, sure_yaz


@dataclass
class ServisOzeti:
    ad: str
    olcum: int
    erisilebilirlik: float  # başarılı ölçümlerin yüzdesi
    kesinti: int
    kesinti_sn: float
    ort_ms: float | None
    en_yuksek_ms: float | None


@dataclass
class Rapor:
    baslangic: float
    bitis: float
    olculen_sn: float  # izlemenin gerçekten çalıştığı süre
    demo: bool
    servisler: list[ServisOzeti] = field(default_factory=list)
    yeni_cihazlar: list[tuple[float, str]] = field(default_factory=list)


def _servis_ozeti(ad: str, satirlar: list[tuple[float, str, float | None]], bosluk: float) -> ServisOzeti:
    sureler = araliklar([z for z, _, _ in satirlar], bosluk) + [0]
    kesinti, kesinti_sn, seri, seri_sn = 0, 0.0, 0, 0.0
    for (_, durum, _), sure in zip(satirlar, sureler):
        if durum == ACIK:
            seri, seri_sn = 0, 0.0
            continue
        seri += 1
        seri_sn += sure
        if seri == ART_ARDA:  # uyarı kuralıyla aynı eşik: tek takılma kesinti değildir
            kesinti += 1
            kesinti_sn += seri_sn
        elif seri > ART_ARDA:
            kesinti_sn += sure
        if sure == 0:  # izleme kapanmış; sonraki hatalar bununla "üst üste" sayılmaz
            seri, seri_sn = 0, 0.0
    ms = [m for _, durum, m in satirlar if durum == ACIK]
    # Aşağı yuvarla: tek bir hata bile varsa %100 görünmesin.
    yuzde = math.floor(10000 * len(ms) / len(satirlar)) / 100
    return ServisOzeti(
        ad, len(satirlar), yuzde, kesinti, kesinti_sn,
        sum(ms) / len(ms) if ms else None, max(ms, default=None),
    )


def rapor_hazirla(
    db: sqlite3.Connection, bitis: float, saat: int, aralik_sn: float, demo: bool = False
) -> Rapor:
    baslangic = bitis - saat * 3600
    bosluk = 3 * aralik_sn
    servisler: dict[str, list] = {}
    zamanlar = set()
    for ad, zaman, durum, ms in db.execute(
        "SELECT ad, zaman, durum, gecikme_ms FROM olcum WHERE zaman BETWEEN ? AND ? ORDER BY id",
        (baslangic, bitis),
    ):
        servisler.setdefault(ad, []).append((zaman, durum, ms))
        zamanlar.add(zaman)
    rapor = Rapor(baslangic, bitis, sum(araliklar(sorted(zamanlar), bosluk)), demo)
    rapor.servisler = [_servis_ozeti(ad, s, bosluk) for ad, s in sorted(servisler.items())]
    rapor.yeni_cihazlar = db.execute(
        "SELECT zaman, mesaj FROM olay WHERE tur = 'YENI_CIHAZ' AND zaman BETWEEN ? AND ? ORDER BY id",
        (baslangic, bitis),
    ).fetchall()
    return rapor


def sayi_yaz(sayi: float | None, basamak: int = 1) -> str:
    return "-" if sayi is None else f"{sayi:.{basamak}f}".replace(".", ",")


BASLIKLAR = [
    "Servis", "Erişilebilirlik (%)", "Kesinti sayısı", "Toplam kesinti",
    "Ortalama gecikme (ms)", "En yüksek gecikme (ms)", "Ölçüm sayısı",
]


def tablo(rapor: Rapor) -> list[list[str]]:
    return [
        [s.ad, sayi_yaz(s.erisilebilirlik, 2), str(s.kesinti), sure_yaz(s.kesinti_sn),
         sayi_yaz(s.ort_ms), sayi_yaz(s.en_yuksek_ms), str(s.olcum)]
        for s in rapor.servisler
    ]


def csv_yap(rapor: Rapor) -> bytes:
    """Türkçe Excel'in doğrudan açabildiği biçim: noktalı virgül ve BOM'lu UTF-8."""
    cikti = io.StringIO()
    yazici = csv.writer(cikti, delimiter=";")
    yazici.writerow(BASLIKLAR + ["İzlemenin çalıştığı süre"])
    yazici.writerows(satir + [sure_yaz(rapor.olculen_sn)] for satir in tablo(rapor))
    return cikti.getvalue().encode("utf-8-sig")


def markdown_yap(rapor: Rapor) -> str:
    def tarih(zaman: float) -> str:
        return datetime.fromtimestamp(zaman).strftime("%d.%m.%Y %H:%M")

    def satir(hucreler: list[str]) -> str:
        return "| " + " | ".join(h.replace("|", "\\|") for h in hucreler) + " |"

    satirlar = ["# Ağ sağlık özeti", ""]
    if rapor.demo:
        satirlar += ["> Demo: bu rapordaki veriler uydurmadır.", ""]
    satirlar += [
        f"- Dönem: {tarih(rapor.baslangic)} - {tarih(rapor.bitis)}",
        f"- Bu dönemde izlemenin çalıştığı süre: {sure_yaz(rapor.olculen_sn)}",
        "", "## Servisler", "",
        satir(BASLIKLAR), satir(["---"] * len(BASLIKLAR)), *map(satir, tablo(rapor)),
        "", f"Kesinti: üst üste en az {ART_ARDA} başarısız ölçüm.",
        "", "## Yeni cihazlar", "",
    ]
    satirlar += [f"- {tarih(z)}: {mesaj}" for z, mesaj in rapor.yeni_cihazlar] or ["Yeni cihaz görülmedi."]
    return "\n".join(satirlar) + "\n"

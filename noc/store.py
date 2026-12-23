"""Ölçümleri, cihazları ve olayları SQLite'ta saklar."""

import sqlite3
from pathlib import Path

from noc.probe import Olcum
from noc.rules import Olay

SEMA = """
CREATE TABLE IF NOT EXISTS cihaz (
    mac TEXT PRIMARY KEY, ip TEXT NOT NULL, ilk_gorulme REAL NOT NULL, son_gorulme REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS olcum (
    id INTEGER PRIMARY KEY, zaman REAL NOT NULL, ad TEXT NOT NULL, adres TEXT NOT NULL,
    port INTEGER NOT NULL, durum TEXT NOT NULL, gecikme_ms REAL
);
CREATE INDEX IF NOT EXISTS olcum_ad_zaman ON olcum (ad, zaman);
CREATE TABLE IF NOT EXISTS olay (
    id INTEGER PRIMARY KEY, zaman REAL NOT NULL, tur TEXT NOT NULL, seviye TEXT NOT NULL,
    mesaj TEXT NOT NULL, bildirildi INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ayar (anahtar TEXT PRIMARY KEY, deger TEXT NOT NULL);
"""


class Depo:
    def __init__(self, yol: str | Path):
        Path(yol).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(yol, timeout=10)
        self.db.executescript(SEMA)

    def kapat(self) -> None:
        self.db.close()

    def cihazlar(self) -> dict[str, str]:
        return dict(self.db.execute("SELECT mac, ip FROM cihaz"))

    def cihazlari_yaz(self, zaman: float, tablo: dict[str, str]) -> None:
        # Eski IP, ARP tablosunda bir süre daha durur. O silinene kadar kayıtlı IP'yi
        # değiştirme; yoksa değişim fark edilmeden kaybolur.
        bilinen = self.cihazlar()
        son_ip = {mac: ip for ip, mac in tablo.items()}
        for mac in son_ip:
            if tablo.get(bilinen.get(mac)) == mac:
                son_ip[mac] = bilinen[mac]
        self.db.executemany(
            "INSERT INTO cihaz VALUES (?, ?, ?, ?) ON CONFLICT(mac) DO UPDATE "
            "SET ip = excluded.ip, son_gorulme = excluded.son_gorulme",
            [(mac, ip, zaman, zaman) for mac, ip in son_ip.items()],
        )

    def olcum_yaz(self, zaman: float, o: Olcum) -> None:
        self.db.execute(
            "INSERT INTO olcum (zaman, ad, adres, port, durum, gecikme_ms) VALUES (?, ?, ?, ?, ?, ?)",
            (zaman, o.ad, o.adres, o.port, o.durum, o.gecikme_ms),
        )

    def son_olcum(self) -> float | None:
        return self.db.execute("SELECT MAX(zaman) FROM olcum").fetchone()[0]

    def gecmis(self, ad: str, adet: int = 33) -> list[tuple[str, float | None]]:
        satirlar = self.db.execute(
            "SELECT durum, gecikme_ms FROM olcum WHERE ad = ? ORDER BY id DESC LIMIT ?", (ad, adet)
        ).fetchall()
        return satirlar[::-1]

    def hatalar(self, ad: str) -> list[float]:
        """Son ölçümden önceki en yakın başarılı ölçümden beri görülen hataların zamanları."""
        return [z for (z,) in self.db.execute(
            "SELECT zaman FROM olcum WHERE ad = :ad AND durum != 'acik' AND id > COALESCE(("
            "  SELECT MAX(id) FROM olcum WHERE ad = :ad AND durum = 'acik'"
            "  AND id < (SELECT MAX(id) FROM olcum WHERE ad = :ad)), 0) ORDER BY id",
            {"ad": ad},
        )]

    def olay_yaz(self, zaman: float, olay: Olay) -> None:
        self.db.execute(
            "INSERT INTO olay (zaman, tur, seviye, mesaj) VALUES (?, ?, ?, ?)",
            (zaman, olay.tur, olay.seviye, olay.mesaj),
        )

    def bildirilecekler(self, baslangic: float, simdi: float) -> list[tuple[int, float, str, str]]:
        return self.db.execute(
            "SELECT id, zaman, seviye, mesaj FROM olay WHERE bildirildi = 0 AND zaman >= ? "
            "AND (seviye != 'bilgi' OR tur = 'SERVIS_DUZELDI') "
            # Bağlantı gelince birikmiş eski hatırlatmalar toplu gitmesin.
            "AND NOT (tur = 'SERVIS_HALA_KAPALI' AND zaman < ?) ORDER BY id",
            (baslangic, simdi - 300),
        ).fetchall()

    def bildirildi(self, olay_id: int) -> None:
        with self.db:
            self.db.execute("UPDATE olay SET bildirildi = 1 WHERE id = ?", (olay_id,))

    def ayar_oku(self, anahtar: str) -> str | None:
        satir = self.db.execute("SELECT deger FROM ayar WHERE anahtar = ?", (anahtar,)).fetchone()
        return satir[0] if satir else None

    def ayar_yaz(self, anahtar: str, deger: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO ayar VALUES (?, ?)", (anahtar, deger))

"""MAC adresinin ilk 3 baytından (OUI) ağ kartının üreticisini bulur."""

from functools import lru_cache
from pathlib import Path

from noc.arp import rastgele_mac_mi

LISTE = Path(__file__).with_name("ureticiler.tsv")


@lru_cache(maxsize=1)
def _liste() -> dict[str, str]:
    satirlar = LISTE.read_text(encoding="utf-8").splitlines()
    return dict(s.split("\t", 1) for s in satirlar if s and not s.startswith("#"))


def uretici(mac: str) -> str:
    if rastgele_mac_mi(mac):
        return "Rastgele MAC"  # adresi üretici vermediği için aramanın anlamı yok
    return _liste().get(mac.replace(":", "")[:6], "Bilinmiyor")

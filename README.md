# Ağ İzleme Paneli

Yerel ağdaki cihazları ve servisleri izleyen, bir şey ters gittiğinde Telegram'dan haber veren küçük bir Python projesi. Amacı, sorunu kullanıcı fark etmeden önce görmek.

![Demo verisiyle panel](docs/panel.png)

## Hemen dene

Kendi ağını taramana gerek yok; demo, uydurma veriyle çalışır. Python 3.11 veya üstü gerekir.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py --demo
```

Panel `http://localhost:8501` adresinde açılır. Demo üç saatlik bir ofis ağı kaydıdır: yeni bir cihaz bağlanır, SSH sunucusu düşüp geri gelir, bir cihazın IP'si değişir, web sitesi yavaşlar ve ağ geçidinin MAC adresi değişir. Uyarıları gerçek izlemedeki kuralların aynısı üretir.

## Neyi izler?

| İzlenen | Nasıl? | Ne zaman olay üretir? | Seviye | Telegram |
|---|---|---|---|---|
| Ağ geçidi | Geçidin IP-MAC eşleşmesi | MAC değişince (ARP sahteciliği belirtisi olabilir) | Kritik | Evet |
| SSH, HTTP/S, RDP gibi servisler | TCP bağlantısı kurma | Üst üste 3 ölçüm başarısız olunca; düzelince de haber verir | Kritik | Evet |
| DNS | UDP üzerinden gerçek bir `example.com` sorgusu | Üst üste 3 ölçüm başarısız olunca; düzelince de haber verir | Kritik | Evet |
| Gecikme | Bağlantı ya da cevap süresi (ms) | Üst üste 3 ölçüm, normalin hem 3 katını hem 50 ms fazlasını aşınca | Uyarı | Evet |
| Yeni cihaz | İşletim sisteminin ARP tablosu | Daha önce görülmemiş bir MAC adresi çıkınca | Uyarı (rastgele MAC ise bilgi) | Yalnızca uyarı |
| IP değişikliği | Aynı MAC'in önceki IP'siyle karşılaştırma | Cihaz eski IP'sini bırakıp yenisine geçince | Bilgi | Hayır |

Varsayılan ölçüm aralığı 60 saniyedir; düşen bir servis yaklaşık 2-3 dakikada bildirilir. "Normal" gecikme, servisin yakın geçmişteki ölçümlerinin ortancasıdır ve en az 10 başarılı ölçüm ister.

## Nasıl çalışır?

```mermaid
flowchart LR
    A[ARP tablosu] --> K[Kurallar]
    P[TCP ve DNS ölçümü] --> K
    D[Demo verisi] --> K
    K --> S[(SQLite)]
    S --> G[Streamlit paneli]
    S --> T[Telegram]
```

Ölçüm ve panel ayrı süreçlerdir. Panel kapansa da izleme sürer; panel veritabanını yalnızca okur.

| Dosya | Görevi |
|---|---|
| `main.py` | Komutlar ve izleme döngüsü |
| `dashboard.py` | Panel |
| `noc/arp.py` | ARP tablosunu ve ağ geçidini okuma |
| `noc/probe.py` | TCP ve DNS ölçümü |
| `noc/rules.py` | Uyarı kuralları |
| `noc/cycle.py` | Bir ölçüm turunu işleme |
| `noc/store.py` | SQLite |
| `noc/notify.py` | Telegram |
| `noc/demo.py` | Demo verisi |

## Kendi ağında kullan

> Yalnızca sahibi olduğun ya da izin aldığın ağda çalıştır.

```bash
cp config.example.toml config.toml   # izlenecek servisleri düzenle
python main.py                       # izlemeyi başlat
python main.py --panel               # ikinci terminalde paneli aç
```

| Seçenek | Ne yapar? |
|---|---|
| `--bir-kez` | Tek ölçüm yapıp çıkar |
| `--tara` | Sessiz cihazları da bulmak için /24 ağındaki her adrese boş bir UDP paketi yollar |

İlk ölçümdeki cihazlar başlangıç kabul edilir ve uyarı üretmez. Liste eksik kalmasın diye ilk çalıştırmada `--tara` kullan.

Yönetici izni gerekmez. macOS'ta cihaz sayısı 0 çıkıyorsa Sistem Ayarları > Gizlilik ve Güvenlik > Yerel Ağ bölümünden Python'a izin ver.

**Telegram (isteğe bağlı):** [@BotFather](https://t.me/BotFather) ile bir bot aç, `.env.example` dosyasını `.env` adıyla kopyalayıp doldur. Bağlantı kesikken gönderilemeyen uyarılar, izleme açık kaldığı sürece yeniden denenir.

## Testler

```bash
python -m pytest
```

Testler dış ağa çıkmaz; ölçüm kodu bu bilgisayarda açılan geçici soketlerle denenir.

## Sınırları

- ARP yalnızca aynı yerel ağ bölümünü görür. Başka VLAN'lardaki cihazlar için o bölümde de çalıştırmak gerekir.
- `--tara` olmadan yalnızca bu bilgisayarın yakın zamanda haberleştiği cihazlar görünür.
- Telefonlar rastgele MAC kullanabildiği için aynı telefon yeni cihaz gibi görünebilir.
- DNS ölçümü, sunucunun dış adları çözebildiğini gösterir. İnternet kesilince çalışan bir iç DNS sunucusu da hatalı görünebilir.
- Tek ağ için tasarlandı. Aynı geçit IP'sini kullanan başka bir ağa geçince yanlış alarm verir.
- MAC adresi taklit edilebilir; bu proje bir güvenlik duvarının ya da saldırı tespit sisteminin yerini tutmaz.
- Yalnızca IPv4 desteklenir. macOS'ta denendi; Linux için kod var ama denenmedi.

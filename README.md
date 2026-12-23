# Ağ İzleme Paneli

[![Kontrol](https://github.com/erankargi/ag-izleme-paneli/actions/workflows/kontrol.yml/badge.svg)](https://github.com/erankargi/ag-izleme-paneli/actions/workflows/kontrol.yml)

Yerel ağdaki cihazları ve servisleri izleyen, bir şey ters gittiğinde Telegram'dan haber veren küçük bir Python projesi. Amacı, sorunu kullanıcı fark etmeden önce görmek.

![Demo verisiyle panel](docs/panel.png)

## Hemen dene

Kendi ağını taramana gerek yok; demo, uydurma veriyle çalışır. Python 3.11 veya üstü gerekir.

```bash
git clone https://github.com/erankargi/ag-izleme-paneli.git
cd ag-izleme-paneli
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py --demo
```

Panel `http://localhost:8501` adresinde açılır. Demo üç saatlik bir ofis ağı kaydıdır: yeni bir cihaz bağlanır, SSH sunucusu 36 dakika kapalı kalıp geri gelir, bir cihazın IP'si değişir, web sitesi yavaşlar ve ağ geçidinin MAC adresi değişir. Uyarıları gerçek izlemedeki kuralların aynısı üretir.

## Neyi izler?

| İzlenen | Nasıl? | Ne zaman olay üretir? | Seviye | Telegram |
|---|---|---|---|---|
| Ağ geçidi | Geçidin IP-MAC eşleşmesi | MAC değişince (ARP sahteciliği belirtisi olabilir) | Kritik | Evet |
| SSH, HTTP/S, RDP gibi servisler | TCP bağlantısı kurma | Üst üste 3 ölçüm başarısız olunca | Kritik | Evet |
| DNS | UDP üzerinden gerçek bir `example.com` sorgusu | Üst üste 3 ölçüm başarısız olunca | Kritik | Evet |
| Gecikme | Bağlantı ya da cevap süresi (ms) | Üst üste 3 ölçüm, normalin hem 3 katını hem 50 ms fazlasını aşınca | Uyarı | Evet |
| Yeni cihaz | İşletim sisteminin ARP tablosu | Daha önce görülmemiş bir MAC adresi çıkınca | Uyarı (rastgele MAC ise bilgi) | Yalnızca uyarı |
| IP değişikliği | Aynı MAC'in önceki IP'siyle karşılaştırma | Cihaz eski IP'sini bırakıp yenisine geçince | Bilgi | Hayır |
| İzlemenin kendisi | Son ölçümden bu yana geçen süre | 3 ölçüm aralığından uzun durup yeniden başlayınca | Uyarı | Evet |

Aynı arıza her dakika mesaj üretmez: ilk uyarıdan sonra kesinti sürdükçe 30 dakikada bir hatırlatma, düzelince de kesinti süresiyle birlikte kapanış mesajı gider.

Gerçek bir deneme: çalışan bir servis bilerek kapatılıp 3 dakika sonra açıldı.

<img src="docs/telegram.png" alt="Telegram'a gelen arıza ve düzelme mesajları" width="400">

Varsayılan ölçüm aralığı 60 saniyedir; düşen bir servis yaklaşık 2-3 dakikada bildirilir. "Normal" gecikme, servisin yakın geçmişteki ölçümlerinin ortancasıdır ve en az 10 başarılı ölçüm ister.

Yeni cihaz uyarılarında ve cihaz listesinde, MAC adresinin ilk 3 baytından bulunan üretici adı da yazar.

## Erişilebilirlik özeti

Panelden son 24 saatin ya da 7 günün özeti CSV veya Markdown olarak indirilir: servis başına erişilebilirlik yüzdesi, kesinti sayısı ve süresi, ortalama ve en yüksek gecikme. Markdown raporunda yeni cihazlar da listelenir. İzlemenin kapalı olduğu süre kesinti sayılmaz; iki raporda da izlemenin gerçekten kaç saat çalıştığı yazar.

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
| `noc/report.py` | Erişilebilirlik özeti, CSV ve Markdown |
| `noc/vendor.py` | MAC adresinden üretici bulma |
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

**Telegram (isteğe bağlı):** [@BotFather](https://t.me/BotFather) ile bir bot aç, `.env.example` dosyasını `.env` adıyla kopyalayıp doldur. Sohbet numaran (`TELEGRAM_CHAT_ID`), bota bir mesaj yazdıktan sonra Telegram Bot API'nin `getUpdates` cevabındaki `chat.id` değeridir. Bağlantı kesikken gönderilemeyen uyarılar, izleme açık kaldığı sürece yeniden denenir.

## Testler

```bash
python -m pytest
```

Testler dış ağa çıkmaz; ölçüm kodu bu bilgisayarda açılan geçici soketlerle denenir. GitHub Actions, testleri her değişiklikte Linux ve macOS'ta çalıştırır; Linux'ta ayrıca gerçek bir ölçüm yapar.

## Sınırları

- ARP yalnızca aynı yerel ağ bölümünü görür. Başka VLAN'lardaki cihazlar için o bölümde de çalıştırmak gerekir.
- `--tara` olmadan yalnızca bu bilgisayarın yakın zamanda haberleştiği cihazlar görünür.
- Telefonlar rastgele MAC kullanabildiği için aynı telefon yeni cihaz gibi görünebilir.
- DNS ölçümü, sunucunun dış adları çözebildiğini gösterir. İnternet kesilince çalışan bir iç DNS sunucusu da hatalı görünebilir.
- Tek ağ için tasarlandı. Aynı geçit IP'sini kullanan başka bir ağa geçince yanlış alarm verir.
- Sahte ARP paketi üretmez, trafiği dinlemez. Servislere normal TCP ve DNS bağlantısıyla sorar; `--tara` ise ağdaki her adrese paket yollar.
- Üretici adı IEEE'nin [açık listesinden](https://standards-oui.ieee.org/oui/oui.csv) gelir (23 Aralık 2026 kopyası). Rastgele MAC'lerde üretici bulunamaz.
- MAC adresi taklit edilebilir; bu proje bir güvenlik duvarının ya da saldırı tespit sisteminin yerini tutmaz.
- İzleyen bilgisayar kapanırsa o sırada uyarı gelmez; kapalı kaldığı süre ancak yeniden başlayınca bildirilir.
- Yalnızca IPv4 desteklenir. macOS'ta bir ev ağında, Linux'ta yalnızca GitHub'ın sunucusunda denendi.

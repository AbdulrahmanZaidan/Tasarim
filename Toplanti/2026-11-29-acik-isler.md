# Açık işler (29 Kasım 2026)

19 Kasım toplantısından kalanların durumu. Taha'nın asistanı yazdı; "Öneri" yazanlar karar değil, onaylanınca [gündemin](2026-11-19-gundem.md) karar tablosuna geçer.

| İş | Kim | Durum |
|---|---|---|
| MANUAL paneli ve saat kaynağı seçici (74HC153, NE555, 74HC14) | Taha | **Bitti** (bölüm 1) |
| Malzeme listesi soruları 15–22 | Abdurrahman karar verir, BOM'u günceller | Taha'nın önerileri bölüm 2'de; [soru dosyasında](2026-11-19-abdurrahmana-sorular.md) da her sorunun altında |
| Danışmana lab ve osiloskop sorusu | Taha gönderir | Mesaj taslağı bölüm 3'te |
| Sipariş (LCSC + AliExpress Arabistan'a, breadboard/kablo/klavye Türkiye'den) | Abdurrahman (yurt dışı), Taha (Türkiye) | BOM kararlarından sonra; sepetler: [siparis/](siparis/README.md) |
| Donanım ilerleme çubuğu | İkimiz | 6. hafta raporundan itibaren iki sayı: tasarım ve simülasyon %83, breadboard yapımı dahil ~%31 |
| KiCad PDF'i (`Abdurrahman/hafta5.1/TA8_semalar.pdf`) | Abdurrahman | `sim/kicad` M1'in 3 yeni entegresiyle yeniden üretildi; PDF eski, KiCad'den yeniden dışa aktarılmalı |

---

## 1. MANUAL paneli ve saat kaynağı seçici (bitti)

`sim/ta8/hw/cpu.py`, `build(clk='netlist', panel={...})`. Varsayılan kip değişmedi (testler, Digital dışa aktarımı aynı).

**Saat kaynağı seçici (SISTEM-PLANI 3.2):**

| Entegre | Görev |
|---|---|
| U112 74HC153 | MCLK = I[S1 S0]: I0 4 MHz osilatör, I1 6/8 MHz soketi (boşsa 10k pull-down), I2 NE555, I3 Arduino pini. S0 = CLKSEL0 anahtarı, S1 = SLOW anahtarı (aynı net VGA zamanlama ROM'unun A16'sına) |
| U113 74HC14 | 1–2: açılış/RESET RC düğümü → /RESET. 3: GO butonu RC → GO_BTN. 4–5: 555 çıkışını keskinleştirir. 6 boş |
| U114 NE555 | Yavaş saat, kararsız: R1 1k, R2 1k + 1 MΩ pot, C 100 nF ya da 1 µF (jumper), CV 10 nF |

555 aralığı (CPU saati = MCLK / 4):

| C | Pot en küçük | Pot en büyük |
|---|---|---|
| 100 nF | 1,2 kHz | 1,8 Hz |
| 1 µF | 120 Hz | 0,18 Hz |

**MANUAL paneli (SISTEM-PLANI 10):** MANUAL anahtarı uROM'ların /OE'sini kapatır. 24 kontrol hattının her biri 47k ile GND'ye, DIP anahtar + 4.7k ile VCC'ye. Veri yolunun 8 hattı DIP anahtar + 2.2k ile VCC'ye (açıkken 10k pull-down'la 0).

**Sonuçlar:**
- `merhaba.asm` dört kaynağın her birinden emülatörle sıfır fark; simülatör uyarıları saat taklidiyle birebir aynı.
- Reset ve GO 74HC14'ün önündeki RC düğümlerinden: HALT/GO programı sıfır fark.
- Panel: planın örneği `DDST=A ALUOP=PASSB FL`, veri yolu 80, GO → A = 80, N = 1 (iki saat kipinde de).
- Panel takılı, MANUAL = 0, anahtarlar açık: program sıfır farkla çalışıyor.
- **Dikkat:** MANUAL = 0 iken veri yolu anahtarı kapalı unutulursa, yolu kimsenin sürmediği çevrimlerde yol 00 yerine anahtarın değerini taşıyor. O çevrimlerde yolu okuyan yok, program etkilenmiyor; ama Arduino izi emülatörden farklı görünür. Kural: normal çalışmada panelin bütün anahtarları açık.
- **Dikkat:** saat kaynağı yalnız makine dururken ve reset basılıyken değiştirilmeli; anahtar dönerken MCLK'de kısa darbe olabilir.
- M1 14/14 entegre; bütün sistem 91 entegre (plan 92; gereksiz çıkan ikinci 74HC00 hariç).
- Testler: `tests/test_hw_cpu.py` `TestClockSource` (4), `TestManualPanel` (3).

```
py cli.py hw run examples/merhaba.asm --clksel 2     555 ile (CPU ~1,2 kHz)
py cli.py hw kicad                                    M1 sayfası artık 14 entegre
```

---

## 2. Malzeme listesi soruları 15–22: Taha'nın önerileri

Karar Abdurrahman'ın; onaylarsan BOM'a ekle.

| Soru | Öneri |
|---|---|
| 15. Saat hattı seri dirençleri | 47 Ω ×10, 33 Ω ×5 |
| 16. 555 elemanları | Netlist'e göre: 1 MΩ potansiyometre ×2 (1 yedek), 1 µF ×3, 1k ×5 (R1, R2'nin seri direnci); 100 nF ve 10 µF listede zaten bol. Hızlı/yavaş aralık için 2 pinli header + jumper (listede var). Reset RC'si 10k + 10 µF, GO RC'si 10k + 100 nF (listede var) |
| 17. 74HCT yedekleri | 74HCT273 ×3, 74HCT377 ×4, 74HCT161 ×2, 74HCT166 ×1 (LCSC'de bulunanlar). Tek paket olduğu için şimdi eklemek ucuz; prototip b ölçümü gerektirmezse yedek kalır |
| 18. Evde 5 V güç | 5 V 3 A regüleli adaptör + 2,1 mm DC jak + 2 A sigorta ve yuvası, Türkiye'den (Taha'nın alımına eklenebilir) |
| 19. PLCC adaptörü | Soketli olanı (çip takılıp çıkarılabilen PLCC32 yuvalı adaptör). Lehimli olanı almayın |
| 20. DIP anahtar | 54 anahtar = 7 adet 8'li; 8 sipariş 1 yedek bırakıyor. Öneri: 10 (panelin 24 + 8 anahtarı netlist'te doğrulandı) |
| 21. LCSC'de 4 ve 25 MHz DIP osilatör | Otomatik kontrol edilemedi (LCSC sayfaları tarayıcı gerektiriyor). BOM'u yüklerken stoğa bak; yoksa 25 MHz için n11'deki son lot |
| 22. Taşıma plakaları | 4 adet MDF (ya da dekota), breadboard sırasından biraz büyük; Türkiye'den, hırdavatçı/kırtasiye. Taha alabilir |

---

## 3. Danışmana mesaj taslağı (lab ve osiloskop)

> Hocam merhaba,
>
> TA-8 projesinde simülasyon dönemini Aralık sonunda bitirip Ocak'ta breadboard'a geçiyoruz. Parçalar gelince saat modülünü (prototip a) kurup bazı zamanlama paylarını ölçmemiz gerekiyor (en küçüğü ~3 ns, ekran belleği bekleme kararı). Bunun için:
>
> 1. Bölümde kullanabileceğimiz bir osiloskop var mı? En az 100 MHz bant genişliği ve 2 kanal yeterli.
> 2. Laboratuvarı hangi gün ve saatlerde kullanabiliriz, kime başvurmalıyız?
> 3. Breadboard'ları labda bırakabileceğimiz bir dolap ya da raf olabilir mi?
>
> Teşekkürler,
> Taha Deniz Akgül, Abdurrahman

Cevap gelince [19 Kasım sorularının 9. maddesine](2026-11-19-tahaya-sorular.md) yazılır.

---

## 4. Hata ayıklama kartı: Arduino Mega kalıyor (karar, Taha)

Taha'nın elindeki T3 Gemstone O1 (TI AM67A, Linux, Raspberry Pi uyumlu 40 pinli başlık) Arduino Mega yerine düşünüldü. Bırakıldı:

- Başlık büyük ihtimalle 3,3 V; TA-8 5 V. Her iki yönde gerilim çevirici gerekir (74HCT245, direnç bölücüler).
- ~55 hat gerekiyor (AB 16, DB 8, kontrol kelimesi 24, MCLK, /BUSREQ, BUSACK, /ARD_RD, /ARD_WR, /RESET); başlıkta ~26 GPIO var. 6× 74HC165 + 3× 74HC595 ile seri hatta indirmek gerekirdi: toplam ~10 ek entegre.
- Arduino tarafının yazılımı (`arduino/ta8_debug`, `ardu_cli.py`) hazır ve sahte cihazla test edildi; Gemstone için yeniden yazılması gerekirdi.

Sonuç: **Arduino Mega 2560 klonu yurt dışı siparişinde kalıyor** (BOM bölüm 5).


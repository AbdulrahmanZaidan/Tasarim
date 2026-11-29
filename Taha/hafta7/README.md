# Hafta 7 (8–14 Aralık 2026): Snake oyunu; saat kaynağı seçici ve MANUAL paneli

## Özet

| İş | Sonuç |
|---|---|
| Oyun | C ile yazıldı, `tacc` ile derleniyor: ROM 2.477 byte, RAM 2.481 byte |
| Hız | Normal hamle ortalama 532 çevrim (~0,53 ms); planın tahmini ~0,6 ms |
| Ekran zamanlaması | Bütün ekran yazmaları, ekranın boş çizildiği pencereye sığıyor |
| Derleyici | Oyun ilk denemede derlendi, doğruluk hatası çıkmadı; 5 kod üretimi iyileştirmesi |
| Oynamak | `py play.py examples/snake.c`; hazır senaryo kipi denendi |
| Saat kaynağı seçici | 74HC153 + NE555 + 74HC14 devrede (M1 14/14); dört kaynağın her birinden emülatörle sıfır fark |
| MANUAL paneli | Planın örneği: `DDST=A ALUOP=PASSB FL`, veri 80, GO → A = 80, N = 1 |
| Testler | 18 oyun testi, 7 devre testi; bütün proje 343 test, hepsi geçiyor |
| Durum | Emülatörde çalışıyor; gerçek ekran ve klavyeyle deneme breadboard kurulunca |

## 1. Oyun

Oyundan bir an (ekranın bir kısmı; `O` baş, `o` gövde, `*` yem, `#` duvar):

```
| TA-8 YILAN OYUNU             SKOR 0005 |
|########################################|
|#     O                                #|
|#     o                                #|
|#     o                                #|
|#            *                         #|
|########################################|
```

- 40×30 karakterlik ekran: üstte başlık ve 4 basamaklı skor, oyun alanının çevresinde duvar.
- Ok tuşları ya da WASD ile oynanıyor; ters yöne dönüş yok sayılıyor.
- Yem rastgele bir boş hücreye konuyor. Rastgele sayılar 16-bit LFSR'dan (kaydırmalı rastgele sayı üreteci) geliyor.
- Yem yenince yılan uzuyor ve skor artıyor; LED'ler skoru gösteriyor.
- Her 5 yemde oyun hızlanıyor; başta 8 karede bir hamle yapılıyor.
- Duvara ya da kendine çarpınca "OYUN BITTI"; Boşluk ya da Enter ile yeniden başlıyor. Uzunluk 256'ya ulaşınca "KAZANDIN".

**Bellek:** ROM 2.477 byte, RAM 2.481 byte. RAM'in 1.920 byte'ı oyun alanının kopyası, 512 byte'ı yılanın gövdesi, gerisi değişkenler. Ekran belleği okunamadığı için oyun alanının bir kopyası RAM'de tutuluyor ([SISTEM-PLANI.md bölüm 11.4](../../SISTEM-PLANI.md)).

Kaynak: `sim/examples/snake.c`.

## 2. Hız ve ekran zamanlaması

| Hamle | Çevrim | Süre |
|---|---:|---|
| Normal hamle | ortalama 532 | ~0,53 ms (planın tahmini ~0,6 ms) |
| Yem yiyen hamle | 844–1.224 | ~0,84–1,22 ms |

Ekrana yalnız ekranın boş çizildiği pencerede yazılabiliyor; pencere 1.312 çevrim sürüyor. Oyunun bütün ekran yazmaları bu pencereye sığıyor: son yazma, pencere açıldıktan en geç 767 çevrim sonra.

## 3. Geliştirirken görülen ve çözülen iki sorun

- **Yem yiyen hamle pencereye zor sığıyordu:** pencere kapanmadan yalnız 18 çevrim önce bitiyordu. Çözüm: yeni yemin yeri RAM'de aranıyor, ekrana bir sonraki karede tek yazmayla çiziliyor.
- **Rastgele konum seçimi bazen uzun sürüyordu:** dolu hücreye düşüp reddedilen denemeler art arda uzun zincirler oluşturuyordu. Konum `(lfsr ^ lfsr>>8)` ile alınınca en kötü durum 33 denemeden 16'ya indi.

## 4. Derleyici

Oyun ilk denemede derlendi; doğruluk hatası çıkmadı. Oyunun sık çalışan kodları için derleyicide 5 kod üretimi iyileştirmesi yapıldı. İki örnek:

| C kodu | Önce | Sonra |
|---|---:|---:|
| `if (s & KRDY)` | 27 çevrim | 9 |
| `tablo[i]` okuma | 76 | 46 |

Bilinen eksikler: `#elif` ve fonksiyon benzeri makro (parametre alan `#define`) yok.

## 5. Terminalde oynamak

`play.py` programı derleyip emülatörde gerçek zamanlı çalıştırıyor ve ekranı terminalde gösteriyor; basılan tuşu klavyenin gönderdiği koda çevirip emülatöre veriyor.

```
py play.py examples/snake.c           oyna (Esc çıkış)
py play.py examples/snake.c --demo    hazır tuş senaryosu (~38 sn)
```

Hazır senaryo kipi denendi. Gerçek bir pencerede klavyeyle oynama henüz elle denenmedi.

**Henüz gerçek donanımda değil:** oyun emülatörde çalışıyor. Gerçek ekran ve klavyeyle deneme breadboard kurulunca.

## 6. Testler

- **+18 oyun testi** (`tests/test_snake.py`). Her hamleden sonra ekranın tamamı, yılanın konumu, uzunluğu, skor ve LED'ler, oyundan bağımsız yazılmış bir Python modeliyle karşılaştırılıyor.
- Senaryolar: düz gitme, dört yöne dönüş, ters yön reddi, yem ve uzama, hızlanma, skor geçişleri (9→10, 99→100, 9999→0000), duvara ve kendine çarpma, yeniden başlama, kazanma.
- **Saat seçici ve panel** (`tests/test_hw_cpu.py`, 7 test): `TestClockSource` (dört kaynak; 555'in frekansı; reset ve GO 74HC14'ten; entegre sayımı), `TestManualPanel` (plan örneği; panel takılı MANUAL = 0; kapalı unutulan DB anahtarı).
- Bütün proje: 343 test, hepsi geçiyor.

## 7. M1'in kalan parçaları: saat kaynağı seçici ve MANUAL paneli

`sim/ta8/hw/cpu.py`: `build(clk='netlist', panel={'word': ..., 'db': ...})`. Varsayılan kip değişmedi (hızlı testler ve Digital dışa aktarımı onu kullanır).

| Entegre | Görev |
|---|---|
| U112 74HC153 | MCLK = I[S1 S0]: I0 4 MHz osilatör, I1 6/8 MHz soketi (boşsa 10k pull-down), I2 NE555, I3 Arduino pini. S0 = CLKSEL0, S1 = SLOW (aynı net VGA zamanlama ROM'unun A16'sına) |
| U113 74HC14 | 1–2 açılış/RESET RC → /RESET; 3 GO butonu RC → GO_BTN; 4–5 555 çıkışını keskinleştirir; 6 boş |
| U114 NE555 | Kararsız: R1 1k, R2 1k + 1 MΩ pot, C 100 nF ya da 1 µF (jumper), CV 10 nF. CPU saati 100 nF'ta 1,8 Hz – 1,2 kHz, 1 µF'ta 0,18 – 120 Hz |

555 modeli `ta8/hw/discrete.py` (`NE555`): kondansatör düğümü iki durumlu net (2/3 ve 1/3 VCC eşikleri); yüksek süre 0,693·(R1+R2)·C, düşük 0,693·R2·C.

**MANUAL paneli (SISTEM-PLANI 10):** MANUAL anahtarı uROM /OE'yi kapatır; 24 kontrol hattı 47k ile GND'ye, DIP anahtar + 4.7k ile VCC'ye; DB DIP anahtarları 2.2k ile VCC'ye (açıkken 10k pull-down). Simülasyonda anahtarlar açılışta kurulan pull değerleri.

| Deneme | Sonuç |
|---|---|
| Dört kaynak | `merhaba.asm` I0, I1 (6 MHz), I2 (555), I3 (Arduino 1 MHz): sıfır fark; ihlal özeti saat taklidiyle aynı |
| Reset, GO | RC düğümlerinden (RST_RC, GO_RC), 74HC14 üzerinden: HALT/GO programı sıfır fark |
| Panel örneği | `DDST=A ALUOP=PASSB FL`, DB 80, GO → A = 80, N = 1 (iki saat kipinde) |
| Panel takılı, MANUAL = 0 | `merhaba.asm` sıfır fark |

**Bulgu:** MANUAL = 0 iken DB anahtarı kapalı unutulursa yolu kimsenin sürmediği çevrimlerde DB 00 yerine anahtarın değerini taşıyor; program etkilenmiyor ama Arduino izi emülatörden farklı görünür. Kural: normal çalışmada panelin anahtarları açık. Saat kaynağı yalnız makine dururken ve reset basılıyken değiştirilir.

```
py cli.py hw run examples/merhaba.asm --clksel 2     555 ile (CPU ~1,2 kHz)
py cli.py hw kicad                                    M1 sayfası 14 entegre
py cli.py hw wiring -o ../Tahadan-Abdurrahmana/TA8-baglanti-tablosu.md
```

Entegre sayısı: M1 14/14; bütün sistem 91 (plan 92; AUX'un ikinci 74HC00'ı gereksiz).

## Gelecek hafta

- Açılış testi ROM'u.
- Arduino iz ve yükleme yazılımı.

## Kullanılan araçlar

Python 3.12 (yalnızca standart kütüphane), unittest, Git/GitHub.

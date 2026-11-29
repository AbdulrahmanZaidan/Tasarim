# Hafta 6 (1–7 Aralık 2026): C derleyicisi nasıl çalışıyor, ona nasıl kod yazılır

## Özet

| İş | Sonuç |
|---|---|
| Derleyicinin anlatımı | Beş aşama, her biri `merhaba.c` üzerinde örnekle: [sim/tacc/README.md](../../sim/tacc/README.md) bölüm 1–2 |
| Aşama gösterici | `py -m tacc PROG.c -o build/PROG.asm --asamalar`: token'lar, ağaç, tipli ağaç, assembly, makine kodu (`sim/tacc/asamalar.py`) |
| Kılavuz | TA-8 için C: ekran, LED, klavye, bellek, dilin kapsamı, hız, hata mesajları: [sim/tacc/README.md](../../sim/tacc/README.md) bölüm 3–8 |
| Örnek: daktilo | `sim/examples/daktilo.c`: klavyeden yazılanı ekrana yazar; ROM 670 byte, RAM 19 byte; iki emülatörde aynı sonuç |
| Testler | Derleyici 52 → 54 test; bütün proje 336 test, hepsi geçiyor |

## 1. Derleyicinin beş aşaması

| Aşama | Dosya | Girdi → çıktı |
|---|---|---|
| 1. Sözcük ayırıcı + ön işlemci | `lexer.py`, `preproc.py` | metin → token'lar; `#include`, `#define` |
| 2. Ayrıştırıcı | `parser.py`, `nodes.py` | token'lar → sözdizimi ağacı |
| 3. Anlam denetimi | `sema.py`, `typesys.py` | ağaç → tipli ağaç; örtük dönüşümler, sabit katlama, bellek yerleri, çağrı grafiği, özyineleme denetimi |
| 4. Kod üretimi | `codegen.py`, `exprgen.py`, `emit.py` | tipli ağaç → TA-8 assembly (her C satırı yorum olarak) |
| 5. Assembler | `ta8/asm.py` | assembly → makine kodu |

Ayrıca: `lib/crt0.asm` açılış kodu (ekranı temizler, `.data` kopyalar, `.bss` sıfırlar, `CALL main`, `HALT`); gerekirse `lib/runtime.asm`, `lib/rt_c.asm` (çarpma, bölme, kaydırma).

## 2. Bir satırın yolculuğu: `LEDS = 0x55;`

```
> py -m tacc examples/merhaba.c -o build/merhaba_c.asm --asamalar
1. token'lar      [LEDS:ad]  [=:işaret]  [0x55:sayı]  [;:işaret]
                  makrodan sonra: ( * ( volatile char * ) 0xF800 ) = 0x55 ;
2. ağaç           Atama (=)
                    hedef: İçeriği (*)
                      Dönüşüm -> volatile char*
                        Sayı 0xF800
                    değer: Sayı 0x55
3. tipli ağaç     Atama (=) : char
                    hedef: İçeriği (*) : volatile char
                      Sabit 0xF800 : volatile char*
                    değer: Sabit 85 : char
4. assembly       LDA #$55
                  STA $F800
5. makine kodu    00E0  40 55      LDA #$55
                  00E2  45 00 F8   STA $F800
```

İki komut, 5 byte, 6 çevrim.

## 3. Daha zor örnekler (`merhaba.c`)

- `v = VRAM + satir * STRIDE + sutun;`: 64 ile çarpma, çarpma rutini (~500–1.000 çevrim) yerine kaydırma: yüksek byte `satir >> 2`, düşük byte `satir << 6`. Satırın tamamı 68 çevrim.
- `while (*s) *v++ = *s++;`: iki etiket (`.L1` gövde, `.L2` koşul), işaretçiler X'e yükleniyor, `INCW` ile artırılıyor, `TST`/`BNE` ile metnin sonundaki 0'da çıkılıyor. Karakter başına 41 çevrim (elle 37).
- Fonksiyon çağrısı: statik çerçeve. `main` argümanları doğrudan `_yaz.satir` (8020), `_yaz.sutun` (8021), `_yaz.s` (8022) adreslerine yazıp `CALL _yaz`. Birbirini çağırmayan fonksiyonlar aynı RAM'i paylaşıyor; bütün program 10 byte RAM.

## 4. Kılavuzun özeti

- **hw.h:** `VRAM` (F000, 30 × 64, 40 sütun görünür, yalnız yazılır), `LEDS` (F800 yazma), `KBD` (F800 okuma, ham PS/2 scan code), `KSTAT` (F801: `KRDY`, `VWIN`, DIP).
- **Bellek:** ROM 0000–7FFF (program, metinler, `const` tablolar), RAM 8000–EFFF (8000–801F derleyici hücreleri, 8020'den globaller ve çerçeveler, EF00–EFFF yığın).
- **Var:** `char` (işaretsiz), `signed char`, `int`, `unsigned`, işaretçi, 1–2 boyutlu dizi, `enum`, `const`, `volatile`; bütün deyimler ve operatörler; `#include`, `#define`, `#if`/`#ifdef`/`#else`.
- **Yok:** özyineleme, struct, long, float, fonksiyon işaretçisi, typedef, goto, `#elif`, parametreli makro; standart kütüphane (`printf` vb.).
- **Hız (ölçülen, çevrim):** `c = c + 1` (char) 10, `a = a + 1` (int) 20, `a++` 7, `a = b * 10` 116, `a = b * c` ~470–1.070, `u = w / 8` 50, `u = w / 10` ~1.430.

## 5. Örnek: `daktilo.c`

```
> py -m tacc examples/daktilo.c -o build/daktilo_c.asm --run --keys 3A,F0,3A,24,F0,24,2D,F0,2D,33,F0,33,1C,F0,1C,32,F0,32,1C,F0,1C,5A,F0,5A,2C,F0,2C,1C,F0,1C,3E,F0,3E,66,F0,66,1E,F0,1E,76
build\daktilo_c.asm: 304 satır assembly, ROM 670 byte, RAM 8020-8032 (19 byte)
RefEmu: durdu (HALT) · LED=00001011 ($0B)
| TA-8 DAKTILO   (ESC: CIKIS)            |
|                                        |
| MERHABA                                |
| TA2                                    |
```

Tuş kodu → harf tablosu `const`, ROM'da (80 byte). `F0` (bırakma) sonrası byte ve `E0` önekleri atlanıyor; Enter alt satır, Backspace silme, Esc çıkış.

## 6. Testler

- `test_tacc.py` `test_asamalar`: beş bölüm var; assembly derleyicinin normal çıktısıyla aynı; `LDA #$55 / STA $F800` byte'ları ROM imajıyla aynı; makro açılımı ve örtük dönüşüm görünüyor.
- `test_tacc.py` `test_daktilo`: harfler, rakam, Enter, Backspace, bırakma ve `E0` önekleri, Esc; RefEmu ve MicroEmu'da aynı ekran ve çevrim.
- Bütün proje: 336 test, hepsi geçiyor.

## Gelecek hafta

- Snake oyununu C ile yazmak.
- Gelen parçaların giriş testleri.

## Kullanılan araçlar

Python 3.12 (yalnızca standart kütüphane), unittest, Git/GitHub.

# tacc: TA-8 C derleyicisi

C ile yazılan programı TA-8'in komutlarına çevirir. Python ile yazıldı, yalnız standart kütüphaneyi kullanır.

Bu sayfada: derleyicinin nasıl çalıştığı (bölüm 1–2) ve TA-8 için nasıl C programı yazılacağı (bölüm 3–8).

```
py -3 -m tacc examples/merhaba.c -o build/merhaba_c.asm --run         derle, çalıştır, ekranı göster
py -3 -m tacc examples/merhaba.c -o build/merhaba_c.asm --asamalar    her aşamanın çıktısını göster
```

Komutlar `sim/` klasöründe çalıştırılır. `-o` verilmezse çıktı kaynağın yanına `.asm` uzantısıyla yazılır; `examples/merhaba.c` için bu, elle yazılmış `examples/merhaba.asm`'nin üzerine yazmak demek. O yüzden `-o build/...` kullanın.

## 1. Zincir: C'den flash'a

```
merhaba.c ──► tacc ──► merhaba_c.asm ──► assembler ──► ROM imajı (.bin) ──► T48 ile flash'a
              (5 aşama)   (TA-8 komutları)   (ta8/asm.py)    (makine kodu)
```

Derleyici makine kodunu doğrudan üretmez, okunabilir assembly yazar; makine koduna çeviren assembler'dır. Böylece derleyicinin çıktısı satır satır okunup denetlenebilir: her C satırı assembly'de yorum olarak durur.

## 2. Derleyicinin içi: beş aşama

| Aşama | Dosya | Girdi → çıktı | Ne yapar |
|---|---|---|---|
| 1. Sözcük ayırıcı (lexer) | `lexer.py` | metin → token'lar | Metni anlamlı en küçük parçalara böler: anahtar kelime (`int`, `while`), ad (`topla`), sayı (`0x55`), metin (`"MERHABA"`), işaret (`+`, `==`, `{`). Boşluk ve yorumlar atılır. |
| 1b. Ön işlemci | `preproc.py` | token'lar → token'lar | `#include` ile dosya ekler (`hw.h`), `#define` adlarını değeriyle değiştirir: `LEDS` → `(*(volatile char *)0xF800)`. `#ifdef`, `#if`, `#else` de var. |
| 2. Ayrıştırıcı (parser) | `parser.py`, `nodes.py` | token'lar → sözdizimi ağacı | C'nin dilbilgisine göre cümleleri tanır ve bir ağaç kurar: `a + b * c`'de çarpma toplamanın altında durur (önce yapılır). Dilbilgisine uymayan yerde durur: `';' bekleniyor`. Desteklenmeyen yapıları (struct, float) burada reddeder. |
| 3. Anlam denetimi (sema) | `sema.py`, `typesys.py` | ağaç → tipli ağaç | Her adın neye karşılık geldiğini bulur (`tanımsız ad: b`), her ifadenin tipini yazar (`char`, `int`, `char*`), C'nin örtük dönüşümlerini ağaca ekler (`char` + `int` → önce `char` `int`'e genişler), sabitleri önceden hesaplar (`2*30+1` → `61`). Değişkenlere yer seçer: `const` tablolar ROM'a, globaller RAM'e. Kimin kimi çağırdığını çıkarır; özyineleme varsa hata verir. |
| 4. Kod üretimi (codegen) | `codegen.py`, `exprgen.py`, `emit.py` | tipli ağaç → assembly | Ağacı dolaşıp her düğüm için TA-8 komutları yazar. 8 bitlik işlem tek komut, 16 bitlik işlem iki komut (önce düşük byte, sonra elde ile yüksek byte). `if`/`while` için etiket ve dallanma, fonksiyon için `CALL`/`RET`. Çarpma ve bölmeyi ya kaydırıp toplamaya çevirir (sabitle) ya da kütüphane rutinine çağırır. En sonda değişkenlerin RAM adreslerini yazar. |
| 5. Assembler | `ta8/asm.py` | assembly → makine kodu | Her komutu opcode byte'ına ve adres byte'larına çevirir: `STA $F800` → `45 00 F8`. Etiketlerin adresini hesaplar. Derleyicinin parçası değil; elle yazılan assembly için de aynı araç. |

Açılış kodu `lib/crt0.asm` her programın başına eklenir: ekran belleğini boşlukla doldurur, ilk değerli globalleri ROM'dan RAM'e kopyalar, diğer globalleri sıfırlar, `main`'i çağırır, dönünce `HALT`. Çarpma, bölme, değişken miktarda kaydırma gerekiyorsa `lib/runtime.asm` ve `lib/rt_c.asm` de eklenir.

### Aşamaları görmek: `--asamalar`

```
py -3 -m tacc examples/merhaba.c -o build/merhaba_c.asm --asamalar
```

Beş aşamanın çıktısını sırayla yazar: her satırın token'ları (ve makro açılımı), ayrıştırıcının ağacı, sema'nın tipli ağacı ve bellek yerleri, assembly, her komutun adresi ve byte'ları. Örnek, `merhaba.c`'nin 19. satırı `LEDS = 0x55;`:

```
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

Çıktıyı dosyaya almak için sonuna `> asamalar.txt` ekleyin.

### Fonksiyonlar nasıl çağrılır: statik çerçeve

Çoğu bilgisayarda yerel değişkenler yığında (stack) durur. TA-8'de yığına göre adresleme yok, olsa da yavaş olurdu. Bu yüzden:

- Her fonksiyonun parametreleri ve yerel değişkenleri **sabit RAM adreslerinde** durur (`_topla.a = $8022`).
- Çağıran, argümanları doğrudan çağrılanın parametre adreslerine yazar, sonra `CALL`.
- Dönüş değeri: `char` A registerında, `int` ve işaretçi `__rv`'de (8000–8001).
- Birbirini çağırmayan fonksiyonlar aynı RAM'i paylaşır (derleyici çağrı grafiğinden hesaplar), RAM az harcanır.
- Bedeli: bir fonksiyon kendini (doğrudan ya da dolaylı) çağıramaz; çağırırsa ikinci çağrı birincinin değişkenlerinin üzerine yazar. Derleyici bunu yakalar: `özyineleme (recursion) desteklenmiyor: f -> f`.

### Doğruluğu nasıl biliyoruz

`tests/test_tacc.py` (54 test): 200 rastgele C programı (~4.400 ifade) hem derlenip emülatörde çalıştırılıyor hem de C kurallarını uygulayan ayrı bir Python hesaplayıcıda; sonuçlar aynı olmalı. Ayrıca kontrol akışı, fonksiyonlar, işaretçiler, switch, örnek programlar (iki emülatörde), hata mesajları ve plandaki çevrim sayıları test ediliyor.

## 3. İlk program

```c
#include "hw.h"

int main(void)
{
    VRAM[1 * STRIDE + 2] = 'A';     /* 1. satır, 2. sütuna A */
    LEDS = 0x55;                    /* LED'ler 01010101 */
    return 0;                       /* main bitince makine durur (HALT) */
}
```

```
py -3 -m tacc deneme.c -o build/deneme.asm --run
```

`--run` programı komut seviyesindeki emülatörde (RefEmu) çalıştırır, çevrim sayısını, LED'leri ve ekranın 40×30'luk görüntüsünü yazar. `--micro` ile mikroadım emülatöründe (gerçek mikrokod ROM'larıyla) çalışır. Klavye için `--keys 33,F0,33` (scan code'lar, onaltılık).

## 4. Makinenin parçaları: `hw.h`

| Ad | Ne | Kullanım |
|---|---|---|
| `VRAM` | Ekran belleği, F000'dan. 30 satır, satır başına 64 byte, ilk 40'ı görünür | `VRAM[satir * STRIDE + sutun] = 'A';` |
| `LEDS` | 8 LED (F800'e yazma) | `LEDS = sayac;` |
| `KBD` | Klavyeden gelen son byte (F800'den okuma) | `k = KBD;` |
| `KSTAT` | Durum (F801'den okuma): b7 `KRDY` byte hazır, b6 `VWIN` ekran yazma penceresi açık, b5–b0 DIP anahtarlar | `if (KSTAT & KRDY) k = KBD;` |
| `COLS`, `ROWS`, `STRIDE` | 40, 30, 64 | |

Dikkat edilecekler:

- **Ekran belleği yalnız yazılır, okunamaz.** Ekranda ne olduğunu bilmek gerekiyorsa (Snake'te yılanın gövdesi) RAM'de bir kopyası tutulur.
- **Ekrana yazarken beklemek gerekmez.** Ekran çizilirken yazılırsa donanım (WAIT) işlemciyi pencere açılana kadar bekletir. Ama bu bekleme bir kareye (~16 ms) kadar sürebilir; çok yazan programlar yazmalarını `VWIN` açıkken toplu yapar.
- **Klavye ham PS/2 kodu verir, harf değil.** Bir tuşa basınca kodu (A = `1C`), bırakınca `F0` ve kodu gelir; ok tuşlarının önünde `E0` olur. Koddan harfe çevirme programın işi (bkz. `examples/daktilo.c`, ROM'da 80 byte'lık tablo).
- Donanım adreslerine erişen işaretçiler `volatile` olmalı; `hw.h`'dekiler öyle. `volatile` derleyiciye "her okuma ve yazmayı aynen yap, önbelleğe alma" der.

## 5. Bellek

| Bölge | Adres | İçinde |
|---|---|---|
| ROM | 0000–7FFF (32 KB) | açılış kodu, program, metinler, `const` tablolar |
| RAM | 8000–801F | derleyicinin yardımcı hücreleri (`__rv` vb.) |
| | 8020– | globaller, sonra fonksiyon çerçeveleri |
| | EF00–EFFF | yığın (yalnız dönüş adresleri) |
| Ekran belleği | F000–F7FF | yalnız yazılır |
| Giriş/çıkış | F800–F801 | LED, klavye, durum |

- `const` global (`const char tablo[] = {...}`) ROM'da durur, RAM harcamaz. Değişmeyen her tabloyu `const` yapın.
- İlk değeri olan global (`char satir = 2;`) RAM'dedir; değeri açılışta ROM'dan kopyalanır.
- İlk değeri olmayan global sıfırla başlar. Yerel değişkenin ilk değeri yoksa içinde ne olduğu belli değildir.
- Derleyici her derlemede kullanılan RAM'i yazar: `RAM 8020-8029 (10 byte)`. RAM ya da ROM yetmezse hata verir.

## 6. Dil: ne var, ne yok

**Var:**

- Tipler: `char` (8 bit, **işaretsiz**: 0..255), `signed char` (−128..127), `int` (16 bit, −32768..32767), `unsigned` (0..65535), işaretçiler (16 bit), 1 ve 2 boyutlu diziler, `enum`, `void`, `const`, `volatile`, `static`.
- Deyimler: `if`/`else`, `while`, `do`/`while`, `for`, `switch`/`case`/`default`, `break`, `continue`, `return`.
- Bütün operatörler: `+ - * / % & | ^ ~ ! << >> && || ?: ++ -- += ...`, `sizeof`, tip dönüşümü.
- Ön işlemci: `#include`, `#define` (parametresiz), `#undef`, `#ifdef`, `#ifndef`, `#if`, `#else`, `#endif`, `#error`.

**Yok** (derleyici satır numaralı Türkçe hata verir; sessizce yanlış kod üretmez):

| Yapı | Neden | Yerine |
|---|---|---|
| Özyineleme | Statik çerçeve (bölüm 2) | Döngü |
| `struct`, `union` | Planın ilk sürümünde yok | Paralel diziler: `char x[N], y[N];` |
| `long`, `float`, `double` | 8 bitlik işlemcide çok yavaş | `int`/`unsigned`; ondalık yerine ölçekli tamsayı |
| Fonksiyon işaretçisi | Planın ilk sürümünde yok | `switch` |
| `typedef`, `goto`, `#elif`, parametreli `#define` | Gerek görülmedi | `#define` sabit, `#else` + `#if` |

**Standart kütüphane yok** (`printf`, `strlen` yok): bare metal, işletim sistemi yok. Ekrana yazma, sayıyı metne çevirme gibi işler programın kendi fonksiyonlarıyla yapılır (örnekler: `examples/`).

## 7. Hızlı kod için

1 MHz'de 1 çevrim = 1 µs. Ölçülen maliyetler (çevrim):

| C | Çevrim | Not |
|---|---:|---|
| `c = c + 1;` (`char`) | 10 | 8 bit: tek byte |
| `a = a + 1;` (`int`) | 20 | 16 bit: iki byte |
| `a++;` (`int`) | 7 | tek komut (`INCW`) |
| `c = t[i];` (`char` dizi) | 20 | |
| `a = ti[i];` (`int` dizi) | 46 | indeks 2 ile çarpılır |
| `a = b * 10;` | 116 | sabitle çarpma: kaydır ve topla |
| `a = b * c;` | ~470–1.070 | kütüphane rutini |
| `u = w / 8;` | 50 | 2'nin kuvvetine bölme: kaydırma |
| `u = w / 10;`, `u = w % 10;` | ~1.430 | kütüphane rutini |

Kurallar:

1. **0..255 yetiyorsa `char` kullanın.** 8 bitlik işlem 16 bitliğin yarısı.
2. **Döngüde `*`, `/`, `%`'den kaçının.** Sayaç kullanın (`examples/sayac.c`: FizzBuzz bölmesiz). Çarpmak gerekiyorsa sabitle çarpın; tercihen 2'nin kuvvetiyle (`satir * 64`).
3. **Değişmeyen tabloları `const` yapın**: ROM'da durur, açılışta kopyalanmaz.
4. **Sık çağrılan küçük işleri satır içinde yazın.** Bir çağrı + dönüş (2 parametre) ~82 çevrim.
5. `--asamalar` ya da `.asm` çıktısında bir satırın neye dönüştüğüne bakın: her C satırı yorum olarak orada.

## 8. Hata mesajları

| Mesaj | Anlamı |
|---|---|
| `';' bekleniyor, '}' bulundu` | Satırın sonunda `;` eksik |
| `ifade bekleniyor, ';' bulundu` | Yarım ifade: `p = 5 + ;` |
| `tanımsız ad: b` | Bildirilmemiş değişken ya da fonksiyon |
| `struct desteklenmiyor` (ve `long`, `float`, ...) | Bölüm 6, tablo |
| `özyineleme (recursion) desteklenmiyor: f -> f` | Fonksiyon kendini çağırıyor |
| `RAM yetmiyor: değişkenler ... adresine kadar uzanıyor` | Diziler çok büyük |
| `program ROM'a sığmıyor (32 KB)` | Program çok büyük |

Her mesaj `dosya:satır:` ile başlar.

## Örnekler (`examples/`)

| Dosya | Ne gösterir |
|---|---|
| `merhaba.c` | Ekrana metin, LED |
| `fib.c` | 16 bit sayılar, bölme ve kalanla sayıyı metne çevirme |
| `sayac.c` | `switch`, 2 boyutlu dizi, ROM'da metin tablosu, bölmesiz sayma |
| `daktilo.c` | Klavye: scan code okuma, ROM'da çeviri tablosu, imleç |
| `snake.c` | Bütün bir oyun: klavye, ekran zamanlaması, rastgele sayı |

## Dosyalar

| Dosya | Görev |
|---|---|
| `__main__.py` | Komut satırı |
| `driver.py` | Aşamaları sırayla çağırır (`compile_c`, `build`, `run`) |
| `lexer.py` | Sözcük ayırıcı |
| `preproc.py` | Ön işlemci |
| `parser.py`, `nodes.py` | Ayrıştırıcı ve ağaç düğümleri |
| `sema.py`, `typesys.py` | Anlam denetimi, tipler |
| `codegen.py`, `exprgen.py`, `emit.py` | Kod üretimi: deyimler, ifadeler, assembly yazıcı |
| `asamalar.py` | `--asamalar`: aşamaların çıktısını gösterir |
| `errors.py` | Hata mesajı biçimi |
| `../lib/crt0.asm`, `runtime.asm`, `rt_c.asm`, `hw.h` | Açılış kodu, çarpma/bölme/kaydırma rutinleri, donanım tanımları |

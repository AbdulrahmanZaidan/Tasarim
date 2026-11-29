/* daktilo.c: klavyeden yazılanı ekrana yazar. C ile TA-8 programı yazmanın
 * küçük bir örneği (sim/tacc/README.md): hw.h, ROM'da sabit tablo, global
 * değişkenler, fonksiyonlar, döngü, switch, klavye ve ekran.
 *
 * Harfler, rakamlar ve boşluk yazılır; Enter alt satıra geçer, Backspace siler,
 * Esc programı bitirir. LED'ler yazılan karakter sayısını gösterir.
 *
 *   py -3 -m tacc examples/daktilo.c -o build/daktilo_c.asm --run --keys 33,F0,33,43,F0,43,76
 *   (33 = H, 43 = I, F0 = tuş bırakıldı, 76 = Esc; ekranda "HI")
 */
#include "hw.h"

#define K_ONEK   0xE0       /* genişletilmiş tuş öneki: atlanır */
#define K_BIRAK  0xF0       /* tuş bırakıldı: sonraki byte (tuşun kodu) atlanır */
#define K_ENTER  0x5A
#define K_SIL    0x66       /* Backspace */
#define K_ESC    0x76

/* PS/2 scan code (set 2) -> karakter; 0: ekrana yazılmayan tuş.
 * const olduğu için ROM'da durur, RAM harcamaz. */
const char harf[0x50] = {
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   /* 00 */
      0,   0,   0,   0,   0, 'Q', '1',   0,   0,   0, 'Z', 'S', 'A', 'W', '2',   0,   /* 10 */
      0, 'C', 'X', 'D', 'E', '4', '3',   0,   0, ' ', 'V', 'F', 'T', 'R', '5',   0,   /* 20 */
      0, 'N', 'B', 'H', 'G', 'Y', '6',   0,   0,   0, 'M', 'J', 'U', '7', '8',   0,   /* 30 */
      0,   0, 'K', 'I', 'O', '0', '9',   0,   0,   0,   0, 'L',   0, 'P',   0,   0,   /* 40 */
};

char satir = 2, sutun = 1;  /* imlecin yeri (ilk değerli global: RAM, açılışta kopyalanır) */
unsigned char adet;         /* yazılan karakter sayısı (sıfırla başlar) */

/* Klavyeden bir byte gelene kadar bekler, onu döndürür. */
char tus_oku(void)
{
    while (!(KSTAT & KRDY))
        ;
    return KBD;
}

void yaz(char r, char c, const char *s)
{
    volatile char *v = VRAM + r * STRIDE + c;
    while (*s)
        *v++ = *s++;
}

int main(void)
{
    char k, c;

    yaz(0, 1, "TA-8 DAKTILO   (ESC: CIKIS)");
    for (;;) {
        k = tus_oku();
        if (k == K_ONEK)
            continue;
        if (k == K_BIRAK) {
            tus_oku();                  /* bırakılan tuşun kodu: yok say */
            continue;
        }
        if (k == K_ESC)
            break;
        switch (k) {
        case K_ENTER:
            satir++;
            sutun = 1;
            break;
        case K_SIL:
            if (sutun > 1) {
                sutun--;
                VRAM[satir * STRIDE + sutun] = ' ';
            }
            break;
        default:
            c = k < sizeof harf ? harf[k] : 0;
            if (c) {
                VRAM[satir * STRIDE + sutun] = c;
                adet++;
                if (++sutun == COLS - 1) {
                    satir++;
                    sutun = 1;
                }
            }
        }
        if (satir == ROWS)
            satir = 2;
        LEDS = adet;
    }
    yaz(ROWS - 1, 1, "BITTI");
    return 0;
}

"""TA-8 işlemcisi: çip seviyesinde, pin pin netlist (SISTEM-PLANI 2–5, 7, 15.1).

Her modül ayrı bir kurucu fonksiyondur ve kendi parçasını bir `Board` olarak
döndürür; modüller arasındaki bağlantı yalnızca net adlarıyla kurulur (Digital
dışa aktarıcı her modülü ayrı bir .dig yapabilsin diye):

    m1_clock()      M1  saat / reset / durdurma / WAIT          U1xx
    m2_control()    M2  uROM, kontrol latch'i, kod çözücüler     U2xx
    m3_address()    M3  PC, AR, X, SP ve AB tamponları           U3xx
    m4_data()       M4  A, IR, F, ALU flash'ları, DB tamponları  U4xx
    aux_gates()     AUX CPU yardımcı kapıları                    U5xx
    m5_memory()     M5  ROM, RAM, adres çözme, LED, KSTAT        U6xx
    m6_vga()        M6  VGA: zamanlama, VRAM, font, çıkış         U7xx
    m7_ps2()        M7  PS/2 klavye alıcısı                       U8xx, D8xx, Q8xx
    stubs()         TB  henüz olmayan M6/M7 parçaları için taklitler  X…

    board = build(sim, program=prog.image)   # hepsini birleştirir, sim'e ekler
    board = build(sim, vga='netlist')        # + M6, VWR_s M1'de senkronlanır
    board = build(sim, kbd='netlist')        # + M7, KRDY ve 540 gerçek; klavye KCLK/KDATA'dan
    board = build(sim, clk='netlist')        # + M1'in 74HC153 saat seçicisi, NE555, 74HC14
    board = build(sim, panel={'word': w, 'db': d})   # + MANUAL paneli (anahtarlar, dirençler)

vga='taklit' (varsayılan): M6 yok, VWR_s test tezgâhından (hızlı; sıfır fark testleri).
vga='netlist': M6'nın tamamı (U701–U719, 25 MHz OSC25) devrede: zamanlama, VRAM adres
seçimi, VRAM, font ROM'u, 74HC166, çıkış katı; X1 taklidi kalkar. VWR (T1 Q7) U111'in
FF2/FF3'ünde iki MCLK ile VWR_s'e senkronlanır (3.6). Görüntü çıkışı: VIDEO, /HSYNC, /VSYNC.
25 MHz saat olay sayısını ~25 kat artırır; bu kip yalnız M6 testlerinde kullanılır.

Net adları SISTEM-PLANI bölüm 2'deki sinyal sözlüğüyle aynıdır: AB0..15, DB0..7,
R0..7, CLK, LCLK, WSTB, STOP, /WAIT, /RESET_s, /MRD, /OE_A, /DD_IR, ...
Kontrol kelimesinin uROM çıkışları ASRC0, DSRC0, ..., HALT; 273 latch
çıkışları aynı adlar + `_L` (ASRC0_L, ..., HALT_L). Register çıkışları:
PC0..15, AR0..15 (= sözlükteki PCIN), X0..15, SP0..7, ACC0..7 (A), IR0..7,
STEP0..3, Z C N V (F), LED0..7.

Hata ayıklama (SISTEM-PLANI 3.3, 10): adımlama (STEPMODE, MICRO, GO), donanım
breakpoint'i (2× 74HC688 + BRK flip-flop'u: BP0..15 anahtarlarındaki adres okunur ya
da yazılırsa o çevrimin commit'inden sonra C'de durur; /BP_EN anahtarı) ve
BUSREQ/BUSACK (Arduino /BUSREQ'i indirir; makine C'de durur, BUSACK = 1 iken AB ve
DB sürücüleri kapalıdır, Arduino /ARD_RD ve /ARD_WR ile belleğe erişir).

clk='netlist' (29 Kasım): MCLK, 74HC153'ün çıkışı (I0 4 MHz OSC4, I1 6/8 MHz soketi OSC_ALT,
I2 NE555 → 74HC14 → CLK555, I3 Arduino ARD_CLK; S0 = CLKSEL0, S1 = SLOW). /RESET ve GO_BTN
74HC14'ten (RC düğümleri RST_RC, GO_RC test tezgâhında). M1 14/14 entegre.
panel={...}: MANUAL anahtarı (giriş) uROM /OE'yi kapatır; 24 kontrol hattının 47k/4.7k
dirençleri ve DB'nin 2.2k anahtarları pull değeri olarak (açılışta kurulur).

Varsayılan kipte kapsam dışı (kodda `# kapsam dışı` ile işaretli): NE555, kaynak seçici
74HC153, RC/74HC14 kısımları (MCLK ve butonlar test tezgâhından temiz sayısal giriş), VWR
senkronlayıcısı yalnız vga='taklit' kipinde (VWR_s test tezgâhından), MANUAL paneli (uROM
/OE = 0). Varsayılan kip hızlıdır ve Digital dışa aktarımı onu kullanır (555 analog).
Bunların netleri `Board.ties` (pasif değer) ya da `Board.pulls` (gerçekte de var
olan pull-up'lar) ile sabitlenir.

Plan bir ayrıntıyı vermediğinde yapılan seçimler her çipin `note` alanında;
planın yazıldığı gibi çalışmadığı yerler "PLAN DÜZELTMESİ" diye işaretli
(bkz. PLAN_FIXES).
"""

from dataclasses import dataclass, field
from functools import lru_cache

from .. import alu, isa, microcode, vga as vga_tables
from .discrete import NE555, D1N4148, Q2N7000, RCTimeout
from .chips import (CY62256, HC00, HC02, HC04, HC08, HC14, HC20, HC32, HC74, HC138, HC139, HC153, HC161,
                    HC157, HC163, HC164, HC166, HC175, HC191, HC245, HC273, HC377, HC540, HC688,
                    SST39SF010)

# ----------------------------------------------------------------------------
# Net adları
# ----------------------------------------------------------------------------
CW_NAMES = ['ASRC0', 'ASRC1', 'DSRC0', 'DSRC1', 'DSRC2', 'DDST0', 'DDST1', 'DDST2',
            'ALUOP0', 'ALUOP1', 'ALUOP2', 'ALUOP3', 'ALUOP4', 'FL', 'MEMW', 'MARK',
            'PCINC', 'PCLD', 'ARINC', 'XINC', 'SPCNT', 'SPDN', 'NEXT', 'HALT']
CW_L = [n + '_L' for n in CW_NAMES]          # 273 çıkışları, bit 0..23
for _name, _bit in isa.BITS.items():          # isa.py ile tutarlılık
    assert CW_NAMES[_bit.bit_length() - 1] == _name, _name
assert (isa.ASRC_SHIFT, isa.DSRC_SHIFT, isa.DDST_SHIFT, isa.ALUOP_SHIFT) == (0, 2, 5, 8)

MODULE_ORDER = ('M1', 'M2', 'M3', 'M4', 'AUX', 'M5', 'M6', 'M7', 'TB')
MODULE_TITLES = {
    'M1': 'M1 Saat / reset / durdurma',
    'M2': 'M2 Kontrol ünitesi',
    'M3': 'M3 Adres registerları',
    'M4': 'M4 Veri ve ALU',
    'AUX': 'CPU yardımcı kapıları',
    'M5': 'M5 Bellek + I/O',
    'M6': 'M6 VGA',
    'M7': 'M7 PS/2 klavye',
    'TB': 'Test tezgâhı taklitleri (M6/M7 yerine; entegre sayımına girmez)',
}

# Planın yazıldığı gibi kurulunca çalışmayan / kendi içinde çelişen yerler ve
# netlist'te yapılan en küçük düzeltme. (Boş liste = düzeltme gerekmedi.)
PLAN_FIXES = [
    "WAIT yolu (SISTEM-PLANI 3.6, ISA-v0-sentez 5.4 yol 3): plan Q2' = NAND(/Q1, "
    "OR(/WAIT, /Q2)) ve 138 G1 = VCC diyor; elle hesap ~236 ns < 250 ns. Hesap, LCLK'in "
    "MCLK kenarından Johnson 74HC74'ün kendi CP→Q gecikmesi kadar (en kötü ~44 ns) sonra "
    "yükseldiğini ve 74HC74 kurulum süresini (~15 ns) atlıyor: D→A kararı LCLK'e değil "
    "MCLK'ye göre örneklenir. Simülasyonda max köşede, 1 MHz'de /WAIT kararı C→D MCLK "
    "kenarından ~257 ns sonra geliyor; VRAM'e pencere kapalıyken yapılan her yazma "
    "beklemeden A fazına geçiyor (merhaba.asm: 14 yazmanın 12'si, bekleme 0). "
    "Düzeltme: WAIT 138'inin G1 ucu VCC yerine CLK (= Q2); bu, OR(/WAIT, /Q2)'yi "
    "138'in içinde yapar. Johnson Q2' = NAND(/Q1, /WAIT) olur, bir kapı seviyesi "
    "(OR, en kötü 25 ns) kalkar ve U104'ün 1. OR kapısı boşa çıkar. Mantık birebir aynı "
    "(/WAIT' = /WAIT | /Q2). Max köşede karar ~232 ns + kurulum 15 = 247 < 250 ns "
    "(pay ~3 ns: sınırda; osiloskopla doğrulanmalı).",
]


def nets(prefix, n, start=0):
    return [f'{prefix}{start + i}' for i in range(n)]


def pins(pin_prefix, net_list, pin_start=0):
    return {f'{pin_prefix}{pin_start + i}': net for i, net in enumerate(net_list)}


@lru_cache(maxsize=None)
def default_urom():
    """Üç uROM imajı (bank 0 ve 1), sim/ta8/microcode.py'den."""
    return tuple(bytes(r) for r in microcode.build())


@lru_cache(maxsize=None)
def default_alu():
    """(ALU-L, ALU-H) imajları, sim/ta8/alu.py'den."""
    return tuple(bytes(t) for t in alu.build_tables())


# ----------------------------------------------------------------------------
# Board: saf veri
# ----------------------------------------------------------------------------
@dataclass
class Board:
    """Bir netlist parçası (tek modül ya da bütün kart).

    chips     çip nesneleri (sırası kurulum sırası)
    pulls     net → 0/1: gerçek pull-up/pull-down dirençleri (AB 10k↑, DB 10k↓, ...)
    ties      net → 0/1: kapsam dışı (5. hafta) sürücülerin yerine pasif değer
    inputs    net → varsayılan: test tezgâhının sürdüğü netler (butonlar, anahtarlar,
              taklitlerin girişleri). MCLK burada değil, `clocks`ta.
    clocks    net → yarım periyot (ns): MCLK 4 MHz = 125 ns
    memories  ad → bellek çipi (UROM0..2, ALU_L, ALU_H, ROM, RAM, VRAM)
    notes     modül düzeyindeki notlar
    """
    chips: list = field(default_factory=list)
    pulls: dict = field(default_factory=dict)
    ties: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)
    clocks: dict = field(default_factory=dict)
    memories: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    @classmethod
    def merge(cls, parts):
        b = cls()
        for p in parts:
            b.chips.extend(p.chips)
            for name in ('pulls', 'ties', 'inputs', 'clocks', 'memories'):
                dst, src = getattr(b, name), getattr(p, name)
                for k, v in src.items():
                    if k in dst and dst[k] is not v and dst[k] != v:
                        raise ValueError(f'{name}: {k} iki modülde farklı ({dst[k]} / {v})')
                    dst[k] = v
            b.notes.extend(p.notes)
        seen = set()
        for c in b.chips:
            if c.ref in seen:
                raise ValueError(f'aynı ref iki kez: {c.ref}')
            seen.add(c.ref)
        return b

    def chip(self, ref):
        for c in self.chips:
            if c.ref == ref:
                return c
        raise KeyError(ref)

    def modules(self):
        """Modül adı → o modülün çipleri (MODULE_ORDER sırasıyla)."""
        out = {m: [] for m in MODULE_ORDER}
        for c in self.chips:
            out.setdefault(c.module, []).append(c)
        return {m: cs for m, cs in out.items() if cs}

    def net_users(self):
        """Net → [(ref, pin), ...] (güç netleri dahil)."""
        users = {}
        for c in self.chips:
            for p, n in c.pins.items():
                users.setdefault(n, []).append((c.ref, p))
        return users

    def ports(self, module):
        """Modülün sınır netleri: başka bir modülün çipine, bir girişe, saate, pull'a
        ya da tie'a da bağlı olan netler (VCC/GND hariç). Digital dışa aktarıcı için."""
        own = {c.ref for c in self.chips if c.module == module}
        ext = set(self.inputs) | set(self.clocks) | set(self.ties) | set(self.pulls)
        out = set()
        for net, us in self.net_users().items():
            if net in ('VCC', 'GND'):
                continue
            mine = any(r in own for r, _ in us)
            other = any(r not in own for r, _ in us)
            if mine and (other or net in ext):
                out.add(net)
        return sorted(out)

    def attach(self, sim):
        """Çipleri, pull'ları, tie'ları ve girişlerin varsayılan değerlerini sim'e verir.
        (Saatleri test tezgâhı ekler: sim.add_clock('MCLK', board.clocks['MCLK']).)"""
        sim.add(*self.chips)
        for net, v in self.pulls.items():
            sim.pull(net, v)
        for net, v in self.ties.items():
            sim.pull(net, v)
        for net, v in self.inputs.items():
            sim.set(net, v)
        return self


def _chip(cls, ref, pin_map, module, note='', **kw):
    return cls(ref, pin_map, module=module, note=note, **kw)


def _unused_gates(units, kind='2'):
    """Kullanılmayan kapı birimlerinin girişleri GND'ye."""
    out = {}
    for u in units:
        if kind == '2':
            out.update({f'{u}A': 'GND', f'{u}B': 'GND'})
        elif kind == '1':
            out[f'{u}A'] = 'GND'
        elif kind == '4':
            out.update({f'{u}{x}': 'GND' for x in 'ABCD'})
    return out


# ----------------------------------------------------------------------------
# M1: saat, reset, durdurma, WAIT (SISTEM-PLANI 3)
# ----------------------------------------------------------------------------
def m1_clock(mclk_half=125, wait_fix=True, vga=False, clk=False, alt_half=None, r555=None):
    """clk=True: saat kaynağı seçici (74HC153), NE555 yavaş saati ve 74HC14 (RC reset, GO
    butonu, 555 çıkışı) devrede; MCLK 153'ün çıkışı, test tezgâhı OSC4'ü (4 MHz) sürer.
    clk=False (varsayılan): MCLK, /RESET ve GO_BTN test tezgâhından temiz sayısal giriş.
    r555 = (R1, R2, C): 555'in elemanları (varsayılan 1k, 1k, 100 nF: ~4,8 kHz).
    wait_fix=False: planın yazıldığı hâli (138 G1 = VCC, Q2' = NAND(/Q1, OR(/WAIT, /Q2)));
    max köşede 1 MHz'de WAIT kaçırır (PLAN_FIXES[0]). Varsayılan: düzeltilmiş hâl."""
    M = 'M1'
    fix = ' PLAN DÜZELTMESİ (PLAN_FIXES[0]).' if wait_fix else ''
    chips = [
        _chip(HC74, 'U101', {
            '/1RD': 'VCC', '/1SD': '/RESET_s', '1CP': 'MCLK', '1D': 'Q1_D', '1Q': 'Q1', '/1Q': 'LCLK',
            '/2RD': 'VCC', '/2SD': '/RESET_s', '2CP': 'MCLK', '2D': 'Q2_D', '2Q': 'CLK', '/2Q': '/CLK',
        }, M, 'Johnson sayacı (3.1): FF1 = Q1, FF2 = Q2. Fazlar A=00 B=10 C=11 D=01. '
              'CLK = Q2 (net adı CLK), LCLK = /Q1. /RESET_s her iki FF\'yi /SD ile 1\'e '
              'kurar → C fazı (3.4). /RD kullanılmaz (VCC).'),
        _chip(HC74, 'U102', {
            '/1RD': '/RESET', '/1SD': 'VCC', '1CP': 'MCLK', '1D': 'VCC', '1Q': 'RST_S1',
            '/2RD': '/RESET', '/2SD': 'VCC', '2CP': 'MCLK', '2D': 'RST_S1', '2Q': '/RESET_s',
        }, M, 'Reset senkronlayıcısı (3.4): 2 FF, D1 = VCC. /RESET düşünce iki FF de '
              'hemen 0 (asenkron başlama), bırakılınca 1 iki MCLK kenarında geçer '
              '(senkron bırakma). Giriş /RESET: RC + buton + Arduino → 74HC14 çıkışı; '
              '74HC14 ve RC 5. hafta, burada test tezgâhından temiz aktif-düşük giriş.'),
        _chip(HC00, 'U103', {
            '1A': 'STOP', '1B': 'Q1', '1Y': 'STOP_Q1_n',
            '2A': 'CLK', '2B': 'STOP_Q1_n', '2Y': 'Q1_D',
            '3A': 'LCLK', '3B': '/WAIT' if wait_fix else 'WAIT_OR', '3Y': 'Q2_D',
            '4A': 'GO_S2', '4B': '/GO_PREV', '4Y': '/GO',
        }, M, 'Johnson sonraki durum (3.1, 3.6): Q1\' = NAND(Q2, NAND(STOP, Q1)) '
              '(= !Q2 | STOP&Q1, 2 kapı); '
              + ('Q2\' = NAND(/Q1, /WAIT); /WAIT, 138\'in G1 = Q2 ucu sayesinde zaten '
                 'OR(/WAIT, /Q2).' if wait_fix else
                 'Q2\' = NAND(/Q1, OR(/WAIT, /Q2)) (138\'li WAIT, OR U104\'te).')
              + ' 4. kapı /GO = NAND(sync2, /prev) (3.3).' + fix),
        _chip(HC32, 'U104', {
            **({'1A': 'GND', '1B': 'GND'} if wait_fix else
               {'1A': '/WAIT', '1B': '/CLK', '1Y': 'WAIT_OR'}),
            '2A': 'MICRO', '2B': 'NEXT_L', '2Y': 'STOP_MN',
            '3A': 'HALT_L', '3B': 'BRK_L', '3Y': 'STOP_HB',
            '4A': 'STOP_HB', '4B': 'STOP_SM', '4Y': 'STOP_T',
        }, M, ('1. kapı boş, girişleri GND (planda OR(/WAIT, /Q2); düzeltmeyle 138\'in '
               'G1 ucuna taşındı). ' if wait_fix else '1. kapı OR(/WAIT, /Q2) Johnson için (3.6). ')
              + 'STOP denkleminin 3 OR\'u (3.3): MICRO|NEXT_L, HALT_L|BRK_L, '
              '(HALT_L|BRK_L)|(STEPMODE_s&(MICRO|NEXT_L)). 4. STOP OR\'u (BRQ_s) AUX U503\'te.'
              + fix),
        _chip(HC08, 'U105', {
            '1A': 'STEPMODE_s', '1B': 'STOP_MN', '1Y': 'STOP_SM',
            '2A': 'STOP_T', '2B': '/GO', '2Y': 'STOP_G',
            '3A': 'BRQ_s', '3B': 'Q1', '3Y': 'BRQ_Q1',
            '4A': 'BRQ_Q1', '4B': 'CLK', '4Y': 'BUSACK_D',
        }, M, 'STEPMODE_s & (MICRO|NEXT_L); (…) & !GO. 3. ve 4. kapı BUSACK D = '
              'BRQ_s & Q1 & Q2 (10): istek var ve makine C fazında.'),
        _chip(HC02, 'U106', {
            '1A': 'Q1', '1B': 'CLK', '1Y': 'WSTB',
            '2A': '/MATCH', '2B': '/ACCESS', '2Y': 'BRK_D',
            **_unused_gates((3, 4)),
        }, M, 'WSTB = NOR(Q1, Q2): A fazında. 2. kapı BRK D = NOR(/MATCH, /ACCESS): '
              'breakpoint adresine bu çevrimde okuma ya da yazma var (10). 3, 4 boş, '
              'girişleri GND.'),
        _chip(HC175, 'U107', {
            '/MR': 'VCC', 'CP': 'MCLK',
            'D0': 'GO_BTN', 'Q0': 'GO_S1',
            'D1': 'GO_S1', 'Q1': 'GO_S2',
            'D2': 'GO_S2', 'Q2': 'GO_PREV', '/Q2': '/GO_PREV',
            'D3': 'STEPMODE', 'Q3': 'STEPMODE_s',
        }, M, 'GO senkronlayıcısı (sync1, sync2, prev; GO = sync2 & !prev tam bir MCLK) ve '
              'STEPMODE senkronlayıcısı. /MR planda yok: VCC seçildi (reset GO\'yu '
              'etkilemesin). GO_BTN: RC + 74HC14 çıkışı (5. hafta), burada temiz giriş. '
              'MICRO senkronlanmaz (plan 3.3: yalnız STEPMODE_s).'),
        _chip(HC138, 'U108', {
            'E3': 'CLK' if wait_fix else 'VCC', '/E1': '/FPAGE', '/E2': 'AB11',
            'A0': '/MEMW', 'A1': 'VWR_s', 'A2': 'GND', '/Y0': '/WAIT',
        }, M, 'WAIT (3.6, DOGRULAMA 2.5): '
              + ('G1 = CLK (= Q2; planda VCC)' if wait_fix else 'G1 = VCC')
              + ', /G2A = /FPAGE, /G2B = A11, A = /MEMW, B = VWR_s, C = GND. Y0 = /WAIT '
              '(F000–F7FF\'ye yazma VE pencere kapalı'
              + (' VE Q2 = 1, yani C ya da D fazı' if wait_fix else '') + '). Y1–Y7 boş.' + fix),
        _chip(HC245, 'U109', {
            'DIR': 'VCC', '/OE': 'GND',
            **{f'A{i}': 'CLK' for i in range(7)}, 'A7': 'GND',
            'B0': 'CLK_PC', 'B1': 'CLK_AR', 'B2': 'CLK_X', 'B3': 'CLK_SP',
            'B4': 'CLK_AFI', 'B5': 'CLK_IO', 'B6': 'CLK_TP',
        }, M, 'CLK tamponu (3.5): her çıkış ayrı bir yıldız dal (gerçekte 47 Ω seri). '
              'Dallar: PC | AR | X | SP+STEP | A+F+IR (aynı dal, 3.5) | LED + BRK '
              '(+KCLR, M7) | test noktası. 8. kanal boş: A7 = GND (çıkışı boşta '
              'salınmasın diye), B7 bağlı değil.'),
        _chip(HC74, 'U110', {
            '/1RD': '/RESET_s', '/1SD': 'VCC', '1CP': 'CLK_IO', '1D': 'BRK_D', '1Q': 'BRK_L',
            '/2RD': '/RESET_s', '/2SD': 'VCC', '2CP': 'MCLK', '2D': 'BUSACK_D', '2Q': 'BUSACK',
        }, M, 'FF1 BRK (10): commit\'te (CLK, LED dalı) BRK D örneklenir. BRK_L = 1 → STOP → '
              'makine C\'de durur; GO bir çevrim çalıştırır ve sonraki commit BRK\'yi yeniden '
              'örnekler (o çevrimde erişim yoksa 0). FF2 BUSACK (10): MCLK ile, D = BRQ_s & C '
              'fazı. BUSACK = 1 → #DS ve #AS kapalı (AB, DB sürülmez). İkisi de /RESET_s ile '
              'temizlenir (3.4). /Q çıkışları boş.'),
        _chip(HC175, 'U111', {
            '/MR': 'VCC', 'CP': 'MCLK',
            'D0': '/BUSREQ', 'Q0': 'BRQ_S1n',
            'D1': 'BRQ_S1n', '/Q1': 'BRQ_s',
            **({'D2': 'VWR', 'Q2': 'VWR_S1', 'D3': 'VWR_S1', 'Q3': 'VWR_s'} if vga else
               {'D2': 'GND', 'D3': 'GND'}),      # vga=False: VWR_s test tezgâhından
        }, M, '/BUSREQ senkronlayıcısı (10): 2 FF, BRQ_s = NOT /BUSREQ iki MCLK gecikmeyle '
              '(/Q1). BRQ_s → STOP (U503) ve BUSACK D (U105). /MR = VCC (U107 gibi). '
              + ('FF2, FF3 VWR ×2 senkronlayıcısı (3.6): VWR (M6, T1 Q7) → VWR_S1 → VWR_s, '
                 'iki MCLK kenarı. VWR 12.5 MHz DCLK ile değişir, MCLK ile ilgisiz: '
                 'iki FF metastabiliteye karşı.' if vga else
                 'FF2, FF3 planda VWR ×2 senkronlayıcısı; vga=\'taklit\' kipinde VWR_s test '
                 'tezgâhından, girişleri GND.')),
    ]
    if not clk:
        b = Board(chips=chips,
                  inputs={'/RESET': 1, 'GO_BTN': 0, 'STEPMODE': 0, 'MICRO': 0},
                  clocks={'MCLK': mclk_half})
        b.notes.append('M1 kapsam dışı: NE555, 74HC153 (kaynak seçici; MCLK doğrudan test '
                       'tezgâhından), 74HC14 (RC/debounce)'
                       + ('.' if vga else ', U111\'in VWR ×2 senkronlayıcısı (VWR_s test tezgâhından).'))
        return b
    r1, r2, c = r555 or (1_000, 1_000, 100e-9)
    chips += [
        _chip(HC153, 'U112', {
            '/1E': 'GND', 'S0': 'CLKSEL0', 'S1': 'SLOW',
            '1I0': 'OSC4', '1I1': 'OSC_ALT', '1I2': 'CLK555', '1I3': 'ARD_CLK', '1Y': 'MCLK',
            '/2E': 'VCC', '2I0': 'GND', '2I1': 'GND', '2I2': 'GND', '2I3': 'GND',
        }, M, 'Saat kaynağı seçici (3.2): MCLK = I[S1 S0]. I0 4 MHz osilatör (1 MHz CPU, '
              'varsayılan), I1 6/8 MHz osilatör soketi (boşsa 10k pull-down), I2 NE555 (74HC14 '
              'ile keskinleştirilmiş), I3 Arduino pini (iz modu). S0 = CLKSEL0 anahtarı, S1 = SLOW '
              'anahtarı: SLOW = 1 iki yavaş kaynakta (555, Arduino); aynı net VGA zamanlama '
              'ROM\'unun A16\'sına gider (8.5). Yalnız makine dururken ve reset basılıyken '
              'değiştirilir: anahtar dönerken MCLK\'de kısa darbe olabilir. 2. yarı boş: '
              '/2E = VCC, girişleri GND.'),
        _chip(HC14, 'U113', {
            '1A': 'RST_RC', '1Y': 'RST_INV', '2A': 'RST_INV', '2Y': '/RESET',
            '3A': 'GO_RC', '3Y': 'GO_BTN',
            '4A': 'T555', '4Y': '/CLK555', '5A': '/CLK555', '5Y': 'CLK555',
            '6A': 'GND',
        }, M, 'Schmitt tetikli tersleyiciler (3.3, 3.4). 1–2: açılış/RESET RC düğümü → /RESET '
              '(RST_RC: 10k VCC\'ye, 10 µF GND\'ye; RESET butonu ve Arduino\'nun açık-akaç hattı '
              'düğümü GND\'ye çeker; düşük = reset). 3: GO butonu (GO_RC: 10k VCC\'ye, 100 nF '
              'GND\'ye, buton GND\'ye; basılı = GO_BTN 1). 4–5: 555 çıkışı iki kez terslenir, '
              'keskin kenarlı CLK555. 6 boş, girişi GND.'),
        _chip(NE555, 'U114', {
            '/RESET': 'VCC', 'OUT': 'T555', 'THR': 'C555', 'TRIG': 'C555', 'DIS': 'D555',
            'CV': 'CV555',
        }, M, f'Yavaş saat (3.2), kararsız: R1 = 1k (VCC–DIS), R2 = 1k + 1 MΩ pot (DIS–THR), '
              f'C = 100 nF ya da 1 µF (jumper: hızlı/yavaş aralık), CV 10 nF GND\'ye. '
              f'Simülasyonda R1 = {r1 / 1e3:g}k, R2 = {r2 / 1e3:g}k, C = {c * 1e9:g} nF.',
              r1=r1, r2=r2, c=c),
    ]
    clocks = {'OSC4': mclk_half}
    pulls = {}
    if alt_half:
        clocks['OSC_ALT'] = alt_half
    else:
        pulls['OSC_ALT'] = 0                      # boş soket, 10k pull-down
    pulls['ARD_CLK'] = 0                          # Arduino pini (iz modunda sürer), 10k pull-down
    b = Board(chips=chips, pulls=pulls,
              inputs={'RST_RC': 1, 'GO_RC': 1, 'STEPMODE': 0, 'MICRO': 0,
                      'CLKSEL0': 0, 'SLOW': 0},
              clocks=clocks)
    if not vga:
        b.notes.append('M1: U111\'in VWR ×2 senkronlayıcısı kapsam dışı (VWR_s test tezgâhından).')
    return b


# ----------------------------------------------------------------------------
# M2: kontrol ünitesi (SISTEM-PLANI 4)
# ----------------------------------------------------------------------------
def m2_control(urom=None, bank=0, panel=None):
    M = 'M2'
    urom = urom if urom is not None else default_urom()
    addr = {**pins('A', nets('STEP', 4)), **pins('A', nets('IR', 8), 4),
            'A12': 'Z', 'A13': 'C', 'A14': 'N', 'A15': 'V',
            'A16': 'VCC' if bank else 'GND'}
    chips = []
    for i in range(3):
        chips.append(_chip(SST39SF010, f'U20{i + 1}', {
            **addr, '/CE': 'GND', '/OE': 'MANUAL', '/WE': 'VCC',
            **pins('DQ', CW_NAMES[8 * i:8 * i + 8]),
        }, M, f'uROM{i} (4.1): A0–3 STEP, A4–11 IR, A12–15 Z C N V, A16 BANK jumper '
              f'(= {"VCC" if bank else "GND"}, bank {bank}). /CE = GND, /WE = VCC, '
              f'/OE = MANUAL (panel 5. hafta: MANUAL = 0). -70 (DOGRULAMA 2b). '
              f'Çıkış: kontrol kelimesi bit {8 * i}–{8 * i + 7}.',
            data=urom[i], speed=70))
    for i in range(3):
        chips.append(_chip(HC273, f'U20{i + 4}', {
            '/MR': '/RESET_s', 'CP': 'LCLK',
            **pins('D', CW_NAMES[8 * i:8 * i + 8]), **pins('Q', CW_L[8 * i:8 * i + 8]),
        }, M, f'Kontrol latch\'i {i} (4.2): CP = LCLK (C→D), /MR = /RESET_s (NOP kelimesi). '
              f'LCLK doğrudan 74HC74\'ten (3.5).'))
    chips += [
        _chip(HC138, 'U207', {
            'A0': 'DSRC0_L', 'A1': 'DSRC1_L', 'A2': 'DSRC2_L',
            'E3': 'VCC', '/E1': 'BUSACK', '/E2': 'GND',
            '/Y1': '/MRD', '/Y2': '/OE_A', '/Y3': '/OE_PCL', '/Y4': '/OE_PCH',
        }, M, '#DS (4.3): G1 = VCC, /G2A = BUSACK, /G2B = GND (ISA-v0-sentez 4.3). '
              'Y0 (yok), Y5–Y6 (ayrılmış), Y7 (yok/panel) boş.'),
        _chip(HC138, 'U208', {
            'A0': 'DDST0_L', 'A1': 'DDST1_L', 'A2': 'DDST2_L',
            'E3': 'VCC', '/E1': 'GND', '/E2': 'GND',
            '/Y1': '/DD_IR', '/Y2': '/DD_A', '/Y3': '/DD_XL', '/Y4': '/DD_XH',
            '/Y5': '/DD_ARL', '/Y6': '/DD_ARH',
        }, M, '#DD (4.3): hep izinli. Çıkışlar senkron yükleme izinleri (saat değil). '
              'Y0 (yok), Y7 (yasak) boş.'),
        _chip(HC139, 'U209', {
            '/1E': 'BUSACK', '1A0': 'ASRC0_L', '1A1': 'ASRC1_L',
            '/1Y0': '/AB_PC', '/1Y1': '/AB_AR', '/1Y2': '/AB_X', '/1Y3': '/AB_SP',
            '/2E': '/FPAGE', '2A0': 'AB11', '2A1': 'GND',
            '/2Y0': '/VRAMSEL', '/2Y1': '/IOSEL',
        }, M, '1. yarı #AS (4.3): /G = BUSACK, Y0..Y3 → PC/AR/X/SP AB tamponlarının /OE\'si. '
              '2. yarı #MS (7.2): /G = /FPAGE, A = A11, B = GND → Y0 /VRAMSEL, Y1 /IOSEL; '
              'Y2, Y3 boş.'),
        _chip(HC688, 'U212', {
            '/G': '/BP_EN', **pins('P', nets('AB', 8)), **pins('Q', nets('BP', 8)),
            '/P=Q': '/MATCH_LO',
        }, M, 'Breakpoint karşılaştırıcısı, alt bayt (10): AB0..7 = BP0..7 ve /BP_EN = 0 ise '
              '/MATCH_LO = 0. BP0..15: 16 DIP anahtarı; /BP_EN: breakpoint açma anahtarı '
              '(pull-up, açık = kapalı; planda yok, 0000 adresinde istemeden durmasın diye).'),
        _chip(HC688, 'U213', {
            '/G': '/MATCH_LO', **pins('P', nets('AB', 8, 8)), **pins('Q', nets('BP', 8, 8)),
            '/P=Q': '/MATCH',
        }, M, 'Breakpoint karşılaştırıcısı, üst bayt, kademeli (10): /G = alt baytın sonucu. '
              '/MATCH = 0 ⇔ AB = BP ve breakpoint açık. BRK D = NOR(/MATCH, /ACCESS) (U106).'),
        _chip(HC161, 'U210', {
            '/MR': '/RESET_s', 'CP': 'CLK_SP', 'CEP': 'VCC', 'CET': 'VCC', '/PE': '/NEXT',
            **pins('D', ['GND'] * 4), **pins('Q', nets('STEP', 4)),
        }, M, 'STEP sayacı (4.4): CEP = CET = 1, /PE = NOT NEXT, P = 0000 (senkron sıfırlama), '
              '/MR = /RESET_s. CLK dalı: SP+STEP (3.5). TC boş.'),
        _chip(HC04, 'U211', {
            '1A': 'FL_L', '1Y': '/FL', '2A': 'PCLD_L', '2Y': '/PCLD',
            '3A': 'NEXT_L', '3Y': '/NEXT', '4A': 'SPCNT_L', '4Y': '/SPCNT',
            '5A': 'MEMW_L', '5Y': '/MEMW', '6A': 'GND',
        }, M, 'Kutup düzeltmeleri (4.2): FL → F /PE, PCLD → PC /PE, NEXT → STEP /PE, '
              'SPCNT → SP /CE (alt), MEMW → /MEMW. 6. kapı boş (girişi GND).'),
    ]
    if panel is None:
        b = Board(chips=chips,
                  ties={'MANUAL': 0},    # kapsam dışı: MANUAL paneli (uROM /OE açık)
                  inputs={'/BP_EN': 1, **{f'BP{i}': 0 for i in range(16)}},
                  memories={f'UROM{i}': chips[i] for i in range(3)})
        b.notes.append('M2: MANUAL paneli bu kartta yok (build(panel=...) ile eklenir): '
                       'MANUAL = 0, uROM /OE açık.')
        return b
    word = panel.get('word', 0)
    b = Board(chips=chips,
              pulls={n: (word >> k) & 1 for k, n in enumerate(CW_NAMES)},
              inputs={'MANUAL': 0, '/BP_EN': 1, **{f'BP{i}': 0 for i in range(16)}},
              memories={f'UROM{i}': chips[i] for i in range(3)})
    b.notes.append('M2 MANUAL paneli (10): MANUAL anahtarı (pull-down, 1 = panel) uROM\'ların '
                   '/OE\'sini kapatır; 24 kontrol hattı (uROM çıkışı = 273 girişi) her biri 47k '
                   'ile GND\'ye (anahtar açık = 0, NOP) ve DIP anahtar + 4.7k ile VCC\'ye '
                   '(anahtar kapalı = 1). uROM sürerken (MANUAL = 0) dirençler etkisiz. '
                   'Simülasyonda anahtarlar açılışta kurulur (pull değeri): '
                   f'kelime ${word:06X}.')
    return b


# ----------------------------------------------------------------------------
# M3: adres registerları ve AB tamponları (SISTEM-PLANI 5.1)
# ----------------------------------------------------------------------------
def _counter16(M, base, name, q, d, pe, cep, cp, note):
    """4× 74HC161 kademeli: CET zinciri TC'den (CET0 = VCC)."""
    out = []
    for k in range(4):
        out.append(_chip(HC161, f'U3{base + k:02d}', {
            '/MR': '/RESET_s', 'CP': cp, '/PE': pe[k], 'CEP': cep,
            'CET': 'VCC' if k == 0 else f'{name}_TC{k - 1}',
            **({'TC': f'{name}_TC{k}'} if k < 3 else {}),
            **pins('D', d[4 * k:4 * k + 4]), **pins('Q', q[4 * k:4 * k + 4]),
        }, M, f'{name} bit {4 * k}–{4 * k + 3}. {note} CET zinciri: '
              + ('CET = VCC (planda yalnız "CET chained from TC"; ilk kademe VCC seçildi).'
                 if k == 0 else 'CET = önceki kademenin TC\'si.')
              + (' TC boş.' if k == 3 else '')))
    return out


def m3_address():
    M = 'M3'
    db = nets('DB', 8)
    chips = []
    chips += _counter16(M, 1, 'PC', nets('PC', 16), nets('AR', 16), ['/PCLD'] * 4, 'PCINC_L',
                        'CLK_PC', 'PC (5.1): /PE = /PCLD, P = AR (PCIN, 16 bit birden), '
                        'CEP = PCINC, /MR = /RESET_s → 0000.')
    chips += _counter16(M, 5, 'AR', nets('AR', 16), db + db, ['/DD_ARL'] * 2 + ['/DD_ARH'] * 2,
                        'ARINC_L', 'CLK_AR', 'AR (5.1): P = DB, alt çift /DD_ARL, üst çift '
                        '/DD_ARH, CEP = ARINC. Çıkışlar = PCIN.')
    chips += _counter16(M, 9, 'X', nets('X', 16), db + db, ['/DD_XL'] * 2 + ['/DD_XH'] * 2,
                        'XINC_L', 'CLK_X', 'X (5.1): P = DB, /DD_XL, /DD_XH, CEP = XINC.')
    chips += [
        _chip(HC191, 'U313', {
            '/PL': '/RESET_s', '/CE': '/SPCNT', 'D/U': 'SPDN_L', 'CP': 'CLK_SP',
            **pins('D', ['VCC'] * 4), **pins('Q', nets('SP', 4)), 'MAX/MIN': 'SP_MM0',
        }, M, 'SP alt nibble (5.1): /CE = NOT SPCNT (U211), D/U = SPDN (1 = aşağı), D = 1111, '
              '/PL = /RESET_s → F. MAX/MIN → üst /CE NAND\'ı (U501). /RC boş.'),
        _chip(HC191, 'U314', {
            '/PL': '/RESET_s', '/CE': '/SPCNT_HI', 'D/U': 'SPDN_L', 'CP': 'CLK_SP',
            **pins('D', ['VCC'] * 4), **pins('Q', nets('SP', 4, 4)),
        }, M, 'SP üst nibble: /CE = NAND(SPCNT, MAX/MIN_alt) (U501). MAX/MIN ve /RC boş.'),
    ]
    buf = [('U315', nets('PC', 8), nets('AB', 8), '/AB_PC', 'PC alt → AB0–7'),
           ('U316', nets('PC', 8, 8), nets('AB', 8, 8), '/AB_PC', 'PC üst → AB8–15'),
           ('U317', nets('AR', 8), nets('AB', 8), '/AB_AR', 'AR alt → AB0–7'),
           ('U318', nets('AR', 8, 8), nets('AB', 8, 8), '/AB_AR', 'AR üst → AB8–15'),
           ('U319', nets('X', 8), nets('AB', 8), '/AB_X', 'X alt → AB0–7'),
           ('U320', nets('X', 8, 8), nets('AB', 8, 8), '/AB_X', 'X üst → AB8–15'),
           ('U321', nets('SP', 8), nets('AB', 8), '/AB_SP', 'SP → AB0–7'),
           ('U322', ['VCC', 'VCC', 'VCC', 'VCC', 'GND', 'VCC', 'VCC', 'VCC'], nets('AB', 8, 8),
            '/AB_SP', 'EF sabiti → AB8–15 (A girişleri EF = 1110 1111\'e bağlı)')]
    for ref, a, bnets, oe, what in buf:
        chips.append(_chip(HC245, ref, {'DIR': 'VCC', '/OE': oe, **pins('A', a), **pins('B', bnets)},
                           M, f'AB tamponu: {what}. DIR = VCC (A→B), /OE = {oe} (#AS).'))
    return Board(chips=chips, pulls={f'AB{i}': 1 for i in range(16)},
                 notes=['AB: 16× 10k pull-up (boşta FFFF).'])


# ----------------------------------------------------------------------------
# M4: A, IR, F, ALU ve DB tamponları (SISTEM-PLANI 5.1–5.2)
# ----------------------------------------------------------------------------
def m4_data(alu_tables=None):
    M = 'M4'
    lo, hi = alu_tables if alu_tables is not None else default_alu()
    acc, db, aluop = nets('ACC', 8), nets('DB', 8), CW_L[8:13]
    chips = [
        _chip(HC161, 'U401', {
            '/MR': '/RESET_s', 'CP': 'CLK_AFI', '/PE': '/FL', 'CEP': 'GND', 'CET': 'GND',
            'D0': 'Znew', 'D1': 'Cnew', 'D2': 'Nnew', 'D3': 'Vnew',
            'Q0': 'Z', 'Q1': 'C', 'Q2': 'N', 'Q3': 'V',
        }, M, 'F (5.1): 4-bit register olarak 161, /PE = NOT FL (U211), CEP = CET = 0, '
              '/MR = /RESET_s → 0000. Q0..3 = Z C N V (uROM A12–15). TC boş.'),
        _chip(HC377, 'U402', {'/E': '/DD_A', 'CP': 'CLK_AFI', **pins('D', nets('R', 8)),
                              **pins('Q', acc)},
              M, 'A (5.1): D = R, /E = /DD_A. Reset yok (açılışta belirsiz).'),
        _chip(HC377, 'U403', {'/E': '/DD_IR', 'CP': 'CLK_AFI', **pins('D', db),
                              **pins('Q', nets('IR', 8))},
              M, 'IR (5.1): D = DB, /E = /DD_IR. Reset yok (0. adım her IR için FETCH).'),
        _chip(HC245, 'U404', {'DIR': 'VCC', '/OE': '/OE_A', **pins('A', acc), **pins('B', db)},
              M, 'A → DB (#DS Y2).'),
        _chip(HC245, 'U405', {'DIR': 'VCC', '/OE': '/OE_PCL', **pins('A', nets('PC', 8)),
                              **pins('B', db)}, M, 'PCL → DB (#DS Y3).'),
        _chip(HC245, 'U406', {'DIR': 'VCC', '/OE': '/OE_PCH', **pins('A', nets('PC', 8, 8)),
                              **pins('B', db)}, M, 'PCH → DB (#DS Y4).'),
        _chip(SST39SF010, 'U407', {
            **pins('A', acc[0:4]), **pins('A', db[0:4], 4), 'A8': 'C', 'A9': 'ACC4',
            **pins('A', aluop, 10), 'A15': 'ACC7', 'A16': 'GND',
            '/CE': 'GND', '/OE': 'GND', '/WE': 'VCC',
            **pins('DQ', nets('R', 4)), 'DQ4': 'c4', 'DQ5': 'Zlo', 'DQ6': 'Clo',
        }, M, 'ALU-L (5.2): A0–3 = A[3:0], A4–7 = DB[3:0], A8 = C, A9 = A4, A10–14 = ALUOP, '
              'A15 = A7, A16 = tablo jumper\'ı (GND). D0–3 = R0–3, D4 = c4, D5 = Zlo, '
              'D6 = Clo, D7 boş. Hep etkin. -70.', data=lo, speed=70),
        _chip(SST39SF010, 'U408', {
            **pins('A', acc[4:8]), **pins('A', db[4:8], 4), 'A8': 'c4', 'A9': 'Zlo', 'A10': 'Z',
            **pins('A', aluop, 11), 'A16': 'GND',
            '/CE': 'GND', '/OE': 'GND', '/WE': 'VCC',
            **pins('DQ', nets('R', 4, 4)), 'DQ4': 'Znew', 'DQ5': 'Chi', 'DQ6': 'Nnew',
            'DQ7': 'Vnew',
        }, M, 'ALU-H (5.2): A0–3 = A[7:4], A4–7 = DB[7:4], A8 = c4, A9 = Zlo, A10 = Z, '
              'A11–15 = ALUOP, A16 = GND. D0–3 = R4–7, D4 = Z, D5 = Chi, D6 = N, D7 = V. '
              '-70.', data=hi, speed=70),
    ]
    return Board(chips=chips, pulls={f'DB{i}': 0 for i in range(8)},
                 memories={'ALU_L': chips[6], 'ALU_H': chips[7]},
                 notes=['DB: 8× 10k pull-down (boşta 00).'])


# ----------------------------------------------------------------------------
# CPU yardımcı kapıları (SISTEM-PLANI 1, 15.1; ISA-v0-sentez 8.1 kapı dağılımı)
# ----------------------------------------------------------------------------
def aux_gates():
    M = 'AUX'
    chips = [
        _chip(HC00, 'U501', {
            '1A': 'SPCNT_L', '1B': 'SP_MM0', '1Y': '/SPCNT_HI',
            '2A': 'AB15', '2B': '/FPAGE', '2Y': '/RAM_CE',
            '3A': 'MEMW_L', '3B': 'WSTB', '3Y': '/MWR',
            **_unused_gates((4,)),
        }, M, 'SP üst /CE = NAND(SPCNT, MAX/MIN_alt) (5.1); RAM /CE = NAND(A15, /FPAGE) '
              '(7.2); /MWR = NAND(MEMW_L, WSTB) (7.2). 4. kapı boş.'),
        _chip(HC08, 'U502', {
            '1A': '/MRD', '1B': '/ARD_RD', '1Y': '/RD',
            '2A': '/MWR', '2B': '/ARD_WR', '2Y': '/WR',
            '3A': '/MRD', '3B': '/MEMW', '3Y': '/ACCESS',
            **_unused_gates((4,)),
        }, M, '/RD = AND(/MRD, /ARD_RD), /WR = AND(/MWR, /ARD_WR) (2). 3. kapı /ACCESS = '
              'AND(/MRD, /MEMW): bu çevrim belleği okuyor ya da yazıyor (breakpoint, 10). '
              '4. boş.'),
        _chip(HC32, 'U503', {
            '1A': 'Clo', '1B': 'Chi', '1Y': 'Cnew',
            '2A': '/IOSEL', '2B': '/MEMW', '2Y': '/LED_E',
            '3A': '/WR', '3B': '/VRAMSEL', '3Y': '/VRAM_WE',
            '4A': 'BRQ_s', '4B': 'STOP_G', '4Y': 'STOP',
        }, M, 'C = OR(Clo, Chi) (5.2); /LED_E = OR(/IOSEL, /MEMW) (7.2); VRAM /WE = '
              'OR(/WR, /VRAMSEL) (7.2; VRAM M6\'da, burada taklit X1); STOP\'un son OR\'u '
              'BRQ_s | (…) (3.3).'),
    ]
    b = Board(chips=chips, pulls={'/ARD_RD': 1, '/ARD_WR': 1, '/BUSREQ': 1})
    b.notes.append('Planda yardımcı 74HC00 ×2. 138\'li WAIT çözümüyle (DOGRULAMA 2.5) '
                   'NAND(MEMW_L, /VWR_s) kapısı kalktı ve Johnson 3 NAND + 1 OR oldu; '
                   '12 NAND\'ın 7\'si kullanılıyor (M1 U103: 4, U501: 3). 2. yardımcı 74HC00 '
                   'gereksiz, netlist\'te yok.')
    b.notes.append('/ARD_RD, /ARD_WR, /BUSREQ: Arduino takılı değilken 10k pull-up. /BUSREQ '
                   'açık-drain (Arduino yalnız 0 sürer ya da bırakır).')
    return b


# ----------------------------------------------------------------------------
# M5: bellek ve I/O (SISTEM-PLANI 7)
# ----------------------------------------------------------------------------
def m5_memory(program=b'', rom_speed=90, ram_data=None):
    M = 'M5'
    ab, db = nets('AB', 16), nets('DB', 8)
    image = bytes(program[:0x8000])
    chips = [
        _chip(SST39SF010, 'U601', {
            **pins('A', ab[:15]), 'A15': 'GND', 'A16': 'GND',
            '/CE': 'AB15', '/OE': '/RD', '/WE': 'VCC', **pins('DQ', db),
        }, M, f'Program ROM (7.1): A0–14 = AB, A15/A16 = bank jumper\'ları (GND: bank 0), '
              f'/CE = A15 (doğrudan kablo), /OE = /RD, /WE = VCC. -{rom_speed} '
              f'(DOGRULAMA 2b: -90 eski stok program ROM\'una).', data=image, speed=rom_speed),
        _chip(CY62256, 'U602', {
            **pins('A', ab[:15]), '/CE': '/RAM_CE', '/OE': '/RD', '/WE': '/WR', **pins('IO', db),
        }, M, 'RAM CY62256-70 (7.1): 8000–EFFF. /CE = NAND(A15, /FPAGE) (U501), '
              '/OE = /RD, /WE = /WR.', data=ram_data),
        _chip(HC20, 'U603', {
            '1A': 'AB15', '1B': 'AB14', '1C': 'AB13', '1D': 'AB12', '1Y': '/FPAGE',
            **_unused_gates((2,), '4'),
        }, M, '/FPAGE = NAND4(A15..A12) (7.2). 2. kapı boş (girişleri GND).'),
        _chip(HC138, 'U604', {
            'A0': 'AB0', 'A1': 'AB1', 'A2': 'AB2', 'E3': 'VCC', '/E1': '/IOSEL', '/E2': '/RD',
            '/Y0': '/KBD_RD', '/Y1': '/STAT_RD',
        }, M, '#IOR (7.2): A0..A2, G1 = VCC (ISA-v0-sentez 6.1), /G2A = /IOSEL, /G2B = /RD. '
              'Y0 /KBD_RD (F800), Y1 /STAT_RD (F801), Y2–Y7 ayrılmış (boş).'),
        _chip(HC377, 'U605', {'/E': '/LED_E', 'CP': 'CLK_IO', **pins('D', db),
                              **pins('Q', nets('LED', 8))},
              M, 'LED portu (7.3): /E = OR(/IOSEL, /MEMW) commit\'te örneklenir, CP = CLK '
                 '(LED dalı). F800–FFFF\'e her yazma buraya.'),
        _chip(HC245, 'U606', {
            'DIR': 'VCC', '/OE': '/STAT_RD',
            **pins('A', nets('DIP', 6)), 'A6': 'VWR_s', 'A7': 'KRDY', **pins('B', db),
        }, M, 'KSTAT (7.3): b7 = KRDY, b6 = VWR_s, b5..b0 = DIP SW5..SW0 → DB, '
              '/OE = /STAT_RD. DIP: anahtar + pull-up/down (burada test tezgâhı girişi).'),
    ]
    return Board(chips=chips, inputs={f'DIP{i}': 0 for i in range(6)},
                 memories={'ROM': chips[0], 'RAM': chips[1]})


# ----------------------------------------------------------------------------
# Test tezgâhı taklitleri: M6 (VRAM) ve M7 (klavye okuma tamponu)
# ----------------------------------------------------------------------------
def stubs(vram_data=None, vga=False, kbd=False):
    M = 'TB'
    chips = [] if vga else [
        _chip(CY62256, 'X1', {
            **pins('A', nets('AB', 11)), **pins('A', ['GND'] * 4, 11),
            '/CE': 'GND', '/OE': 'VCC', '/WE': '/VRAM_WE', **pins('IO', nets('DB', 8)),
        }, M, 'VRAM taklidi (M6 yok): yalnız yazılır. A0–10 = AB0–10, /WE = '
              'OR(/WR, /VRAMSEL) (U503), /OE = VCC. Gerçekte veri DB → 74HC245 '
              '(/OE = /BUFEN) üzerinden, adres 3× 74HC157 üzerinden gelir; burada '
              'doğrudan DB/AB.', data=vram_data),
    ]
    chips += [] if kbd else [
        _chip(HC540, 'X2', {
            '/OE1': '/KBD_RD', '/OE2': 'GND', **pins('A', nets('KSR', 8)),
            **pins('/Y', nets('DB', 8)),
        }, M, 'Klavye okuma tamponu taklidi (M7\'nin 74HC540\'ı, /OE1 = /KBD_RD): '
              'KSR0..7 = kaydırma registerının terslenmiş veri bitleri (test tezgâhı; '
              'boşken 00 → DB\'de FF, bus.py ile aynı). KRDY de test tezgâhından; '
              'okuma sonrası temizleme (KCLR) test tezgâhında modellenir.'),
    ]
    return Board(chips=chips,
                 inputs={**({} if vga else {'VWR_s': 1}),
                         **({} if kbd else {'KRDY': 0, **{f'KSR{i}': 0 for i in range(8)}})},
                 memories={} if vga else {'VRAM': chips[0]},
                 notes=['VWR_s M1\'deki U111\'de VWR\'den (M6) senkronlanıyor (vga=\'netlist\').'
                        if vga else
                        'VWR_s gerçekte M1\'deki 2. 74HC175\'te VWR\'den (M6) senkronlanır; '
                        'burada test tezgâhı doğrudan VWR_s\'i sürer (varsayılan 1 = pencere '
                        'açık, NO-VGA jumper\'ı gibi).'])

# ----------------------------------------------------------------------------
# M6: VGA zamanlaması (SISTEM-PLANI 8.1–8.2). Abdurrahman/hafta5/m6_uret.py'den taşındı.
# ----------------------------------------------------------------------------
def m6_vga(dclk_ext=False, osc_half=20, vram_data=None, font=None, timing_only=False):
    """M6 VGA (SISTEM-PLANI 8): 19 entegre.
    U701–U711 zamanlama (8.1–8.2), U712–U719 karakter hattı ve çıkış katı (8.3–8.5).
    timing_only: yalnız U701–U711 (hafta5/m6_uret.py ve gecikme analizi için).
    dclk_ext: ÷2 FF'si boşta, DCLK dışarıdan (en kötü gecikme analizinde).
    font: font ROM'u imajı (varsayılan vga.default_font(): font8x8_basic). vram_data: VRAM içeriği.
    Çıkışlar: VIDEO (= AND(QH, BLANK_n); R, G, B buna bağlı), /HSYNC, /VSYNC; CPU'ya VWR."""
    M = 'M6'
    gnd4 = {f'D{i}': 'GND' for i in range(4)}
    ff1 = ({'1CP': 'GND', '1D': 'FF1_QN', '1Q': 'FF1_Q', '/1Q': 'FF1_QN'} if dclk_ext else
           {'1CP': 'OSC25', '1D': '/DCLK', '1Q': 'DCLK', '/1Q': '/DCLK'})
    rom = _chip(SST39SF010, 'U710', {
        **{f'A{i}': f'H{i}' for i in range(6)}, **{f'A{6 + i}': f'V{i}' for i in range(10)},
        'A16': 'SLOW', '/CE': 'GND', '/OE': 'GND', '/WE': 'VCC',
        'DQ0': 'R_HSYNC_n', 'DQ1': 'R_VSYNC_n', 'DQ2': 'R_BLANK_n', 'DQ3': 'R_BUFEN_n',
        'DQ4': '/HEND', 'DQ5': '/VEND', 'DQ6': 'R_VMUX', 'DQ7': 'R_VWR',
    }, M, "Zamanlama ROM'u (8.2): A0–5 = H, A6–15 = V, A16 = SLOW. İçerik ta8.vga.timing_rom().",
        data=bytes(vga_tables.timing_rom()))
    chips = [
        _chip(HC74, 'U701', {
            '/1RD': 'VCC', '/1SD': 'VCC', **ff1,
            '/2RD': 'VCC', '/2SD': 'VCC', '2CP': 'DCLK', '2D': 'LD_D', '2Q': 'CCLK', '/2Q': 'LD',
        }, M, "FF1: 25 MHz ÷ 2 → DCLK 12.5 MHz (8.1). FF2: LD flip-flop'u, D = NAND4(Q2, Q1, Q0, 1); "
              'LD = /Q yalnız noktanın 0. periyodunda 1, CCLK = Q = /LD.'),
        _chip(HC163, 'U702', {'/MR': 'VCC', 'CP': 'DCLK', **gnd4, 'CEP': 'VCC', 'CET': 'VCC',
                              '/PE': 'VCC', 'Q0': 'DOT0', 'Q1': 'DOT1', 'Q2': 'DOT2', 'Q3': 'DOT3'},
              M, 'Nokta sayacı (8.1): DCLK ile sayar; karakter = 8 nokta (Q0–Q2, mod 8). Q3 kullanılmaz.'),
        _chip(HC20, 'U703', {'1A': 'DOT2', '1B': 'DOT1', '1C': 'DOT0', '1D': 'VCC', '1Y': 'LD_D',
                             '2A': 'GND', '2B': 'GND', '2C': 'GND', '2D': 'GND'},
              M, "LD_D = NAND4(DOT2, DOT1, DOT0, 1): nokta 7'de 0. 2. kapı boş."),
        _chip(HC163, 'U704', {'/MR': '/HEND', 'CP': 'CCLK', **gnd4, 'CEP': 'VCC', 'CET': 'VCC',
                              '/PE': 'VCC', 'Q0': 'H0', 'Q1': 'H1', 'Q2': 'H2', 'Q3': 'H3', 'TC': 'H_TC'},
              M, "HCHAR alt 4 bit (8.2). /MR senkron temizleme = /HEND (ROM D4): H = 49'dan sonra 0."),
        _chip(HC163, 'U705', {'/MR': '/HEND', 'CP': 'CCLK', **gnd4, 'CEP': 'VCC', 'CET': 'H_TC',
                              '/PE': 'VCC', 'Q0': 'H4', 'Q1': 'H5', 'Q2': 'H6', 'Q3': 'H7'},
              M, 'HCHAR üst 2 bit (H4, H5); Q2, Q3 kullanılmaz.'),
        _chip(HC04, 'U706', {'1A': '/HEND', '1Y': 'HEND', **{f'{u}A': 'GND' for u in range(2, 7)}},
              M, 'HEND = NOT /HEND: VLINE satır sonunda bir artar. 2–6. kapı boş.'),
        _chip(HC163, 'U707', {'/MR': '/VEND', 'CP': 'CCLK', **gnd4, 'CEP': 'HEND', 'CET': 'HEND',
                              '/PE': 'VCC', 'Q0': 'V0', 'Q1': 'V1', 'Q2': 'V2', 'Q3': 'V3', 'TC': 'V_TC1'},
              M, 'VLINE bit 0–3 (8.2): yalnız HEND = 1 iken (satır sonu) sayar. /MR = /VEND (ROM D5).'),
        _chip(HC163, 'U708', {'/MR': '/VEND', 'CP': 'CCLK', **gnd4, 'CEP': 'HEND', 'CET': 'V_TC1',
                              '/PE': 'VCC', 'Q0': 'V4', 'Q1': 'V5', 'Q2': 'V6', 'Q3': 'V7', 'TC': 'V_TC2'},
              M, 'VLINE bit 4–7.'),
        _chip(HC163, 'U709', {'/MR': '/VEND', 'CP': 'CCLK', **gnd4, 'CEP': 'HEND', 'CET': 'V_TC2',
                              '/PE': 'VCC', 'Q0': 'V8', 'Q1': 'V9', 'Q2': 'V10', 'Q3': 'V11'},
              M, 'VLINE bit 8–9; Q2, Q3 kullanılmaz.'),
        rom,
        _chip(HC377, 'U711', {'/E': 'CCLK', 'CP': 'DCLK',
                              **{f'D{i}': n for i, n in enumerate(['R_HSYNC_n', 'R_VSYNC_n', 'R_BLANK_n',
                                                                   'R_BUFEN_n', '/HEND', '/VEND', 'R_VMUX',
                                                                   'R_VWR'])},
                              'Q0': '/HSYNC', 'Q1': '/VSYNC', 'Q2': 'BLANK_n', 'Q3': '/BUFEN',
                              'Q4': 'T1_HEND_n', 'Q5': 'T1_VEND_n', 'Q6': 'VMUX', 'Q7': 'VWR'},
              M, 'T1 registerı (8.2): /E = /LD = CCLK, CP = DCLK; ROM çıkışlarını karakter sınırında '
                 'yakalar, böylece sync/blank kayan glyph ile aynı hizada çıkar (8.3). '
                 'Q7 = VWR → M1 U111 senkronlayıcısı → VWR_s.'),
    ]
    b = Board(chips=chips, inputs={'SLOW': 0}, memories={'VGA_ROM': rom})
    if not dclk_ext:
        b.clocks['OSC25'] = osc_half
    if timing_only:
        b.notes.append('M6 yalnız zamanlama (U701–U711).')
        return b
    # --- karakter hattı (8.3) ve CPU ile paylaşım (8.5)
    video = [f'H{i}' for i in range(6)] + [f'V{i}' for i in range(4, 9)]      # {V8..V4, H5..H0}
    cpu_a = nets('AB', 11)
    for k, ref in enumerate(('U712', 'U713', 'U714')):
        pm = {'S': 'VMUX', '/E': 'GND'}
        for u in range(4):
            bit = 4 * k + u
            if bit < 11:
                pm.update({f'{u + 1}I0': video[bit], f'{u + 1}I1': cpu_a[bit], f'{u + 1}Y': f'VA{bit}'})
            else:
                pm.update({f'{u + 1}I0': 'GND', f'{u + 1}I1': 'GND'})
        lo, hi = 4 * k, min(4 * k + 3, 10)
        b.chips.append(_chip(HC157, ref, pm, M,
                             f'VRAM adres seçimi (8.3, 8.5), bit {lo}–{hi}: S = VMUX; 0 → görüntü '
                             f'{{V8..V4, H5..H0}}, 1 → CPU AB0–10 (pencere). /E = GND.'
                             + (' 4. birim boş, girişleri GND.' if k == 2 else '')))
    vram = _chip(CY62256, 'U715', {
        **pins('A', nets('VA', 11)), **pins('A', ['GND'] * 4, 11),
        '/CE': 'GND', '/OE': 'VMUX', '/WE': '/VRAM_WE', **pins('IO', nets('VD', 8)),
    }, M, 'VRAM (8.3, 8.5): 2 KB kullanılır (A11–14 = GND). /OE = VMUX: görüntü sırasında okunur, '
          'pencerede çıkışı kapalı. /WE = /VRAM_WE = OR(/WR, /VRAMSEL) (U503); CPU yalnız VWR '
          'penceresinde yazabilir (WAIT). IO = VD0–7 → font ROM\'u A3–10 ve U716 B tarafı.',
        data=vram_data)
    font_rom = _chip(SST39SF010, 'U717', {
        'A0': 'V1', 'A1': 'V2', 'A2': 'V3', **pins('A', nets('VD', 8), 3),
        **pins('A', ['GND'] * 6, 11), '/CE': 'GND', '/OE': 'GND', '/WE': 'VCC',
        **pins('DQ', nets('FD', 8)),
    }, M, 'Font ROM\'u (8.3): A0–2 = V3..V1 (font satırı, her satır iki kez), A3–10 = karakter '
          'kodu (VD), A11–16 = font bankası jumper\'ları (burada GND, bank 0). Bit 7 en soldaki nokta.',
        data=bytes(font if font is not None else vga_tables.default_font()))
    b.chips += [
        vram,
        _chip(HC245, 'U716', {'DIR': 'VCC', '/OE': '/BUFEN', **pins('A', nets('DB', 8)),
                              **pins('B', nets('VD', 8))},
              M, 'DB → VRAM tamponu (8.5): DIR = VCC (A → B), /OE = /BUFEN (T1 Q3); yalnız '
                 'VMUX penceresinin içinde açık, VRAM çıkışıyla en az 6 µs arayla.'),
        font_rom,
        _chip(HC166, 'U718', {'DS': 'GND', **pins('D', nets('FD', 8)), '/CE': 'GND', 'CP': 'DCLK',
                              '/MR': 'VCC', '/PE': 'CCLK', 'Q7': 'QH'},
              M, 'Glyph kaydırma registerı (8.3): /PE = CCLK (= /LD), T1 ile aynı DCLK kenarında '
                 'glyph\'i yükler; sonra 8 nokta D7 (sol) önce olmak üzere QH\'den çıkar. DS = GND.'),
        _chip(HC08, 'U719', {'1A': 'QH', '1B': 'BLANK_n', '1Y': 'VIDEO', **_unused_gates((2, 3, 4))},
              M, 'Çıkış katı (8.4): VIDEO = AND(QH, BLANK_n) → renk jumper\'ı → 470 Ω → R, G, B '
                 '(~0.69 V). /HSYNC, /VSYNC 100 Ω ile DE-15\'e. 2–4. kapı boş.'),
    ]
    b.memories.update({'VRAM': vram, 'FONT': font_rom})
    # VD yüzmesin: VMUX penceresinde /BUFEN kapalıyken ne VRAM (/OE = VMUX = 1) ne U716 sürer;
    # font ROM'unun A3–10 girişleri boşta kalırdı (çip seviyesi simülasyon bulgusu, 19 Kasım).
    b.pulls.update({f'VD{i}': 0 for i in range(8)})
    b.notes.append('M6 BULGU (19 Kasım): VD0–7 pencerede /BUFEN kapalıyken yüzüyordu (font ROM\'u '
                   'girişleri boşta); 10k pull-down SIP dizisi eklendi (planda yok).')
    b.notes.append('M6: SLOW test tezgâhından (gerçekte saat seçici). R/G/B dirençleri, renk '
                   'jumper\'ı ve DE-15 netlist dışında (pasif).')
    return b


# ----------------------------------------------------------------------------
# M7: PS/2 klavye alıcısı (SISTEM-PLANI 9)
# ----------------------------------------------------------------------------
def m7_ps2():
    """PS/2 alıcısı: 6 entegre (U801–U806) + 2N7000, 2× 1N4148, RC zaman aşımı.

    KCLK, KDATA: mini-DIN-6 (1 veri, 3 GND, 4 +5 V, 5 saat), 4.7k pull-up, açık akaç.
    Klavye çerçevesi: start (0), 8 veri (LSB önce), tek eşlik, stop (1); veri saat yüksekken
    değişir, düşen kenardan önce ve yükselen kenardan sonra ≥ 5 µs kararlı.
    Kaydırma KCLK'nın YÜKSELEN kenarında (plan 9): zaman aşımı boşta etkin olduğu için düşen
    kenarda kaydırılsaydı her çerçevenin start biti silinirdi; yükselende önceki düşük yarım
    periyot (~40 µs) zaman aşımını bırakmaya yeter.
    """
    M = 'M7'
    ks = [f'KS{i}' for i in range(10)]
    chips = [
        _chip(HC14, 'U801', {
            '1A': 'KCLK', '1Y': '/KCLK_s', '2A': '/KCLK_s', '2Y': 'KCLK_s',
            '3A': 'KDATA', '3Y': '/KDATA', '4A': '/KBD_RD', '4Y': 'KBD_RD',
            '5A': 'KTO_RC', '5Y': '/TIMEOUT', '6A': 'GND',
        }, M, 'Hat alıcıları (9): KCLK iki kez terslenir (KCLK_s, 164 saati: yükselen kenar), '
              'KDATA bir kez (/KDATA: start biti 1 olarak girer). KBD_RD = NOT /KBD_RD (KCLR D). '
              '5. birim RC zaman aşımının eşik dedektörü: /TIMEOUT. 6. birim boş.'),
        _chip(HC164, 'U802', {'DSA': '/KDATA', 'DSB': 'VCC', 'CP': 'KCLK_s', '/MR': '/CLR164',
                              **pins('Q', ks[:8])},
              M, 'SR1 (9): KCLK_s ile kaydırır. Çerçeve sonunda KS0 = /stop, KS1 = /eşlik, '
                 'KS2..KS7 = /D7../D2.'),
        _chip(HC164, 'U803', {'DSA': 'KS7', 'DSB': 'VCC', 'CP': 'KCLK_s', '/MR': '/CLR164',
                              'Q0': 'KS8', 'Q1': 'KS9', 'Q2': 'KRDY'},
              M, 'SR2: KS8 = /D1, KS9 = /D0; 11. kenarda start işaretçisi Q2\'ye gelir → KRDY '
                 '(KSTAT b7, U606). Q3–Q7 boş.'),
        _chip(HC540, 'U804', {'/OE1': '/KBD_RD', '/OE2': 'GND',
                              **{f'A{i}': ks[9 - i] for i in range(8)}, **pins('/Y', nets('DB', 8))},
              M, 'Okuma tamponu (9): F800 okunurken (/KBD_RD) terslenmiş veri bitlerini DB\'ye '
                 'gerçek değerleriyle koyar: A0 = KS9 (/D0) … A7 = KS2 (/D7). Boş SR → FF.'),
        _chip(HC74, 'U805', {
            '/1RD': '/RESET_s', '/1SD': 'VCC', '1CP': 'CLK_IO', '1D': 'KCLR_D', '1Q': 'KCLR',
            '/1Q': '/KCLR', '/2RD': 'VCC', '/2SD': 'VCC', '2CP': 'GND', '2D': 'GND',
        }, M, 'KCLR flip-flop\'u (9): D = AND(KBD_RD, KRDY), CP = CLK_IO (LED + BRK dalı, 3.5). '
              'F800\'ün okunduğu çevrimin commit\'inde 1 olur, bir çevrim sonra 0: SR\'yi temizler. '
              'FF2 boş.'),
        _chip(HC08, 'U806', {
            '1A': 'KBD_RD', '1B': 'KRDY', '1Y': 'KCLR_D',
            '2A': '/RESET_s', '2B': '/KCLR', '2Y': 'KCLR_RST',
            '3A': 'KCLR_RST', '3B': '/TIMEOUT', '3Y': '/CLR164',
            '4A': 'GND', '4B': 'GND',
        }, M, 'KCLR D ve SR temizleme (9): /CLR164 = AND(/RESET_s, /KCLR, /TIMEOUT), iki kapı. '
              '4. kapı boş.'),
        _chip(D1N4148, 'D801', {'A': 'KRDY', 'K': 'KINH'}, M,
              'Susturma diyot-VEYA\'sı (9): KRDY → KINH.'),
        _chip(D1N4148, 'D802', {'A': 'KCLR', 'K': 'KINH'}, M,
              'Susturma diyot-VEYA\'sı: KCLR → KINH (temizleme bitene kadar susturma sürer).'),
        _chip(Q2N7000, 'Q801', {'G': 'KINH', 'D': 'KCLK'}, M,
              'Susturma (9): KINH = 1 iken KCLK\'ı 0\'a çeker; klavye bekler, byte kaybolmaz. '
              'KINH\'de 100k pull-down (gate).'),
        _chip(RCTimeout, 'RC801', {'IN': 'KCLK', 'OUT': 'KTO_RC'}, M,
              'Zaman aşımı (9): 22k / 10 nF, 3. 1N4148 ile KCLK düşükken boşalır. KCLK ~190 µs '
              'kesintisiz yüksek kalırsa (yarım çerçeve, ya da boşta) U801/5 → /TIMEOUT = 0 → SR '
              'temizlenir. Susturmada KCLK düşük tutulduğu için hazır byte korunur.'),
    ]
    return Board(chips=chips, pulls={'KCLK': 1, 'KDATA': 1, 'KINH': 0},
                 notes=['M7: KCLK/KDATA 4.7k pull-up (konnektör), KINH 100k pull-down. Klavye test '
                        'tezgâhından (ta8.hw.ps2.Keyboard): açık akaç, ~12.5 kHz.'])


MODULES = {'M1': m1_clock, 'M2': m2_control, 'M3': m3_address, 'M4': m4_data,
           'AUX': aux_gates, 'M5': m5_memory, 'M6': m6_vga, 'M7': m7_ps2, 'TB': stubs}


def build(sim=None, program=b'', urom=None, alu_tables=None, rom_speed=90, bank=0,
          mclk_half=125, ram_data=None, vram_data=None, wait_fix=True, vga='taklit',
          kbd='taklit', clk='taklit', alt_half=None, r555=None, panel=None):
    """Bütün CPU kartını kurar. `sim` verilirse çipler, pull'lar, tie'lar ve girişlerin
    varsayılan değerleri ona eklenir (saat eklenmez). Board döndürür.
    vga: 'taklit' (VWR_s test tezgâhından) ya da 'netlist' (M6 + VWR senkronu).
    kbd: 'taklit' (KRDY, KSR ve X2 test tezgâhından) ya da 'netlist' (M7; klavye KCLK/KDATA).
    clk: 'taklit' (MCLK, /RESET, GO_BTN test tezgâhından) ya da 'netlist' (M1'in 74HC153 saat
         seçicisi, NE555, 74HC14; test tezgâhı OSC4'ü sürer, reset RST_RC, GO GO_RC ile).
         alt_half: 6/8 MHz soketindeki osilatörün yarım periyodu (None: soket boş).
         r555: (R1, R2, C) 555 elemanları.
    panel: None (MANUAL paneli yok, MANUAL = 0) ya da {'word': 24 bit kontrol kelimesi,
         'db': 8 bit veri yolu anahtarları}: MANUAL anahtarı ve panelin dirençleri devrede."""
    for name, v in (('vga', vga), ('kbd', kbd), ('clk', clk)):
        if v not in ('taklit', 'netlist'):
            raise ValueError(f"{name} = 'taklit' | 'netlist', verilen: {v!r}")
    net = vga == 'netlist'
    knet = kbd == 'netlist'
    board = Board.merge([
        m1_clock(mclk_half, wait_fix, vga=net, clk=clk == 'netlist', alt_half=alt_half,
                 r555=r555),
        m2_control(urom, bank, panel),
        m3_address(),
        m4_data(alu_tables),
        aux_gates(),
        m5_memory(program, rom_speed, ram_data),
        *([m6_vga(vram_data=vram_data)] if net else []),
        *([m7_ps2()] if knet else []),
        stubs(vram_data, vga=net, kbd=knet),
    ])
    if panel is not None:
        db = panel.get('db', 0)
        for i in range(8):                      # DB DIP: kapalı anahtar 2.2k ile VCC'ye,
            if (db >> i) & 1:                   # DB'nin 10k pull-down'ını yener
                board.pulls[f'DB{i}'] = 1
        board.notes.append(f'MANUAL paneli DB anahtarları: ${db:02X} (kapalı anahtar 2.2k VCC; '
                           'açık: 10k pull-down). Sürücü varsa (DSRC) anahtarlar etkisiz.')
    if wait_fix:
        board.notes.extend(f'PLAN DÜZELTMESİ: {f}' for f in PLAN_FIXES)
    if sim is not None:
        board.attach(sim)
    return board

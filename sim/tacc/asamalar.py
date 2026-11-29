"""Derleyicinin aşamalarını tek tek gösterir (anlatım ve hata ayıklama için).

    py -3 -m tacc prog.c -o build/prog.asm --asamalar

Sıra, derleyicinin kendi sırasıdır (driver.compile_c):
    1. Sözcük ayırıcı (lexer) ve ön işlemci: metin -> token'lar, #include/#define
    2. Ayrıştırıcı (parser): token'lar -> sözdizimi ağacı (AST)
    3. Anlam denetimi (sema): tipler, adlar, örtük dönüşümler, bellek yerleri
    4. Kod üretimi (codegen): ağaç -> TA-8 assembly
    5. Assembler: assembly -> makine kodu (adres ve byte'lar)
Yalnız kaynak dosyanın kendisi gösterilir; #include edilen dosyalar (hw.h) ve
crt0/runtime atlanır.
"""

from ta8 import asm

from . import nodes as N
from .codegen import CodeGen
from .lexer import tokenize
from .parser import parse
from .preproc import preprocess
from .sema import analyze

KIND = {'id': 'ad', 'kw': 'anahtar', 'num': 'sayı', 'chr': 'karakter', 'str': 'metin', 'op': 'işaret'}

# Ağaçta düğüm adlarının Türkçesi
NODE_TR = {
    'Program': 'Program', 'FuncDef': 'Fonksiyon', 'FuncDecl': 'Fonksiyon bildirimi',
    'VarDecl': 'Değişken', 'InitList': 'Başlangıç listesi', 'Block': 'Blok',
    'DeclStmt': 'Bildirim', 'ExprStmt': 'İfade', 'If': 'if', 'While': 'while',
    'DoWhile': 'do-while', 'For': 'for', 'Switch': 'switch', 'Case': 'case',
    'Default': 'default', 'Break': 'break', 'Continue': 'continue', 'Return': 'return',
    'Empty': 'boş deyim', 'Num': 'Sayı', 'Const': 'Sabit', 'Str': 'Metin', 'Ident': 'Ad',
    'Unary': 'Tekli', 'Deref': 'İçeriği (*)', 'AddrOf': 'Adresi (&)', 'Binary': 'İşlem',
    'Logical': 'Mantık', 'Assign': 'Atama (=)', 'CompoundAssign': 'Bileşik atama',
    'IncDec': 'Artır/azalt', 'LvRead': 'hedefin değeri', 'Cond': 'Koşul (?:)',
    'Comma': 'Virgül', 'Call': 'Çağrı', 'Index': 'Dizi elemanı ([])', 'Cast': 'Dönüşüm',
    'SizeofType': 'sizeof', 'SizeofExpr': 'sizeof',
}

# Ağaçta satır üstünde yazılan (alt düğüm olmayan) alanlar
INLINE = ('op', 'name', 'value', 'data', 'prefix')
SKIP = ('sym', 'label', 'storage', 'cases', 'default', 'exact', 'unsigned', 'decimal',
        'implicit', 'ctype', 'to', 'params')


def _tok_text(t):
    if t.kind == 'num':
        return t.text or str(t.value[0])
    return t.text or str(t.value)


def _by_line(toks, filename):
    lines = {}
    for t in toks:
        if t.kind != 'eof' and t.file == filename:
            lines.setdefault(t.line, []).append(t)
    return lines


def tokens_section(source, filename, pp_toks):
    out = []
    raw = _by_line(tokenize(source, filename), filename)
    pp = _by_line(pp_toks, filename)
    src_lines = source.splitlines()
    n_inc = sum(1 for t in pp_toks if t.kind != 'eof' and t.file != filename)
    for no in sorted(raw):
        toks = raw[no]
        out.append(f'{no:4} | {src_lines[no - 1].rstrip()}')
        if toks[0].is_op('#'):
            out.append('       ön işlemci yönergesi (derleyiciye token olarak gitmez)')
            continue
        out.append('       ' + '  '.join(f'[{_tok_text(t)}:{KIND[t.kind]}]' for t in toks))
        after = pp.get(no, [])
        if [_tok_text(t) for t in after] != [_tok_text(t) for t in toks]:
            out.append('       makrodan sonra: ' + ' '.join(_tok_text(t) for t in after))
    total = sum(len(v) for v in pp.values())
    out.append('')
    out.append(f'Toplam: bu dosyadan {total} token; #include edilen dosyalardan {n_inc} token.')
    return out


def _value(v):
    if isinstance(v, bytes):
        return '"' + v.decode('latin-1').encode('unicode_escape').decode('ascii') + '"'
    if isinstance(v, tuple):            # Num: (değer, işaretsiz, onluk)
        return str(v[0]) if v[2] else f'0x{v[0]:X}'
    return str(v)


def tree(node, typed=False, depth=0, label=None, filename=None):
    """Düğümü girintili satırlar olarak döndürür."""
    out = []
    pad = '  ' * depth
    head = f'{label}: ' if label else ''
    if isinstance(node, list):
        for x in node:
            out += tree(x, typed, depth, label, filename)
        return out
    if not isinstance(node, N.Node):
        return [f'{pad}{head}{_value(node)}']
    name = type(node).__name__
    parts = [NODE_TR.get(name, name)]
    for f in INLINE:
        if f in node._fields and getattr(node, f) is not None and not isinstance(getattr(node, f), N.Node):
            v = getattr(node, f)
            if f == 'prefix':
                parts.append('önek' if v else 'sonek')
            elif isinstance(node, N.Num) and f == 'value':
                parts.append(_value((v, node.unsigned, node.decimal)))
            elif isinstance(node, N.Const) and node.type is not None and node.type.is_ptr:
                parts.append(f'0x{v:04X}')
            else:
                parts.append(_value(v))
    if isinstance(node, (N.VarDecl, N.FuncDef, N.FuncDecl)) and node.ctype is not None:
        parts.append(f'({node.ctype})')
    if isinstance(node, N.Cast) and node.to is not None:
        parts.append(f'-> {node.to}' + (' (örtük)' if node.implicit else ''))
    if typed and isinstance(node, N.Expr) and node.type is not None:
        parts.append(f': {node.type}')
    if typed and isinstance(node, (N.VarDecl,)) and node.sym is not None and node.sym.storage:
        parts.append('[' + {'frame': 'çerçevede, RAM', 'rom': 'ROM', 'data': 'RAM, ilk değerli',
                            'bss': 'RAM, sıfırla başlar'}.get(node.sym.storage, node.sym.storage) + ']')
    out.append(f'{pad}{head}' + ' '.join(parts))
    stores = getattr(node, 'init_stores', None) if typed and isinstance(node, N.VarDecl) else None
    if stores:
        for off, _, e in stores:
            out += tree(e, typed, depth + 1, 'ilk' if len(stores) == 1 else f'ilk [+{off}]', filename)
    for f in node._fields:
        if stores is not None and f == 'init':
            continue
        v = getattr(node, f)
        if f in SKIP or (f in INLINE and not isinstance(v, N.Node)):
            continue
        if v is None or (isinstance(v, list) and not v):
            continue
        if isinstance(v, (N.Node, list)):
            sub = {'cond': 'koşul', 'then': 'doğruysa', 'other': 'değilse', 'body': 'gövde',
                   'init': 'ilk', 'step': 'adım', 'left': 'sol', 'right': 'sağ',
                   'target': 'hedef', 'operand': None, 'args': 'argüman', 'func': None,
                   'items': None, 'decls': None, 'expr': None, 'base': 'dizi',
                   'index': 'indeks', 'value': 'değer'}.get(f, f)
            out += tree(v, typed, depth + 1, sub, filename)
    return out


def _own(items, filename):
    return [d for d in items if getattr(d, 'file', filename) == filename]


def symbols_section(unit, cg):
    out = []
    if unit.globals:
        out.append('Global değişkenler:')
        for g in unit.globals:
            yer = {'rom': 'ROM (sabit)', 'data': 'RAM, ilk değerli', 'bss': 'RAM, sıfırla başlar'}.get(g.storage, g.storage)
            out.append(f'  {g.type} {g.name}  ->  {yer}, {g.type.size} byte')
    out.append('Fonksiyonlar ve çağrı grafiği:')
    for f in unit.funcs:
        callees = sorted({c for c, _ in f.calls})
        params = ', '.join(f'{p.type} {p.name}' for p in f.params) or 'void'
        out.append(f'  {f.sym.type.ret} {f.name}({params})'
                   + (f'  çağırdıkları: {", ".join(callees)}' if callees else ''))
        for v in f.locals:
            out.append(f'      yerel: {v.type} {v.name}')
    out.append('Özyineleme denetimi: yok (geçti).')
    return out


def frames_section(asm_text):
    out = []
    on = False
    for line in asm_text.splitlines():
        if line.startswith('; ---- RAM ----'):
            on = True
            continue
        if on:
            out.append('  ' + line)
    return out


def listing_section(prog, asm_text):
    """Programın kendi kodu: ilk fonksiyon etiketinden ROM verilerinin sonuna kadar.
    C satırı yorumları ve etiketler de araya yazılır."""
    lines = asm_text.splitlines()
    first = next(i for i, l in enumerate(lines) if l.startswith('_') and l.endswith(':'))
    lo = prog.symbols.get(lines[first][:-1], 0)
    hi = prog.symbols.get('__data_rom', 0x8000)
    entries = [e for e in prog.listing if lo <= e[1] < hi and e[2]]
    k = 0
    out = []
    for raw in lines[first:]:
        st = raw.strip()
        if st.startswith('__data_rom'):
            break
        if not st:
            continue
        if k < len(entries) and entries[k][3] == raw:
            _, addr, data, _ = entries[k]
            k += 1
            hexs = ' '.join(f'{b:02X}' for b in data)
            if len(hexs) > 14:
                hexs = hexs[:11] + '...'
            out.append(f'{addr:04X}  {hexs:<14}  {st}')
        elif st.startswith(';') and not st.startswith('; ----'):
            out.append(f'{"":20}{st}')
        elif st.endswith(':') or ':' in st.split(';')[0]:
            out.append(f'{"":20}{st}')
    out.append('')
    out.append(f'Program kodu {hi - lo} byte ({lo:04X}-{hi - 1:04X}); '
               f'açılış kodu (crt0) 0000-{lo - 1:04X}.')
    return out


def show(source, filename, asm_dir=None, out=print):
    def title(t):
        out('')
        out('=' * 72)
        out(t)
        out('=' * 72)

    toks = preprocess(source, filename, [], None)
    title('1. Sözcük ayırıcı (lexer) ve ön işlemci: metin -> token\'lar')
    for line in tokens_section(source, filename, toks):
        out(line)

    prog = parse(toks)
    title('2. Ayrıştırıcı (parser): token\'lar -> sözdizimi ağacı')
    for line in tree(_own(prog.items, filename), filename=filename):
        out(line)

    unit = analyze(prog)
    title('3. Anlam denetimi (sema): tipler, örtük dönüşümler, bellek yerleri')
    for line in tree(_own(prog.items, filename), typed=True, filename=filename):
        out(line)
    out('')
    for line in symbols_section(unit, None):
        out(line)

    cg = CodeGen(unit, source, filename, asm_dir)
    text = cg.generate()
    title('4. Kod üretimi (codegen): ağaç -> TA-8 assembly')
    body = text.split('; ---- RAM ----')[0]
    for line in body.splitlines():
        if line.lstrip().startswith('.include'):
            continue
        out(line)
    out('Bellek yerleşimi (RAM):')
    for line in frames_section(text):
        out(line)

    p = asm.assemble(text, filename=filename)
    title('5. Assembler: assembly -> makine kodu (adres, byte\'lar, satır)')
    for line in listing_section(p, text):
        out(line)
    return text, p

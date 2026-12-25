"""The conformance judge.

    python3 -I judge.py questions SRC QUESTIONS             write the questions (testee.cinch's form)
    python3 -I judge.py judge SRC QUESTIONS ANSWERS [CRATE]  judge the answers, and the crate's beside them

With RESULT in the environment the second also writes that file: the suite, how many questions every judge
agrees on, and each judge's own count (conformance/result.json), with the commit in PORT_COMMIT when there is one.

SRC holds the fetched upstreams. Three judges:

- a. The web platform tests (SRC/wpt/encoding): every whole-input case of textdecoder-fatal,
  -fatal-single-byte, -utf16-surrogates, -mistakes, -eof, -byte-order-marks, -ignorebom, -labels and
  single-byte-decoder that names an encoding this library reads, with the answers those files state.
- b. The standard, as a program: its decoders' and encoders' own steps, a byte at a time over a
  queue, with its index files. It answers every question. It is written from the text, shares
  nothing with the library or tools/tables.py, and is slow.
- c. Python's own decoders. Its UTF-8 one follows the same rule for U+FFFD. Its single-byte tables
  come from other sources than the standard's (Unicode's mapping files), where a's and b's are the
  library's own source again; PYTHON_OTHERWISE lists each character on which they differ, and a byte
  Python leaves without one is the C1 control of its number. For the East Asian encodings the
  standard's index files are held to Python's tables, and PYTHON_EAST lists each difference.

The questions: a's cases; every string of up to two bytes, and every string of three and four over
the bytes where UTF-8's rules change, with malformed ones of each kind by name (cinch-unicode's list); every pair and many triples of the 16-bit units where UTF-16's do, cut
at each length; every byte of every single-byte encoding; every BMP character and a sample above
into every encoding that writes them; for the multi-byte encodings
what `multibyte_questions` says; every label, with white space, in capitals and one letter wrong; marks of
each encoding before each other, under each of the three rules for marks; random text, damaged, from a fixed seed; and
one text of 3 MB in each of five encodings, whole and with its last byte malformed; UTF-8 with a single fault at
each of 131 places; and one character or bad byte at each place around runs of ASCII.

The library answers each question again with its answer's own size as the limit, and one byte less
(testee.cinch).

Exit status: 0 all agree; 1 some do not, each told up to 40; 2 the files cannot be read.
"""
import itertools
import datetime
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

# cinch-unicode's list, beside this file in the shipped tree and in its own checkout here.
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'cinch-unicode/conformance')]
import multibyte  # noqa: E402
from utf8_strings import broken, short_strings  # noqa: E402

DECODE, STRICT, ENCODE, ENCODE_STRICT, NAME, KEPT, KEPT_STRICT, DROPPED = range(8)
MARKS = {'UTF-8': b'\xef\xbb\xbf', 'UTF-16BE': b'\xfe\xff', 'UTF-16LE': b'\xff\xfe'}


# Python's name for an encoding where it has another, and the bytes it reads otherwise: the standard's
# KOI8-U has the Belarusian letter short U where Python's has two box lines, and its windows-1255 the
# point holam haser for vav, which Python's leaves out.
PYTHON_NAMES = {'macintosh': 'mac_roman', 'x-mac-cyrillic': 'mac_cyrillic', 'windows-874': 'cp874', 'ISO-8859-8-I': 'iso-8859-8'}
PYTHON_OTHERWISE = {('KOI8-U', 0xAE): '\u045E', ('KOI8-U', 0xBE): '\u040E', ('windows-1255', 0xCA): '\u05BA'}


class Malformed(Exception):
    pass


# The standard, as a program ------------------------------------------------------------------

class Standard:
    def __init__(self, at):
        groups = json.loads((at / 'encodings.json').read_text())
        self.groups = {g['heading']: [e['name'] for e in g['encodings']] for g in groups}
        self.owner = {label: e['name'] for g in groups for e in g['encodings'] for label in e['labels']}
        self.names = [e['name'] for g in groups for e in g['encodings']]
        self.single = {}
        for name in self.groups['Legacy single-byte encodings']:
            text = (at / f"index-{name.lower().replace('-i', '') if name == 'ISO-8859-8-I' else name.lower()}.txt").read_text(encoding='utf-8')
            self.single[name] = {int(m[1]): int(m[2], 16) for m in re.finditer(r'^\s*(\d+)\t0x([0-9A-F]+)', text, re.MULTILINE)}
        self.multibyte = multibyte.Indexes(at)
        self.pointer = {name: {c: p for p, c in sorted(ix.items(), reverse=True)} for name, ix in self.single.items()}

    def get(self, label):
        """Get an encoding: the name, or None."""
        return self.owner.get(label.strip(b'\t\n\x0c\r ').decode('latin-1').translate(LOWER))

    def decode(self, name, data, mode):
        """The steps of `name`'s decoder; mode is 'replacement' or 'fatal'."""
        out = []
        if name == 'UTF-8':
            handler = self.utf8(data)
        elif name in ('UTF-16BE', 'UTF-16LE'):
            handler = self.utf16(data, name == 'UTF-16BE')
        elif name == 'replacement':
            handler = iter([None] if data else [])
        elif name in multibyte.NAMES:
            handler = self.multibyte.decode(name, data)
        elif name == 'x-user-defined':
            handler = (b if b < 0x80 else 0xF780 + b - 0x80 for b in data)
        else:
            handler = (b if b < 0x80 else self.single[name].get(b - 0x80) for b in data)
        for item in handler:
            if item is None and mode == 'fatal':
                raise Malformed
            out.append(0xFFFD if item is None else item)
        return ''.join(map(chr, out)).encode('utf-8')

    @staticmethod
    def utf8(data):
        queue, point, needed, seen, lower, upper = list(reversed(data)), 0, 0, 0, 0x80, 0xBF
        while True:
            if not queue:
                if needed:
                    yield None
                return
            byte = queue.pop()
            if needed == 0:
                if byte <= 0x7F:
                    yield byte
                elif 0xC2 <= byte <= 0xDF:
                    needed, point = 1, byte & 0x1F
                elif 0xE0 <= byte <= 0xEF:
                    lower = 0xA0 if byte == 0xE0 else lower
                    upper = 0x9F if byte == 0xED else upper
                    needed, point = 2, byte & 0xF
                elif 0xF0 <= byte <= 0xF4:
                    lower = 0x90 if byte == 0xF0 else lower
                    upper = 0x8F if byte == 0xF4 else upper
                    needed, point = 3, byte & 0x7
                else:
                    yield None
                continue
            if not lower <= byte <= upper:
                point = needed = seen = 0
                lower, upper = 0x80, 0xBF
                queue.append(byte)
                yield None
                continue
            lower, upper = 0x80, 0xBF
            point = point << 6 | byte & 0x3F
            seen += 1
            if seen == needed:
                yield point
                point = needed = seen = 0

    @staticmethod
    def utf16(data, big):
        queue, lead_byte, lead = list(reversed(data)), None, None
        while True:
            if not queue:
                if lead_byte is not None or lead is not None:
                    yield None
                return
            byte = queue.pop()
            if lead_byte is None:
                lead_byte = byte
                continue
            unit = (lead_byte << 8) + byte if big else (byte << 8) + lead_byte
            lead_byte = None
            if lead is not None:
                first, lead = lead, None
                if 0xDC00 <= unit <= 0xDFFF:
                    yield 0x10000 + ((first - 0xD800) << 10) + (unit - 0xDC00)
                    continue
                pair = [unit >> 8, unit & 0xFF] if big else [unit & 0xFF, unit >> 8]
                queue.extend(reversed(pair))
                yield None
            elif 0xD800 <= unit <= 0xDBFF:
                lead = unit
            elif 0xDC00 <= unit <= 0xDFFF:
                yield None
            else:
                yield unit

    def encode(self, name, text, mode):
        """The steps of `name`'s encoder over a str; mode is 'html' or 'fatal'."""
        out = bytearray()
        if name in multibyte.NAMES:
            for item in self.multibyte.encode(name, [ord(ch) for ch in text]):
                if isinstance(item, bytes):
                    out += item
                elif mode == 'fatal':
                    raise Malformed
                elif name != 'ISO-2022-JP':
                    out += b'&#%d;' % item
            return bytes(out)
        for ch in text:
            c = ord(ch)
            if c < 0x80:
                out.append(c)
            elif name == 'UTF-8':
                out += ch.encode()
            elif name == 'x-user-defined' and 0xF780 <= c <= 0xF7FF:
                out.append(c - 0xF780 + 0x80)
            elif name != 'x-user-defined' and c in self.pointer[name]:
                out.append(self.pointer[name][c] + 0x80)
            elif mode == 'fatal':
                raise Malformed
            else:
                out += b'&#%d;' % c
        return bytes(out)

    def answer(self, op, label, data):
        """What the library should say: a code and the bytes, None for a refusal's place."""
        name = self.get(label)
        if name is None:
            return 1, b''
        if op == NAME:
            return 0, name.encode()
        if op in (DECODE, STRICT, KEPT, KEPT_STRICT, DROPPED):
            # Decode looks for any mark; a TextDecoder for its own encoding's, or with ignoreBOM for none.
            for owner, mark in MARKS.items():
                if data.startswith(mark) and (op == DECODE or owner == name and op in (STRICT, DROPPED)):
                    name, data = owner, data[len(mark):]
                    break
            try:
                return 0, self.decode(name, data, 'fatal' if op in (STRICT, KEPT_STRICT) else 'replacement')
            except Malformed:
                return 2, None
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError as e:
            return 5, b'%d' % e.start
        if name in ('replacement', 'UTF-16BE', 'UTF-16LE'):
            name = 'UTF-8'
        try:
            return 0, self.encode(name, text, 'fatal' if op == ENCODE_STRICT else 'html')
        except Malformed:
            return 4, None


LOWER = {c: c + 32 for c in range(65, 91)}


# The web platform tests ----------------------------------------------------------------------

def js(text):
    """A JavaScript string literal's inside, as UTF-8; JSON reads it once \\xNN is \\u00NN."""
    return json.loads('"' + re.sub(r'\\x([0-9A-Fa-f]{2})', r'\\u00\1', text) + '"').encode('utf-16', 'surrogatepass').decode('utf-16').encode()


def octets(text):
    return bytes(int(x, 0) for x in re.findall(r'0x[0-9A-Fa-f]+|\d+', text))


def platform(at):
    """The platform tests' cases: file, op, label, input, and the answer the file states, None for a
    refusal. A count of 0 for a file means its form changed, and is refused."""
    read = lambda name: (at / name).read_text(encoding='utf-8')
    cases = []

    def add(name, found):
        found = list(found)
        if not found:
            sys.exit(f'{name}: no case found; its form has changed')
        cases.extend((name, *c) for c in found)

    text = read('textdecoder-fatal.any.js')
    add('textdecoder-fatal', ((STRICT, m[1].encode(), octets(m[2]), None)
                              for m in re.finditer(r"\{ encoding: '([^']+)', input: \[([^\]]*)\]", text)))
    text = read('textdecoder-utf16-surrogates.any.js')
    found = [(m[1].encode(), octets(m[2]), js(m[3])) for m in
             re.finditer(r"encoding: '([^']+)',\s*input: \[([^\]]*)\],\s*expected: '([^']*)'", text)]
    add('textdecoder-utf16-surrogates', [(DECODE, *c) for c in found] + [(STRICT, a, b, None) for a, b, _ in found])
    text = read('textdecoder-mistakes.any.js')
    number = lambda s: [int(x.replace('_', ''), 0) for x in re.findall(r'0x[0-9a-fA-F_]+|\d+', s)]
    units = lambda s: ''.join(map(chr, number(s))).encode()
    found = [(DECODE, b'utf-8', bytes(number(m[1])), units(m[2]))
             for m in re.finditer(r'\{ bytes: \[([^\]]*)\], charcodes: \[([^\]]*)\] \}', text)]
    for m in re.finditer(r'\{ invalid: \[([^\]]*)\], replaced: \[([^\]]*)\] \}', text):
        for label, order in ((b'utf-16le', 'little'), (b'utf-16be', 'big')):
            found.append((DECODE, label, b''.join(u.to_bytes(2, order) for u in number(m[1])), units(m[2])))
    add('textdecoder-mistakes', found)
    text = read('textdecoder-eof.any.js')
    add('textdecoder-eof', ((DECODE, (m[1] or 'utf-8').encode(), octets(m[2]), js(m[3])) for m in re.finditer(
        r'new TextDecoder\((?:"([^"]+)")?\)\.decode\(new Uint8Array\(\[([^\]]*)\]\)\), "([^"]*)"\)', text)
        ))
    text = read('textdecoder-byte-order-marks.any.js')
    want = js(re.search(r"var string = '([^']*)'", text)[1])
    found = [(m[1].encode(), octets(m[2]), octets(m[3])) for m in
             re.finditer(r"encoding: '([^']+)',\s*bom: \[([^\]]*)\],\s*bytes: \[([^\]]*)\]", text)]
    add('textdecoder-byte-order-marks', [(STRICT, a, x, want) for a, m, b in found for x in (b, m + b)])
    text = read('textdecoder-ignorebom.any.js')
    add('textdecoder-ignorebom', ((STRICT, m[1].encode(), octets(m[2]), b'abc') for m in
                                  re.finditer(r"\{encoding: '([^']+)', bytes: \[([^\]]*)\]\}", text)))
    text = read('textdecoder-fatal-single-byte.any.js')
    found = [(m[1].encode(), set(octets(m[2]))) for m in re.finditer(r"\{encoding: '([^']+)', bad: \[([^\]]*)\]\}", text)]
    add('textdecoder-fatal-single-byte', ((STRICT, label, bytes([b]), None if b in bad else ...)
                                          for label, bad in found for b in range(256)))
    table = read('resources/encodings.js')
    groups = json.loads(table[table.index('['):table.rindex(']') + 1])
    add('textdecoder-labels', ((NAME, x, b'', e['name'].encode()) for g in groups for e in g['encodings']
                               for label in e['labels'] for x in spaced(label.encode())))
    text = read('resources/single-byte-decoder.js')
    indexes = json.loads(re.search(r'singleByteIndexes = (\{.*?\})', text, re.DOTALL)[1])
    everything = bytes(range(256))
    labels = {e['name']: e['labels'] for g in groups for e in g['encodings']}
    add('single-byte-decoder', ((DECODE, label.encode(), everything, ''.join(
        chr(b) if b < 128 else chr(indexes[name][b - 128] or 0xFFFD) for b in everything).encode())
        for name in indexes for label in labels[name]))
    return cases


def spaced(label):
    yield label
    yield label.upper()
    for ws in (b' ', b'\t', b'\n', b'\f', b'\r'):
        yield from (ws + label, label + ws, ws + label + ws)


# The questions -------------------------------------------------------------------------------

def questions(src):
    standard = Standard(src / 'whatwg')
    for _, op, label, data, _ in platform(src / 'wpt/encoding'):
        yield op, label, data
    strings = list(short_strings())
    for op in (DECODE, STRICT):
        # Many malformed strings to a question: a `~` between them starts each afresh.
        for k in range(0, len(strings), 64):
            yield op, b'utf-8', b'~' + b'~'.join(strings[k:k + 64])
        for s in strings[::37] + strings[:300]:
            yield op, b'utf-8', s
        for s in map(bytes.fromhex, broken.values()):
            for data in (s, b'12345678ab' + s, 'é'.encode() + s + b'A'):
                yield op, b'utf-8', data
    units = [0x0000, 0x0041, 0x007F, 0x0080, 0x07FF, 0x0800, 0xD7FF, 0xD800, 0xD83D, 0xDBFF, 0xDC00, 0xDE00, 0xDFFF,
             0xE000, 0xFEFF, 0xFFFE, 0xFFFF]
    for label, order in ((b'utf-16le', 'little'), (b'utf-16be', 'big')):
        for t in itertools.chain(itertools.product(units, repeat=2), itertools.product(units[4:], repeat=3)):
            whole = b''.join(u.to_bytes(2, order) for u in t)
            for data in (whole, whole[:-1]):
                yield DECODE, label, data
                yield STRICT, label, data
    yield from multibyte_questions(standard)
    writers = [*standard.single, *multibyte.NAMES, 'x-user-defined', 'UTF-8', 'UTF-16LE', 'UTF-16BE', 'replacement']
    for name in [*standard.single, 'x-user-defined', 'replacement']:
        for b in range(256):
            yield DECODE, name.encode(), bytes([b])
            yield STRICT, name.encode(), bytes([b])
    letters = [chr(c) for c in [*range(0xD800), *range(0xE000, 0x10000), *range(0x10000, 0x110000, 997), 99999, 100000, 999999, 1000000,
                                0x10FFFF]]
    for name in writers:
        for k in range(0, len(letters), 500):
            yield ENCODE, name.encode(), ''.join(letters[k:k + 500]).encode()
        can = range(0xF780, 0xF800) if name == 'x-user-defined' else standard.pointer.get(name, range(0x80, 0x3000))
        ok = ''.join(c for c in letters if ord(c) < 128 or ord(c) in can)
        if name in multibyte.NAMES:
            ok = ''.join(c for c in letters[:0x100] + letters[0x100::7] if writable(standard, name, c))
        yield ENCODE_STRICT, name.encode(), ok.encode()
        yield ENCODE_STRICT, name.encode(), (ok + '\u4E00').encode()
    for text in (b'\xff', b'ab\xc3', b'\xed\xa0\x80', b'12345678\xe2\x82'):
        yield ENCODE, b'koi8-r', text
        yield ENCODE_STRICT, b'utf-8', text
    for label in standard.owner:
        b = label.encode()
        for x in (*spaced(b), b[:-1], b + b'x', b[1:], b'\0' + b, b + b'\x0b', b'\xa0' + b, b.replace(b'-', b'_')):
            yield NAME, x, b''
    for a, b in itertools.product(MARKS, [*MARKS, 'windows-1252', 'x-user-defined', 'replacement', 'GBK']):
        for rest in (b'', b'A', b'\0A', b'A\0', MARKS[a], b'\xff'):
            for data in (MARKS[a] + rest, MARKS[a][:-1] + rest):
                for op in (DECODE, STRICT, KEPT, KEPT_STRICT, DROPPED):
                    yield op, b.encode(), data
    yield from long_texts()
    yield from single_faults(broken.values())
    yield from runs(standard)
    rng = random.Random(28)
    for _ in range(4000):
        text = ''.join(rng.choice(letters) if rng.random() < rng.choice((0.02, 0.5)) else chr(rng.randrange(32, 127))
                       for _ in range(rng.randrange(1, 90)))
        for label, codec in ((b'utf-8', 'utf-8'), (b'utf-16le', 'utf-16-le'), (b'utf-16be', 'utf-16-be')):
            data = bytearray(text.encode(codec))
            for _ in range(rng.randrange(3)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            yield rng.randrange(2), label, bytes(data[:rng.randrange(len(data) + 1)] if rng.random() < 0.3 else data)


def single_faults(broken):
    """UTF-8 with one fault, at every place across more than two blocks of 64 bytes: a validator that goes by
    blocks may miss one where they meet. And the same texts without it."""
    for around in ('a', 'é', '漢', '😀'):
        unit = around.encode()
        for at in range(131):
            before = b'x' * (at % len(unit)) + unit * (at // len(unit))
            for s in map(bytes.fromhex, broken):
                yield STRICT, b'utf-8', before + s + unit * 5
            yield STRICT, b'utf-8', before + unit * 5
            for cut in range(1, len(unit)):
                yield STRICT, b'utf-8', before + unit * 5 + unit[:cut]


def runs(standard):
    """One character, or one malformed byte, at every place around runs of ASCII, which are read eight bytes at a time;
    and runs alone in `replacement`, which refuses them too."""
    for n in (1, 7, 8, 9, 16, 24):
        for op in (DECODE, STRICT):
            yield op, b'replacement', b'a' * n
    for name in [*standard.single, *multibyte.NAMES, 'x-user-defined', 'UTF-16LE', 'UTF-16BE']:
        codec = {'UTF-16LE': 'utf-16-le', 'UTF-16BE': 'utf-16-be'}.get(name)
        if name == 'x-user-defined':
            can = ['\uF780', '\uF7FF']
        elif codec:
            can = ['\x80', 'ÿ', 'Ā', '漢', '😀']
        else:
            can = [c for c in map(chr, range(0x80, 0x10000, 7)) if not 0xD800 <= ord(c) < 0xE000 and writable(standard, name, c)][::40][:5]
        for before in range(19):
            for after in (0, 1, 7, 8, 9, 17):
                for c in [*can, '\0']:
                    text = 'a' * before + c + 'b' * after
                    data = text.encode(codec) if codec else standard.encode(name, text, 'fatal')
                    for op in (DECODE, STRICT):
                        yield op, name.encode(), data
                        yield op, name.encode(), data[:before] + b'\xff' + data[before:]
                    if not codec:
                        for op in (ENCODE, ENCODE_STRICT):
                            yield op, name.encode(), text.encode()
                            yield op, name.encode(), ('a' * before + '\u0F00' + 'b' * after).encode()


def long_texts():
    """A text of 3 MB in encodings of each kind, whole and broken only at its last byte: a loop that used stack for
    each character would run out of it."""
    text = 'Grüße, 漢字かな, 中文 and ASCII, the longer part of it.\n'
    for label, codec, last in ((b'utf-8', 'utf-8', b'\xff'), (b'utf-16le', 'utf-16-le', b'A'), (b'gb18030', 'gb18030', b'\xff'),
                               (b'iso-2022-jp', 'iso2022_jp', b'\x80'), (b'windows-1252', 'cp1252', b'')):
        line = text.encode(codec, 'ignore')
        data = line * (3_000_000 // len(line))
        yield STRICT, label, data
        yield DECODE, label, data
        if last:
            yield STRICT, label, data + last
    data = text.encode() * (3_000_000 // len(text.encode()))
    for label in (b'utf-8', b'gb18030', b'iso-2022-jp', b'windows-1252'):
        yield ENCODE, label, data
    yield ENCODE, b'gb18030', data + b'\xff'
    yield ENCODE_STRICT, b'windows-1252', b'A' * 3_000_000 + '漢'.encode()


def writable(standard, name, c):
    try:
        standard.encode(name, c, 'fatal')
    except Malformed:
        return False
    return True


def multibyte_questions(standard):
    """For each multi-byte encoding: every string of one and two bytes; strings of three and four over the bytes where
    its rules change; EUC-JP's and gb18030's longer characters; and for ISO-2022-JP every string of up to three
    of its bytes that matter, every pair in its two-byte mode, and random runs of its parts."""
    rng = random.Random(1978)
    pairs = [bytes(t) for t in itertools.product(range(0x80, 0x100), range(256))]
    edges = {
        'gb18030': bytes([0x2F, 0x30, 0x39, 0x3A, 0x41, 0x7F, 0x80, 0x81, 0x84, 0x90, 0xE3, 0xFE, 0xFF]),
        'Big5': bytes([0x41, 0x7F, 0x80, 0x81, 0xA0, 0xA4, 0xFE, 0xFF]),
        'EUC-JP': bytes([0x41, 0x80, 0x8E, 0x8F, 0xA0, 0xA1, 0xB0, 0xDF, 0xE0, 0xFE, 0xFF]),
        'Shift_JIS': bytes([0x3F, 0x40, 0x7F, 0x80, 0x81, 0xA0, 0xB1, 0xE0, 0xF0, 0xFC, 0xFD]),
        'EUC-KR': bytes([0x40, 0x41, 0x7F, 0x81, 0xB0, 0xC8, 0xFE, 0xFF])}
    longer = {name: [bytes(t) for k in (3, 4) for t in itertools.product(e, repeat=k)] for name, e in edges.items()}
    longer['EUC-JP'] += [bytes((0x8F, a, b)) for a in range(0xA1, 0xFF) for b in range(0xA1, 0xFF)]
    four = lambda p: bytes((p // 12600 + 0x81, p // 1260 % 10 + 0x30, p // 10 % 126 + 0x81, p % 10 + 0x30))
    near = {p + d for r in standard.multibyte.ranges for p in r[:1] for d in (-1, 0, 1)} | {7456, 7457, 7458, 39419, 39420, 188999, 1237575, 1237576}
    longer['gb18030'] += [four(p) for p in sorted(near | set(range(0, 1587600, 997))) if 0 <= p < 1587600]
    longer['GBK'] = longer['gb18030'][::9]
    for name in edges | {'GBK': b''}:
        for op in (DECODE, STRICT):
            for few in (pairs, longer[name]):
                # A line feed is no part of a character, so each string starts afresh after one.
                for k in range(0, len(few), 64):
                    yield op, name.encode(), b'\n'.join(few[k:k + 64])
                for s in few[::29]:
                    yield op, name.encode(), s
    for op in (DECODE, STRICT):
        for k in range(1, 4):
            for t in itertools.product(b'\x1b$(@BIJ!~A\\\x0e\x80', repeat=k):
                yield op, b'iso-2022-jp', bytes(t)
        for a in range(0x20, 0x81):
            yield op, b'iso-2022-jp', b'\x1b$B' + b''.join(bytes((a, b)) for b in range(0x21, 0x7F))
            yield op, b'iso-2022-jp', b'\x1b$@' + b'\x1b$B'.join(bytes((a, b)) for b in range(256))
        parts = [b'\x1b(B', b'\x1b(J', b'\x1b(I', b'\x1b$@', b'\x1b$B', b'$"', b'0!', b'A', b'\\', b'~', b'1', b'\x1b', b'\x1b(', b'\x80', b'\x0f', b'!']
        for _ in range(4000):
            yield op, b'iso-2022-jp', b''.join(rng.choice(parts) for _ in range(rng.randrange(1, 9)))
    pool = 'AZ09\\~\n\x0e\x0f\x1b' + '\xa5\u203e\u2212\uff0d\uff61\uff9f\uff71\u3042\u4e9c\u6f22\xe9\u20ac\ud55c\ue000\ue5e5\ue7c7\U0001f600'
    for name in multibyte.NAMES:
        for op in (ENCODE, ENCODE_STRICT):
            for _ in range(1500):
                yield op, name.encode(), ''.join(rng.choice(pool) for _ in range(rng.randrange(1, 9))).encode()
        letters = [chr(c) for c in rng.sample([*range(0x80, 0xD800), *range(0xE000, 0x10000)], 9000) if writable(standard, name, chr(c))]
        for _ in range(1500):
            text = ''.join(rng.choice(letters) if rng.random() < 0.6 else chr(rng.randrange(32, 127)) for _ in range(rng.randrange(1, 40)))
            data = bytearray(standard.encode(name, text, 'fatal'))
            for _ in range(rng.randrange(3)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            yield rng.randrange(2), name.encode(), bytes(data)


def records(data, head):
    """The records of a file: `head` bytes, a length of three, that many bytes, and after a head of
    two its second byte says a label's length before them."""
    i = 0
    while i < len(data):
        first = data[i:i + head]
        n = int.from_bytes(data[i + head:i + head + 3], 'little')
        i += head + 3
        label = data[i:i + first[1]] if head == 2 else b''
        i += len(label)
        if i + n > len(data):
            sys.exit('a record ends early')
        yield first[0], label, data[i:i + n]
        i += n


def python_single(name, byte):
    """Python's character for a byte, corrected by PYTHON_OTHERWISE; U+FFFD for none."""
    if (name, byte) in PYTHON_OTHERWISE:
        return PYTHON_OTHERWISE[name, byte]
    text = bytes([byte]).decode(PYTHON_NAMES.get(name, name), 'replace')
    return chr(byte) if text == '\uFFFD' and 0x80 <= byte < 0xA0 else text


# Python's codec whose table is nearest each encoding's, and where the standard has another character: the bytes,
# the standard's and Python's. gb18030's are of the 2005 edition in Python and the 2022 one in the
# standard, which besides reads A3A0 as the ideographic space.
PYTHON_EAST = {
    'gb18030': ('gb18030', 'a3a0:3000/E5E5 a6d9:FE10/E78D a6da:FE12/E78E a6db:FE11/E78F a6dc:FE13/E790 a6dd:FE14/E791 '
                'a6de:FE15/E792 a6df:FE16/E793 a6ec:FE17/E794 a6ed:FE18/E795 a6f3:FE19/E796 a8bc:1E3F/E7C7 fe59:9FB4/E81E '
                'fe61:9FB5/E826 fe66:9FB6/E82B fe67:9FB7/E82C fe6d:9FB8/E832 fe7e:9FB9/E843 fe90:9FBA/E854 fea0:9FBB/E864'),
    'Big5': ('big5hkscs', 'a145:2027/2022 a14e:FE51/FF64 a1c2:00AF/203E a1e3:FF5E/223C a1f2:2295/2641 a1f3:2299/2609 '
             'a241:2215/FF0F a242:FE68/FF3C a244:FFE5/00A5 a246:FFE0/00A2 a247:FFE1/00A3'),
    'EUC-JP': ('euc_jp', 'a1c1:FF5E/301C a1c2:2225/2016 a1dd:FF0D/2212 a1f1:FFE0/00A2 a1f2:FFE1/00A3 a2cc:FFE2/00AC '
               '8fa2b7:FF5E/007E'),
    'Shift_JIS': ('cp932', ''), 'EUC-KR': ('cp949', '')}


def python_east(standard):
    """The standard's index files against Python's tables, for each character Python has: how many agree and what
    does not. The library's answers for the same bytes are held to the standard's above."""
    agree, wrong = 0, []
    for name, (codec, otherwise) in PYTHON_EAST.items():
        strings = [bytes(t) for t in itertools.product(range(0x81, 0xFF), range(0x40, 0xFF))]
        if name == 'EUC-JP':
            strings += [bytes((0x8F, a, b)) for a in range(0xA1, 0xFF) for b in range(0xA1, 0xFF)]
        if name == 'gb18030':
            strings += [bytes((p // 12600 + 0x81, p // 1260 % 10 + 0x30, p // 10 % 126 + 0x81, p % 10 + 0x30)) for p in range(0, 1587600, 7)]
        found = []
        for b in strings:
            try:
                theirs = b.decode(codec)
            except UnicodeDecodeError:
                continue
            ours = standard.decode(name, b, 'replacement').decode()
            if ours == theirs:
                agree += 1
            elif not (name == 'Shift_JIS' and any('\uF8F0' <= c <= '\uF8F3' for c in theirs)):
                # cp932 gives A0, FD, FE and FF, alone or after a katakana, private characters of its own.
                found.append(b.hex() + ':' + '+'.join(f'{ord(c):04X}' for c in ours) + '/' + '+'.join(f'{ord(c):04X}' for c in theirs))
        wrong += [f"Python's {name}: {d}" for d in sorted({*found} ^ {*otherwise.split()})]
    return agree, wrong


def judge(src, asked, ours, crate):
    standard = Standard(src / 'whatwg')
    asked, ours = list(records(asked, 2)), [(code, b) for code, _, b in records(ours, 1)]
    crate = [(code, b) for code, _, b in records(crate, 1)] if crate else None
    if len(ours) != len(asked) or (crate and len(crate) != len(asked)):
        print(f'{len(asked)} questions, {len(ours)} answers, {len(crate or ())} of the crate')
        return 1
    wrong, count, missed = [], Counter(), set()

    def check(what, k, good, want):
        count[what] += 1
        if not good:
            count[what, 'wrong'] += 1
            missed.add(k)
            op, label, data = asked[k]
            wrong.append(f'{what}: op {op}, {label!r}, {data[:40].hex()}: got {ours[k][0]} {ours[k][1][:60]!r}, want {want!r}')

    for k, (name, *_, want) in enumerate(platform(src / 'wpt/encoding')):
        code, b = ours[k]
        check('platform ' + name, k, code == 2 if want is None else code == 0 and want in (b, ...), want)
    for k, (op, label, data) in enumerate(asked):
        code, b = standard.answer(op, label, data)
        got = ours[k]
        check('the standard', k, got[0] == code and (b is None or got[1] == b), (code, b and b[:60]))
        if b is None and got[0] == code:
            # The place told is exact: what is before it stands alone, and nothing longer does. A character
            # takes at most four bytes, so a longer part that stood would end within four.
            i = int(got[1])
            body = data
            if code == 2:
                stands = [standard.answer(op, label, data[:i + n])[0] == 0 for n in range(5) if i + n <= len(data)]
                check('the place', k, stands[0] and not any(stands[1:]), 'the first fault')
            else:
                text = body[i:].decode('utf-8', 'replace')
                check('the place', k, standard.answer(op, label, body[:i])[0] == 0 and standard.answer(op, label, text[:1].encode())[0] == 4, 'the first fault')
        if op == DECODE and standard.get(label) == 'UTF-8' and not data.startswith((b'\xff\xfe', b'\xfe\xff')):
            rest = data.removeprefix(MARKS['UTF-8'])
            check('Python', k, got == (0, rest.decode('utf-8', 'replace').encode()), 'its answer')
        if op == DECODE and len(data) == 1 and standard.get(label) in standard.single:
            check("Python's single-byte tables", k, got == (0, python_single(standard.get(label), data[0]).encode()), 'its answer')
        if crate:
            check('encoding_rs', k, crate[k][0] == got[0] and (got[0] != 0 or crate[k][1] == got[1]), (crate[k][0], crate[k][1][:60]))
    agree, otherwise = python_east(standard)
    print(f"the standard's East Asian tables and Python's: {agree} characters alike")
    wrong += otherwise
    for what in [w for w in count if isinstance(w, str)]:
        print(f'{what}: {count[what] - count[what, "wrong"]} of {count[what]}')
    if 'RESULT' in os.environ:
        sections = {w: {'passed': count[w] - count[w, 'wrong'], 'total': count[w]} for w in count if isinstance(w, str) and w != 'encoding_rs'}
        sections["Python's East Asian tables, beside the standard's"] = {'passed': agree, 'total': agree + len(otherwise)}
        Path(os.environ['RESULT']).write_text(json.dumps({
            'suite': "the Encoding Standard's own steps on every question, the web platform tests' cases and Python's decoders",
            'passed': len(asked) - len(missed), 'total': len(asked), 'date': datetime.date.today().isoformat(),
            **({'port_commit': os.environ['PORT_COMMIT']} if os.environ.get('PORT_COMMIT') else {}),
            'sections': sections}, indent=1) + '\n')
    print('\n'.join(wrong[:40]))
    print('all agree' if not wrong else f'{len(wrong)} disagree')
    return 1 if wrong else 0


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ('questions', 'judge'):
        print(__doc__)
        return 2
    src = Path(sys.argv[2])
    if sys.argv[1] == 'questions':
        with open(sys.argv[3], 'wb') as out:
            out.writelines(bytes([op, len(label)]) + len(data).to_bytes(3, 'little') + label + data for op, label, data in questions(src))
        return 0
    return judge(src, *(Path(p).read_bytes() for p in sys.argv[3:5]), Path(sys.argv[5]).read_bytes() if len(sys.argv) > 5 else None)


if __name__ == '__main__':
    sys.exit(main())

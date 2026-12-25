"""The conformance judge.

    python3 -I judge.py questions SRC QUESTIONS             write the questions (testee.cinch's form)
    python3 -I judge.py judge SRC QUESTIONS ANSWERS [CRATE]  judge the answers, and the crate's beside them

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
  Python leaves without one is the C1 control of its number.

The questions: a's cases; every string of up to two bytes, and every string of three and four over
the bytes where UTF-8's rules change, with malformed ones of each kind by name (cinch-unicode's list); every pair and many triples of the 16-bit units where UTF-16's do, cut
at each length; every byte of every single-byte encoding; every BMP character and a sample above
into every encoding that writes them; every encoding not read yet; every label, with white space, in capitals and one letter wrong; marks of
each encoding before each other, under each of the three rules for marks; and random text, damaged, from a fixed seed.

The library answers each question again with its answer's own size as the limit, and one byte less
(testee.cinch).

Exit status: 0 all agree; 1 some do not, each told up to 40; 2 the files cannot be read.
"""
import itertools
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

# cinch-unicode's list, beside this file in the shipped tree and in its own checkout here.
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'cinch-unicode/conformance')]
from utf8_strings import broken, short_strings  # noqa: E402

DECODE, STRICT, ENCODE, ENCODE_STRICT, NAME, KEPT, KEPT_STRICT, DROPPED = range(8)
UNREAD = {'GBK', 'gb18030', 'Big5', 'EUC-JP', 'ISO-2022-JP', 'Shift_JIS', 'EUC-KR'}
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
            if name in UNREAD:
                return 6, b''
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
        if name in UNREAD:
            return 6, b''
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
        if m[1] != 'Big5'))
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
    writers = [*standard.single, 'x-user-defined', 'UTF-8', 'UTF-16LE', 'UTF-16BE', 'replacement']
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
        yield ENCODE_STRICT, name.encode(), ok.encode()
        yield ENCODE_STRICT, name.encode(), (ok + '\u4E00').encode()
    for name in sorted(UNREAD):
        for op in (DECODE, STRICT, ENCODE, ENCODE_STRICT, KEPT, DROPPED):
            for data in (b'', b'A', 'é'.encode()):
                yield op, name.encode(), data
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
    rng = random.Random(28)
    for _ in range(4000):
        text = ''.join(rng.choice(letters) if rng.random() < rng.choice((0.02, 0.5)) else chr(rng.randrange(32, 127))
                       for _ in range(rng.randrange(1, 90)))
        for label, codec in ((b'utf-8', 'utf-8'), (b'utf-16le', 'utf-16-le'), (b'utf-16be', 'utf-16-be')):
            data = bytearray(text.encode(codec))
            for _ in range(rng.randrange(3)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            yield rng.randrange(2), label, bytes(data[:rng.randrange(len(data) + 1)] if rng.random() < 0.3 else data)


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


def judge(src, asked, ours, crate):
    standard = Standard(src / 'whatwg')
    asked, ours = list(records(asked, 2)), [(code, b) for code, _, b in records(ours, 1)]
    crate = [(code, b) for code, _, b in records(crate, 1)] if crate else None
    if len(ours) != len(asked) or (crate and len(crate) != len(asked)):
        print(f'{len(asked)} questions, {len(ours)} answers, {len(crate or ())} of the crate')
        return 1
    wrong, count = [], Counter()

    def check(what, k, good, want):
        count[what] += 1
        if not good:
            count[what, 'wrong'] += 1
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
    for what in [w for w in count if isinstance(w, str)]:
        print(f'{what}: {count[what] - count[what, "wrong"]} of {count[what]}')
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

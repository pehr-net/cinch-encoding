"""The standard's multi-byte decoders and encoders as a program, for conformance/judge.py: the steps of
the Encoding Standard's handlers, one byte or character at a time over a queue, with its index files.
Written from the text and slow; it shares nothing with the library or tools/tables.py.

A decoder yields code points, and None for an error. An encoder yields bytes, and for an error the code
point it names.
"""
import re

ASCII, ROMAN, KATAKANA, LEAD, TRAIL, ESCAPE_START, ESCAPE = range(7)
NAMES = ('GBK', 'gb18030', 'Big5', 'EUC-JP', 'ISO-2022-JP', 'Shift_JIS', 'EUC-KR')


def inside(low, value, high):
    return low <= value <= high


class Indexes:
    def __init__(self, at):
        def read(name):
            text = (at / f'index-{name}.txt').read_text(encoding='utf-8')
            return {int(m[1]): int(m[2], 16) for m in re.finditer(r'^\s*(\d+)\t0x([0-9A-F]+)', text, re.MULTILINE)}
        self.gb, self.ranges, self.big5 = read('gb18030'), sorted(read('gb18030-ranges').items()), read('big5')
        self.jis0208, self.jis0212, self.korean = read('jis0208'), read('jis0212'), read('euc-kr')
        self.katakana = read('iso-2022-jp-katakana')
        text = (at / 'encoding.bs').read_text(encoding='utf-8')
        # The gb18030 encoder's table, from the standard's text.
        table = text[text.index('<h4 id=gb18030-encoder'):]
        table = table[:table.index('</table>')]
        self.side = {int(c, 16): bytes([int(a, 16), int(b, 16)])
                     for c, a, b in re.findall(r'U\+([0-9A-F]{4})\D*?0x([0-9A-F]{2}) 0x([0-9A-F]{2})', re.sub(r'<[^>]*>', ' ', table))}
        assert len(self.side) == 18, len(self.side)
        self.pointers = {
            'gb': self.first(self.gb), 'jis0208': self.first(self.jis0208), 'korean': self.first(self.korean),
            'shift': self.first({p: c for p, c in self.jis0208.items() if not 8272 <= p <= 8835}),
            'big5': self.first({p: c for p, c in self.big5.items() if p >= (0xA1 - 0x81) * 157})}
        for c in (0x2550, 0x255E, 0x2561, 0x256A, 0x5341, 0x5345):
            self.pointers['big5'][c] = max(p for p, x in self.big5.items() if x == c)

    @staticmethod
    def first(index):
        return {c: p for p, c in sorted(index.items(), reverse=True)}

    def range_point(self, pointer):
        if 39419 < pointer < 189000 or pointer > 1237575:
            return None
        if pointer == 7457:
            return 0xE7C7
        offset, point = [r for r in self.ranges if r[0] <= pointer][-1]
        return point + pointer - offset

    def range_pointer(self, point):
        if point == 0xE7C7:
            return 7457
        pointer, offset = [r for r in self.ranges if r[1] <= point][-1]
        return pointer + point - offset

    # Decoders --------------------------------------------------------------------------------

    def decode(self, name, data):
        queue = list(reversed(data))
        return {'GBK': self.d_gb, 'gb18030': self.d_gb, 'Big5': self.d_big5, 'EUC-JP': self.d_euc_jp, 'EUC-KR': self.d_korean,
                'Shift_JIS': self.d_shift, 'ISO-2022-JP': self.d_iso}[name](queue)

    def d_gb(self, queue):
        first = second = third = 0
        while True:
            if not queue:
                if first or second or third:
                    yield None
                return
            byte = queue.pop()
            if third:
                if not inside(0x30, byte, 0x39):
                    queue += [byte, third, second]
                    first = second = third = 0
                    yield None
                    continue
                point = self.range_point((first - 0x81) * 12600 + (second - 0x30) * 1260 + (third - 0x81) * 10 + byte - 0x30)
                first = second = third = 0
                yield point
            elif second:
                if inside(0x81, byte, 0xFE):
                    third = byte
                    continue
                queue += [byte, second]
                first = second = 0
                yield None
            elif first:
                if inside(0x30, byte, 0x39):
                    second = byte
                    continue
                leading, first, pointer = first, 0, None
                if inside(0x40, byte, 0x7E) or inside(0x80, byte, 0xFE):
                    pointer = (leading - 0x81) * 190 + byte - (0x40 if byte < 0x7F else 0x41)
                yield from self.known(queue, byte, self.gb.get(pointer))
            elif byte < 0x80:
                yield byte
            elif byte == 0x80:
                yield 0x20AC
            elif inside(0x81, byte, 0xFE):
                first = byte
            else:
                yield None

    @staticmethod
    def known(queue, byte, point):
        """The last steps every one of them has: the character, or an error with an ASCII byte put back."""
        if point is None and byte < 0x80:
            queue.append(byte)
        yield point

    def d_big5(self, queue):
        lead = 0
        while queue:
            byte = queue.pop()
            if lead:
                leading, lead, pointer = lead, 0, None
                if inside(0x40, byte, 0x7E) or inside(0xA1, byte, 0xFE):
                    pointer = (leading - 0x81) * 157 + byte - (0x40 if byte < 0x7F else 0x62)
                two = {1133: (0xCA, 0x304), 1135: (0xCA, 0x30C), 1164: (0xEA, 0x304), 1166: (0xEA, 0x30C)}.get(pointer)
                if two:
                    yield from two
                else:
                    yield from self.known(queue, byte, self.big5.get(pointer))
            elif byte < 0x80:
                yield byte
            elif inside(0x81, byte, 0xFE):
                lead = byte
            else:
                yield None
        if lead:
            yield None

    def d_korean(self, queue):
        lead = 0
        while queue:
            byte = queue.pop()
            if lead:
                leading, lead = lead, 0
                pointer = (leading - 0x81) * 190 + byte - 0x41 if inside(0x41, byte, 0xFE) else None
                yield from self.known(queue, byte, self.korean.get(pointer))
            elif byte < 0x80:
                yield byte
            elif inside(0x81, byte, 0xFE):
                lead = byte
            else:
                yield None
        if lead:
            yield None

    def d_euc_jp(self, queue):
        lead, jis0212 = 0, False
        while queue:
            byte = queue.pop()
            if lead == 0x8E and inside(0xA1, byte, 0xDF):
                lead = 0
                yield 0xFF61 - 0xA1 + byte
            elif lead == 0x8F and inside(0xA1, byte, 0xFE):
                jis0212, lead = True, byte
            elif lead:
                leading, lead, point = lead, 0, None
                if inside(0xA1, leading, 0xFE) and inside(0xA1, byte, 0xFE):
                    point = (self.jis0212 if jis0212 else self.jis0208).get((leading - 0xA1) * 94 + byte - 0xA1)
                jis0212 = False
                yield from self.known(queue, byte, point)
            elif byte < 0x80:
                yield byte
            elif byte in (0x8E, 0x8F) or inside(0xA1, byte, 0xFE):
                lead = byte
            else:
                yield None
        if lead:
            yield None

    def d_shift(self, queue):
        lead = 0
        while queue:
            byte = queue.pop()
            if lead:
                leading, lead, pointer = lead, 0, None
                if inside(0x40, byte, 0x7E) or inside(0x80, byte, 0xFC):
                    pointer = (leading - (0x81 if leading < 0xA0 else 0xC1)) * 188 + byte - (0x40 if byte < 0x7F else 0x41)
                    if inside(8836, pointer, 10715):
                        yield 0xE000 - 8836 + pointer
                        continue
                yield from self.known(queue, byte, self.jis0208.get(pointer))
            elif byte <= 0x80:
                yield byte
            elif inside(0xA1, byte, 0xDF):
                yield 0xFF61 - 0xA1 + byte
            elif inside(0x81, byte, 0x9F) or inside(0xE0, byte, 0xFC):
                lead = byte
            else:
                yield None
        if lead:
            yield None

    def d_iso(self, queue):
        state = output_state = ASCII
        lead, output = 0, False
        while True:
            byte = queue.pop() if queue else None
            if state in (ASCII, ROMAN, KATAKANA, LEAD):
                if byte is None:
                    return
                if byte == 0x1B:
                    state = ESCAPE_START
                    continue
                output = False
                if state == LEAD:
                    if inside(0x21, byte, 0x7E):
                        lead, state = byte, TRAIL
                        continue
                    yield None
                elif state == KATAKANA:
                    yield 0xFF61 - 0x21 + byte if inside(0x21, byte, 0x5F) else None
                elif byte > 0x7F or byte in (0x0E, 0x0F):
                    yield None
                else:
                    yield {0x5C: 0xA5, 0x7E: 0x203E}.get(byte, byte) if state == ROMAN else byte
            elif state == TRAIL:
                if byte == 0x1B:
                    state = ESCAPE_START
                    yield None
                elif byte is not None and inside(0x21, byte, 0x7E):
                    state = LEAD
                    yield self.jis0208.get((lead - 0x21) * 94 + byte - 0x21)
                else:
                    state = LEAD
                    yield None
            elif state == ESCAPE_START:
                if byte in (0x24, 0x28):
                    lead, state = byte, ESCAPE
                    continue
                if byte is not None:
                    queue.append(byte)
                output, state = False, output_state
                yield None
            else:
                leading, lead = lead, 0
                chosen = {(0x28, 0x42): ASCII, (0x28, 0x4A): ROMAN, (0x28, 0x49): KATAKANA, (0x24, 0x40): LEAD,
                          (0x24, 0x42): LEAD}.get((leading, byte))
                if chosen is not None:
                    state = output_state = chosen
                    before, output = output, True
                    if before:
                        yield None
                    continue
                queue += [leading] if byte is None else [byte, leading]
                output, state = False, output_state
                yield None

    # Encoders --------------------------------------------------------------------------------

    def encode(self, name, points):
        if name == 'ISO-2022-JP':
            yield from self.e_iso(list(reversed(points)))
            return
        one = {'GBK': self.e_gbk, 'gb18030': self.e_gb18030, 'Big5': self.e_big5, 'EUC-JP': self.e_euc_jp, 'Shift_JIS': self.e_shift,
               'EUC-KR': self.e_korean}[name]
        for c in points:
            yield bytes([c]) if c < 0x80 else one(c)

    def e_gbk(self, c, gbk=True):
        if c == 0xE5E5:
            return c
        if gbk and c == 0x20AC:
            return b'\x80'
        if c in self.side:
            return self.side[c]
        pointer = self.pointers['gb'].get(c)
        if pointer is not None:
            leading, trailing = divmod(pointer, 190)
            return bytes([leading + 0x81, trailing + (0x40 if trailing < 0x3F else 0x41)])
        if gbk:
            return c
        pointer = self.range_pointer(c)
        byte1, pointer = divmod(pointer, 12600)
        byte2, pointer = divmod(pointer, 1260)
        byte3, byte4 = divmod(pointer, 10)
        return bytes([byte1 + 0x81, byte2 + 0x30, byte3 + 0x81, byte4 + 0x30])

    def e_gb18030(self, c):
        return self.e_gbk(c, False)

    def e_big5(self, c):
        pointer = self.pointers['big5'].get(c)
        if pointer is None:
            return c
        leading, trailing = divmod(pointer, 157)
        return bytes([leading + 0x81, trailing + (0x40 if trailing < 0x3F else 0x62)])

    def e_korean(self, c):
        pointer = self.pointers['korean'].get(c)
        return c if pointer is None else bytes([pointer // 190 + 0x81, pointer % 190 + 0x41])

    def e_euc_jp(self, c):
        if c in (0xA5, 0x203E):
            return b'\x5c' if c == 0xA5 else b'\x7e'
        if inside(0xFF61, c, 0xFF9F):
            return bytes([0x8E, c - 0xFF61 + 0xA1])
        pointer = self.pointers['jis0208'].get(0xFF0D if c == 0x2212 else c)
        return c if pointer is None else bytes([pointer // 94 + 0xA1, pointer % 94 + 0xA1])

    def e_shift(self, c):
        if c == 0x80:
            return b'\x80'
        if c in (0xA5, 0x203E):
            return b'\x5c' if c == 0xA5 else b'\x7e'
        if inside(0xFF61, c, 0xFF9F):
            return bytes([c - 0xFF61 + 0xA1])
        pointer = self.pointers['shift'].get(0xFF0D if c == 0x2212 else c)
        if pointer is None:
            return c
        leading, trailing = divmod(pointer, 188)
        return bytes([leading + (0x81 if leading < 0x1F else 0xC1), trailing + (0x40 if trailing < 0x3F else 0x41)])

    def e_iso(self, queue):
        """An error's reference is read from the queue in turn, as the standard's html mode puts it there."""
        state = ASCII
        while True:
            if not queue:
                if state != ASCII:
                    yield b'\x1b(B'
                return
            c = queue.pop()
            if state in (ASCII, ROMAN) and c in (0x0E, 0x0F, 0x1B):
                yield 0xFFFD
                queue += reversed(b'&#65533;')
            elif state == ASCII and c < 0x80:
                yield bytes([c])
            elif state == ROMAN and (c < 0x80 and c not in (0x5C, 0x7E) or c in (0xA5, 0x203E)):
                yield bytes([{0xA5: 0x5C, 0x203E: 0x7E}.get(c, c)])
            elif c < 0x80:
                queue.append(c)
                state = ASCII
                yield b'\x1b(B'
            elif c in (0xA5, 0x203E):
                queue.append(c)
                state = ROMAN
                yield b'\x1b(J'
            else:
                full = 0xFF0D if c == 0x2212 else self.katakana[c - 0xFF61] if inside(0xFF61, c, 0xFF9F) else c
                pointer = self.pointers['jis0208'].get(full)
                if pointer is None:
                    if state == LEAD:
                        queue.append(c)
                        state = ASCII
                        yield b'\x1b(B'
                        continue
                    yield c
                    queue += reversed(b'&#%d;' % c)
                elif state != LEAD:
                    queue.append(c)
                    state = LEAD
                    yield b'\x1b$B'
                else:
                    yield bytes([pointer // 94 + 0x21, pointer % 94 + 0x21])

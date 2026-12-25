"""Counts the instructions this library and encoding_rs take for each byte of a text, by callgrind.

    python3 -I bench/count.py OURS CRATE WORK
    python3 -I bench/count.py --profile OURS WORK OP:LABEL:TEXT...   the functions that take most, for a byte of text

OURS and CRATE are bench/one.cinch and competitors/ built: `PROGRAM OP LABEL FILE`. Each count is the
whole program's less the same program's with `read`, for the text's bytes as they go in. A count is not a
time: it does not see that one instruction may handle 16 bytes, or wait for memory. Both programs must give an
answer of one size, or the line says so.
"""
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SIZE = 1_000_000
WORDS = ('the of and to in is that for it as was with be by on not he his but at are this have from or had an they '
         'which one you were all her she there would their we him been has when who will no more if out so up said').split()


def texts():
    """One text of about SIZE bytes of UTF-8 for each kind, from a fixed seed."""
    rng = random.Random(8)

    def lines(word, space):
        out, size = [], 0
        while size < SIZE:
            line = space.join(word() for _ in range(12)) + '\n'
            out.append(line)
            size += len(line.encode())
        return ''.join(out)

    def of(letters, least=2, most=8):
        return lambda: ''.join(rng.choice(letters) for _ in range(rng.randrange(least, most)))
    hanzi = bytes(b for r in range(0xB0, 0xC8) for c in range(0xA1, 0xFF) for b in (r, c)).decode('gb2312')
    kanji = ''.join(c for r in range(0xB0, 0xC8) for c in bytes(b for t in range(0xA1, 0xFF) for b in (r, t)).decode('euc_jp'))
    kana = ''.join(map(chr, range(0x3042, 0x3094)))
    hangul = bytes(b for r in range(0xB0, 0xC9) for c in range(0xA1, 0xFF) for b in (r, c)).decode('euc_kr')
    big = bytes(b for r in range(0xA4, 0xC6) for c in [*range(0x40, 0x7F), *range(0xA1, 0xFF)] for b in (r, c)).decode('big5')
    russian = ''.join(map(chr, range(0x430, 0x450)))
    accents = of('abcdeilmnoprstuéèàçêô')
    return {
        'English': lines(lambda: rng.choice(WORDS), ' '),
        'French': lines(accents, ' '),
        'Russian': lines(of(russian), ' '),
        'Chinese': lines(of(hanzi), ', '),
        'Chinese, traditional': lines(of(big), ', '),
        'Japanese': lines(of(kana * 6 + kanji), ', '),
        'Korean': lines(of(hangul, 2, 5), ' '),
    }


CASES = [('UTF-8', 'utf-8', t) for t in ('English', 'French', 'Russian', 'Chinese')] + [
    ('UTF-16LE', 'utf-16-le', 'English'), ('UTF-16LE', 'utf-16-le', 'Chinese'),
    ('windows-1252', 'cp1252', 'English'), ('windows-1252', 'cp1252', 'French'), ('windows-1251', 'cp1251', 'Russian'),
    ('gb18030', 'gb18030', 'Chinese'), ('Big5', 'big5', 'Chinese, traditional'), ('Shift_JIS', 'shift_jis', 'Japanese'),
    ('EUC-JP', 'euc_jp', 'Japanese'), ('ISO-2022-JP', 'iso2022_jp', 'Japanese'), ('EUC-KR', 'euc_kr', 'Korean')]


def count(work, program, op, label, path):
    p = subprocess.run(['valgrind', '--tool=callgrind', f'--callgrind-out-file={work}/callgrind.out', program, op, label, path],
                       capture_output=True, text=True)
    m = re.search(r'Collected : (\d+)', p.stderr)
    if p.returncode or not m:
        sys.exit(f'{program} {op} {label} {path}: exit {p.returncode}\n{p.stderr[-2000:]}')
    return int(m[1]), p.stdout


def profile(ours, work, wanted):
    work.mkdir(parents=True, exist_ok=True)
    made = texts()
    for w in wanted:
        op, label, text = w.split(':')
        codec = next(c for n, c, _ in CASES if n == label)
        data = made[text].encode('utf-8' if op == 'encode' else codec)
        (work / 'text').write_bytes(data)
        print('==', w, round(count(work, ours, op, label, str(work / 'text'))[0] / len(data), 2))
        shown = subprocess.run(['callgrind_annotate', '--threshold=97', f'{work}/callgrind.out'], capture_output=True, text=True).stdout
        for m in list(re.finditer(r'^ *([\d,]+) \(.*?\)  \S*?:(\S+)', shown, re.M))[:16]:
            print(f'{int(m[1].replace(",", "")) / len(data):9.2f}  {m[2]}')


def main():
    if sys.argv[1] == '--profile':
        return profile(sys.argv[2], Path(sys.argv[3]), sys.argv[4:])
    ours, crate, work = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    made = texts()
    cases = [(what, op, *case) for op, what in (('valid', 'check'), ('decode', 'decode'), ('encode', 'encode'))
             for case in CASES
             if (label := case[0]) and not (op != 'decode' and label == 'UTF-16LE' or op == 'encode' and label == 'UTF-8'
                                            or op == 'valid' and label != 'UTF-8')]

    def row(n, what, op, label, codec, text):
        at = work / str(n)
        at.mkdir(parents=True, exist_ok=True)
        data = made[text].encode('utf-8' if op == 'encode' else codec)
        path = at / 'text'
        path.write_bytes(data)
        each, answers = [], []
        for program in (ours, crate):
            took, answer = count(at, program, op, label, str(path))
            each.append((took - count(at, program, 'read', label, str(path))[0]) / len(data))
            answers.append(answer)
        differ = '' if answers[0] == answers[1] else f' ANSWERS DIFFER {answers}'
        return f'| {what} {label} | {text} | {each[0]:.2f} | {each[1]:.2f} |{differ}'
    print('| | Text | Ours | encoding_rs |\n| --- | --- | --- | --- |')
    with ThreadPoolExecutor(min(4, len(os.sched_getaffinity(0)))) as pool:
        for line in pool.map(row, range(len(cases)), *zip(*cases)):
            print(line, flush=True)


if __name__ == '__main__':
    main()

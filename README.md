# cinch-encoding

The character encodings of the web, by the WHATWG [Encoding Standard](https://encoding.spec.whatwg.org/), in
[Cinch](https://github.com/iand675/cinch): the job the Rust crate
[encoding_rs](https://github.com/hsivonen/encoding_rs) does for Firefox. **Status: in development.
The library compiles and passes its tests and conformance run. It is slow: counted in
instructions, not timed, it takes 2 to 550 times what encoding_rs does, and 15 to 90 times in 17 of the 28 cases (below).
The Rust and Python packages have not been built.**

## What works

| Part | State |
| --- | --- |
| Finding an encoding by any of its 228 labels | works |
| UTF-8: well-formedness, and decoding with U+FFFD or refusal | works |
| UTF-16LE, UTF-16BE, byte order marks | works |
| The 28 single-byte encodings, x-user-defined and replacement, both ways | works |
| gb18030, GBK, Big5, EUC-KR, EUC-JP, Shift_JIS, ISO-2022-JP, both ways | works |
| Decoding a stream in pieces; encoding_rs's `mem` functions | not planned at first |

The library is `encoding/codec`: `decode`, `decode-strict`, `encode` and `encode-strict`, from bytes to
bytes, with UTF-8 as the text. Rust and Python call it through `cinch-encoding.cinch`
([the package's page](docs/package-readme.md)).

## What is proved, and what is tested

Checked by Cinch at `dd48b4847` with none of our patches. port.json states each claim, with false
versions of it that must be refused:

- **Round trip**, for each character: what UTF-8 writes is read back as the same character, and so are the two
  halves of a UTF-16 character and every byte of x-user-defined.
- **Refusal**, for each character: a byte alone is accepted only below 80, and UTF-8 bytes that are accepted are the one way their character is
  written, and it is a character Unicode allows. So overlong forms, surrogates, characters past U+10FFFF
  and cut or stray bytes are all refused. In UTF-16, half a character alone is an error.
- **Reading is safe:** every access is in bounds, no input traps, every loop ends.
- **No effects:** the library does no input or output and calls no C.

Tested, and not proved: that the loops take the proved steps in order over a whole text; the shortcuts for
runs of ASCII; the standard library's vector validator, whose word that a whole text is UTF-8 is taken; how many bytes one
U+FFFD stands for; labels and byte order marks; and every table. The check program goes through all the
single-byte tables, and it writes every character of Unicode in each East Asian encoding and reads it
back. The standard itself writes some characters as another's bytes, so these do not come back:

| Encoding | Not read back as written |
| --- | --- |
| GBK, gb18030 | 18 private-use characters, from U+E78D to U+E864, read as the characters that replaced them in 2022 |
| EUC-JP, Shift_JIS | U+00A5 and U+203E, read as `\` and `~`; U+2212, read as U+FF0D |
| ISO-2022-JP | the 63 half-width katakana, read as full-width; U+2212, read as U+FF0D |

The `conformance` step asks the library about 185,000 questions. Its judges:

- the web platform tests' own cases, and the standard's steps run as a program. For the rules (errors, marks, U+FFFD)
  these are a real check. For the tables they only show faithful copying, since their answers come
  from the same index files;
- Python's decoders, whose tables have another source. The standard decides where they differ, and the judge
  accepts exactly these differences:

  | Encoding | Byte | The standard | Python |
  | --- | --- | --- | --- |
  | KOI8-U | AE | U+045E, short U, small | U+255D, a box corner |
  | KOI8-U | BE | U+040E, short U, capital | U+256C, a box crossing |
  | windows-1255 | CA | U+05BA, holam haser for vav | none |
  | several | some of 80 to 9F | the control character of that number | none |

  AE and BE are where the Belarusian letter goes; Python keeps KOI8-R's box lines there.

  For the East Asian encodings the standard's index files are held to Python's tables, 245,458
  characters alike and 38 not. `PYTHON_EAST` in [the judge](conformance/judge.py) lists each: 20 in
  gb18030, where Python has the 2005 edition; 11 in Big5 and 7 in EUC-JP, where the two sources chose
  different characters for a symbol such as the wave dash. Characters Python lacks are not compared.

The compiled library agrees with every judge ([the verdict](conformance/verdict.txt)). The questions include
texts of 3 MB in five encodings, whole and with the last byte malformed.


## Speed

Instructions for each byte that goes in, counted by callgrind on texts of about 1 MB (the `count` step,
[bench/count.md](bench/count.md) has every row). A count is not a time, and no time has been measured.

| | Text | Ours | encoding_rs 0.8.44 |
| --- | --- | --- | --- |
| check UTF-8 | English | 5.63 | 0.14 |
| check UTF-8 | Chinese | 50.83 | 0.84 |
| decode UTF-16LE | English | 308.00 | 4.00 |
| decode windows-1252 | English | 446.00 | 0.81 |
| decode gb18030 | Chinese | 738.77 | 29.15 |
| encode windows-1251 | Russian | 3083.38 | 28.10 |
| encode Big5 | Chinese, traditional | 1211.04 | 663.60 |

encoding_rs returns a text that is valid UTF-8 already as it stands, without a copy, and takes the text it encodes
as checked; ours copies the one and checks the other.

## Tables

The modules of `encoding/` named `-data` hold string constants and nothing else.
`tools/tables.py` makes them from the standard's files, and the conformance step makes them again
and compares. `encoding/table` reads them.

## Working here

Cinch runs on another machine, through a runner (cinch-ports' README, "Runners"):

```bash
export CINCH_PORTS_RUNNER=PATH/TO/YOUR/runner.py
python3 ../cinch-ports/run.py fetch          # the standard, the platform tests and the crate
python3 ../cinch-ports/run.py entry -- main.cinch   # the test suite
python3 ../cinch-ports/run.py conformance
python3 ../cinch-ports/run.py source         # the standard, brought into scratch/ to read
```

## Layout

- `encoding/`: the library. `buffer` holds every access to a byte and `table` every read of a table; `utf8`,
  `label`, `single` (the single-byte encodings), `east` (six East Asian ones), `iso2022jp`, `decode` and `encode` build on it, and `codec` is what callers import.
- `main.cinch`: the test suite. `testee.cinch`, `conformance/`: the judged run.
- `cinch-encoding.cinch`, `conformance/routes/`: the exports to Rust and Python, and their cases.
- `proofs/`: the check program, and a false version of each claim that must be refused.

## Licence

Apache-2.0, and BSD-3-Clause for the tables made from the standard's data ([NOTICE](NOTICE),
[LICENSE.whatwg](LICENSE.whatwg)).

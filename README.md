# cinch-encoding

The character encodings of the web, by the WHATWG [Encoding Standard](https://encoding.spec.whatwg.org/), in
[Cinch](https://github.com/iand675/cinch): the job the Rust crate
[encoding_rs](https://github.com/hsivonen/encoding_rs) does for Firefox. **Status: in development.
The library compiles and passes its tests and conformance run. It is slow: counted in
instructions, not timed, it takes 1.3 to 29 times what encoding_rs does, and more than 10 times in 15 of the 28 cases (below).
The Rust and Python packages build and give the same right answers
in 48 cases ([the result](conformance/routes/result.json)); neither is published.**

## What works

| Part | State |
| --- | --- |
| Finding an encoding by any of its 228 labels | works |
| UTF-8: well-formedness, and decoding with U+FFFD or refusal | works |
| UTF-16LE, UTF-16BE, byte order marks | works |
| The 28 single-byte encodings, x-user-defined and replacement, both ways | works |
| gb18030, GBK, Big5, EUC-KR, EUC-JP, Shift_JIS, ISO-2022-JP, both ways | works |
| Decoding a stream in pieces; encoding_rs's `mem` functions | not written yet |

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

The `conformance` step asks the library 294,506 questions. Its judges:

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
| check UTF-8 | English | 0.36 | 0.14 |
| check UTF-8 | Chinese | 2.91 | 0.84 |
| decode UTF-16LE | English | 32.50 | 4.00 |
| decode windows-1252 | English | 23.13 | 0.81 |
| decode gb18030 | Chinese | 623.31 | 29.15 |
| encode windows-1251 | Russian | 352.60 | 28.10 |
| encode Big5 | Chinese, traditional | 874.21 | 663.60 |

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

## Feature coverage

<!-- coverage:begin -->
Counted by function, against the Rust crate encoding_rs 0.8.44, and Python 3.14's codecs where it has more: 108 public functions, of which 103 are planned here.

| | of all functions | of the planned ones |
|---|---|---|
| Code | 9% (10 of 108) | 9% (10 of 103) |
| Tests | 9% (10 of 108) | 9% (10 of 103) |
| Proved in bounds | 9% (10 of 108) | 9% (10 of 103) |
| Proved never to trap | 9% (10 of 108) | 9% (10 of 103) |
| Proved to end | 9% (10 of 108) | 9% (10 of 103) |
| Proved right | 0% (0 of 108) | 0% (0 of 103) |

Code: we have it, for a program in Cinch; what Rust and Python can call is said elsewhere on this page. Tests: its answers were compared with the reference or an official test set. The three proofs of safety are counted apart: in bounds (every read and write by index stays inside its buffer), never to trap, and always to end. All three hold of 9% (10 of 108), which is the one figure the results page gives. Proved right: that it gives the right answer is proved. A function with no read by index, or nothing that can trap, is ticked only where a claim covers it, and a type or a constant has nothing to prove and is not. Computed from the committed list and results, never typed in.

**Not written yet:** `Encoding::for_label_no_replacement`, `Encoding::for_bom`, `Encoding::can_encode_everything`, `Encoding::is_ascii_compatible`, `Encoding::is_single_byte`, `Encoding::decode: the encoding a mark chose`, `Encoding: whether anything was replaced, in the answers of the three decode functions`, `Encoding::encode: the encoding written and whether anything was replaced`, `Encoding::new_decoder`, `Encoding::new_decoder_with_bom_removal`, `Encoding::new_decoder_without_bom_handling`, `Encoding::new_encoder`, `Encoding::ascii_valid_up_to`, `Encoding::iso_2022_jp_ascii_valid_up_to`, `Encoding: equality`, `Encoding: ordering`, `Encoding: Hash`, `Encoding: Serialize and Deserialize`, `Decoder::encoding`, `Decoder::max_utf8_buffer_length`, `Decoder::max_utf8_buffer_length_without_replacement`, `Decoder::decode_to_utf8`, `Decoder::decode_to_str`, `Decoder::decode_to_string`, `Decoder::decode_to_str_without_replacement`, `Decoder::decode_to_string_without_replacement`, `Decoder::decode_to_utf8_without_replacement`, `Decoder::max_utf16_buffer_length`, `Decoder::decode_to_utf16`, `Decoder::decode_to_utf16_without_replacement`, `Decoder::latin1_byte_compatible_up_to`, `Encoder::encoding`, `Encoder::has_pending_state`, `Encoder::max_buffer_length_from_utf8_if_no_unmappables`, `Encoder::max_buffer_length_from_utf8_without_replacement`, `Encoder::encode_from_utf8`, `Encoder::encode_from_utf8_to_vec`, `Encoder::encode_from_utf8_without_replacement`, `Encoder::encode_from_utf8_to_vec_without_replacement`, `Encoder::max_buffer_length_from_utf16_if_no_unmappables`, `Encoder::max_buffer_length_from_utf16_without_replacement`, `Encoder::encode_from_utf16`, `Encoder::encode_from_utf16_without_replacement`, `mem::is_ascii`, `mem::is_basic_latin`, `mem::is_utf8_latin1`, `mem::is_str_latin1`, `mem::is_utf16_latin1`, `mem::is_utf8_bidi`, `mem::is_str_bidi`, `mem::is_utf16_bidi`, `mem::is_char_bidi`, `mem::is_utf16_code_unit_bidi`, `mem::check_utf8_for_latin1_and_bidi`, `mem::check_str_for_latin1_and_bidi`, `mem::check_utf16_for_latin1_and_bidi`, `mem::convert_utf8_to_utf16`, `mem::convert_str_to_utf16`, `mem::convert_utf8_to_utf16_without_replacement`, `mem::convert_utf16_to_utf8_partial`, `mem::convert_utf16_to_utf8`, `mem::convert_utf16_to_str_partial`, `mem::convert_utf16_to_str`, `mem::convert_latin1_to_utf16`, `mem::convert_latin1_to_utf8_partial`, `mem::convert_latin1_to_utf8`, `mem::convert_latin1_to_str_partial`, `mem::convert_latin1_to_str`, `mem::convert_utf8_to_latin1_lossy`, `mem::convert_utf16_to_latin1_lossy`, `mem::decode_latin1`, `mem::encode_latin1_lossy`, `mem::utf16_valid_up_to`, `mem::utf8_latin1_up_to`, `mem::str_latin1_up_to`, `mem::ensure_utf16_validity`, `mem::copy_ascii_to_ascii`, `mem::copy_ascii_to_basic_latin`, `mem::copy_basic_latin_to_ascii`, `codecs: the error handler ignore`, `codecs: the error handler backslashreplace`, `codecs: the error handler namereplace`, `codecs: the error handlers surrogateescape and surrogatepass`, `codecs: the byte order marks as constants`, `codecs: UTF-7`, `codecs: UTF-32`, `codecs: IBM and EBCDIC code pages beyond the standard`, `codecs: the other Mac, Kazakh, Tajik and HP encodings`, `codecs: ISO-8859-1 and ISO-8859-9 as they are, not as windows-1252 and windows-1254`, `codecs: Japanese encodings of 2004 and the other forms of ISO-2022-JP`, `codecs: Johab, and code pages 949 and 950 with their own tables`, `codecs: IDNA, Punycode, unicode_escape and raw_unicode_escape`.

**Partly written, and counted as not written:**

- `The 40 encodings, a constant each`: a name for UTF-8 and the two UTF-16s; the other 37 are found by their label, or by their number with encoding-of

**Left out on purpose:**

- `Debug text of Encoding, Decoder and Encoder`: text for Rust's own debugging
- `codecs: register, register_error, lookup_error and CodecInfo`: Python's own registry and classes for codecs written in Python
- `codecs: open, EncodedFile and the stream classes`: files, which this library does not touch
- `codecs: base64, bz2, hex, quopri, rot13, uu and zlib`: not encodings of text
- `codecs: mbcs and oem`: Windows' own setting, which a pure function cannot read
<!-- coverage:end -->

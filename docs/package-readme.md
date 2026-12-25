# cinch-encoding

Reads and writes text in the character encodings of the web, by the
[Encoding Standard](https://encoding.spec.whatwg.org/) that browsers follow. Written in
[Cinch](https://github.com/iand675/cinch) and compiled to a library: no Cinch is needed to use it.

**In development. Linux on x86-64 only.**

```python
import cinch_encoding as enc

enc.decode("windows-1252", b"caf\xe9", -1)          # b'caf\xc3\xa9', UTF-8 bytes
enc.encode("koi8-r", "Привет €", -1)                # the euro sign becomes &#8364;
enc.encoding_name("latin1")                          # b'windows-1252'
```

- `decode(label_name, input, max_out)`: bytes to UTF-8, as a browser does it. A byte order mark overrides the
  label, and malformed bytes become U+FFFD.
- `decode_strict(label_name, input, max_out)`: malformed bytes are refused, and only the encoding's own mark is
  dropped.
- `encode(label_name, text, max_out)`: UTF-8 to the encoding, with an HTML character reference for a character it
  lacks. `encode_strict` refuses instead. For UTF-16 and `replacement` both write UTF-8, as the
  standard has it.
- `encoding_name(label_name)`: the standard's name for a label.
- `utf8_valid_up_to(input)`: how many bytes from the start are well-formed UTF-8.

`max_out` is the most bytes an answer may have; a negative number sets no limit. A decoded answer is at most
three times its input.

**Refusals** carry a code: 1 an unknown label, 2 malformed bytes, 3 an answer past `max_out`, 4 a
character the encoding lacks, 5 text to encode that is not UTF-8, 6 an encoding not written yet.

**Encodings:** UTF-8, UTF-16, the 28 single-byte encodings, x-user-defined and replacement. Not yet: GBK,
gb18030, Big5, EUC-JP, ISO-2022-JP, Shift_JIS and EUC-KR. There is no decoding of a stream in pieces.

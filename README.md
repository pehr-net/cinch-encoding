# cinch-encoding

The character encodings of the web, by the WHATWG [Encoding Standard](https://encoding.spec.whatwg.org/), in
[Cinch](https://github.com/iand675/cinch): the job the Rust crate
[encoding_rs](https://github.com/hsivonen/encoding_rs) does for Firefox. **Status: in development.
Written, not yet compiled.**

## What works

| Part | State |
| --- | --- |
| Finding an encoding by any of its 228 labels | written |
| UTF-8: well-formedness, and decoding with U+FFFD or refusal | written |
| UTF-16LE, UTF-16BE, byte order marks | written |
| The 28 single-byte encodings, x-user-defined and replacement, both ways | written |
| gb18030, GBK, Big5, EUC-KR, EUC-JP, Shift_JIS, ISO-2022-JP | next; found by label and refused |
| Decoding a stream in pieces; encoding_rs's `mem` functions | not planned at first |

The library is `encoding/codec`: `decode`, `decode-strict`, `encode` and `encode-strict`, from bytes to
bytes, with UTF-8 as the text. Rust and Python call it through `cinch-encoding.cinch`
([the package's page](docs/package-readme.md)).

## What is claimed, and what is tested

Three claims about reading are stated in port.json: every access is in bounds, no input traps, and
every loop ends; and three about effects: the library does no input or output and calls no C. None
has been checked yet.

That the answers are right is tested, not proved. The `conformance` step asks the library about
110,000 questions and judges them three ways: the web platform tests' own cases, the standard's
steps run as a program, and Python's UTF-8 decoder. The same judge has passed the algorithm in a
Python copy, which says nothing about the compiled library.

## Tables

`encoding/label-data.cinch` and `encoding/single-byte-data.cinch` hold string constants and nothing else.
`tools/tables.py` makes them from the standard's files, and the conformance step makes them again
and compares. They are read through cinch-unicode's `unicode/lookup`.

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

- `encoding/`: the library. `buffer` holds every access to a byte; `utf8`, `label`, `decode` and `encode`
  build on it, and `codec` is what callers import.
- `main.cinch`: the test suite. `testee.cinch`, `conformance/`: the judged run.
- `cinch-encoding.cinch`, `conformance/routes/`: the exports to Rust and Python, and their cases.
- `proofs/`: the check program, and a false version of each claim that must be refused.

## Licence

Apache-2.0, and BSD-3-Clause for the tables made from the standard's data ([NOTICE](NOTICE),
[LICENSE.whatwg](LICENSE.whatwg)).

# The instructions this library and encoding_rs take for each byte of a text, by callgrind (bench/count.py).
# A count, so the machine's other work does not change it. Arguments: the optimisation level (2); and to see where
# ours go, for each OP:LABEL:TEXT that follows (decode:gb18030:Chinese), the functions that take most.
set -eo pipefail
CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
  --out "$PORT_CACHE/programs" --opt "${1:-2}" bench/one.cinch 2>&1 | tail -3
cargo build --release --locked --offline --quiet --manifest-path competitors/Cargo.toml --target-dir "$PORT_CACHE/competitors"
if [ $# -gt 1 ]; then
  shift
  python3 -I bench/count.py --profile "$PORT_CACHE/programs/one" "$PORT_CACHE/count" "$@"
  exit
fi
python3 -I bench/count.py "$PORT_CACHE/programs/one" "$PORT_CACHE/competitors/release/encoding-competitors" "$PORT_CACHE/count" |
  tee "$PORT_OUT/count.md"

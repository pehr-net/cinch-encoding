# Ask this library, built by Stage 3, the judge's questions, and judge the answers
# (conformance/judge.py says what is judged); the verdict is printed and brought back (port.json,
# step "conformance"). Argument: the optimisation level (2).
set -eo pipefail
python3 -I tools/tables.py "$PORT_SRC/whatwg" --check
at="$PORT_CACHE/conformance"; mkdir -p "$at"
CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
  --out "$PORT_CACHE/programs" --opt "${1:-2}" testee.cinch 2>&1 | tail -3
python3 -I conformance/judge.py questions "$PORT_SRC" "$at/questions"
# A program runs on 1 GiB of stack unless told otherwise, and a library on its caller's: 2 MiB on a thread of Rust's.
CINCH_STACK_SIZE=2M "$PORT_CACHE/programs/testee" "$at/questions" > "$at/ours"
RESULT="$PORT_OUT/conformance-result.json" python3 -I conformance/judge.py judge "$PORT_SRC" "$at/questions" "$at/ours" | tee "$PORT_OUT/verdict.txt"

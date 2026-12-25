# Entry files of the tree, each built by Stage 3 at --opt 2 and run, whatever became of the one before;
# fails when any did (port.json, step "entry").
set -o pipefail
failed=0
for entry in "$@"; do
  echo "== $entry"
  CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
    --out "$PORT_CACHE/programs" --opt 2 "$entry" --run 2>&1 | tail -60 || { echo "== $entry failed"; failed=1; }
done
exit $failed

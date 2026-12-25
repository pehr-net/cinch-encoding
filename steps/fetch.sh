# The upstreams at upstream.json's commits, into PORT_SRC; runs none of them. Of the web platform
# tests only encoding/ and the licence are checked out (port.json, step "fetch", in the fetch
# sandbox).
set -e
python3 -I -c '
import json
for k, u in json.load(open("upstream.json"))["upstreams"].items():
    print(k, u["repo"], u["commit"])' | while read -r name repo commit; do
  dir="$PORT_SRC/$name"
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$commit" ]; then
    rm -rf "${dir:?}"; git init -q "$dir"
    git -C "$dir" remote add origin "$repo"
    if [ "$name" = wpt ]; then git -C "$dir" sparse-checkout set --no-cone /encoding/ /LICENSE.md; fi
    git -C "$dir" fetch -q --depth 1 --filter=blob:none origin "$commit"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  fi
  git -C "$dir" log -1 --format="$name %H %cs"
done

# The standard, its data files and the web platform tests' encoding directory as fetched, for
# reading (port.json, step "source"). Python packs them: GNU tar needs a system call the sandbox
# refuses.
set -e
python3 -I - <<'PY'
import os, tarfile
skip = lambda t: None if {'.git', 'review-drafts'} & set(t.name.split('/')) else t
with tarfile.open(os.environ['PORT_OUT'] + '/source.tar.gz', 'w:gz') as out:
    for name in ('whatwg', 'wpt/LICENSE.md', 'wpt/encoding'):
        out.add(os.environ['PORT_SRC'] + '/' + name, name, filter=skip)
PY

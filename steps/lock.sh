# The crate competitors/ names, and what it needs, downloaded; then competitors/Cargo.lock, which pins them,
# printed. Runs none of it.
set -e
cargo fetch --quiet --manifest-path competitors/Cargo.toml
cat competitors/Cargo.lock

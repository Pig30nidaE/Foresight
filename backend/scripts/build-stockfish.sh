#!/bin/sh
# Build the checksum-pinned Stockfish 18 release for the CPU that will run it.
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
destination=${1:-"$script_dir/../../.cache/stockfish/stockfish"}
case "$destination" in
    /*) ;;
    *) destination="$PWD/$destination" ;;
esac

work=$(mktemp -d "${TMPDIR:-/tmp}/foresight-stockfish.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

check_sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$2")
    else
        actual=$(shasum -a 256 "$2")
    fi
    if [ "${actual%% *}" != "$1" ]; then
        echo "SHA-256 mismatch: $2" >&2
        exit 1
    fi
}

archive="$work/stockfish-sf_18.tar.gz"
if [ -n "${STOCKFISH_SOURCE_TARBALL:-}" ]; then
    cp "$STOCKFISH_SOURCE_TARBALL" "$archive"
else
    curl -fL --retry 2 -o "$archive" \
        'https://codeload.github.com/official-stockfish/Stockfish/tar.gz/refs/tags/sf_18'
fi
check_sha256 22a195567e3493e7c9ca8bf8fa2339f4ffc876384849ac8a417ff4b919607e7b "$archive"
mkdir "$work/source"
tar -xzf "$archive" --strip-components=1 -C "$work/source"

fetch_network() {
    target="$work/source/src/$1"
    if [ -n "${STOCKFISH_NET_DIR:-}" ]; then
        cp "$STOCKFISH_NET_DIR/$1" "$target"
    else
        curl -fL --retry 2 -o "$target" "https://tests.stockfishchess.org/api/nn/$1" ||
            curl -fL --retry 2 -o "$target" "https://raw.githubusercontent.com/official-stockfish/networks/master/$1"
    fi
    check_sha256 "$2" "$target"
}

fetch_network nn-c288c895ea92.nnue c288c895ea924429ea9092e3f36b2b3c1f00f2a3a4c759ff7e57e79e3b43e4a7
fetch_network nn-37f18f62d772.nnue 37f18f62d772f3107e1d6aaca3898c130c3c86f2ab63e6555fbbca20635a899d

arch=${STOCKFISH_ARCH:-native}
compiler=${STOCKFISH_COMP:-gcc}
darwin_review_default=0
if [ "$(uname -s)" = Darwin ]; then
    compiler=${STOCKFISH_COMP:-clang}
    if [ "$(uname -m)" = arm64 ]; then
        arch=${STOCKFISH_ARCH:-apple-silicon}
        darwin_review_default=1
    fi
fi
darwin_review=${STOCKFISH_DARWIN_REVIEW_OPTIMIZATIONS:-$darwin_review_default}
case "$darwin_review" in
    0) ;;
    1)
        if [ "$darwin_review_default" != 1 ]; then
            echo "Darwin review optimizations require macOS arm64" >&2
            exit 1
        fi
        patch -d "$work/source" -p1 -F 0 -i "$script_dir/stockfish-darwin-review.patch"
        ;;
    *)
        echo "STOCKFISH_DARWIN_REVIEW_OPTIMIZATIONS must be 0 or 1" >&2
        exit 1
        ;;
esac
jobs=${STOCKFISH_BUILD_JOBS:-$(getconf _NPROCESSORS_ONLN)}
if [ "$jobs" -gt 8 ]; then
    jobs=8
fi
make -C "$work/source/src" -j"$jobs" profile-build ARCH="$arch" COMP="$compiler"

mkdir -p "$(dirname "$destination")"
install -m 755 "$work/source/src/stockfish" "$destination"
# Keep the upstream license, source archive and any applied changes alongside
# the binary. The two verified NNUE files are embedded in the executable.
install -m 644 "$work/source/Copying.txt" "$(dirname "$destination")/stockfish-Copying.txt"
install -m 644 "$archive" "$(dirname "$destination")/stockfish-sf_18.tar.gz"
if [ "$darwin_review" = 1 ]; then
    install -m 644 "$script_dir/stockfish-darwin-review.patch" "$destination.darwin-review.patch"
else
    rm -f "$destination.darwin-review.patch"
fi
printf 'Built Stockfish 18 (%s, %s, Darwin review optimizations=%s): %s\n' "$arch" "$compiler" "$darwin_review" "$destination"

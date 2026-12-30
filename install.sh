#!/usr/bin/env bash
# Tone Wizard installer for Linux:   bash install.sh
# Options are passed on:             bash install.sh --dir ~/ToneWizard --model small --yes
# Installs nothing system-wide except, if you agree, the Vulkan driver package an AMD/Intel graphics card needs.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PY_TAG=20261123; PY_VER=3.13.18
PY_FILE="cpython-$PY_VER+$PY_TAG-x86_64-unknown-linux-gnu-install_only.tar.gz"
PY_SHA=7d42d8c2da1e5beeddc4aa086faccb7438b1676e2e14bdf65f06e9a5d0ae9aea
die() { echo "  x $*" >&2; exit 1; }

[ "$(uname -m)" = x86_64 ] || die "Tone Wizard needs a 64-bit Intel or AMD computer (this is $(uname -m))."
[ "$EUID" -ne 0 ] || die "please run this as your normal user, without sudo."
for c in curl tar sha256sum; do command -v $c >/dev/null || die "'$c' is missing; install it with your package manager."; done
[ -f "$HERE/installer/setup.py" ] || die "installer/setup.py is missing; download the whole Tone Wizard folder."

missing=""
ldconfig -p 2>/dev/null | grep -q libgomp.so.1 || missing="libgomp"
if ! command -v nvidia-smi >/dev/null; then ldconfig -p 2>/dev/null | grep -q libvulkan.so.1 || missing="$missing vulkan"; fi
if [ -n "$missing" ]; then
  pk=""
  if command -v apt-get >/dev/null; then pk="sudo apt-get install -y libgomp1 libvulkan1 mesa-vulkan-drivers"
  elif command -v dnf >/dev/null; then pk="sudo dnf install -y libgomp vulkan-loader mesa-vulkan-drivers"
  elif command -v pacman >/dev/null; then pk="sudo pacman -S --needed --noconfirm gcc-libs vulkan-icd-loader"
  elif command -v zypper >/dev/null; then pk="sudo zypper --non-interactive install libgomp1 libvulkan1"; fi
  echo "  Missing for the AI engine:$missing"
  if [ -n "$pk" ]; then
    read -rp "  Install with: $pk  ? (Y/n) " a </dev/tty || a=n
    [[ "${a,,}" == n* ]] || $pk || echo "  ! that did not work; going on without it"
  fi
fi

cache="${XDG_CACHE_HOME:-$HOME/.cache}/tone-wizard"; mkdir -p "$cache"
file="$cache/$PY_FILE"
good() { [ -f "$1" ] && echo "$PY_SHA  $1" | sha256sum -c --status; }
if ! good "$file"; then
  echo "  Getting a private copy of Python (nothing is installed on your system)..."
  curl -fL --retry 5 --progress-bar -o "$file.part" "https://github.com/astral-sh/python-build-standalone/releases/download/$PY_TAG/${PY_FILE//+/%2B}" || die "download failed; check your internet connection."
  good "$file.part" || { rm -f "$file.part"; die "the download arrived damaged; run me again."; }
  mv "$file.part" "$file"
fi
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
tar -xzf "$file" -C "$tmp"; touch "$tmp/PORTABLE"
rc=0; "$tmp/python/bin/python3" -I -B "$HERE/installer/setup.py" --no-start "$@" || rc=$?
[ $rc -ne 3 ] || exit 0          # quit or removed
[ $rc -eq 0 ] || exit $rc
home="$(cat "$cache/last-install" 2>/dev/null || true)"
rm -rf "$tmp"; trap - EXIT
if [ -t 0 ] && [ -x "$home/tone-wizard" ]; then
  read -rp "  Start Tone Wizard now? (Y/n) " a || a=n
  [[ "${a,,}" == n* ]] || exec "$home/tone-wizard"
fi

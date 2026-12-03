#!/usr/bin/env bash
# Voxdesk installer: virtualenv + engines + desktop menu entry.
# Usage: ./install.sh [--cpu] [--chatterbox] [--no-kokoro] [--no-piper]
#
# Kokoro currently supports Python 3.10–3.12. If your system Python is newer, the script uses
# `uv` (https://docs.astral.sh/uv/) or an installed python3.12/3.11/3.10 for the virtualenv.
set -euo pipefail
cd "$(dirname "$0")"
HERE="$(pwd)"

CPU=0; CHATTERBOX=0; KOKORO=1; PIPER=1
for a in "$@"; do
  case "$a" in
    --cpu) CPU=1 ;;
    --chatterbox) CHATTERBOX=1 ;;
    --no-kokoro) KOKORO=0 ;;
    --no-piper) PIPER=0 ;;
    *) echo "unknown option $a"; exit 1 ;;
  esac
done

missing=()
command -v ffmpeg >/dev/null || missing+=(ffmpeg)
command -v espeak-ng >/dev/null || missing+=(espeak-ng)
if ((${#missing[@]})); then
  echo "Recommended system packages missing: ${missing[*]}"
  echo "  Debian/Ubuntu: sudo apt install ${missing[*]}"
  echo "  Fedora:        sudo dnf install ${missing[*]}"
  echo "  Arch:          sudo pacman -S ${missing[*]}"
  echo "(continuing – MP3/Opus export needs ffmpeg, Kokoro non-English voices need espeak-ng)"
  echo
fi

# ---- pick a Python that the engines support (3.10–3.12)
pyver() { "$1" -c 'import sys; print("%d%02d" % sys.version_info[:2])' 2>/dev/null || echo 0; }
PY=""
for cand in ${PYTHON:-} python3.12 python3.11 python3.10 python3; do
  if command -v "$cand" >/dev/null; then
    v=$(pyver "$cand")
    if [ "$v" -ge 310 ] && [ "$v" -le 312 ]; then PY="$cand"; break; fi
  fi
done

USE_UV=0
if [ ! -d .venv ]; then
  if [ -n "$PY" ]; then
    echo "Using $PY ($($PY --version))"
    "$PY" -m venv .venv
  elif command -v uv >/dev/null; then
    echo "System Python is too new for Kokoro – creating a Python 3.12 venv with uv"
    uv venv --python 3.12 .venv
    USE_UV=1
  else
    echo "No Python 3.10–3.12 found, and uv is not installed."
    echo "Kokoro needs Python ≤ 3.12. Install uv and re-run:"
    echo "    curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo "or install python3.12 from your distribution, or run with --no-kokoro."
    if [ "$KOKORO" = 1 ]; then exit 1; fi
    python3 -m venv .venv
  fi
fi
. .venv/bin/activate
[ -x .venv/bin/pip ] || USE_UV=1
pipi() { if [ "$USE_UV" = 1 ]; then uv pip install --python .venv/bin/python "$@"; else pip install "$@"; fi; }
[ "$USE_UV" = 1 ] || pip install -U pip wheel

if [ "$CPU" = 1 ] || ! command -v nvidia-smi >/dev/null; then
  if [ "$KOKORO" = 1 ] || [ "$CHATTERBOX" = 1 ]; then
    echo "Installing CPU-only PyTorch (no NVIDIA GPU detected or --cpu given; ~200 MB instead of ~3 GB)"
    pipi torch --index-url https://download.pytorch.org/whl/cpu || true
  fi
fi

extras="dev"
[ "$KOKORO" = 1 ] && extras="$extras,kokoro"
[ "$PIPER" = 1 ] && extras="$extras,piper"
pipi -e ".[${extras}]"
# Chatterbox pins old torch/numpy; install it separately without those pins
[ "$CHATTERBOX" = 1 ] && "$HERE/install_chatterbox.sh"

# ---- menu entry + icon
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
mkdir -p "$APPS" "$ICONS"
cp "$HERE/packaging/voxdesk.svg" "$ICONS/voxdesk.svg"
sed "s|@EXEC@|$HERE/.venv/bin/voxdesk|" "$HERE/packaging/voxdesk.desktop.in" > "$APPS/voxdesk.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true

# ---- put `voxdesk` and `voxdesk-cli` on PATH (~/.local/bin)
BIN="$HOME/.local/bin"
mkdir -p "$BIN"
ln -sf "$HERE/.venv/bin/voxdesk" "$BIN/voxdesk"
ln -sf "$HERE/.venv/bin/voxdesk-cli" "$BIN/voxdesk-cli"

echo
echo "Done. Start Voxdesk from your app menu, or run:  voxdesk"
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Note: $BIN is not on your PATH yet. Open a new terminal, or run:  export PATH=\"$BIN:\$PATH\"" ;;
esac

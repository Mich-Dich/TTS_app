#!/usr/bin/env bash
# Install the Chatterbox engine (voice cloning) into Voxdesk's virtualenv.
#
# Why not `pip install chatterbox-tts`?
#  * The system Python is "externally managed" (PEP 668) – packages belong in .venv.
#  * chatterbox-tts pins torch==2.6.0 / numpy<2 / gradio. That would downgrade the
#    torch Kokoro already uses (and torch 2.6 lacks support for the newest NVIDIA GPUs).
#    Chatterbox runs fine on current torch, so we install it without its pins and add
#    the libraries it actually needs.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "No .venv found – run ./install.sh first."
  exit 1
fi
PY=.venv/bin/python
if command -v uv >/dev/null; then
  pipi() { uv pip install --python "$PY" "$@"; }
elif "$PY" -m pip --version >/dev/null 2>&1; then
  pipi() { "$PY" -m pip install "$@"; }
else
  echo "Neither uv nor pip is available for .venv. Install uv:"
  echo "    curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi

echo "Python in .venv: $($PY --version)"
"$PY" -c 'import torch; print("Keeping torch", torch.__version__, "· CUDA:", torch.cuda.is_available())' \
  || { echo "torch is missing in .venv"; pipi torch; }

# torchaudio from the same index family as torch, without touching torch itself
"$PY" -c 'import torchaudio' 2>/dev/null || pipi torchaudio

pipi --no-deps "chatterbox-tts>=0.1.7"
pipi librosa==0.11.0 s3tokenizer "transformers==5.2.0" "diffusers==0.29.0" "resemble-perth>=1.0.0" \
     conformer==0.3.2 safetensors spacy-pkuseg pykakasi==2.3.0 pyloudnorm omegaconf einops onnx
# resemble-perth (Chatterbox's audio watermark) still imports pkg_resources, which setuptools 81+
# removed; without it the watermarker silently becomes None and loading Chatterbox fails.
pipi "setuptools<81"

echo
"$PY" - <<'EOF'
import warnings; warnings.filterwarnings("ignore")
import torch
import perth
from chatterbox.tts import ChatterboxTTS  # noqa: F401
assert perth.PerthImplicitWatermarker is not None, "resemble-perth failed to import (pkg_resources?)"
try:
    import kokoro  # noqa: F401
    k = "Kokoro still works"
except Exception as e:  # noqa: BLE001
    k = f"WARNING: Kokoro no longer imports ({e})"
print("OK: Chatterbox installed.", k, "| torch", torch.__version__,
      "| GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none (CPU – slow)")
EOF
echo "Restart Voxdesk, pick Chatterbox as engine, then File ▸ Add my voice…"
echo "(First use downloads the model from Hugging Face, ~3 GB.)"

#!/bin/bash
# Toplantı kaydı - Linux başlatıcı:  ./baslat_linux.sh
# Ses: PulseAudio/PipeWire (hoparlör için "Monitor of ..." kaynağı). Ekran kareleri: X11 (ffmpeg x11grab).
cd "$(dirname "$0")" || exit 1
command -v ffmpeg >/dev/null || echo "UYARI: ffmpeg yok (ekran kareleri alınamaz): sudo apt install ffmpeg"
if [ ! -x .venv/bin/python ]; then
  echo "İlk çalıştırma: Python ortamı kuruluyor (birkaç dakika)…"
  python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -r requirements-linux.txt || exit 1
fi
if command -v nvidia-smi >/dev/null && [ ! -f .venv/gpu_kurulu ]; then
  echo "NVIDIA kart bulundu, CUDA kütüphaneleri kuruluyor…"
  .venv/bin/pip install -r requirements-gpu.txt && touch .venv/gpu_kurulu
fi
# pip ile gelen CUDA kütüphanelerini ctranslate2 bulsun
LIBS=$(.venv/bin/python -c 'import glob,os,site;print(":".join(glob.glob(os.path.join(site.getsitepackages()[0],"nvidia","*","lib"))))' 2>/dev/null)
export LD_LIBRARY_PATH="$LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
.venv/bin/python kayit_web.py

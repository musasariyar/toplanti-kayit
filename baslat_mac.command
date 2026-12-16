#!/bin/bash
# Toplantı kaydı - Mac başlatıcı (Finder'da çift tıkla). Terminal penceresi açık kaldıkça arayüz çalışır.
cd "$(dirname "$0")" || exit 1
command -v ffmpeg >/dev/null || [ -x /opt/homebrew/bin/ffmpeg ] || { echo "ffmpeg yok: brew install ffmpeg"; read -r; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "İlk çalıştırma: Python ortamı kuruluyor (birkaç dakika)…"
  python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -r requirements-mac.txt \
    || { echo "Kurulum başarısız."; read -r; exit 1; }
fi
.venv/bin/python kayit_web.py

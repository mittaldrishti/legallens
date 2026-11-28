#!/usr/bin/env bash
# Usage:  ./run.sh            lite install (small, recommended)
#         ML=1 ./run.sh       also install deep-learning extras (needs ~2 GB free)
#         EXTRA=1 ./run.sh    also install PyMuPDF + OCR helpers
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q --no-cache-dir -r requirements.txt
[ "$EXTRA" = "1" ] && pip install -q --no-cache-dir -r requirements-extra.txt
[ "$ML" = "1" ] && pip install -q --no-cache-dir -r requirements-ml.txt
[ -f .env ] || cp .env.example .env
python server.py

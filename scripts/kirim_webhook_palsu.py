"""Tiru panggilan webhook Fonnte ke server lokal / URL ngrok.

Berguna untuk memastikan endpoint /webhook bisa diakses SEBELUM disambungkan ke Fonnte.
Balasan bot akan dikirim lewat Fonnte (atau hanya dicetak di log jika FONNTE_DRY_RUN=true).

    python scripts/kirim_webhook_palsu.py --pesan "antrean"
    python scripts/kirim_webhook_palsu.py --url https://xxxx.ngrok-free.app/webhook --pesan "antrean"
"""

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8000/webhook")
ap.add_argument("--pesan", required=True)
ap.add_argument("--pengirim", default=settings.owner_wa_number)
args = ap.parse_args()

payload = {"device": "628000000000", "sender": args.pengirim, "message": args.pesan,
           "name": "Uji", "member": "", "timestamp": int(time.time()),
           "inboxid": f"uji-{time.time_ns()}"}
url = args.url
if settings.webhook_secret and "secret=" not in url:
    url += ("&" if "?" in url else "?") + "secret=" + settings.webhook_secret
req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                             headers={"Content-Type": "application/json",
                                      "ngrok-skip-browser-warning": "1"})
with urllib.request.urlopen(req, timeout=30) as r:
    print(r.status, r.read().decode())
print("Lihat log server / WhatsApp pemilik untuk balasan bot.", file=sys.stderr)

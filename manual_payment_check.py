
import json
import time
import hmac
import hashlib
import os
import urllib.request
import urllib.error

from dotenv import load_dotenv

load_dotenv()

secret = os.getenv("PAYMENT_WEBHOOK_SECRET")

if not secret:
    raise RuntimeError(
        "PAYMENT_WEBHOOK_SECRET is missing from .env"
    )

timestamp = str(int(time.time()))

payload = {
    "id": "pay_test_order_015",
    "type": "payment.succeeded",
    "data": {
        "order_id": 15,
        "amount": 900
    }
}

body = json.dumps(
    payload,
    separators=(",", ":")
).encode()

signed_payload = timestamp.encode() + b"." + body

signature = hmac.new(
    secret.encode(),
    signed_payload,
    hashlib.sha256
).hexdigest()

request = urllib.request.Request(
    "http://127.0.0.1:8000/api/payments/webhook",
    data=body,
    headers={
        "Content-Type": "application/json",
        "X-Signature": f"t={timestamp},v1={signature}"
    },
    method="POST"
)

try:
    with urllib.request.urlopen(request) as response:
        print("HTTP:", response.status)
        print(response.read().decode())

except urllib.error.HTTPError as error:
    print("HTTP:", error.code)
    print(error.read().decode())

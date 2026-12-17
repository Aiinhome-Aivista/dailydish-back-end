"""Stateless, image-based CAPTCHA.

* The answer is NEVER sent to the client - only a PNG image (glyphs are rasterised, so the
  text cannot be read from the response body) and a signed token (`captcha_id`).
* The token carries an HMAC of the answer + expiry, so no server-side storage is needed and it
  works across multiple gunicorn workers. A small in-process set additionally blocks re-use of a
  solved token within the same worker (best effort; the rate limiter bounds the rest).
* Needs: Pillow. Secret: CAPTCHA_SECRET (falls back to a key derived from JWT_SECRET).
"""
import base64
import hashlib
import hmac
import io
import json
import os
import random
import secrets
import threading
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CAPTCHA_EXPIRY_SECONDS = 120
CAPTCHA_LENGTH = 6
# No 0/O, 1/I/L, 5/S, 2/Z lookalikes.
CAPTCHA_CHARS = "ABCDEFGHJKMNPQRTUVWXY346789"

_used = {}  # nonce -> expiry
_used_lock = threading.Lock()


def _key() -> bytes:
    secret = os.getenv("CAPTCHA_SECRET") or os.getenv("JWT_SECRET") or ""
    if not secret:
        raise RuntimeError("CAPTCHA_SECRET or JWT_SECRET must be set")
    return hmac.new(secret.encode(), b"dailydish-captcha-v1", hashlib.sha256).digest()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _answer_mac(nonce: str, answer: str) -> str:
    return hmac.new(_key(), f"{nonce}|{answer}".encode(), hashlib.sha256).hexdigest()


def _sign(payload: str) -> str:
    return hmac.new(_key(), payload.encode(), hashlib.sha256).hexdigest()


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)  # scalable font (Pillow >= 10.1)
    except TypeError:
        return ImageFont.load_default()


def _render(text: str) -> str:
    """Return a transparent-background PNG as a data URI (dark glyphs, noise, distortion)."""
    rnd = random.SystemRandom()
    width, height = 220, 70
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    font = _font(40)
    x = 12
    for ch in text:
        glyph = Image.new("RGBA", (56, 60), (0, 0, 0, 0))
        ImageDraw.Draw(glyph).text((8, 6), ch, font=font, fill=(20, 20, 20, 255))
        glyph = glyph.rotate(rnd.uniform(-28, 28), resample=Image.BICUBIC, expand=False)
        img.alpha_composite(glyph, (x, rnd.randint(2, 10)))
        x += rnd.randint(30, 34)

    draw = ImageDraw.Draw(img)
    for _ in range(5):  # strike-through lines
        draw.line(
            [(rnd.randint(0, 40), rnd.randint(8, height - 8)), (rnd.randint(width - 40, width), rnd.randint(8, height - 8))],
            fill=(20, 20, 20, 200), width=rnd.randint(1, 2),
        )
    for _ in range(140):  # speckle
        draw.point((rnd.randint(0, width - 1), rnd.randint(0, height - 1)), fill=(20, 20, 20, 255))

    # Wave distortion.
    amp, period, phase = rnd.uniform(2.0, 3.5), rnd.uniform(40, 60), rnd.uniform(0, 6.28)
    src = img.copy()
    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    import math
    for col in range(width):
        shift = int(amp * math.sin(2 * math.pi * col / period + phase))
        out.paste(src.crop((col, 0, col + 1, height)), (col, shift))
    out = out.filter(ImageFilter.SMOOTH_MORE)

    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def generate_captcha():
    """Return (captcha_id, captcha_image_data_uri). The answer is not returned."""
    answer = "".join(secrets.choice(CAPTCHA_CHARS) for _ in range(CAPTCHA_LENGTH))
    nonce = secrets.token_hex(8)
    expires = int(time.time()) + CAPTCHA_EXPIRY_SECONDS
    payload = _b64e(json.dumps({"n": nonce, "e": expires, "m": _answer_mac(nonce, answer)}, separators=(",", ":")).encode())
    captcha_id = f"{payload}.{_sign(payload)}"
    return captcha_id, _render(answer)


def verify_captcha(captcha_id, user_input) -> bool:
    try:
        payload, sig = str(captcha_id).split(".", 1)
        if not hmac.compare_digest(sig, _sign(payload)):
            return False
        data = json.loads(_b64d(payload))
        nonce, expires, mac = data["n"], int(data["e"]), data["m"]
    except Exception:
        return False

    now = time.time()
    if now > expires:
        return False

    with _used_lock:
        for k in [k for k, v in _used.items() if v < now]:
            _used.pop(k, None)
        if nonce in _used:
            return False
        _used[nonce] = expires  # one-time use (per worker)

    answer = str(user_input or "").strip().upper()
    return hmac.compare_digest(_answer_mac(nonce, answer), mac)

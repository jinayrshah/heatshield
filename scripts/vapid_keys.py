"""Print a new VAPID key pair for Web Push (B2).

Run once on the server and put the two lines in .env:

    python -m scripts.vapid_keys >> .env

The keys are printed, not stored anywhere else. Keep the private key secret.
Changing the keys later makes every browser subscribe again.
"""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def make_keys() -> tuple[str, str]:
    """Return (public, private), both base64url: the public key as the
    uncompressed P-256 point browsers expect, the private key as the raw 32-byte
    scalar that pywebpush accepts."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return _b64url(public), _b64url(private)


if __name__ == "__main__":
    pub, priv = make_keys()
    print(f"VAPID_PUBLIC_KEY={pub}")
    print(f"VAPID_PRIVATE_KEY={priv}")

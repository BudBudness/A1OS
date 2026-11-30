"""Password hashing helpers used by platform API authentication."""

import hashlib
import secrets


def hash_password(password: str, iterations: int = 200_000) -> str:
    salt = secrets.token_bytes(16).hex()
    derived_key = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), iterations
    )
    return f"pbkdf2_sha256${iterations}${salt}${derived_key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, raw_iterations, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(raw_iterations)
        if iterations <= 0:
            return False
        derived_key = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), iterations
        )
        return secrets.compare_digest(derived_key.hex(), expected)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False

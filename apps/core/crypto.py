"""Field encryption (Fernet/AES-128-CBC+HMAC) and keyed lookup hashes.

* Encrypted values can be decrypted only with FIELD_ENCRYPTION_KEY (supports rotation: a comma-separated
  list where the first key encrypts and all keys decrypt).
* Lookup hashes use HMAC-SHA256 with a separate HASH_PEPPER so equality checks (e.g. duplicate CNIC) work
  without storing or indexing plaintext.
"""
import hashlib
import hmac
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import models


def _fernet():
    keys = [k.strip() for k in settings.FIELD_ENCRYPTION_KEY.split(",") if k.strip()]
    return MultiFernet([Fernet(k.encode()) for k in keys])


def encrypt_str(value: str) -> str:
    if value in (None, ""):
        return ""
    return _fernet().encrypt(value.encode()).decode()


def decrypt_str(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # pragma: no cover - indicates key misconfiguration
        raise ValueError("Unable to decrypt field: wrong FIELD_ENCRYPTION_KEY") from exc


def keyed_hash(value: str, purpose: str) -> str:
    msg = f"{purpose}:{value}".encode()
    return hmac.new(settings.HASH_PEPPER.encode(), msg, hashlib.sha256).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(fileobj) -> str:
    digest = hashlib.sha256()
    fileobj.seek(0)
    for chunk in iter(lambda: fileobj.read(65536), b""):
        digest.update(chunk)
    fileobj.seek(0)
    return digest.hexdigest()


def canonical_json(data) -> str:
    """Deterministic serialisation used before hashing agreement content."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def canonical_hash(data) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


class EncryptedTextField(models.TextField):
    """Transparently encrypts on save and decrypts on load. Not searchable by design."""

    def from_db_value(self, value, expression, connection):
        return decrypt_str(value) if value else value

    def to_python(self, value):
        return value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return encrypt_str(value) if value else value

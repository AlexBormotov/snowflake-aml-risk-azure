"""The Snowflake key is read in memory, whatever mode the bind mount reports for the file (PLAN-002 A6)."""

import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from loader.load_dev import snowflake_private_key


@pytest.fixture
def key_file(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "snowflake.p8"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(b"right"),
        )
    )
    os.chmod(path, 0o666)  # what Docker Desktop on Windows reports for a bind-mounted file
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY_PATH", str(path))
    return key


def test_a_key_file_writable_by_others_is_decrypted_with_the_passphrase(key_file, monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE", "right")
    assert snowflake_private_key().public_key().public_numbers() == key_file.public_key().public_numbers()


def test_a_wrong_passphrase_fails(key_file, monkeypatch):
    monkeypatch.setenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE", "wrong")
    with pytest.raises(ValueError):
        snowflake_private_key()

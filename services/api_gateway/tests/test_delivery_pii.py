import pytest
from cryptography.fernet import Fernet

from app.security.delivery_pii import (
    DeliveryPiiCiphertextError,
    DeliveryPiiEncryptionKeyError,
    decrypt_delivery_pii,
    encrypt_delivery_pii,
)


def test_delivery_pii_round_trip() -> None:
    encryption_key = Fernet.generate_key().decode()
    plaintext = "Customer address and phone"

    encrypted_value = encrypt_delivery_pii(
        value=plaintext,
        encryption_key=encryption_key,
    )

    assert encrypted_value != plaintext
    assert (
        decrypt_delivery_pii(
            encrypted_value=encrypted_value,
            encryption_key=encryption_key,
        )
        == plaintext
    )


def test_decrypts_ciphertext_created_by_previous_cryptography_version() -> None:
    # Created by cryptography 46 with a public test key and test plaintext.
    key = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
    ciphertext = (
        "gAAAAABq5kEvKUMqmMuCxoV3By3kB0TyW62aYXz0-WTx2Hgrt-tlFBSUM-s3"
        "v6zYnPWmAc-016geU5sXAwvkij-dwCdGZUlqScNytfPymXEPtPWfJ5p_xBg="
    )

    assert decrypt_delivery_pii(ciphertext, key) == "ci-fixture-address"


def test_delivery_pii_rejects_an_invalid_key() -> None:
    with pytest.raises(DeliveryPiiEncryptionKeyError):
        encrypt_delivery_pii(
            value="Customer phone",
            encryption_key="not-a-valid-key",
        )


def test_delivery_pii_rejects_invalid_ciphertext() -> None:
    encryption_key = Fernet.generate_key().decode()

    with pytest.raises(DeliveryPiiCiphertextError):
        decrypt_delivery_pii(
            encrypted_value="not-a-valid-token",
            encryption_key=encryption_key,
        )

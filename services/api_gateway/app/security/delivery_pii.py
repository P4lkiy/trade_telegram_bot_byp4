from cryptography.fernet import Fernet, InvalidToken


class DeliveryPiiEncryptionKeyError(ValueError):
    pass


class DeliveryPiiCiphertextError(ValueError):
    pass


def build_delivery_pii_fernet(encryption_key: str) -> Fernet:
    if not encryption_key:
        raise DeliveryPiiEncryptionKeyError("Delivery PII encryption key is missing")

    try:
        return Fernet(encryption_key.encode())
    except (TypeError, ValueError) as error:
        raise DeliveryPiiEncryptionKeyError(
            "Delivery PII encryption key is invalid",
        ) from error


def encrypt_delivery_pii(
    value: str,
    encryption_key: str,
) -> str:
    if not value:
        raise ValueError("Delivery PII value must not be empty")

    return build_delivery_pii_fernet(encryption_key).encrypt(value.encode()).decode()


def decrypt_delivery_pii(
    encrypted_value: str,
    encryption_key: str,
) -> str:
    try:
        return (
            build_delivery_pii_fernet(encryption_key)
            .decrypt(encrypted_value.encode())
            .decode()
        )
    except InvalidToken as error:
        raise DeliveryPiiCiphertextError(
            "Delivery PII ciphertext is invalid",
        ) from error

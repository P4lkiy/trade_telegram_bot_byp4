import pytest

from app.security.access_code_crypto import (
    ACCESS_CODE_ALPHABET,
    AccessCodeFormatError,
    calculate_access_code_digest,
    generate_access_code,
    normalize_access_code,
)


def test_generate_access_code_has_human_friendly_format() -> None:
    access_code = generate_access_code()

    groups = access_code.split("-")
    normalized_code = access_code.replace("-", "")

    assert len(groups) == 5
    assert all(len(group) == 4 for group in groups)
    assert set(normalized_code) <= set(ACCESS_CODE_ALPHABET)


def test_normalize_access_code_accepts_formatting_variants() -> None:
    assert normalize_access_code("abcd-efgh-jklm-npqr-stuv") == "ABCDEFGHJKLMNPQRSTUV"


def test_calculate_access_code_digest_is_stable_for_same_code() -> None:
    secret = "a" * 64

    digest = calculate_access_code_digest(
        access_code="ABCD-EFGH-JKLM-NPQR-STUV",
        secret=secret,
    )

    assert digest == calculate_access_code_digest(
        access_code="abcd efgh-jklm-npqr-stuv",
        secret=secret,
    )
    assert len(digest) == 64


@pytest.mark.parametrize(
    "access_code",
    [
        "",
        "ABCD-EFGH-JKLM-NPQR-STU",
        "ABCD-EFGH-JKLM-NPQR-STU0",
    ],
)
def test_normalize_access_code_rejects_invalid_code(
    access_code: str,
) -> None:
    with pytest.raises(AccessCodeFormatError):
        normalize_access_code(access_code)


def test_access_code_digest_depends_on_code_and_secret() -> None:
    access_code = "ABCD-EFGH-JKLM-NPQR-STUV"
    digest = calculate_access_code_digest(
        access_code=access_code,
        secret="a" * 64,
    )

    assert digest != calculate_access_code_digest(
        access_code="ABCD-EFGH-JKLM-NPQR-STUW",
        secret="a" * 64,
    )
    assert digest != calculate_access_code_digest(
        access_code=access_code,
        secret="b" * 64,
    )

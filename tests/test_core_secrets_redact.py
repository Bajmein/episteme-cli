"""``redact_secrets``, ``has_new_secrets`` and the placeholder rules of ``core.secrets``."""

from __future__ import annotations

import pytest

from episteme.core.errors import EpistemeError
from episteme.core.secrets import (
    REDACTED,
    _reject_secrets,
    find_secrets,
    has_new_secrets,
    redact_secrets,
)

REAL = "aB3dE5fG7hJ9kL1m"
PEM = "-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"


def test_an_assigned_value_is_redacted_and_the_key_is_kept() -> None:
    assert redact_secrets(f"password = {REAL}") == f"password = {REDACTED}"


def test_a_url_password_is_redacted() -> None:
    text = f"git clone https://user:{REAL}@host/repo"

    assert REAL not in redact_secrets(text)


def test_a_private_key_goes_whole() -> None:
    assert redact_secrets(f"before\n{PEM}\nafter") == f"before\n{REDACTED}\nafter"


def test_a_key_hidden_with_zero_width_characters_is_redacted_after_normalising() -> None:
    hidden = "pass\u200bword = " + REAL

    assert REAL not in redact_secrets(hidden)


def test_text_without_credentials_is_returned_as_it_is() -> None:
    assert redact_secrets("nothing to hide here") == "nothing to hide here"


@pytest.mark.parametrize("value", ["$DB_PASSWORD", "${DB_PASSWORD}", "<your-password>", "xxxxxxxx"])
def test_placeholders_are_not_credentials(value: str) -> None:
    assert find_secrets(f"password = {value}") is None


def test_a_new_secret_is_detected_and_an_old_one_is_not() -> None:
    old = f"password = {REAL}"

    assert has_new_secrets(f"{old}\nkey = value", old) is False
    assert has_new_secrets("password = zZ9yY8xX7wW6vV5u", old) is True


def test_a_secret_nested_in_a_value_is_rejected_with_the_field_name() -> None:
    with pytest.raises(EpistemeError, match="tags looks like a secret"):
        _reject_secrets("tags", {"k": [f"password = {REAL}"]})


def test_a_clean_nested_value_is_accepted() -> None:
    _reject_secrets("tags", {"k": ["fine", ("also", "fine")]})

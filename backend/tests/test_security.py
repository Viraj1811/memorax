from app.core.security import (
    API_KEY_PREFIX,
    generate_api_key,
    hash_api_key,
    verify_bootstrap_token,
)


def test_generated_keys_are_unique_and_prefixed() -> None:
    key_a, prefix_a = generate_api_key()
    key_b, _ = generate_api_key()
    assert key_a != key_b
    assert key_a.startswith(API_KEY_PREFIX)
    assert key_a.startswith(prefix_a)
    assert len(key_a) > 40


def test_hash_is_deterministic_and_depends_on_pepper() -> None:
    assert hash_api_key("mx_abc", "pepper-1") == hash_api_key("mx_abc", "pepper-1")
    assert hash_api_key("mx_abc", "pepper-1") != hash_api_key("mx_abc", "pepper-2")
    assert hash_api_key("mx_abc", "pepper-1") != hash_api_key("mx_abd", "pepper-1")
    assert len(hash_api_key("mx_abc", "pepper-1")) == 64


def test_bootstrap_token_verification() -> None:
    assert verify_bootstrap_token("secret-token-value", "secret-token-value")
    assert not verify_bootstrap_token("wrong", "secret-token-value")
    assert not verify_bootstrap_token(None, "secret-token-value")
    assert not verify_bootstrap_token("anything", None)
    assert not verify_bootstrap_token("", "")

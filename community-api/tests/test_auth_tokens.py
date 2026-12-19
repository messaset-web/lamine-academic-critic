from auth_tokens import create_one_time_token, digest_one_time_token, token_digest_matches


def test_one_time_token_has_256_bits_of_entropy_and_url_safe_encoding():
    token = create_one_time_token()
    assert len(token.raw) >= 43
    assert all(char.isalnum() or char in "-_" for char in token.raw)
    assert len(token.digest) == 64
    assert token.raw != token.digest


def test_digest_is_stable_and_raw_token_is_not_needed_for_storage():
    token = create_one_time_token()
    assert token.digest == digest_one_time_token(token.raw)
    assert token_digest_matches(token.raw, token.digest)
    assert not token_digest_matches(token.raw + "x", token.digest)


def test_independent_tokens_are_distinct():
    first = create_one_time_token()
    second = create_one_time_token()
    assert first.raw != second.raw
    assert first.digest != second.digest


def test_invalid_token_inputs_do_not_match():
    assert not token_digest_matches("", "a" * 64)
    assert not token_digest_matches("token", "short")

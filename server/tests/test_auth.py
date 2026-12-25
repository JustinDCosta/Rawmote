import time

import pytest
from conftest import ORIGIN
from softkey import PRESENT, SoftKey

from rawmote.auth import AuthError, digest


def join(rawmote, key, label="Phone"):
    code = rawmote.auth.new_code("phone", 5)
    begun = rawmote.auth.start_registration(code, label)
    return rawmote.auth.finish_registration(code, label, begun["ticket"], key.register(begun["options"]))


def test_a_phone_joins_with_a_code_and_signs_in_again_later(rawmote, key):
    first = join(rawmote, key)
    assert rawmote.auth.session(first)
    begun = rawmote.auth.start_sign_in()
    second = rawmote.auth.finish_sign_in(begun["ticket"], key.sign(begun["options"]))
    assert second != first
    assert rawmote.auth.session(second)["passkey_id"] == rawmote.auth.passkeys()[0]["id"]


def test_a_code_works_once(rawmote, key):
    code = rawmote.auth.new_code("phone", 5)
    begun = rawmote.auth.start_registration(code, "Phone")
    rawmote.auth.finish_registration(code, "Phone", begun["ticket"], key.register(begun["options"]))
    with pytest.raises(AuthError, match="not valid"):
        rawmote.auth.start_registration(code, "Another")


def test_codes_expire_and_do_not_mix(rawmote):
    assert not rawmote.auth.code_is_valid(rawmote.auth.new_code("phone", -1), "phone")
    computer_code = rawmote.auth.new_code("computer", 5)
    assert not rawmote.auth.code_is_valid(computer_code, "phone")
    assert rawmote.auth.code_is_valid(computer_code.lower().replace("-", " "), "computer")


def test_an_unknown_phone_is_refused(rawmote, key):
    join(rawmote, key)
    begun = rawmote.auth.start_sign_in()
    stranger = SoftKey(key.rp_id, ORIGIN)
    with pytest.raises(AuthError, match="not registered"):
        rawmote.auth.finish_sign_in(begun["ticket"], stranger.sign(begun["options"]))


def test_a_forged_signature_is_refused(rawmote, key):
    join(rawmote, key)
    begun = rawmote.auth.start_sign_in()
    forger = SoftKey(key.rp_id, ORIGIN)
    forger.id = key.id
    with pytest.raises(AuthError, match="could not be verified"):
        rawmote.auth.finish_sign_in(begun["ticket"], forger.sign(begun["options"]))


def test_another_site_cannot_borrow_the_fingerprint(rawmote, key):
    join(rawmote, key)
    begun = rawmote.auth.start_sign_in()
    key.origin = "https://home.example.ts.net:9999"  # another app on the same server
    with pytest.raises(AuthError, match="could not be verified"):
        rawmote.auth.finish_sign_in(begun["ticket"], key.sign(begun["options"]))


def test_a_touch_without_a_fingerprint_is_refused(rawmote, key):
    join(rawmote, key)
    begun = rawmote.auth.start_sign_in()
    with pytest.raises(AuthError, match="could not be verified"):
        rawmote.auth.finish_sign_in(begun["ticket"], key.sign(begun["options"], flags=PRESENT))


def test_an_answer_cannot_be_replayed(rawmote, key):
    join(rawmote, key)
    begun = rawmote.auth.start_sign_in()
    answer = key.sign(begun["options"])
    rawmote.auth.finish_sign_in(begun["ticket"], answer)
    with pytest.raises(AuthError):
        rawmote.auth.finish_sign_in(begun["ticket"], answer)


def test_sessions_end(rawmote, key):
    token = join(rawmote, key)
    rawmote.store.run("UPDATE sessions SET seen_at = ?", time.time() - 61 * 86400)
    assert rawmote.auth.session(token) is None
    assert rawmote.auth.session("") is None


def test_tokens_and_codes_are_stored_hashed(rawmote, key):
    token = join(rawmote, key)
    assert rawmote.store.one("SELECT token_hash FROM sessions")["token_hash"] == digest(token)


def test_removing_a_phone_signs_it_out_but_never_the_last_one(rawmote, key):
    token = join(rawmote, key, "Old phone")
    with pytest.raises(AuthError, match="only phone"):
        rawmote.auth.remove_passkey(rawmote.auth.passkeys()[0]["id"])
    join(rawmote, SoftKey(key.rp_id, ORIGIN), "New phone")
    rawmote.auth.remove_passkey(rawmote.auth.passkeys()[0]["id"])
    assert rawmote.auth.session(token) is None
    assert [p["label"] for p in rawmote.auth.passkeys()] == ["New phone"]

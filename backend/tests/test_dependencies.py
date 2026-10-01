"""Real code paths the HoYoverse fakes in other tests skip over, run offline."""

from genshin.utility import auth


def test_login_can_encrypt_credentials():
    # Email/password login encrypts the credentials with HoYoverse's public key before
    # sending them; this needs the `rsa` package (missing it broke every login: HTTP 500).
    encrypted = auth.encrypt_credentials("someone@example.invalid", 1)
    assert isinstance(encrypted, str) and len(encrypted) > 100

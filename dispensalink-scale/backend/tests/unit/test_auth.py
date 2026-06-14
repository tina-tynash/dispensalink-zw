"""
Unit tests for auth security functions.
No DB or network — pure logic testing.
"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../"))
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("DATABASE_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")

import pytest
import jwt
import bcrypt
from unittest.mock import patch


# ── Import the functions we're testing ───────────────────────────────────
from backend.auth_service.main import _make_access, _make_refresh, _verify

SECRET = "test-secret"

# ── Patch JWT_SECRET used inside module ──────────────────────────────────
@pytest.fixture(autouse=True)
def patch_secret(monkeypatch):
    monkeypatch.setattr("backend.auth_service.main.JWT_SECRET", SECRET)


class TestJwtTokens:
    def test_access_token_decodes_correctly(self):
        token = _make_access("user-123", "dispensary_assistant", "fac-456")
        payload = jwt.decode(token, SECRET, algorithms=["HS256"])
        assert payload["sub"] == "user-123"
        assert payload["role"] == "dispensary_assistant"
        assert payload["type"] == "access"

    def test_refresh_token_decodes_correctly(self):
        token = _make_refresh("user-123")
        payload = jwt.decode(token, SECRET, algorithms=["HS256"])
        assert payload["sub"] == "user-123"
        assert payload["type"] == "refresh"

    def test_access_token_has_jti(self):
        t1 = _make_access("u1", "admin", "")
        t2 = _make_access("u1", "admin", "")
        p1 = jwt.decode(t1, SECRET, algorithms=["HS256"])
        p2 = jwt.decode(t2, SECRET, algorithms=["HS256"])
        assert p1["jti"] != p2["jti"]  # every token unique

    def test_verify_valid_token(self):
        token = _make_access("user-1", "dispensary_assistant", "")
        payload = _verify(token)
        assert payload["sub"] == "user-1"

    def test_verify_expired_token_raises(self):
        from fastapi import HTTPException
        expired = jwt.encode(
            {"sub": "u1", "type": "access", "exp": int(time.time()) - 10},
            SECRET, algorithm="HS256"
        )
        with pytest.raises(HTTPException) as exc_info:
            _verify(expired)
        assert exc_info.value.status_code == 401
        assert "expired" in exc_info.value.detail.lower()

    def test_verify_tampered_token_raises(self):
        from fastapi import HTTPException
        token = _make_access("user-1", "admin", "") + "tampered"
        with pytest.raises(HTTPException) as exc_info:
            _verify(token)
        assert exc_info.value.status_code == 401

    def test_verify_wrong_secret_raises(self):
        from fastapi import HTTPException
        token = jwt.encode({"sub": "u1", "exp": int(time.time()) + 3600},
                           "wrong-secret", algorithm="HS256")
        with pytest.raises(HTTPException):
            _verify(token)


class TestPasswordHashing:
    def test_bcrypt_hash_verifies(self):
        password = "SecurePass123!"
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
        assert bcrypt.checkpw(password.encode(), hashed.encode())

    def test_wrong_password_fails_verify(self):
        hashed = bcrypt.hashpw(b"correct", bcrypt.gensalt(rounds=4)).decode()
        assert not bcrypt.checkpw(b"wrong", hashed.encode())

    def test_two_hashes_of_same_password_differ(self):
        pw = b"same_password"
        h1 = bcrypt.hashpw(pw, bcrypt.gensalt(rounds=4))
        h2 = bcrypt.hashpw(pw, bcrypt.gensalt(rounds=4))
        assert h1 != h2  # different salts

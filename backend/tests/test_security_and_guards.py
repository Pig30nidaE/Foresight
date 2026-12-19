import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
from fastapi import HTTPException, Request

from app.api.deps import (
    get_current_admin,
    get_current_user_completed,
    get_optional_token_payload,
    get_token_payload,
    upsert_user_from_claims,
)
from app.core.config import Settings, settings
from app.core.security import create_access_token, decode_access_token, parse_uuid


class TokenValidationTests(unittest.TestCase):
    def test_created_token_round_trips_and_rejects_other_algorithms(self):
        secret = "test-secret-that-is-long-enough-for-hs256"
        with patch.object(settings, "JWT_SECRET", secret), \
             patch.object(settings, "BRIDGE_JWT_SECRET", ""), \
             patch.object(settings, "JWT_ISSUER", "test-issuer"), \
             patch.object(settings, "JWT_ALGORITHM", "HS256"):
            token = create_access_token(
                sub="user-1", provider="test", provider_account_id="123",
                email=None, name=None, picture=None,
            )
            self.assertEqual(decode_access_token(token)["iss"], "test-issuer")
            with patch.object(settings, "JWT_ALGORITHM", "HS384"):
                with self.assertRaises(HTTPException) as ctx:
                    decode_access_token(token)
                self.assertEqual(ctx.exception.status_code, 503)
                with self.assertRaises(HTTPException) as ctx:
                    create_access_token(
                        sub="user-1", provider="test", provider_account_id="123",
                        email=None, name=None, picture=None,
                    )
                self.assertEqual(ctx.exception.status_code, 503)

    def test_bridge_token_validation(self):
        secret = "test-bridge-secret-that-is-long-enough-for-hs384-validation"
        now = datetime.now(timezone.utc)
        claims = {
            "sub": "user-1",
            "iss": "test-issuer",
            "aud": "another-service",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        }
        with patch.object(settings, "BRIDGE_JWT_SECRET", secret), \
             patch.object(settings, "JWT_ALGORITHM", "HS256"), \
             patch.object(settings, "JWT_ISSUER", "test-issuer"):
            token = jwt.encode(claims, secret, algorithm="HS256")
            self.assertEqual(decode_access_token(token)["sub"], "user-1")
            invalid_claims = [
                ({**claims, "exp": now - timedelta(minutes=1)}, "Token expired"),
                ({key: value for key, value in claims.items() if key != "exp"}, "Invalid token"),
                ({**claims, "iss": "other-issuer"}, "Invalid token"),
                ({key: value for key, value in claims.items() if key != "iss"}, "Invalid token"),
                ({**claims, "nbf": now + timedelta(minutes=5)}, "Invalid token"),
                ({**claims, "iat": now + timedelta(minutes=5)}, "Invalid token"),
            ]
            for payload, message in invalid_claims:
                with self.subTest(message=message), self.assertRaises(HTTPException) as ctx:
                    decode_access_token(jwt.encode(payload, secret, algorithm="HS256"))
                self.assertEqual(ctx.exception.status_code, 401)
                self.assertEqual(ctx.exception.detail, message)
            with self.assertRaises(HTTPException) as ctx:
                decode_access_token(jwt.encode(claims, "wrong-secret-that-is-long-enough", algorithm="HS256"))
            self.assertEqual(ctx.exception.status_code, 401)
            with self.assertRaises(HTTPException) as ctx:
                decode_access_token(jwt.encode(claims, secret, algorithm="HS384"))
            self.assertEqual(ctx.exception.status_code, 401)
            with self.assertRaises(HTTPException) as ctx:
                decode_access_token("malformed")
            self.assertEqual(ctx.exception.status_code, 401)


class TokenDependencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_bearer_authentication(self):
        secret = "test-bridge-secret-that-is-long-enough"
        claims = {
            "sub": "user-1",
            "iss": "test-issuer",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
        with patch.object(settings, "BRIDGE_JWT_SECRET", secret), \
             patch.object(settings, "JWT_ALGORITHM", "HS256"), \
             patch.object(settings, "JWT_ISSUER", "test-issuer"):
            token = jwt.encode(claims, secret, algorithm="HS256")
            self.assertEqual((await get_token_payload(f"Bearer {token}"))["sub"], "user-1")
            read = Request({"type": "http", "method": "GET"})
            self.assertIsNone(await get_optional_token_payload(read, "Bearer malformed"))
            with self.assertRaises(HTTPException) as ctx:
                await get_token_payload("Bearer malformed")
            self.assertEqual(ctx.exception.status_code, 401)


class SecurityGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_oauth_provider_conflict_returns_only_masked_email(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        result.all.return_value = [SimpleNamespace(signup_completed=True)]
        db = SimpleNamespace(execute=AsyncMock(return_value=result))
        claims = {"provider": "discord", "provider_account_id": "123", "email": "player@example.org"}

        with self.assertRaises(HTTPException) as ctx:
            await upsert_user_from_claims(db, claims)

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail, {"code": "EMAIL_CONFLICT", "masked_email": "pl****@example.org"})

    def test_parse_uuid_invalid_raises_400(self):
        with self.assertRaises(HTTPException) as ctx:
            parse_uuid("not-a-uuid", field="post_id")
        self.assertEqual(ctx.exception.status_code, 400)

    async def test_signup_guard_blocks_incomplete_user(self):
        user = SimpleNamespace(signup_completed=False)
        with self.assertRaises(HTTPException) as ctx:
            await get_current_user_completed(user=user)
        self.assertEqual(ctx.exception.status_code, 403)

    async def test_signup_guard_allows_completed_user(self):
        user = SimpleNamespace(signup_completed=True)
        result = await get_current_user_completed(user=user)
        self.assertTrue(result.signup_completed)

    async def test_admin_guard_blocks_plain_user(self):
        user = SimpleNamespace(signup_completed=True, role="user")
        with self.assertRaises(HTTPException) as ctx:
            await get_current_admin(user=user)
        self.assertEqual(ctx.exception.status_code, 403)

    async def test_admin_guard_accepts_admin(self):
        user = SimpleNamespace(signup_completed=True, role="admin")
        result = await get_current_admin(user=user)
        self.assertEqual(result.role, "admin")

    def test_cors_origins_ignore_wildcard_with_credentials(self):
        settings = Settings(
            _env_file=None,
            FORESIGHT_CORS_ORIGINS="*,https://app.example.com",
        )
        self.assertEqual(settings.ALLOWED_ORIGINS, ["https://app.example.com"])


if __name__ == "__main__":
    unittest.main()

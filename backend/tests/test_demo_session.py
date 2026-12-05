import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, Response

from app.api.routes import demo_session
from app.core.config import Settings
from app.models.auth import DemoSessionRequest, Role
from scripts.seed_corepay import COREPAY


class DemoSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_hosted_demo_requires_code_before_issuing_either_role(self):
        settings = Settings(
            mongodb_uri="",
            mongodb_db_name="test",
            jwt_secret_key="x" * 32,
            integration_secret="",
            enable_demo_auth=True,
            enable_api_docs=False,
            cors_allowed_origins=(),
            demo_access_code="demo-test-code",
        )
        with patch("app.api.routes.find_member", new_callable=AsyncMock) as find_member:
            for role, code in ((Role.TECH_LEAD, None), (Role.DEVELOPER, "otro")):
                request = DemoSessionRequest(role=role, access_code=code)
                with self.assertRaises(HTTPException) as denied:
                    await demo_session(request, object(), settings, Response())
                self.assertEqual(denied.exception.status_code, 403)

            find_member.assert_not_awaited()
            find_member.return_value = COREPAY.members[0]
            request = DemoSessionRequest(role=Role.TECH_LEAD, access_code="demo-test-code")
            response = Response()
            authorized = await demo_session(request, object(), settings, response)
            self.assertEqual(authorized.profile.projects, ["corepay"])
            self.assertTrue(authorized.access_token)
            self.assertEqual(response.headers["cache-control"], "no-store")

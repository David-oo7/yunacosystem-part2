"""Render API mijozi testlari (tarmoqsiz: urlopen mock qilinadi)."""
import io
import json
import unittest
import urllib.error
from unittest import mock

from cloud import render_api


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class RenderAPITestCase(unittest.TestCase):
    def setUp(self):
        self.api = render_api.RenderAPI("test-key")

    def _patch(self, response=None, error=None):
        target = "urllib.request.urlopen"
        if error is not None:
            return mock.patch(target, side_effect=error)
        return mock.patch(target, return_value=response)

    def test_not_configured(self):
        api = render_api.RenderAPI("")
        self.assertFalse(api.configured)
        with self.assertRaises(render_api.RenderError):
            api.service("srv-1")

    def test_service_and_suspended(self):
        with self._patch(_FakeResponse({"id": "srv-1", "suspended": True})):
            self.assertEqual(self.api.service("srv-1")["id"], "srv-1")
            self.assertTrue(self.api.suspended("srv-1"))

    def test_suspended_string_values(self):
        with self._patch(_FakeResponse({"suspended": "not_suspended"})):
            self.assertFalse(self.api.suspended("srv-1"))
        with self._patch(_FakeResponse({"suspended": "suspended"})):
            self.assertTrue(self.api.suspended("srv-1"))

    def test_latest_deploy_unwraps(self):
        payload = [{"deploy": {"id": "dep-1", "status": "live"}}]
        with self._patch(_FakeResponse(payload)):
            deploy = self.api.latest_deploy("srv-1")
        self.assertEqual(deploy["status"], "live")

    def test_latest_deploy_error_is_none(self):
        with self._patch(error=urllib.error.URLError("down")):
            self.assertIsNone(self.api.latest_deploy("srv-1"))

    def test_restart_uses_post(self):
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(None)) as m:
            self.assertTrue(self.api.restart("srv-1"))
        request = m.call_args[0][0]
        self.assertEqual(request.method, "POST")
        self.assertIn("/services/srv-1/restart", request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")

    def test_deploy_and_rollback(self):
        with mock.patch("urllib.request.urlopen", return_value=_FakeResponse(None)) as m:
            self.api.deploy("srv-1")
            body = json.loads(m.call_args[0][0].data.decode("utf-8"))
            self.assertEqual(body["clearCache"], "do_not_clear")
            self.api.rollback("srv-1", "dep-9")
            body = json.loads(m.call_args[0][0].data.decode("utf-8"))
            self.assertEqual(body["deployId"], "dep-9")

    def test_logs(self):
        calls = []

        def fake(payload):
            def _open(request, timeout=0):
                calls.append(request.full_url)
                if "/owners" in request.full_url:
                    return _FakeResponse([{"owner": {"id": "own-1"}}])
                return _FakeResponse({"logs": [{"message": "ERROR x\ny"}]})
            return _open

        with mock.patch("urllib.request.urlopen", side_effect=fake(None)):
            lines = self.api.logs("srv-1", minutes=5, limit=10)
        self.assertEqual(lines, ["ERROR x", "y"])
        self.assertTrue(any("ownerId=own-1" in url for url in calls))

    def test_http_error_becomes_render_error(self):
        err = urllib.error.HTTPError(
            "https://api.render.com/v1/services/x", 401, "Unauthorized",
            {}, io.BytesIO(b'{"message":"bad key"}'),
        )
        with self._patch(error=err):
            with self.assertRaises(render_api.RenderError):
                self.api.service("x")


if __name__ == "__main__":
    unittest.main()

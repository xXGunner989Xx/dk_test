import base64
import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from selenium.common.exceptions import WebDriverException

from mybets_capture import MYBETS_URL, NetworkCapture, capture_mybets


def event(method, **params):
    return {"message": json.dumps({"message": {"method": "Network." + method, "params": params}})}


def request(request_id="1", resource_type="XHR"):
    return event("requestWillBeSent", requestId=request_id, type=resource_type,
                 request={"url": "https://sportsbook.draftkings.com/example?token=private",
                          "method": "GET", "headers": {"Authorization": "secret"},
                          "postData": "private-payload"})


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.driver = Mock()
        self.capture = NetworkCapture(self.driver, self.directory)

    def test_waits_for_completion_and_saves_json_without_request_secrets(self):
        self.capture.consume([request(), event("responseReceived", requestId="1", response={
            "url": "https://sportsbook.draftkings.com/example?token=private",
            "status": 200, "mimeType": "application/json",
        })])
        self.driver.execute_cdp_cmd.assert_not_called()
        payload = {"bets": [{"status": "OPEN", "selections": [{"score": 2}]}]}
        self.driver.execute_cdp_cmd.return_value = {"body": json.dumps(payload), "base64Encoded": False}
        self.capture.consume([event("loadingFinished", requestId="1")])
        manifest = self.capture.finish()
        record = manifest["requests"][0]
        self.assertEqual(record["query_parameters"], ["token"])
        self.assertEqual(record["status"], 200)
        self.assertIn("bets[].status", record["field_hints"])
        self.assertIn("bets[].selections[].score", record["field_hints"])
        self.assertNotIn("private", json.dumps(manifest["requests"]))
        self.assertNotIn("secret", json.dumps(manifest["requests"]))
        path = self.directory / record["file"]
        self.assertEqual(json.loads(path.read_text()), payload)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.directory / "index.json").stat().st_mode), 0o600)

    def test_base64_json_is_saved_even_with_generic_mime_type(self):
        self.driver.execute_cdp_cmd.return_value = {
            "body": base64.b64encode(b'{"status":"OPEN"}').decode(), "base64Encoded": True,
        }
        self.capture.consume([request(resource_type="Fetch"), event("loadingFinished", requestId="1")])
        self.assertEqual(self.capture.requests[0]["result"], "saved_json")

    def test_non_json_unavailable_failed_and_pending_are_reported(self):
        self.driver.execute_cdp_cmd.side_effect = [
            {"body": "<html>Login required</html>"}, WebDriverException("body evicted"),
        ]
        self.capture.consume([
            request("1"), event("loadingFinished", requestId="1"),
            request("2"), event("loadingFinished", requestId="2"),
            request("3"), event("loadingFailed", requestId="3"), request("4"),
        ])
        manifest = self.capture.finish()
        self.assertEqual([r["result"] for r in manifest["requests"]],
                         ["not_json", "body_unavailable", "loading_failed", "unfinished_at_capture_end"])

    def test_ignores_old_responses_and_non_api_resources(self):
        self.capture.consume([
            event("responseReceived", requestId="old", response={"status": 200}),
            event("loadingFinished", requestId="old"),
            request("image", "Image"), event("loadingFinished", requestId="image"),
        ])
        self.assertEqual(self.capture.requests, [])
        self.driver.execute_cdp_cmd.assert_not_called()

    def test_redirects_preserve_both_requests(self):
        self.driver.execute_cdp_cmd.return_value = {"body": "{}"}
        self.capture.consume([
            request(), event("requestWillBeSent", requestId="1", type="XHR",
                             redirectResponse={"status": 302},
                             request={"url": "https://myaccount.draftkings.com/auth/login", "method": "GET"}),
            event("loadingFinished", requestId="1"),
        ])
        self.assertEqual(self.capture.requests[0]["result"], "redirected")
        self.assertEqual(self.capture.requests[0]["status"], 302)
        self.assertEqual(self.capture.requests[1]["result"], "saved_json")

    def test_websocket_endpoints_are_recorded_without_query_values(self):
        self.capture.consume([event("webSocketCreated", url="wss://example.org/live?token=secret")])
        self.assertEqual(self.capture.websockets, [{"endpoint": "wss://example.org/live",
                                                  "query_parameters": ["token"]}])

    @patch("mybets_capture.time.monotonic", side_effect=[0, 1])
    def test_capture_discards_login_events_before_navigation(self, monotonic):
        self.driver.get_log.side_effect = [[request("login")], []]
        directory = capture_mybets(self.driver, self.directory, 1)
        self.driver.get.assert_called_once_with(MYBETS_URL)
        self.assertLess(self.driver.mock_calls.index(unittest.mock.call.get_log("performance")),
                        self.driver.mock_calls.index(unittest.mock.call.get(MYBETS_URL)))
        self.assertEqual(json.loads((directory / "index.json").read_text())["requests"], [])
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)


if __name__ == "__main__":
    unittest.main()

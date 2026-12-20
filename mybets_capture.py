"""Inspect browser network responses without replaying authenticated requests."""

import base64
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

MYBETS_URL = "https://sportsbook.draftkings.com/mybets"


def endpoint_details(url):
    parsed = urlsplit(url)
    return {
        "endpoint": "{}://{}{}".format(parsed.scheme, parsed.netloc, parsed.path),
        "query_parameters": sorted({key for key, _ in parse_qsl(parsed.query)}),
    }


def write_json(path, data):
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        json.dump(data, output, indent=2, ensure_ascii=False)
        output.write("\n")


def field_hints(data):
    """List suggestive field paths, not values; these are only discovery hints."""
    hints = set()
    terms = ("bet", "wager", "contest", "selection", "market", "status", "score", "outcome")

    def visit(value, path="", depth=0):
        if depth > 12 or len(hints) >= 80:
            return
        if isinstance(value, dict):
            for key, child in value.items():
                child_path = path + "." + key if path else key
                if any(term in key.lower() for term in terms):
                    hints.add(child_path)
                visit(child, child_path, depth + 1)
        elif isinstance(value, list):
            for child in value[:5]:
                visit(child, path + "[]", depth + 1)

    visit(data)
    return sorted(hints)[:80]


class NetworkCapture:
    def __init__(self, driver, directory):
        self.driver = driver
        self.directory = Path(directory)
        self.pending = {}
        self.requests = []
        self.websockets = []

    def consume(self, entries):
        from selenium.common.exceptions import WebDriverException

        for entry in entries:
            message = json.loads(entry["message"])["message"]
            method, params = message["method"], message.get("params", {})
            request_id = params.get("requestId")
            if method == "Network.webSocketCreated":
                self.websockets.append(endpoint_details(params["url"]))
            elif method == "Network.requestWillBeSent":
                if params.get("type") not in ("Fetch", "XHR"):
                    continue
                request = params["request"]
                record = {
                    **endpoint_details(request["url"]),
                    "method": request["method"],
                    "resource_type": params["type"],
                    "result": "pending",
                }
                previous = self.pending.get(request_id)
                if previous and "redirectResponse" in params:
                    previous["status"] = params["redirectResponse"]["status"]
                    previous["result"] = "redirected"
                self.requests.append(record)
                self.pending[request_id] = record
            elif method == "Network.responseReceived" and request_id in self.pending:
                response = params["response"]
                self.pending[request_id].update({
                    **endpoint_details(response["url"]),
                    "status": response["status"],
                    "mime_type": response.get("mimeType", ""),
                })
            elif method == "Network.loadingFailed" and request_id in self.pending:
                self.pending.pop(request_id)["result"] = "loading_failed"
            elif method == "Network.loadingFinished" and request_id in self.pending:
                record = self.pending.pop(request_id)
                try:
                    response = self.driver.execute_cdp_cmd(
                        "Network.getResponseBody", {"requestId": request_id}
                    )
                except WebDriverException:
                    record["result"] = "body_unavailable"
                    continue
                body = response["body"]
                if response.get("base64Encoded"):
                    body = base64.b64decode(body)
                try:
                    data = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    record["result"] = "not_json"
                    continue
                filename = "response-{:04d}.json".format(len([
                    item for item in self.requests if "file" in item
                ]) + 1)
                write_json(self.directory / filename, data)
                record.update({"result": "saved_json", "file": filename,
                               "field_hints": field_hints(data)})

    def finish(self):
        for record in self.pending.values():
            record["result"] = "unfinished_at_capture_end"
        manifest = {
            "page": MYBETS_URL,
            "requests": self.requests,
            "websockets": self.websockets,
            "notes": [
                "Only Fetch/XHR requests initiated during capture are included.",
                "Headers, request bodies, and URL query values are not saved.",
                "JSON response bodies may contain private account and bet data.",
                "Field hints are heuristics; inspect the JSON to confirm meaning.",
                "WebSocket endpoints are listed; streaming messages are not captured.",
            ],
        }
        write_json(self.directory / "index.json", manifest)
        return manifest


def capture_mybets(driver, output_root, seconds):
    from selenium.common.exceptions import TimeoutException

    output_root = Path(output_root)
    output_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="mybets-", dir=str(output_root)))
    capture = NetworkCapture(driver, directory)
    driver.execute_cdp_cmd("Network.enable", {
        "maxTotalBufferSize": 50000000,
        "maxResourceBufferSize": 10000000,
    })
    driver.get_log("performance")  # Discard events from login before navigating.
    print("Opening My Bets. During capture, view the tabs/cards you want to inspect.")
    try:
        try:
            driver.get(MYBETS_URL)
        except TimeoutException:
            print("Page navigation timed out; continuing to capture available responses.")
        print("Recording browser Fetch/XHR responses for {} seconds.".format(seconds))
        deadline = time.monotonic() + seconds
        while True:
            capture.consume(driver.get_log("performance"))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.25, remaining))
    finally:
        manifest = capture.finish()
        count = sum(item["result"] == "saved_json" for item in manifest["requests"])
        print("Saved {} JSON responses. Request index: {}".format(count, directory / "index.json"))
    return directory

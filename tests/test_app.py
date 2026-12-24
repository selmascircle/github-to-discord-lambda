import base64
import hashlib
import hmac
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import app

SECRET = "test-secret"


@pytest.fixture
def discord(monkeypatch):
    """A local stand-in for Discord that records what it receives."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.received.append((self.headers, json.loads(body)))
            self.send_response(self.server.status)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.received, server.status = [], 204
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", f"http://127.0.0.1:{server.server_port}/")
    yield server
    server.shutdown()
    server.server_close()


def issue_payload(action="opened", **overrides):
    issue = {
        "number": 7,
        "title": "It broke",
        "body": "Steps to reproduce @everyone",
        "html_url": "https://github.com/octo/repo/issues/7",
        "created_at": "2025-01-01T00:00:00Z",
        "user": {
            "login": "octocat",
            "html_url": "https://github.com/octocat",
            "avatar_url": "https://avatars.githubusercontent.com/u/1",
        },
        **overrides,
    }
    return {"action": action, "issue": issue, "repository": {"full_name": "octo/repo"}}


def invoke(payload, github_event="issues", signature=None, encode=False):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    if signature is None:
        signature = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    event = {
        "headers": {"x-github-event": github_event, "x-hub-signature-256": signature},
        "body": base64.b64encode(raw).decode() if encode else raw.decode(),
        "isBase64Encoded": encode,
    }
    return app.lambda_handler(event, None)["statusCode"]


@pytest.mark.parametrize("encode", [False, True])
def test_opened_issue_is_sent(discord, encode):
    assert invoke(issue_payload(), encode=encode) == 200
    [(headers, message)] = discord.received
    assert not headers["User-Agent"].startswith("Python-urllib")
    assert message["allowed_mentions"] == {"parse": []}
    embed = message["embeds"][0]
    assert embed["title"] == "#7 It broke"
    assert embed["url"] == "https://github.com/octo/repo/issues/7"
    assert embed["author"]["name"] == "octocat"


def test_empty_body_and_long_title(discord):
    assert invoke(issue_payload(body=None, title="x" * 300)) == 200
    embed = discord.received[0][1]["embeds"][0]
    assert embed["description"] == ""
    assert len(embed["title"]) == 256


@pytest.mark.parametrize("signature", ["", "sha256=bad", "sha256=é"])
def test_bad_signature_is_rejected(discord, signature):
    assert invoke(issue_payload(), signature=signature) == 401
    assert discord.received == []


@pytest.mark.parametrize(
    "github_event, action", [("ping", None), ("issues", "closed"), ("issue_comment", "opened")]
)
def test_other_events_are_ignored(discord, github_event, action):
    assert invoke(issue_payload(action), github_event=github_event) == 200
    assert discord.received == []


def test_non_json_body(discord):
    assert invoke(b"payload=%7B%7D") == 400


def test_discord_error_is_reported(discord):
    discord.status = 429
    assert invoke(issue_payload()) == 502


def test_discord_unreachable(discord, monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "http://127.0.0.1:1/")
    assert invoke(issue_payload()) == 502

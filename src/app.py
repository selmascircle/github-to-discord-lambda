"""AWS Lambda that posts newly opened GitHub issues to a Discord channel."""

import base64
import hashlib
import hmac
import json
import logging
import os
import urllib.error
import urllib.request

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# GitHub gives up on a webhook delivery after 10 seconds.
DISCORD_TIMEOUT_SECONDS = 5
TITLE_LIMIT = 256  # Discord's maximum embed title length
DESCRIPTION_LIMIT = 500  # Discord allows 4096; keep notifications short
EMBED_COLOR = 0x238636


def lambda_handler(event, context):
    # Function URLs always send header names in lowercase.
    headers = event.get("headers") or {}
    body = event.get("body") or ""
    raw_body = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()

    if not is_valid_signature(raw_body, headers.get("x-hub-signature-256", "")):
        logger.warning("Rejected request with a missing or invalid signature")
        return respond(401, "Invalid signature")

    github_event = headers.get("x-github-event")
    if github_event == "ping":
        return respond(200, "pong")
    if github_event != "issues":
        return respond(200, "Ignored event")

    try:
        payload = json.loads(raw_body)
    except ValueError:
        return respond(400, "Body is not JSON; set the webhook content type to application/json")

    if payload.get("action") != "opened":
        return respond(200, "Ignored action")

    try:
        send_to_discord(build_message(payload))
    except urllib.error.HTTPError as error:
        logger.error("Discord returned %s: %s", error.code, error.read(500))
        return respond(502, "Discord rejected the notification")
    except OSError as error:  # includes URLError and timeouts
        logger.error("Could not reach Discord: %s", error)
        return respond(502, "Could not reach Discord")

    return respond(200, "Notification sent")


def is_valid_signature(raw_body, signature):
    secret = os.environ["GITHUB_WEBHOOK_SECRET"]
    if not secret:
        raise RuntimeError("GITHUB_WEBHOOK_SECRET must not be empty")
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def build_message(payload):
    issue = payload["issue"]
    repo = payload["repository"]
    user = issue["user"]

    embed = {
        "author": {
            "name": user["login"],
            "url": user["html_url"],
            "icon_url": user["avatar_url"],
        },
        "title": truncate(f"#{issue['number']} {issue['title']}", TITLE_LIMIT),
        "url": issue["html_url"],
        "description": truncate(issue.get("body") or "", DESCRIPTION_LIMIT),
        "color": EMBED_COLOR,
        "timestamp": issue["created_at"],
        "footer": {"text": repo["full_name"]},
    }
    return {
        "content": f"New issue in **{repo['full_name']}**",
        "embeds": [embed],
        # Issue text is untrusted: never let it ping anyone.
        "allowed_mentions": {"parse": []},
    }


def send_to_discord(message):
    request = urllib.request.Request(
        os.environ["DISCORD_WEBHOOK_URL"],
        data=json.dumps(message).encode(),
        headers={
            "Content-Type": "application/json",
            # Discord blocks urllib's default User-Agent.
            "User-Agent": "github-to-discord-lambda/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=DISCORD_TIMEOUT_SECONDS):
        pass


def truncate(text, limit):
    return text if len(text) <= limit else text[: limit - 1] + "…"


def respond(status, message):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"message": message}),
    }

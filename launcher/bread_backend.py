"""Launcher-only ASGI wrapper; tags responses to verify the proxy's exact backend."""
import os
import json

from app.main import app as backend_app
from app.database.init import create_tables

create_tables()

INSTANCE = os.environ["BREAD_INSTANCE_ID"].encode("ascii")


async def app(scope, receive, send):
    if scope.get("type") == "http" and scope.get("path") == "/api/system/launcher-instance":
        body = json.dumps({"instance_id": os.environ["BREAD_INSTANCE_ID"]}).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"x-bread-instance", INSTANCE),
            ],
        })
        await send({"type": "http.response.body", "body": body})
        return

    async def tagged_send(message):
        if message["type"] == "http.response.start":
            message = dict(message)
            message["headers"] = list(message.get("headers", [])) + [(b"x-bread-instance", INSTANCE)]
        await send(message)

    await backend_app(scope, receive, tagged_send)

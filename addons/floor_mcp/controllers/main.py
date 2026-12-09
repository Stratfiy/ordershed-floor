# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Model Context Protocol endpoint for a factory's Floor.

One address, POST /mcp, speaking JSON-RPC 2.0 as the protocol's HTTP transport
describes. The caller sends an API key as a Bearer token; everything runs as
that key's user, with that user's access rights, on a read-only database
connection. There are no tools that change anything.
"""

import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


def _reply(payload, status=200):
    body = b"" if payload is None else json.dumps(payload, default=str).encode()
    headers = [("Content-Type", "application/json"), ("Cache-Control", "no-store")]
    return request.make_response(body, headers=headers, status=status)


def _error(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


class FloorMcp(http.Controller):
    @http.route(
        "/mcp", type="http", auth="bearer", bearer_scope="rpc",
        methods=["POST"], csrf=False, readonly=True, save_session=False,
    )
    def mcp(self):
        try:
            message = json.loads(request.httprequest.get_data() or b"")
        except ValueError:
            return _reply(_error(None, -32700, "Parse error"), 400)
        if isinstance(message, list):
            answers = [a for a in (self._handle(m) for m in message) if a is not None]
            return _reply(answers) if answers else _reply(None, 202)
        answer = self._handle(message)
        return _reply(answer) if answer is not None else _reply(None, 202)

    def _handle(self, message):
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Invalid request")
        method, msg_id = message.get("method"), message.get("id")
        params = message.get("params") or {}
        if "id" not in message:
            return None  # a notification, such as notifications/initialized
        if not isinstance(method, str) or not isinstance(params, dict):
            return _error(msg_id, -32600, "Invalid request")
        Mcp = request.env["floor.mcp"]
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "ordershed-floor", "title": "OrderShed Floor", "version": "1.0.0"},
                "instructions": Mcp._instructions(),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": Mcp._tool_list()}
        elif method == "tools/call":
            name, arguments = params.get("name"), params.get("arguments") or {}
            if not isinstance(name, str) or not isinstance(arguments, dict):
                return _error(msg_id, -32602, "Invalid params")
            result = Mcp._call(name, arguments)
        else:
            return _error(msg_id, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

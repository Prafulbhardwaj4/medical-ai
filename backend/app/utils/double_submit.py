"""Stops a double click or a client retry from running a money action twice.

Without any header: an identical request is refused (409) while the first is still running.
With an Idempotency-Key header: a repeat also gets the first successful answer back.
Held in memory, which is enough for one API instance; it is empty after a restart.
"""
import hashlib
import json
import re
import time

MONEY_PATHS = re.compile(
    r"^/(billing/|refunds/|credits/hospitals/|admin/sa/billing/payments/|admin/sa/hospitals/\d+/renew"
    r"|patients/\d+/(collect|revert)-"
    r"|pharmacy/(prescription/[^/]+/(collect-payment|dispense)|admission-orders/\d+/dispense)"
    r"|admissions/[^/]+/(charges|topup-requests|collect-balance)"
    r"|portal-appointments-staff/\d+/(collect-payment|no-show/refund))"
)
KEEP_SECONDS = 24 * 3600
MAX_STORED = 2000


class DoubleSubmitMiddleware:
    def __init__(self, app):
        self.app = app
        self.running = set()
        self.done = {}  # key -> (expires, body_hash, start_message, response_body)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PATCH") or not MONEY_PATHS.match(scope["path"]):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization")
        if not auth:
            return await self.app(scope, receive, send)

        chunks, more = [], True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)

        body_hash = hashlib.sha256(body + b"?" + scope.get("query_string", b"")).hexdigest()
        client_key = headers.get(b"idempotency-key", b"")[:128]
        key = (hashlib.sha256(auth).hexdigest(), scope["method"], scope["path"], client_key or body_hash)

        stored = self.done.get(key) if client_key else None
        if stored and stored[0] > time.monotonic():
            if stored[1] != body_hash:
                return await self._refuse(send, 422, "This Idempotency-Key was already used for a different request.")
            await send(stored[2])
            await send({"type": "http.response.body", "body": stored[3]})
            return
        if key in self.running:
            return await self._refuse(send, 409, "This is already being processed. Please wait a moment and check before retrying.")

        sent = False

        async def _receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        start, out = {}, []

        async def _send(message):
            if message["type"] == "http.response.start":
                start.update(message, headers=list(message.get("headers", [])))
            elif client_key:
                out.append(message.get("body", b""))
                if not message.get("more_body") and 200 <= start.get("status", 500) < 300:
                    while len(self.done) >= MAX_STORED:
                        self.done.pop(next(iter(self.done)))
                    self.done[key] = (time.monotonic() + KEEP_SECONDS, body_hash, dict(start), b"".join(out))
            await send(message)

        self.running.add(key)
        try:
            await self.app(scope, _receive, _send)
        finally:
            self.running.discard(key)

    @staticmethod
    async def _refuse(send, status, detail):
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
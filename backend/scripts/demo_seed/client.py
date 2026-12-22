"""Calls the real API in-process (no server needed). One bearer token per account, made the same way tests do."""
from fastapi.testclient import TestClient

from app.main import app
from app.utils.auth import create_access_token

_http = TestClient(app, raise_server_exceptions=False)
_http.__enter__()   # one long-lived event loop: starting a new one per call costs ~60 ms
RELEASE = []  # DB sessions of the script: closed before every call so SQLite is never locked by us
FAILS = []   # (who, method, path, status, detail) - printed at the end


def _headers(account, act_as=None):
    h = {"Authorization": "Bearer " + create_access_token({"sub": str(account.id)})}
    if act_as:
        h["X-Act-As"] = act_as
    return h


class Api:
    def __init__(self, account, act_as=None, label=None):
        self.id = account.id
        self._account = account
        self.act_as = act_as
        self.label = label or getattr(account, "email", str(account.id))

    def call(self, method, path, body=None, params=None, expect=(200, 201), quiet=False):
        for s in RELEASE:
            s.rollback()
        r = _http.request(method, path, json=body, params=params, headers=_headers(self._account, self.act_as))
        if r.status_code not in expect:
            try:
                detail = r.json().get("detail")
            except Exception:
                detail = r.text[:200]
            if not quiet:
                FAILS.append((self.label, method, path, r.status_code, str(detail)[:160]))
            return None
        try:
            return r.json()
        except Exception:
            return {}

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body, **kw)

    def put(self, path, body=None, **kw):
        return self.call("PUT", path, body, **kw)

    def patch(self, path, body=None, **kw):
        return self.call("PATCH", path, body, **kw)


class PortalApi:
    """Patient-portal account (separate login system)."""
    def __init__(self, account):
        from app.utils.portal_auth import create_portal_access_token
        self.account = account
        self.token_fn = lambda a: create_portal_access_token(a.id)

    def call(self, method, path, body=None, expect=(200, 201)):
        for s in RELEASE:
            s.rollback()
        r = _http.request(method, path, json=body, headers={"Authorization": "Bearer " + self.token_fn(self.account)})
        if r.status_code not in expect:
            try:
                detail = r.json().get("detail")
            except Exception:
                detail = r.text[:200]
            FAILS.append((f"portal:{self.account.phone}", method, path, r.status_code, str(detail)[:160]))
            return None
        try:
            return r.json()
        except Exception:
            return {}

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body, **kw)


def public_post(path, body):
    """Calls an open endpoint (home-page forms) without logging in."""
    for s in RELEASE:
        s.rollback()
    r = _http.post(path, json=body)
    if r.status_code not in (200, 201):
        FAILS.append(("public", "POST", path, r.status_code, r.text[:160]))
        return None
    return r.json()
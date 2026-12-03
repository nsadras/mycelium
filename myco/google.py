"""Read-only Google access. Credentials never enter the application database."""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx

SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/calendar.events.readonly",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
)


class GoogleError(ValueError):
    pass


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"br", "p", "div", "li"}:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def mail_body(payload):
    plain, html = [], []

    def visit(part):
        if part.get("filename"):
            return  # Attachments are outside the first connector's scope.
        data = part.get("body", {}).get("data")
        if data and part.get("mimeType") in {"text/plain", "text/html"}:
            text = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
            (plain if part["mimeType"] == "text/plain" else html).append(text)
        for child in part.get("parts", []):
            visit(child)
    visit(payload)
    if plain:
        return "\n".join(plain)
    parser = PlainHTML()
    parser.feed("\n".join(html))
    return "".join(parser.text)


class GoogleClient:
    def __init__(self, store_path, *, credentials_dir=None, client_file=None, transport=None):
        fingerprint = hashlib.sha256(str(Path(store_path).resolve()).encode()).hexdigest()[:16]
        root = Path(credentials_dir) if credentials_dir else Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "myco" / fingerprint
        self.token_path = root / "google.json"
        self.client_file = client_file or os.environ.get("MYCO_GOOGLE_CLIENT_FILE")
        self.redirect_uri = "http://127.0.0.1:8000/api/myco/google/callback"
        self.transport = transport
        self.lock = asyncio.Lock()
        self.pending = None

    def client_config(self):
        if not self.client_file:
            raise GoogleError("Set MYCO_GOOGLE_CLIENT_FILE to your Google Desktop OAuth client JSON file")
        try:
            config = json.loads(Path(self.client_file).read_text())["installed"]
            return {key: config[key] for key in ("client_id", "client_secret")}
        except (OSError, ValueError, KeyError) as exc:
            raise GoogleError("Could not read Google Desktop OAuth client configuration") from exc

    def tokens(self):
        try:
            return json.loads(self.token_path.read_text())
        except FileNotFoundError:
            return {}

    def save_tokens(self, tokens):
        self.token_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.token_path.parent, 0o700)
        fd, name = tempfile.mkstemp(dir=self.token_path.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(tokens, stream)
            os.replace(name, self.token_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def status(self):
        tokens = self.tokens()
        return {"configured": bool(self.client_file), "connected": bool(tokens.get("refresh_token")),
                "account": tokens.get("account"), "calendars": tokens.get("calendars", ["primary"])}

    def connect_url(self):
        config = self.client_config()
        verifier = secrets.token_urlsafe(64)
        state = secrets.token_urlsafe(32)
        self.pending = {"state": state, "verifier": verifier, "expires": time.monotonic() + 600}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": config["client_id"], "redirect_uri": self.redirect_uri,
            "response_type": "code", "scope": " ".join(SCOPES), "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "consent",
        })

    async def _request(self, method, url, **kwargs):
        try:
            async with httpx.AsyncClient(timeout=30, transport=self.transport) as client:
                response = await client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise GoogleError("Google could not be reached; check the connection and retry") from exc
        if response.status_code >= 400:
            # Never expose response bodies, OAuth codes or credential-bearing URLs.
            detail = "Reconnect Google" if response.status_code in {400, 401, 403} else "Google request failed"
            raise GoogleError(f"{detail} (HTTP {response.status_code})")
        return response.json() if response.content else {}

    async def authorize(self, state, code):
        async with self.lock:
            pending, self.pending = self.pending, None
            if not pending or pending["expires"] < time.monotonic() or not secrets.compare_digest(state, pending["state"]):
                raise GoogleError("Google connection attempt expired or state did not match; connect again")
            data = await self._request("POST", "https://oauth2.googleapis.com/token", data={
                **self.client_config(), "code": code, "code_verifier": pending["verifier"],
                "redirect_uri": self.redirect_uri, "grant_type": "authorization_code",
            })
            if not data.get("refresh_token") or not set(SCOPES) <= set(data.get("scope", "").split()):
                raise GoogleError("Google did not grant the requested read access and offline access")
            profile = await self._request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile",
                                          headers={"Authorization": f"Bearer {data['access_token']}"})
            self.save_tokens({**data, "expires_at": time.time() + data.get("expires_in", 3600),
                              "account": profile["emailAddress"], "calendars": ["primary"]})

    async def access_token(self):
        async with self.lock:
            data = self.tokens()
            if not data.get("refresh_token"):
                raise GoogleError("Connect Google in Myco settings first")
            if data.get("expires_at", 0) < time.time() + 60:
                renewed = await self._request("POST", "https://oauth2.googleapis.com/token", data={
                    **self.client_config(), "refresh_token": data["refresh_token"], "grant_type": "refresh_token"})
                data.update(renewed, expires_at=time.time() + renewed.get("expires_in", 3600))
                self.save_tokens(data)
            return data["access_token"]

    async def disconnect(self):
        async with self.lock:
            token = self.tokens().get("refresh_token")
            self.token_path.unlink(missing_ok=True)
            self.pending = None
            if token:
                try:
                    await self._request("POST", "https://oauth2.googleapis.com/revoke", data={"token": token})
                except GoogleError:
                    return {"warning": "Local credentials removed. Remote revocation failed; remove Myco access in your Google account."}
        return {}

    async def select_calendars(self, calendars):
        async with self.lock:
            data = self.tokens()
            if not data.get("refresh_token"):
                raise GoogleError("Connect Google first")
            data["calendars"] = list(dict.fromkeys(calendars))
            self.save_tokens(data)
        return self.status()

    async def get(self, service, path, params=None):
        token = await self.access_token()
        base = {"gmail": "https://gmail.googleapis.com/gmail/v1/users/me/",
                "calendar": "https://www.googleapis.com/calendar/v3/"}[service]
        return await self._request("GET", base + path, params={k: v for k, v in (params or {}).items() if v is not None},
                                   headers={"Authorization": f"Bearer {token}"})

    async def calendars(self, page_token=None):
        data = await self.get("calendar", "users/me/calendarList", {"maxResults": 100, "pageToken": page_token})
        return {"items": [{k: item[k] for k in ("id", "summary", "timeZone", "primary") if k in item}
                           for item in data.get("items", [])], "next_page_token": data.get("nextPageToken")}

    async def search_mail(self, query, page_token=None):
        # Search snippets consume the same bounded tool context as full reads.
        # Page at the provider so later results remain reachable without dropping IDs.
        data = await self.get("gmail", "threads", {"q": query, "maxResults": 5, "pageToken": page_token})
        return {"threads": [{key: thread[key] for key in ("id", "snippet") if key in thread}
                            for thread in data.get("threads", [])],
                "next_page_token": data.get("nextPageToken")}

    async def thread(self, thread_id):
        return await self.get("gmail", "threads/" + quote(thread_id, safe=""), {"format": "full"})

    async def events(self, calendar_id, start, end, page_token=None):
        if calendar_id not in self.status()["calendars"]:
            raise GoogleError("Select this calendar in Myco settings before reading it")
        return await self.get("calendar", "calendars/" + quote(calendar_id, safe="") + "/events", {
            "timeMin": start, "timeMax": end, "singleEvents": "true", "showDeleted": "true",
            "orderBy": "startTime", "maxResults": 5, "pageToken": page_token,
        })

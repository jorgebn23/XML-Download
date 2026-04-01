from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import requests


@dataclass
class StoredSession:
    internal_token: str
    requests_session: requests.Session
    created_at: float = field(default_factory=time.time)
    portal_token: str | None = None
    current_url: str | None = None
    current_html: str | None = None
    current_obj_class: str | None = None
    current_auth_token: str | None = None
    current_gxstate: dict[str, Any] = field(default_factory=dict)
    current_hidden_fields: dict[str, str] = field(default_factory=dict)
    last_json_response: dict[str, Any] | None = None
    last_raw_response: str | None = None
    active_company: dict[str, str] | None = None
    empresas: list[dict[str, str]] = field(default_factory=list)
    discovery: dict[str, Any] = field(default_factory=dict)
    importada_via_cookies: bool = False


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, StoredSession] = {}

    def create(self, requests_session: requests.Session) -> StoredSession:
        token = str(uuid.uuid4())
        stored_session = StoredSession(
            internal_token=token,
            requests_session=requests_session,
        )
        with self._lock:
            self._sessions[token] = stored_session
        return stored_session

    def get(self, token: str) -> StoredSession | None:
        with self._lock:
            return self._sessions.get(token)

    def delete(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)


session_store = SessionStore()

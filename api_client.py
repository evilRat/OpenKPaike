from __future__ import annotations

import base64
import hashlib
import json
import os
import ssl
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import certifi
import requests


BASE_URL = "https://gateway.ingcare.com/api"
PUBLIC_ID = "t511ophvqo6q210wopsp092h"
PUBLIC_SECRET = "oicp7iwtnpdsip1jdmrsmq0bqjtrfhir"
EXTRA_CA_FILES = ("lets-encrypt-yr1.der", "isrg-root-yr.der")


def _resource_root() -> Path:
    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root:
        return Path(bundled_root)
    return Path(__file__).resolve().parent


def _certificate_bundle_path() -> str:
    """Combine certifi with the intermediate chain omitted by the OpenK gateway."""
    certifi_pem = Path(certifi.where()).read_bytes()
    extra_pems: list[bytes] = []
    for filename in EXTRA_CA_FILES:
        certificate_path = _resource_root() / "certs" / filename
        if not certificate_path.is_file():
            raise RuntimeError(f"缺少内置 HTTPS 证书: {certificate_path}")
        der = certificate_path.read_bytes()
        extra_pems.append(ssl.DER_cert_to_PEM_cert(der).encode("ascii"))

    bundle = certifi_pem + b"\n" + b"\n".join(extra_pems)
    digest = hashlib.sha256(bundle).hexdigest()[:16]
    target = Path(tempfile.gettempdir()) / f"openk-paike-ca-{digest}.pem"
    if not target.is_file() or target.read_bytes() != bundle:
        temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        temporary.write_bytes(bundle)
        os.replace(temporary, target)
    return str(target)


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, endpoint: str = ""):
        super().__init__(message)
        self.status = status
        self.endpoint = endpoint


@dataclass
class AuthState:
    token: str
    tenant: str = ""
    school_id: str = ""


class OpenKApi:
    def __init__(self, auth: AuthState, timeout: float = 20.0):
        self.auth = auth
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = _certificate_bundle_path()
        self.call_log: list[dict[str, Any]] = []
        basic = base64.b64encode(f"{PUBLIC_ID}:{PUBLIC_SECRET}".encode()).decode()
        self.session.headers.update({
            "Authorization": f"Basic {basic}",
            "Product": "Product " + base64.b64encode(b"OPEN-K-BUSINESS").decode(),
            "tenant": auth.tenant,
            "token": f"Bearer {auth.token}",
            "Content-Type": "application/json;charset=UTF-8",
        })
        if auth.school_id:
            self.session.headers["schoolId"] = auth.school_id

    def call(self, method: str, endpoint: str, *, params: dict[str, Any] | None = None,
             json_body: Any = None) -> Any:
        params = dict(params or {})
        params.setdefault("ts", __import__("time").time_ns() // 1_000_000)
        record = {
            "method": method,
            "endpoint": endpoint,
            "params": params,
            "request": json_body,
        }
        try:
            response = self.session.request(method, BASE_URL + endpoint, params=params,
                                            json=json_body, timeout=self.timeout)
        except requests.RequestException as exc:
            record.update({"status": "", "response": "", "error": f"网络错误: {exc}"})
            self.call_log.append(record)
            raise ApiError(f"网络错误: {exc}", endpoint=endpoint) from exc
        try:
            payload = response.json()
        except ValueError:
            payload = None
        record.update({
            "status": response.status_code,
            "response": payload if payload is not None else response.text[:8000],
        })
        self.call_log.append(record)
        if response.status_code >= 400:
            detail = payload.get("msg") if isinstance(payload, dict) else response.text[:300]
            raise ApiError(f"HTTP {response.status_code}: {detail}", response.status_code, endpoint)
        if isinstance(payload, dict) and payload.get("isError"):
            raise ApiError(str(payload.get("msg") or payload.get("message") or "业务接口返回失败"),
                           response.status_code, endpoint)
        return payload

    def campuses(self) -> list[dict[str, Any]]:
        payload = self.call("GET", "/authority/org/campus/user")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def set_campus(self, campus: dict[str, Any]) -> None:
        self.auth.school_id = str(campus.get("id") or campus.get("schoolId") or "")
        self.session.headers["schoolId"] = self.auth.school_id

    def students(self) -> list[dict[str, Any]]:
        payload = self.call("GET", f"/ea/child/findBySchool/{self.auth.school_id}")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def courses(self, student_id: str) -> list[dict[str, Any]]:
        payload = self.call("GET", f"/ea/schedule/down/info/child/list/course/{student_id}")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def teachers(self, course_id: str) -> list[dict[str, Any]]:
        payload = self.call("GET", f"/ea/schedule/down/info/list/teacher/no/operator/{course_id}")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def classrooms(self, course_id: str) -> list[dict[str, Any]]:
        payload = self.call("GET", f"/ea/classroom/course/{course_id}")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def time_frames(self, course_id: str) -> list[dict[str, Any]]:
        payload = self.call("GET", f"/ea/time/frame/course/{course_id}")
        return payload.get("data", []) if isinstance(payload, dict) else []

    def add_schedule(self, payload: dict[str, Any]) -> Any:
        return self.call("POST", "/ea/schedule/batch/add", json_body=payload)

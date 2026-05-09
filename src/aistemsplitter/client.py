from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Union
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_BASE_URL = "https://api.aistemsplitter.org/v1"

Transport = Callable[
    [str, str, dict[str, str], Optional[bytes]],
    tuple[int, dict[str, str], Union[dict[str, Any], bytes, str]],
]
Sleep = Callable[[float], None]


@dataclass
class AIStemSplitterError(Exception):
    message: str
    status_code: int
    code: str
    details: Any = None

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


class AIStemSplitter:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport | None = None,
        sleep: Sleep = time.sleep,
    ) -> None:
        if not api_key:
            raise AIStemSplitterError("Missing API key", 0, "CONFIG_ERROR")

        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._transport = transport or _default_transport
        self._sleep = sleep

    def get_credits(self) -> dict[str, Any]:
        return self._request("GET", "/credits")

    def create_upload(
        self,
        *,
        filename: str,
        content_type: str,
        content_length: int,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/audio/uploads",
            {
                "filename": filename,
                "contentType": content_type,
                "contentLength": content_length,
            },
        )

    def upload_audio(
        self,
        data: bytes,
        *,
        filename: str,
        content_type: str,
    ) -> dict[str, Any]:
        reservation = self.create_upload(
            filename=filename,
            content_type=content_type,
            content_length=len(data),
        )

        headers = dict(reservation["uploadHeaders"])
        headers["Content-Type"] = content_type
        status, _response_headers, payload = self._transport(
            "POST",
            reservation["uploadUrl"],
            headers,
            data,
        )
        uploaded = _parse_worker_upload(status, payload)
        split_input = {
            "type": "uploaded_file",
            "uploadId": reservation["uploadId"],
            "fileUrl": uploaded["url"],
            "storageKey": uploaded["key"],
        }

        return {
            "uploadId": reservation["uploadId"],
            "fileUrl": uploaded["url"],
            "storageKey": uploaded["key"],
            "expiresAt": reservation["expiresAt"],
            "input": split_input,
        }

    def create_split(
        self,
        request: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return self._request("POST", "/audio/splits", request, headers)

    def get_split(self, split_id: str) -> dict[str, Any]:
        return self._request("GET", f"/audio/splits/{quote(split_id, safe='')}")

    def wait_for_split(
        self,
        split_id: str,
        *,
        timeout: float = 300,
        interval: float = 2,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout

        while True:
            split = self.get_split(split_id)
            if split["status"] in {"succeeded", "failed"}:
                return split

            if time.monotonic() >= deadline:
                raise AIStemSplitterError(
                    f"Timed out waiting for split {split_id}",
                    0,
                    "TIMEOUT",
                )

            self._sleep(min(interval, max(0, deadline - time.monotonic())))

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        if extra_headers:
            headers.update(extra_headers)

        encoded_body = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            encoded_body = json.dumps(body).encode("utf-8")

        status, _response_headers, payload = self._transport(
            method,
            f"{self.base_url}{path}",
            headers,
            encoded_body,
        )
        parsed = _parse_payload(payload)

        if status < 300 and parsed.get("success") is True and "data" in parsed:
            return parsed["data"]

        if parsed.get("success") is False and isinstance(parsed.get("error"), dict):
            error = parsed["error"]
            raise AIStemSplitterError(
                str(error.get("message", "AIStemSplitter API request failed")),
                status,
                str(error.get("code", "API_ERROR")),
                parsed,
            )

        raise AIStemSplitterError(
            f"AIStemSplitter API request failed with status {status}",
            status,
            "HTTP_ERROR",
            parsed,
        )


def _default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
) -> tuple[int, dict[str, str], dict[str, Any] | bytes | str]:
    request = Request(url, data=body, headers=headers, method=method)

    try:
        with urlopen(request, timeout=60) as response:
            return (
                response.status,
                dict(response.headers.items()),
                response.read(),
            )
    except HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


def _parse_worker_upload(
    status: int,
    payload: dict[str, Any] | bytes | str,
) -> dict[str, Any]:
    parsed = _parse_payload(payload)
    data = parsed.get("data")
    if status < 300 and parsed.get("success") is True and isinstance(data, dict):
        if data.get("url") and data.get("key"):
            return data

    raise AIStemSplitterError(
        str(parsed.get("message") or parsed.get("error") or "Upload failed"),
        status,
        str(parsed.get("error") or "UPLOAD_ERROR"),
        parsed,
    )


def _parse_payload(payload: dict[str, Any] | bytes | str) -> dict[str, Any]:
    if isinstance(payload, dict):
        return payload

    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")

    if not payload:
        return {}

    return json.loads(payload)

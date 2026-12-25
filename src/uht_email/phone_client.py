"""Standalone HTTP client for any USB-attached iOS HID + Accessibility daemon.

Expected minimal REST contract on PHONE_DAEMON_URL:
  - GET  /health                               -> {"ok": true, ...}
  - GET  /ax/tree?max_items=120&include_frames=true -> {"elements": [{"label": ..., "frame": "{{x, y}, {w, h}}"}]}
  - GET  /screenshot?jpeg=1&max_width=828      -> raw JPEG/PNG bytes
  - POST /unlock   {"passcode": "...", "wake_first": true}
  - POST /wake     {}
  - POST /lock     {}
  - POST /launch   {"bundle_id": "com.apple.Preferences"}
  - POST /tap      {"x": 0.5, "y": 0.5, "profile": "normal"}
  - POST /scroll   {"dir": "up"|"down", "distance": 0.45, "speed": "flick"}
  - POST /type     {"text": "...", "wpm": 65.0, "typo_rate": 0.0}
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import httpx

_FRAME_RE = re.compile(
    r"\{\{\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\}\s*,\s*\{\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\}\}"
)


def load_dotenv(path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from `.env` without modifying system environment."""
    target = path or Path.cwd() / ".env"
    vals: dict[str, str] = {}
    if not target.exists():
        return vals
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def ax_frame_to_norm_center(
    frame: Any,
    *,
    logical_viewport: tuple[float, float] = (414.0, 896.0),
) -> tuple[float, float]:
    """Convert an iOS Accessibility frame (`{{x, y}, {w, h}}` or dict/tuple) into normalized (0..1, 0..1) tap coords."""
    vw, vh = logical_viewport
    if isinstance(frame, str):
        m = _FRAME_RE.search(frame)
        if not m:
            raise ValueError(f"Unrecognized AX frame string: {frame!r}")
        x, y, w, h = (float(m.group(i)) for i in range(1, 5))
    elif isinstance(frame, dict):
        x = float(frame.get("x", 0.0))
        y = float(frame.get("y", 0.0))
        w = float(frame.get("width", frame.get("w", 0.0)))
        h = float(frame.get("height", frame.get("h", 0.0)))
    elif isinstance(frame, (list, tuple)) and len(frame) >= 4:
        x, y, w, h = (float(frame[i]) for i in range(4))
    else:
        raise ValueError(f"Unsupported AX frame type: {type(frame).__name__}")

    cx = max(0.01, min(0.99, (x + w / 2.0) / vw))
    cy = max(0.01, min(0.99, (y + h / 2.0) / vh))
    return round(cx, 5), round(cy, 5)


class PhoneClient:
    """Thin Bearer-authenticated HTTP client for the USB iPhone automation daemon."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        env_file = load_dotenv()
        self.base_url = (
            base_url
            or os.environ.get("PHONE_DAEMON_URL")
            or env_file.get("PHONE_DAEMON_URL")
            or "http://127.0.0.1:8090"
        ).rstrip("/")
        self.token = (
            token
            or os.environ.get("PHONE_DAEMON_TOKEN")
            or env_file.get("PHONE_DAEMON_TOKEN")
            or ""
        )
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PhoneClient":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._client.get(path, params=params)
        resp.raise_for_status()
        return resp.json()

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(path, json=payload)
        resp.raise_for_status()
        return resp.json()

    def health(self) -> dict[str, Any]:
        return self.get("/health")

    def ax_tree(self, max_items: int = 120, include_frames: bool = True) -> dict[str, Any]:
        return self.get("/ax/tree", params={"max_items": max_items, "include_frames": include_frames})

    def screenshot(self, out_path: Path, max_width: int = 828, quality: int = 88) -> Path:
        resp = self._client.get("/screenshot", params={"jpeg": 1, "max_width": max_width, "quality": quality})
        resp.raise_for_status()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(resp.content)
        return out_path

    def launch(self, app: str) -> dict[str, Any]:
        if "." in app:
            return self.post("/launch", {"bundle_id": app})
        return self.post("/launch", {"app": app})

    def tap(self, x: float, y: float, profile: str = "normal") -> dict[str, Any]:
        return self.post("/tap", {"x": x, "y": y, "profile": profile})

    def scroll(self, direction: str = "up", distance: float = 0.45, speed: str = "flick") -> dict[str, Any]:
        return self.post("/scroll", {"dir": direction, "distance": distance, "speed": speed})

    def type_text(self, text: str, wpm: float = 65.0, typo_rate: float = 0.0) -> dict[str, Any]:
        return self.post("/type", {"text": text, "wpm": wpm, "typo_rate": typo_rate})

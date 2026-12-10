"""Lokal bot -> Render bot lease kontroli testlari (tarmoqsiz, soxta server)."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core import render_lease


class _FakeWorker:
    """Render worker o'rnida: so'rovlarni yozib oladi."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length > 0 else b"{}"
                outer.calls.append(
                    {
                        "path": self.path,
                        "key": self.headers.get("X-API-Key"),
                        "body": json.loads(raw or b"{}"),
                    }
                )
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:  # noqa: ANN002
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def worker(monkeypatch):
    server = _FakeWorker()
    monkeypatch.setenv("RENDER_BOT_URL", server.url)
    monkeypatch.setenv("BACKEND_API_KEY", "test-key")
    # Testda 6 soniyalik kutish kerak emas.
    monkeypatch.setattr(render_lease, "SETTLE_SECONDS", 0)
    yield server
    render_lease.stop()
    server.close()


def test_pause_sends_ttl_and_key(worker):
    assert render_lease.pause(ttl_seconds=45) is True

    call = worker.calls[-1]
    assert call["path"] == "/control/pause"
    assert call["key"] == "test-key"
    assert call["body"]["ttl_seconds"] == 45


def test_resume_clears_pause(worker):
    assert render_lease.resume() is True
    assert worker.calls[-1]["path"] == "/control/resume"


def test_start_pauses_before_polling_and_stop_resumes(worker):
    render_lease.start()
    assert worker.calls[0]["path"] == "/control/pause"

    render_lease.stop()
    assert worker.calls[-1]["path"] == "/control/resume"
    # stopdan keyin heartbeat thread yubormaydi
    count = len(worker.calls)
    threading.Event().wait(0.2)
    assert len(worker.calls) == count


def test_without_api_key_is_noop(worker, monkeypatch):
    monkeypatch.delenv("BACKEND_API_KEY", raising=False)
    assert render_lease.pause() is False
    assert render_lease.start() is None
    assert worker.calls == []


def test_without_url_is_noop(worker, monkeypatch):
    monkeypatch.delenv("RENDER_BOT_URL", raising=False)
    monkeypatch.setenv("RENDER_BOT_URL", "")
    assert render_lease.pause() is False
    assert worker.calls == []

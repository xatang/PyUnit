"""Unit tests for core PyUnit runtime utilities.

Uses only the Python standard library so tests can run cleanly with:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import logging
import sys
import tempfile
import types
import unittest
from pathlib import Path

# Provide a minimal FastAPI stub only when FastAPI is not installed locally,
# allowing unit tests for WebSocketConnectionManager and logger utilities to run
# without requiring full production dependencies.
if "fastapi" not in sys.modules:
    try:
        import fastapi  # noqa: F401
    except ModuleNotFoundError:
        fastapi_stub = types.ModuleType("fastapi")

        class _WebSocketStub:  # pragma: no cover - typing placeholder
            pass

        fastapi_stub.WebSocket = _WebSocketStub
        sys.modules["fastapi"] = fastapi_stub

from api.logger import SizeLimitedFileHandler, _as_bool  # noqa: E402
from api.websocket_manager import WebSocketConnectionManager  # noqa: E402


class _FakeWebSocket:
    def __init__(self, *, fail_on_send: bool = False) -> None:
        self.accepted = False
        self.sent: list[str] = []
        self.fail_on_send = fail_on_send

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, message: str) -> None:
        if self.fail_on_send:
            raise RuntimeError("simulated disconnect")
        self.sent.append(message)


class TestWebSocketConnectionManager(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_and_dynamic_channel_routing(self) -> None:
        manager = WebSocketConnectionManager()
        ws_logs = _FakeWebSocket()
        ws_dryer_1 = _FakeWebSocket()
        ws_dryer_2 = _FakeWebSocket()

        await manager.connect(ws_logs, "app_logs")
        await manager.connect(ws_dryer_1, "dryer_1_stats")
        await manager.connect(ws_dryer_2, "dryer_2_stats")

        self.assertTrue(ws_logs.accepted)
        self.assertEqual(len(manager.active_connections), 3)
        self.assertIn("dryer_1_stats", manager.dynamic_channels)
        self.assertIn("dryer_2_stats", manager.dynamic_channels)

        await manager.broadcast("log-line", "app_logs")
        await manager.broadcast("d1-payload", "dryer_1_stats")
        await manager.broadcast("ignored", "unknown_channel")

        self.assertEqual(ws_logs.sent, ["log-line"])
        self.assertEqual(ws_dryer_1.sent, ["d1-payload"])
        self.assertEqual(ws_dryer_2.sent, [])

    async def test_broadcast_prunes_dead_connections_and_empty_channels(self) -> None:
        manager = WebSocketConnectionManager()
        healthy = _FakeWebSocket()
        broken = _FakeWebSocket(fail_on_send=True)

        await manager.connect(healthy, "dryer_1_stats")
        await manager.connect(broken, "dryer_1_stats")

        await manager.broadcast("ping", "dryer_1_stats")
        self.assertEqual(healthy.sent, ["ping"])
        self.assertEqual(len(manager.active_connections), 1)
        self.assertEqual(manager.dynamic_channels["dryer_1_stats"], [healthy])

        manager.disconnect(healthy)
        self.assertEqual(len(manager.active_connections), 0)
        self.assertNotIn("dryer_1_stats", manager.dynamic_channels)


class TestLoggerUtilities(unittest.TestCase):
    def test_as_bool_parsing(self) -> None:
        for truthy in ("1", "true", "TRUE", " yes ", "On"):
            with self.subTest(value=truthy):
                self.assertTrue(_as_bool(truthy))

        for falsy in (None, "", "0", "false", "no", "off", "random"):
            with self.subTest(value=falsy):
                self.assertFalse(_as_bool(falsy))

    def test_size_limited_file_handler_truncates_when_exceeding_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "app.log"
            handler = SizeLimitedFileHandler(
                str(log_path),
                encoding="utf-8",
                maxBytes=512,
                targetBytes=256,
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            try:
                for i in range(105):
                    record = logging.LogRecord(
                        name="test",
                        level=logging.INFO,
                        pathname=__file__,
                        lineno=1,
                        msg=f"entry-{i:03d}-" + ("x" * 20),
                        args=(),
                        exc_info=None,
                    )
                    handler.emit(record)
                handler.flush()
            finally:
                handler.close()

            content = log_path.read_text(encoding="utf-8")
            self.assertIn("Log truncated", content)
            self.assertIn("entry-104", content)


if __name__ == "__main__":
    unittest.main()

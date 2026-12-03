"""net.protocol length-prefixed JSON freymingi testlari."""
import asyncio
import struct
import unittest

from net import protocol


class _FakeWriter:
    """Asyncore StreamWriter'ning minimalnusxa: yozuvlar buffer'ga tushadi."""
    def __init__(self):
        self.buffer = bytearray()

    def write(self, data: bytes):
        self.buffer.extend(data)

    async def drain(self):
        pass


class ProtocolRoundTripTestCase(unittest.TestCase):
    def _run(self, coro):
        return asyncio.run(coro)

    def test_write_then_read_roundtrip(self):
        async def scenario():
            w = _FakeWriter()
            msg = {"kind": protocol.KIND_TOOL_REQ, "req_id": "abc123",
                   "name": "get_system_stats", "arguments": {"x": 1}, "user_id": 42}
            await protocol.write_msg(w, msg)

            reader = asyncio.StreamReader()
            reader.feed_data(bytes(w.buffer))
            reader.feed_eof()

            got = await protocol.read_msg(reader)
            self.assertEqual(got, msg)

        self._run(scenario())

    def test_multiple_frames_sequentially(self):
        async def scenario():
            w = _FakeWriter()
            frames = [{"kind": protocol.KIND_HEARTBEAT},
                      {"kind": protocol.KIND_HELLO, "token": "t", "device_id": "d", "name": "n"},
                      {"kind": protocol.KIND_ERR, "reason": "xato"}]
            for f in frames:
                await protocol.write_msg(w, f)

            reader = asyncio.StreamReader()
            reader.feed_data(bytes(w.buffer))
            reader.feed_eof()

            for expected in frames:
                got = await protocol.read_msg(reader)
                self.assertEqual(got, expected)
            # EOF -> None
            self.assertIsNone(await protocol.read_msg(reader))

        self._run(scenario())

    def test_utf8_non_ascii_preserved(self):
        async def scenario():
            w = _FakeWriter()
            msg = {"kind": protocol.KIND_TOOL_RESP, "result": "Salom, choom — 你好 🎯"}
            await protocol.write_msg(w, msg)
            reader = asyncio.StreamReader()
            reader.feed_data(bytes(w.buffer))
            reader.feed_eof()
            got = await protocol.read_msg(reader)
            self.assertEqual(got["result"], msg["result"])

        self._run(scenario())

    def test_write_rejects_oversized_payload(self):
        async def scenario():
            w = _FakeWriter()
            huge = "A" * (protocol.MAX_FRAME_BYTES + 10)
            with self.assertRaises(protocol.ProtocolError):
                await protocol.write_msg(w, {"kind": protocol.KIND_TOOL_RESP, "result": huge})

        self._run(scenario())

    def test_read_rejects_oversized_frame_header(self):
        async def scenario():
            reader = asyncio.StreamReader()
            # soxta bosh qism: MAX'tan katta uzunlik
            reader.feed_data(struct.pack(">I", protocol.MAX_FRAME_BYTES + 1))
            reader.feed_eof()
            with self.assertRaises(protocol.ProtocolError):
                await protocol.read_msg(reader)

        self._run(scenario())

    def test_read_invalid_json_raises(self):
        async def scenario():
            reader = asyncio.StreamReader()
            body = b"{not valid json"
            reader.feed_data(struct.pack(">I", len(body)) + body)
            reader.feed_eof()
            with self.assertRaises(protocol.ProtocolError):
                await protocol.read_msg(reader)

        self._run(scenario())


if __name__ == "__main__":
    unittest.main()

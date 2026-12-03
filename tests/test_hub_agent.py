"""Hub + real agent_client integration testi (localhost TCP).

Haqiqiy Hub server'ini ochamiz, haqiqiy agent_client sessiyasini fon thread'ida
ishga tushiramiz, so'ng tool'ni agent ustida dispatch qilib natijani tekshiramiz.
Shuningdek noto'g'ri token bilan ulanish rad etilishini tekshiramiz.
"""
import asyncio
import threading
import time
import unittest

from core.config import config
from net import protocol
from net.hub_server import Hub
import net.agent_client as agent_client

TEST_TOKEN = "unit-test-secret-xyz"


class HubAgentTestCase(unittest.TestCase):
    def setUp(self):
        self._orig = {
            "agent_token": config.agent_token,
            "hub_host": config.hub_host,
            "hub_port": config.hub_port,
        }
        config.agent_token = TEST_TOKEN

    def tearDown(self):
        for key, val in self._orig.items():
            setattr(config, key, val)

    @staticmethod
    def _agent_body():
        try:
            asyncio.run(agent_client._run_once())
        except Exception:
            pass

    def _wait_online_device(self, hub, timeout=15):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for did, _nm, online, _ls in hub.list_devices():
                if online:
                    return did
            time.sleep(0.1)
        return None

    async def _try_wrong_token(self, port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            await protocol.write_msg(writer, {
                "kind": protocol.KIND_HELLO, "token": "WRONG-TOKEN",
                "device_id": "attacker", "name": "attacker",
            })
            ack = await asyncio.wait_for(protocol.read_msg(reader), timeout=10)
            return ack is not None and ack.get("ok") is False
        finally:
            try:
                writer.close()
            except Exception:
                pass

    def test_registration_dispatch_and_wrong_token(self):
        hub = Hub(host="127.0.0.1", port=0)
        hub.start_in_thread()
        port = hub.bound_port
        self.assertTrue(port, "hub haqiqiy portni band qilmadi")
        try:
            config.hub_host = "127.0.0.1"
            config.hub_port = port
            threading.Thread(target=self._agent_body, daemon=True).start()

            device_id = self._wait_online_device(hub)
            self.assertIsNotNone(device_id, "agent ro'yxatga ulanmadi")

            # list_devices agent'ni ko'rsatadi
            devices = hub.list_devices()
            self.assertTrue(any(d[0] == device_id and d[2] for d in devices))

            # Haqiqiy tool mahalliy (agent tomonida) bajariladi
            result, files = hub.dispatch_tool(device_id, "get_system_stats", {}, 111, timeout=30)
            self.assertIsInstance(result, str)
            self.assertTrue(result.strip(), "get_system_stats bo'sh qaytdi")
            self.assertIsInstance(files, list)

            # Noto'g'ri token rad etiladi
            rejected = asyncio.run(self._try_wrong_token(port))
            self.assertTrue(rejected, "noto'g'ri token rad etilmadi")
        finally:
            hub.stop()


if __name__ == "__main__":
    unittest.main()

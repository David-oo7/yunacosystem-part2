"""
Laptop agentni ishga tushirish:  python -m laptop_agent

Kerakli env (.env yoki muhit):
    YUNA_AGENT_URL=https://yuna-cloud.onrender.com   (wss:// ga o'zi aylantiradi)
    AGENT_TOKEN=<cloud bilan bir xil token>
    AGENT_SECRET=<HMAC maxfiy kaliti; bo'sh bo'lsa AGENT_TOKEN ishlatiladi>
    AGENT_TOOL_TIMEOUT=120                            (ixtiyoriy)

Ixtiyoriy: AGENT_ALLOWED_TOOLS="get_system_stats,power_ops,..." (vergul bilan).
"""
from __future__ import annotations

import asyncio
import logging
import sys

from core.config import config
from core.logging_setup import setup_logging
from core.singleton import acquire
from laptop_agent.client import LaptopAgent


def main() -> int:
    setup_logging()
    logger = logging.getLogger("laptop_agent")

    if not acquire("agent"):
        print(
            "Agent allaqachon ishlayapti (memory/.agent.lock band). "
            "Ikkinchi nusxa ochilmaydi."
        )
        return 1

    if not config.agent_token:
        print("AGENT_TOKEN bo'sh. Cloud bilan bir xil tokenni .env ga yozing.")
        return 2
    if not config.agent_url:
        print("YUNA_AGENT_URL bo'sh. Masalan: https://yuna-cloud.onrender.com")
        return 2

    agent = LaptopAgent(
        url=config.agent_url,
        token=config.agent_token,
        secret=config.agent_secret,
        tool_timeout=config.agent_tool_timeout,
    )
    logger.info("Agent ishga tushdi: %s (vosita: %s ta)", agent.url, len(agent.allowed))
    print(f"Agent ishga tushdi: {agent.url} | vosita: {len(agent.allowed)} ta")

    # Tuzatuvchi: hodisalarni Supabase'dan o'qib, Freebuff/OpenCode bilan
    # taklif tayyorlaydi. Sukut bo'yicha o'chiq (FIXER_ENABLED=0).
    repair_worker = None
    if config.fixer_enabled:
        try:
            from laptop_agent.repair import RepairWorker

            repair_worker = RepairWorker()
            repair_worker.start()
        except Exception:  # noqa: BLE001 - tuzatuvchi agentni to'xtatmasin
            logger.exception("Tuzatuvchini ishga tushirib bo'lmadi")
    else:
        logger.info("Tuzatuvchi o'chirilgan (FIXER_ENABLED=0)")

    try:
        asyncio.run(agent.run_forever())
    except KeyboardInterrupt:
        pass
    finally:
        if repair_worker is not None:
            repair_worker.stop()
        logger.info("Agent to'xtadi")
    return 0


if __name__ == "__main__":
    sys.exit(main())

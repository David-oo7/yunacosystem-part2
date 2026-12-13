"""Kuzatuv (watchdog): /health + Render holati, ogohlantirish va avtomatik restart.

Har nishon (xizmat) alohida tekshiriladi. Ketma-ket `fail_threshold` marta xato
bo'lsa "muammo" deb belgilanadi. Muammo bir marta egasiga xabar qilinadi va
tuzalganda yana bir marta yakun xabari yuboriladi.

Muhim qoidalar:
  - `bot_paused=true` xato emas (lokal bot lease ushlab turibdi).
  - `yuna-cloud` suspended bo'lishi normal; "running" bo'lsa ogohlantirish.
  - Har nishon faqat BOSHQASINI restart qiladi (o'zini emas).
  - 401/402/403 va "Conflict: getUpdates" da restart qilinmaydi.
  - Soatiga `max_restarts` martadan ko'p restart qilinmaydi.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections import deque

from cloud import log_sanitizer
from cloud.incidents import IncidentStore, incident_text
from cloud.render_api import RenderAPI, RenderError
from core.config import config

logger = logging.getLogger(__name__)

SELF_NAME = ""
RESTARTABLE_KINDS = ("down", "network", "timeout", "unknown")


def _http_json(url: str, timeout: float) -> tuple[int, dict | None, str]:
    """GET JSON: (status, payload, xato matni). Xato bo'lsa status=0."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = int(getattr(resp, "status", 200))
    except urllib.error.HTTPError as exc:
        return int(exc.code), None, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, None, str(exc)
    try:
        return status, json.loads(raw) if raw else {}, ""
    except ValueError:
        return status, None, "javob JSON emas"


def telegram_notifier(text: str) -> bool:
    """Egaga Telegram xabar yuboradi (polling'siz, oddiy HTTP orqali)."""
    token = config.telegram_token
    owner = config.owner_id
    if not token or not owner:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({
        "chat_id": owner,
        "text": text[:4000],
        "disable_web_page_preview": True,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except Exception as exc:  # noqa: BLE001 - xabar yuborilmasa kuzatuv davom etadi
        logger.warning("Telegram ogohlantirishi yuborilmadi: %s", str(exc)[:200])
        return False


class Target:
    def __init__(
        self,
        name: str,
        health_url: str,
        service_id: str = "",
        expected: str = "running",
    ):
        self.name = name
        self.health_url = health_url
        self.service_id = service_id
        self.expected = expected


class Watchdog:
    def __init__(
        self,
        targets: list[Target],
        notifier=None,
        api: RenderAPI | None = None,
        store: IncidentStore | None = None,
        interval: int = 90,
        fail_threshold: int = 3,
        health_timeout: float = 60.0,
        autofix: bool = False,
        max_restarts: int = 3,
        alert_cooldown_min: int = 30,
        enabled: bool = True,
        health_get=None,
    ):
        self.targets = list(targets)
        self.notifier = notifier
        self.api = api
        self.store = store
        self.interval = max(15, int(interval))
        self.fail_threshold = max(1, int(fail_threshold))
        self.health_timeout = max(5.0, float(health_timeout))
        self.autofix = bool(autofix)
        self.max_restarts = max(0, int(max_restarts))
        self.alert_cooldown_min = max(1, int(alert_cooldown_min))
        self.enabled = bool(enabled)
        self._health_get = health_get or _http_json
        self._states: dict[str, dict] = {
            t.name: {"state": "unknown", "fails": 0, "detail": "", "incident": ""}
            for t in self.targets
        }
        self._restarts: deque[float] = deque()
        self._last_run = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- yordamchilar ----

    def _notify(self, text: str) -> bool:
        if not self.notifier:
            return False
        try:
            return bool(self.notifier(text))
        except Exception:  # noqa: BLE001 - xabar kuzatuvni to'xtatmasin
            logger.exception("Ogohlantirish yuborishda xato")
            return False

    def _tag(self, target: Target, detail: str) -> str:
        return f"[{target.name}] {detail}"

    def _evaluate(self, target: Target, status: int, payload: dict | None, error: str) -> tuple[bool, str, str]:
        """(ok, detail, kind) qaytaradi. kind: auth/conflict/down/timeout/..."""
        if status == 0:
            return False, error or "javob yo'q", "down"
        if status in (401, 402, 403):
            return False, f"HTTP {status} (kalit yoki balans)", "auth"
        if status >= 500 or status != 200:
            return False, f"HTTP {status}", "down"
        if not isinstance(payload, dict):
            return False, "javob JSON emas", "down"

        if target.name == "userbot":
            if payload.get("status") != "ok":
                return False, f"status={payload.get('status')}", "down"
            if payload.get("worker") is not True:
                return False, "worker ishlamayapti", "down"
            bot_state = str(payload.get("userbot") or "")
            if bot_state not in ("connected", "not_linked"):
                return False, f"userbot={bot_state}", "down"
            if payload.get("running") is False and config.userbot_enabled:
                return False, "userbot jarayoni to'xtagan", "down"
            if str(payload.get("reply_mode") or "") == "local":
                return True, "AI ishlamayapti, lokal rejim ishlayapti", "info"
            return True, "ishlayapti", "ok"

        # backend va boshqa HTTP xizmatlar
        if payload.get("status") not in (None, "ok"):
            return False, f"status={payload.get('status')}", "down"
        bot = payload.get("bot")
        if isinstance(bot, dict) and bot.get("last_error"):
            return True, f"bot xatosi: {str(bot['last_error'])[:120]}", "info"
        return True, "ishlayapti", "ok"

    def _render_state(self, target: Target) -> dict:
        """Render API'dan xizmat holati va oxirgi deploy."""
        info: dict = {"suspended": None, "status": "", "deploy": "", "error": ""}
        if self.api is None or not target.service_id:
            return info
        try:
            service = self.api.service(target.service_id)
            if "suspended" in service:
                info["suspended"] = bool(service.get("suspended"))
            info["status"] = str(service.get("status") or "")
            deploy = self.api.latest_deploy(target.service_id)
            if deploy:
                info["deploy"] = str(deploy.get("status") or "")
        except RenderError as exc:
            info["error"] = str(exc)[:200]
        return info

    def _restart_allowed(self) -> bool:
        now = time.time()
        while self._restarts and now - self._restarts[0] > 3600:
            self._restarts.popleft()
        return len(self._restarts) < self.max_restarts

    def _try_restart(self, target: Target, kind: str, incident_id: str) -> str:
        """1-daraja: avtomatik restart. Natija matni qaytadi."""
        if not self.autofix or self.api is None or not target.service_id:
            return ""
        if kind not in RESTARTABLE_KINDS:
            return ""
        if target.name == SELF_NAME:
            return ""
        if not self._restart_allowed():
            return "soatiga restart limiti tugadi"
        try:
            self.api.restart(target.service_id)
        except RenderError as exc:
            return f"restart bajarilmadi: {exc}"
        self._restarts.append(time.time())
        self.store.record_action(
            target.name, "restart", "Render restart yuborildi", incident_id
        )
        logger.warning("Watchdog: %s restart qilindi", target.name)
        return "restart yuborildi"

    # ---- asosiy sikl ----

    def check_once(self) -> dict:
        """Bitta tekshiruv sikli. Natijani va holatni qaytaradi."""
        results: dict[str, dict] = {}
        for target in self.targets:
            if target.expected == "suspended":
                # Bunday nishon uchun /health tekshirilmaydi: hollat faqat Render'dan.
                render = self._render_state(target)
                status, payload, error = 0, None, ""
                if render.get("suspended") is False:
                    ok, kind = False, "cloud_running"
                    detail = "kutilgan: to'xtatilgan, lekin xizmat ishlayapti"
                elif render.get("suspended") is True:
                    ok, kind = True, "ok"
                    detail = "to'xtatilgan (kutilgan holat)"
                else:
                    ok, kind = False, "unknown"
                    detail = "Render holati noma'lum"
            else:
                status, payload, error = self._health_get(
                    target.health_url, self.health_timeout
                )
                ok, detail, kind = self._evaluate(target, status, payload, error)
                render = self._render_state(target)
                if render.get("suspended") is True:
                    ok = False
                    kind = "suspended"
                    detail = "xizmat to'xtatilgan (suspended)"
                elif render.get("suspended") is None and render.get("error"):
                    detail += "; Render holati noma'lum"

            with self._lock:
                state = self._states[target.name]
                prev = state.get("state")

                if ok:
                    state["fails"] = 0
                    state["state"] = "ok"
                    state["detail"] = detail
                    if prev == "problem":
                        self._on_recovered(target, state)
                    results[target.name] = {"state": "ok", "detail": detail}
                    continue

                state["fails"] += 1
                state["detail"] = detail
                if state["fails"] < self.fail_threshold and prev != "problem":
                    state["state"] = "unknown"
                    results[target.name] = {
                        "state": "unknown",
                        "detail": f"{detail} ({state['fails']}/{self.fail_threshold})",
                    }
                    continue

                state["state"] = "problem"
                incident_id = self._on_problem(target, state, kind, detail, status, payload)
                results[target.name] = {
                    "state": "problem",
                    "detail": detail,
                    "incident": incident_id,
                }

        self._last_run = time.time()
        return self.snapshot()

    def _diagnose_logs(self, target: Target) -> tuple[str, str]:
        """Muammo paytida Render loglaridan sababni aniqlaydi (tozalangan)."""
        if self.api is None or not target.service_id:
            return "", ""
        try:
            lines = self.api.logs(target.service_id, minutes=15, limit=200)
        except Exception:  # noqa: BLE001 - RenderError va boshqa xatolar
            return "", ""
        if not lines:
            return "", ""
        excerpt = log_sanitizer.excerpt("\n".join(lines))
        info = log_sanitizer.classify(excerpt)
        return str(info.get("kind") or ""), excerpt

    def _on_problem(
        self,
        target: Target,
        state: dict,
        kind: str,
        detail: str,
        status: int,
        payload: dict | None,
    ) -> str:
        excerpt = ""
        if payload is not None:
            excerpt = log_sanitizer.excerpt(json.dumps(payload, ensure_ascii=False))
        if kind in ("down", "unknown", "suspended"):
            log_kind, log_excerpt = self._diagnose_logs(target)
            if log_kind and log_kind != "unknown":
                kind = log_kind
                detail = f"{detail} ({log_kind})"
                if log_excerpt:
                    excerpt = (excerpt + "\n" + log_excerpt)[-8000:]
        incident = self.store.open(
            target.name,
            kind,
            f"{target.name}: {detail}",
            log_excerpt=excerpt,
        )
        incident_id = str(incident.get("id") or "")
        state["incident"] = incident_id

        if incident.get("status") == "open":
            action = self._try_restart(target, kind, incident_id)
            if action:
                self.store.update(incident_id, result=action)
                if "limit" in action or "bajarilmadi" in action:
                    self.store.set_status(incident_id, "diagnosing", result=action)
                incident = self.store.get(incident_id) or incident

        if self.store.alert_allowed(incident, self.alert_cooldown_min):
            lines = [f"🚨 Muammo: {target.name}", detail]
            if kind == "conflict":
                lines.append(
                    "Ikkita bot bir token'da ishlayapti. Kompyuterdagi botni "
                    "yoki yuna-cloud'ni to'xtating."
                )
            elif kind == "auth":
                lines.append("Kalit yoki balans muammosi. Restart foyda bermaydi.")
            elif kind == "cloud_running":
                lines.append(
                    "yuna-cloud kutilmaganda ishlayapti — ikki poller bo'lishi mumkin."
                )
            elif kind == "suspended":
                lines.append("Xizmat to'xtatilgan. Dashboard'da tekshiring.")
            if self.autofix:
                lines.append("Avtomatik tuzatish yoqilgan, restart sinab ko'rildi.")
            else:
                lines.append("Qo'lda ko'ring (avtomatik tuzatish o'chirilgan).")
            if self._notify("\n".join(lines)):
                self.store.mark_notified(incident_id)
        return incident_id

    def _on_recovered(self, target: Target, state: dict) -> None:
        incident_id = state.get("incident") or ""
        if incident_id:
            try:
                self.store.close(incident_id, result="Xizmat tuzaldi")
            except Exception:  # noqa: BLE001
                logger.exception("Hodisani yopib bo'lmadi")
        state["incident"] = ""
        self.store.record_action(target.name, "recovered", "Xizmat yana ishlayapti", incident_id)
        if self._notify(f"✅ {target.name} yana ishlayapti."):
            logger.info("Watchdog: %s tuzaldi, xabar yuborildi", target.name)

    # ---- holat va oqim ----

    def snapshot(self) -> dict:
        with self._lock:
            targets = {
                name: {
                    "state": data["state"],
                    "detail": data["detail"],
                    "fails": data["fails"],
                }
                for name, data in self._states.items()
            }
        return {
            "enabled": self.enabled,
            "last_run": self._last_run,
            "interval_seconds": self.interval,
            "autofix": self.autofix,
            "targets": targets,
        }

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return
        self._stop.clear()

        def _loop() -> None:
            # Birinchi tekshiruv darhol emas: xizmat ko'tarilib bo'lsin.
            self._stop.wait(30)
            while not self._stop.is_set():
                try:
                    self.check_once()
                except Exception:  # noqa: BLE001 - kuzatuv hech qachon yiqilmasin
                    logger.exception("Watchdog sikli xatosi")
                self._stop.wait(self.interval)

        self._thread = threading.Thread(target=_loop, name="watchdog", daemon=True)
        self._thread.start()
        logger.info("Watchdog yoqildi: %s nishon, har %s soniya",
                    len(self.targets), self.interval)

    def stop(self) -> None:
        self._stop.set()
        self._thread = None


WATCHDOG: Watchdog | None = None


def status_snapshot() -> dict:
    if WATCHDOG is None:
        # Sababni ko'rsatamiz: env ko'rinyaptimi va nishon bormi.
        return {
            "enabled": False,
            "reason": "watchdog ishga tushmagan",
            "env_enabled": config.watchdog_enabled,
            "targets_cfg": config.watchdog_targets,
            "targets": {},
        }
    snap = WATCHDOG.snapshot()
    snap["env_enabled"] = config.watchdog_enabled
    snap["targets_cfg"] = config.watchdog_targets
    return snap


def render_services_text() -> str:
    """/status uchun: nishonlar holati va Render ma'lumoti."""
    snap = status_snapshot()
    lines = ["🩺 Server holati"]
    labels = {"ok": "✅", "problem": "🚨", "unknown": "⚠️"}
    for name, data in (snap.get("targets") or {}).items():
        mark = labels.get(data.get("state", ""), "•")
        lines.append(f"{mark} {name}: {data.get('detail') or data.get('state')}")
    if not snap.get("targets"):
        lines.append("Kuzatuv o'chirilgan yoki nishon yo'q.")
    last = snap.get("last_run") or 0
    if last:
        lines.append("Oxirgi tekshiruv: " + time.strftime("%d.%m %H:%M:%S", time.localtime(last)))
    try:
        from userbot.local_reply import state as local_state

        info = local_state.snapshot()
        lines.append(
            f"AI rejimi: {info.get('reply_mode', '?')} · "
            f"xatolar: {info.get('ai_fail_count', 0)}"
        )
    except Exception:  # noqa: BLE001 - lokal javob moduli bo'lmasligi mumkin
        pass
    lines.append(f"Ochiq hodisalar: {_open_count()}")
    return "\n".join(lines)


def _open_count() -> int:
    try:
        return len(IncidentStore().list_status(("open", "diagnosing", "proposed"), limit=50))
    except Exception:  # noqa: BLE001
        return 0


def build_targets() -> list[Target]:
    """Env bo'yicha nishonlar ro'yxati.

    WATCHDOG_TARGETS=backend  -> userbot xizmatida backend kuzatiladi.
    WATCHDOG_TARGETS=userbot  -> backend xizmatida userbot kuzatiladi.
    """
    raw = config.watchdog_targets or []
    targets: list[Target] = []
    urls = {
        "backend": config.watchdog_backend_url,
        "userbot": config.watchdog_userbot_url,
    }
    ids = {
        "backend": config.render_service_id_backend,
        "userbot": config.render_service_id_userbot,
        "cloud": config.render_service_id_cloud,
    }
    for name in raw:
        if name == "cloud":
            targets.append(Target("cloud", "", ids.get("cloud", ""), expected="suspended"))
            continue
        url = urls.get(name, "")
        if not url:
            logger.warning("Watchdog: %s uchun URL sozlanmagan, o'tkazib yuborildi", name)
            continue
        targets.append(Target(name, url, ids.get(name, ""), expected="running"))
    return targets


def start_watchdog() -> Watchdog | None:
    """Env sozlamalari bo'yicha watchdog'ni ishga tushiradi (bir marta)."""
    global WATCHDOG
    if WATCHDOG is not None:
        return WATCHDOG
    if not config.watchdog_enabled:
        logger.info("Watchdog o'chirilgan (WATCHDOG_ENABLED=0)")
        return None
    targets = build_targets()
    if not targets:
        logger.info("Watchdog: nishon yo'q (WATCHDOG_TARGETS bo'sh)")
        return None
    api = RenderAPI(config.render_api_key) if config.render_api_key else None
    if api is None:
        logger.warning("Watchdog: RENDER_API_KEY yo'q — faqat /health tekshiriladi")
    WATCHDOG = Watchdog(
        targets=targets,
        notifier=telegram_notifier,
        api=api,
        store=IncidentStore(),
        interval=config.watchdog_interval_seconds,
        fail_threshold=config.watchdog_fail_threshold,
        health_timeout=config.watchdog_health_timeout_seconds,
        autofix=config.watchdog_autofix,
        max_restarts=config.watchdog_max_restarts_per_hour,
        alert_cooldown_min=config.watchdog_alert_cooldown_min,
    )
    WATCHDOG.start()
    return WATCHDOG


def stop_watchdog() -> None:
    global WATCHDOG
    if WATCHDOG is not None:
        WATCHDOG.stop()
        WATCHDOG = None

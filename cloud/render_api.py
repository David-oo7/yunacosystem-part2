"""Render API mijozi (kuzatuv uchun).

Faqat kerakli so'rovlar: xizmat holati, oxirgi deploy, restart, deploy,
rollback va loglar. Kalit faqat cloud muhitida turadi (`RENDER_API_KEY`);
laptop agent Render'ga murojaat qilmaydi.

Xato (401, 429, tarmoq) watchdog'ni yiqitmaydi: `RenderError` ko'tariladi va
chaqiruvchi "Render API mavjud emas" deb belgilaydi.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

BASE_URL = "https://api.render.com/v1"


class RenderError(RuntimeError):
    """Render API javob bermadi yoki xato qaytardi."""


class RenderAPI:
    def __init__(self, key: str = "", base_url: str = BASE_URL, timeout: float = 20.0):
        self.key = (key or "").strip()
        self.base_url = (base_url or BASE_URL).rstrip("/")
        self.timeout = float(timeout)
        self._owner_id: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.key)

    # ---- past daraja ----

    def _request(self, method: str, path: str, body: dict | None = None):
        if not self.key:
            raise RenderError("RENDER_API_KEY sozlanmagan")
        url = self.base_url + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.key}")
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                status = int(getattr(resp, "status", 200))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RenderError(f"HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RenderError(f"tarmoq xatosi: {exc}") from exc
        if not raw:
            return status, None
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    # ---- xizmat ----

    def service(self, service_id: str) -> dict:
        _status, data = self._request("GET", f"/services/{service_id}")
        return data if isinstance(data, dict) else {}

    def suspended(self, service_id: str) -> bool | None:
        """Xizmat to'xtatilganmi? Noma'lum bo'lsa None.

        Render `suspended` ni satr sifatida qaytaradi: "suspended" yoki
        "not_suspended". Bool deb hisoblash xato natija beradi.
        """
        try:
            data = self.service(service_id)
        except RenderError:
            return None
        if "suspended" not in data:
            return None
        value = data.get("suspended")
        if isinstance(value, bool):
            return value
        if value is None:
            return None
        return str(value).strip().lower() in ("suspended", "true", "1", "yes")

    def latest_deploy(self, service_id: str) -> dict | None:
        try:
            _status, data = self._request(
                "GET", f"/services/{service_id}/deploys?limit=1"
            )
        except RenderError:
            return None
        if isinstance(data, list) and data:
            item = data[0] or {}
            return item.get("deploy", item) if isinstance(item, dict) else None
        return None

    # ---- harakatlar ----

    def restart(self, service_id: str) -> bool:
        self._request("POST", f"/services/{service_id}/restart")
        return True

    def deploy(self, service_id: str, clear_cache: bool = False) -> bool:
        self._request(
            "POST",
            f"/services/{service_id}/deploys",
            {"clearCache": "clear" if clear_cache else "do_not_clear"},
        )
        return True

    def rollback(self, service_id: str, deploy_id: str) -> bool:
        self._request(
            "POST", f"/services/{service_id}/rollback", {"deployId": deploy_id}
        )
        return True

    # ---- owner / loglar ----

    def owner_id(self) -> str:
        if self._owner_id:
            return self._owner_id
        try:
            _status, data = self._request("GET", "/owners?limit=1")
        except RenderError:
            return ""
        if isinstance(data, list) and data:
            item = data[0] or {}
            owner = item.get("owner", item) if isinstance(item, dict) else {}
            self._owner_id = str(owner.get("id") or "")
        return self._owner_id or ""

    def logs(
        self, service_id: str, minutes: int = 15, limit: int = 200
    ) -> list[str]:
        """Oxirgi `minutes` daqiqadagi log qatorlari (yenidan eskiga)."""
        owner = self.owner_id()
        if not owner:
            raise RenderError("owner ID topilmadi")
        now = datetime.now(timezone.utc)
        params = {
            "ownerId": owner,
            "resourceIds": service_id,
            "startTime": (now - timedelta(minutes=max(1, int(minutes)))).isoformat(),
            "endTime": now.isoformat(),
            "direction": "backward",
            "limit": max(1, min(int(limit), 500)),
        }
        _status, data = self._request(
            "GET", "/logs?" + urllib.parse.urlencode(params)
        )
        lines: list[str] = []
        if isinstance(data, dict):
            for item in data.get("logs") or []:
                if isinstance(item, dict):
                    text = item.get("message") or item.get("text") or ""
                else:
                    text = str(item)
                for line in str(text).splitlines():
                    if line.strip():
                        lines.append(line)
        elif isinstance(data, list):
            lines = [str(item) for item in data if str(item).strip()]
        return lines[: max(1, int(limit))]

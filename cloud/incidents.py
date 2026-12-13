"""Hodisalar (incidents) va kuzatuv harakatlari jurnali.

Bir muammo = bir hodisa. Hodisa holati bazada turadi (Supabase yoki SQLite),
shuning uchun xizmat qayta ishga tushsa ham tasdiq kutilayotgan taklif
yo'qolmaydi. Telegram tugmalari faqat incident ID ni olib yuradi.

Muhim: Supabase jadvali hali yaratilmagan bo'lsa (migrations/004) yoki cloud
javob bermasa, do'stona tarzda lokal SQLite'ga o'tiladi — kuzatuv to'xtamaydi.
"""
from __future__ import annotations

import logging
import sqlite3
import time
import uuid
from pathlib import Path

from core.config import config

logger = logging.getLogger(__name__)

STATUSES = (
    "open",
    "diagnosing",
    "proposed",
    "approved",
    "applied",
    "verified",
    "rolled_back",
    "failed",
    "rejected",
    "expired",
    "closed",
)
OPEN_STATUSES = ("open", "diagnosing", "proposed")

TABLE = "yuna_incidents"
ACTIONS = "yuna_watchdog_actions"

_FIELDS = (
    "service", "kind", "status", "severity", "summary", "log_excerpt",
    "diagnosis", "branch", "diff_stat", "attempts", "approved_by",
    "approved_at", "result", "notified_at", "created_at",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS yuna_incidents (
    id TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'warning',
    summary TEXT NOT NULL DEFAULT '',
    log_excerpt TEXT NOT NULL DEFAULT '',
    diagnosis TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT '',
    diff_stat TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    approved_by TEXT NOT NULL DEFAULT '',
    approved_at REAL,
    result TEXT NOT NULL DEFAULT '',
    notified_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS yuna_watchdog_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
"""


def incident_text(incident: dict) -> str:
    """Hodisani Telegram uchun qisqa matnga aylantiradi."""
    status = incident.get("status", "open")
    lines = [
        f"🚨 {incident.get('service', '?')}: {incident.get('summary') or incident.get('kind')}",
        f"Holat: {status} · tur: {incident.get('kind', '?')}",
    ]
    if incident.get("diagnosis"):
        lines.append(str(incident["diagnosis"]))
    if incident.get("branch"):
        lines.append(f"Branch: {incident['branch']}")
    if incident.get("diff_stat"):
        lines.append(str(incident["diff_stat"]))
    if incident.get("result"):
        lines.append(f"Natija: {incident['result']}")
    return "\n".join(lines)


class IncidentStore:
    def __init__(self, remote: bool | None = None, db_path: str | None = None):
        self.remote = config.supabase_configured if remote is None else bool(remote)
        self.db_path = db_path or config.db_path
        if not self.remote:
            self._init_local()

    # ---- lokal SQLite ----

    def _init_local(self) -> None:
        path = Path(self.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def _local(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(sql, params)
            rows = cur.fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def _degrade(self, exc: Exception) -> None:
        """Cloud baza ishlamadi: lokal SQLite'ga o'tadi (bir marta ogohlantiradi)."""
        logger.warning(
            "Incidents: cloud baza ishlamadi (%s) — lokal sqlite ishlatiladi",
            str(exc)[:200],
        )
        self.remote = False
        self._init_local()

    # ---- Supabase ----

    def _cloud(self, table: str, method: str, params: dict | None = None,
               body=None, prefer: str | None = None):
        from memory import cloud as memory_cloud

        return memory_cloud._request(
            method, table, params=params, body=body, prefer=prefer
        )

    # ---- umumiy ----

    def get(self, incident_id: str) -> dict | None:
        if self.remote:
            try:
                rows = self._cloud(TABLE, "GET", {"id": f"eq.{incident_id}", "limit": 1})
                return rows[0] if rows else None
            except Exception as exc:  # noqa: BLE001 - baza xatosi kuzatuvni to'xtatmasin
                self._degrade(exc)
        rows = self._local("SELECT * FROM yuna_incidents WHERE id = ?", (incident_id,))
        return dict(rows[0]) if rows else None

    def list_status(self, statuses: tuple[str, ...] = OPEN_STATUSES, limit: int = 20) -> list[dict]:
        if self.remote:
            try:
                params = {
                    "status": "in.(" + ",".join(statuses) + ")",
                    "order": "created_at.desc",
                    "limit": int(limit),
                }
                return list(self._cloud(TABLE, "GET", params) or [])
            except Exception as exc:  # noqa: BLE001
                self._degrade(exc)
        marks = ",".join("?" for _ in statuses)
        rows = self._local(
            f"SELECT * FROM yuna_incidents WHERE status IN ({marks}) "
            "ORDER BY created_at DESC LIMIT ?",
            (*statuses, int(limit)),
        )
        return [dict(row) for row in rows]

    def open(
        self,
        service: str,
        kind: str,
        summary: str,
        severity: str = "warning",
        log_excerpt: str = "",
    ) -> dict:
        """Ochiq shu turdagi hodisa bo'lsa uni qaytaradi, aks holda yangi ochadi."""
        for item in self.list_status(OPEN_STATUSES, limit=50):
            if item.get("service") == service and item.get("kind") == kind:
                return item
        now = time.time()
        incident = {
            "id": uuid.uuid4().hex,
            "service": service,
            "kind": kind,
            "status": "open",
            "severity": severity,
            "summary": summary,
            "log_excerpt": log_excerpt[:8000],
            "diagnosis": "",
            "branch": "",
            "diff_stat": "",
            "attempts": 0,
            "approved_by": "",
            "approved_at": None,
            "result": "",
            "notified_at": None,
            "created_at": now,
            "updated_at": now,
        }
        saved = False
        if self.remote:
            try:
                body = [dict(incident, owner_id=config.ae_owner_uid)]
                self._cloud(TABLE, "POST", body=body, prefer="return=representation")
                saved = True
            except Exception as exc:  # noqa: BLE001
                self._degrade(exc)
        if not saved:
            self._local(
                "INSERT INTO yuna_incidents (id, service, kind, status, severity, "
                "summary, log_excerpt, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    incident["id"], service, kind, "open", severity,
                    summary, incident["log_excerpt"], now, now,
                ),
            )
        logger.warning("Hodisa ochildi: %s / %s", service, kind)
        return incident

    def update(self, incident_id: str, **fields) -> dict | None:
        clean = {k: v for k, v in fields.items() if k in _FIELDS}
        if not clean:
            return self.get(incident_id)
        clean["updated_at"] = time.time()
        if self.remote:
            try:
                self._cloud(
                    TABLE, "PATCH", {"id": f"eq.{incident_id}"},
                    body=clean, prefer="return=minimal",
                )
                return self.get(incident_id)
            except Exception as exc:  # noqa: BLE001
                self._degrade(exc)
        sets = ", ".join(f"{key} = ?" for key in clean)
        self._local(
            f"UPDATE yuna_incidents SET {sets} WHERE id = ?",
            (*clean.values(), incident_id),
        )
        return self.get(incident_id)

    def set_status(self, incident_id: str, status: str, **fields) -> dict | None:
        if status not in STATUSES:
            raise ValueError(f"noma'lum holat: {status}")
        return self.update(incident_id, status=status, **fields)

    def close(self, incident_id: str, result: str = "") -> dict | None:
        return self.update(incident_id, status="closed", result=result)

    def mark_notified(self, incident_id: str) -> None:
        self.update(incident_id, notified_at=time.time())

    def alert_allowed(self, incident: dict, cooldown_min: int) -> bool:
        """Shu hodisa uchun ogohlantirish yuborish mumkinmi (cooldown)?."""
        last = incident.get("notified_at")
        if not last:
            return True
        try:
            elapsed = time.time() - float(last)
        except (TypeError, ValueError):
            return True
        return elapsed >= max(1, int(cooldown_min)) * 60

    def expire_proposals(self, ttl_hours: int) -> int:
        deadline = time.time() - max(1, int(ttl_hours)) * 3600
        expired = 0
        for item in self.list_status(("proposed",), limit=100):
            created = item.get("created_at")
            try:
                too_old = float(created) < deadline
            except (TypeError, ValueError):
                too_old = False
            if too_old:
                try:
                    self.set_status(item["id"], "expired", result="Muddat o'tdi")
                    expired += 1
                except Exception:  # noqa: BLE001 - bitta hodisa siklni to'xtatmasin
                    logger.exception("Taklifni muddati o'tgan deb belgilab bo'lmadi")
        return expired

    def record_action(
        self, service: str, action: str, result: str = "", incident_id: str = ""
    ) -> None:
        """Harakat jurnali: kim (xizmat), qachon, nima, natija."""
        now = time.time()
        if self.remote:
            body = [{
                "owner_id": config.ae_owner_uid,
                "incident_id": incident_id,
                "service": service,
                "action": action,
                "result": result[:2000],
                "created_at": now,
            }]
            try:
                self._cloud(ACTIONS, "POST", body=body, prefer="return=minimal")
                return
            except Exception as exc:  # noqa: BLE001
                self._degrade(exc)
        self._local(
            "INSERT INTO yuna_watchdog_actions "
            "(incident_id, service, action, result, created_at) VALUES (?,?,?,?,?)",
            (incident_id, service, action, result[:2000], now),
        )

    def recent_actions(self, limit: int = 20) -> list[dict]:
        if self.remote:
            try:
                return list(self._cloud(ACTIONS, "GET", {"limit": int(limit)}) or [])
            except Exception as exc:  # noqa: BLE001
                self._degrade(exc)
        rows = self._local(
            "SELECT * FROM yuna_watchdog_actions ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [dict(row) for row in rows]

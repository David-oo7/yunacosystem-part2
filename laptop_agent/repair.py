"""Laptop tomonidagi tuzatuvchi: hodisani o'qish, worktree, CLI, tekshiruv.

Oqim:
  1) Supabase'dagi `yuna_incidents` dan kod xatosini oladi.
  2) origin/master'dan vaqtinchalik `git worktree` ochadi (ishchi papkangiz
     va commit qilinmagan ishlaringiz tegilmaydi).
  3) `fix/auto-YYYYMMDD-HHMM` branch'da Freebuff yoki OpenCode'ni chaqiradi.
  4) Fayl chegarasi, `compileall` va `pytest` darvozasidan o'tkazadi.
  5) Faqat branch'ni push qiladi va tasdiq uchun Telegram xabar yuboradi.
  6) [Qo'llash] bosilsa branch master'ga qo'shiladi va push qilinadi.

Render API kaliti bu yerda ishlatilmaydi: restart/deploy faqat cloud ishi.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from cloud import log_sanitizer
from cloud.incidents import IncidentStore, incident_text
from core.config import config
from laptop_agent import fixer_cli

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent

FIXABLE_KINDS = ("code", "module", "build")

# Agent bu fayllarga tegsa taklif avtomatik rad etiladi.
FORBIDDEN_PREFIXES = (
    ".env",
    "core/safety.py",
    "laptop_agent/protocol.py",
    "cloud/agent_hub.py",
    "userbot/rules.py",
    "companion_desktop/",
    "launcher_app/",
    "scripts/",
    "memory/",
    "secrets/",
)

# Bu fayllar o'zgarsa qo'shimcha tasdiq kerak.
EXTRA_APPROVAL_PREFIXES = ("requirements", "render.yaml", "migrations/")

GATE_TIMEOUT = 900


def _git(args: list[str], cwd: str | Path, timeout: float = 180.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def changed_files(workdir: str | Path) -> list[str]:
    """Worktree'dagi o'zgargan va yangi fayllar ro'yxati (git status)."""
    code, out, _err = _git(["status", "--porcelain"], workdir, timeout=60)
    if code != 0:
        return []
    files = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        files.append(path.replace("\\", "/"))
    return files


def changed_lines(workdir: str | Path) -> int:
    """Qo'shilgan/o'chirilgan satrlar soni."""
    total = 0
    for args in (["diff", "--numstat"], ["diff", "--cached", "--numstat"]):
        code, out, _err = _git(args, workdir, timeout=60)
        if code != 0:
            continue
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            for value in parts[:2]:
                if value.isdigit():
                    total += int(value)
    return total


def check_scope(files: list[str], lines: int, max_files: int = 5, max_lines: int = 150) -> tuple[bool, str, bool]:
    """(ruxsat, sabab, qo'shimcha_tasdiq) qaytaradi."""
    for path in files:
        norm = path.lower()
        if any(norm == p or norm.startswith(p) for p in FORBIDDEN_PREFIXES):
            return False, f"taqiqlangan fayl: {path}", False
    if len(files) > max_files:
        return False, f"juda ko'p fayl: {len(files)} > {max_files}", False
    if lines > max_lines:
        return False, f"juda ko'p satr: {lines} > {max_lines}", False
    extra = any(
        path.lower().startswith(p) for path in files for p in EXTRA_APPROVAL_PREFIXES
    )
    return True, "", extra


def send_telegram(text: str, markup: dict | None = None) -> bool:
    """Egaga xabar (ixtiyoriy tugmalar bilan) yuboradi."""
    token = config.telegram_token
    owner = config.owner_id
    if not token or not owner:
        return False
    import json

    payload: dict = {"chat_id": owner, "text": text[:4000], "disable_web_page_preview": True}
    if markup:
        payload["reply_markup"] = markup
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return int(getattr(resp, "status", 200)) == 200
    except Exception as exc:  # noqa: BLE001
        logger.warning("Taklif xabari yuborilmadi: %s", str(exc)[:200])
        return False


def proposal_keyboard(incident_id: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Qo'llash", "callback_data": f"fx_apply:{incident_id}"},
                {"text": "❌ Rad etish", "callback_data": f"fx_reject:{incident_id}"},
            ],
            [
                {"text": "📄 Diff", "callback_data": f"fx_diff:{incident_id}"},
            ],
        ]
    }


class RepairWorker:
    def __init__(
        self,
        repo_root: str | Path | None = None,
        store: IncidentStore | None = None,
        enabled: bool | None = None,
        poll_seconds: int | None = None,
        primary: str | None = None,
        fallback: str | None = None,
        timeout: int | None = None,
        max_attempts: int | None = None,
        max_files: int | None = None,
        max_lines: int | None = None,
        ttl_hours: int | None = None,
        runner=None,
        notifier=None,
    ):
        self.repo_root = Path(repo_root or BASE_DIR)
        self.store = store or IncidentStore(remote=config.supabase_configured)
        self.enabled = config.fixer_enabled if enabled is None else bool(enabled)
        self.poll_seconds = max(10, poll_seconds or config.incident_poll_seconds)
        self.primary = primary or config.fixer_primary
        self.fallback = fallback or config.fixer_fallback
        self.timeout = timeout or config.fixer_timeout_seconds
        self.max_attempts = max_attempts or config.fixer_max_attempts
        self.max_files = max_files or config.fixer_max_files
        self.max_lines = max_lines or config.fixer_max_changed_lines
        self.ttl_hours = ttl_hours or config.incident_proposal_ttl_hours
        self.runner = runner or (
            lambda prompt, workdir: fixer_cli.run_chain(
                prompt, workdir, self.primary, self.fallback, self.timeout
            )
        )
        self.notifier = notifier or send_telegram
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- yordamchi ----

    def fixers_available(self) -> list[str]:
        return fixer_cli.detect_fixers(self.primary, self.fallback)

    def _finish(self, incident: dict, status: str, result: str, **fields) -> dict:
        incident_id = str(incident.get("id") or "")
        self.store.set_status(incident_id, status, result=result[:1500], **fields)
        self.store.record_action(
            incident.get("service", ""), status, result, incident_id
        )
        return self.store.get(incident_id) or incident

    def _new_worktree(self, incident_id: str) -> tuple[str, str]:
        """origin/master'dan branch bilan vaqtinchalik worktree ochadi."""
        branch = "fix/auto-" + time.strftime("%Y%m%d-%H%M%S")
        self.store.record_action("", "worktree", branch, incident_id)
        code, _out, err = _git(["fetch", "origin", "master"], self.repo_root)
        if code != 0:
            raise RuntimeError(f"git fetch xatosi: {err[:200]}")
        path = Path(tempfile.gettempdir()) / f"yuna-fix-{branch.split('/')[-1]}"
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        code, _out, err = _git(
            ["worktree", "add", "-b", branch, str(path), "origin/master"],
            self.repo_root,
        )
        if code != 0:
            raise RuntimeError(f"worktree ochilmadi: {err[:200]}")
        return branch, str(path)

    def _drop_worktree(self, path: str, branch: str = "") -> None:
        if path:
            _git(["worktree", "remove", "--force", path], self.repo_root, timeout=120)
            shutil.rmtree(path, ignore_errors=True)
        _git(["worktree", "prune"], self.repo_root, timeout=60)
        if branch:
            _git(["branch", "-D", branch], self.repo_root, timeout=60)

    def _gate(self, workdir: str) -> tuple[bool, str]:
        steps = (
            ("compileall", [sys.executable, "-m", "compileall", "-q", "."], 300),
            ("pytest", [sys.executable, "-m", "pytest", "tests", "-q"], GATE_TIMEOUT),
        )
        for name, cmd, timeout in steps:
            try:
                proc = subprocess.run(
                    cmd, cwd=workdir, capture_output=True, text=True, timeout=timeout
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                return False, f"{name}: {exc}"
            if proc.returncode != 0:
                tail = ((proc.stdout or "") + (proc.stderr or "")).strip()[-800:]
                return False, f"{name} yiqildi: {tail}"
        return True, "compileall va pytest o'tdi"

    # ---- taklif ----

    def tick(self) -> dict:
        if not self.enabled:
            return {"ok": False, "reason": "FIXER_ENABLED=0"}
        try:
            self.store.expire_proposals(self.ttl_hours)
        except Exception:  # noqa: BLE001 - baza xatosi siklni to'xtatmasin
            logger.exception("Muddati o'tgan takliflarni belgilab bo'lmadi")

        candidates = [
            item for item in self.store.list_status(("open", "diagnosing"), limit=20)
            if item.get("kind") in FIXABLE_KINDS
            and int(item.get("attempts") or 0) < self.max_attempts
        ]
        if not candidates:
            return {"ok": True, "reason": "tuzatish kerak bo'lgan kod xatosi yo'q"}
        incident = sorted(candidates, key=lambda x: float(x.get("created_at") or 0))[0]
        return self.propose(incident)

    def propose(self, incident: dict) -> dict:
        incident_id = str(incident.get("id") or "")
        attempt = int(incident.get("attempts") or 0) + 1
        log = str(incident.get("log_excerpt") or "")
        info = log_sanitizer.classify(log)
        self.store.set_status(
            incident_id, "diagnosing",
            attempts=attempt,
            diagnosis=f"Xato: {info['title']}\nTaklif: {info['advice']}",
        )

        if not self.fixers_available():
            self._finish(
                incident, "failed",
                "Freebuff va OpenCode topilmadi — faqat tashxis yuborildi",
                diagnosis=f"Xato: {info['title']}\nTaklif: {info['advice']}",
            )
            self.notifier(
                f"⚠️ {incident.get('service', '?')}: {info['title']}\n"
                f"{info['advice']}\n\nTuzatuvchi CLI topilmadi, kod tegilmadi."
            )
            return {"ok": False, "reason": "fixer topilmadi"}

        prompt = fixer_cli.build_prompt(
            info["kind"], info["title"], info["advice"] or "",
            log, service=str(incident.get("service") or ""),
        )
        branch = ""
        worktree = ""
        try:
            branch, worktree = self._new_worktree(incident_id)
            result = self.runner(prompt, worktree)
            if not result.get("ok"):
                self._drop_worktree(worktree, branch)
                self._finish(
                    incident, "failed",
                    "Tuzatuvchi ishlamadi: " + str(result.get("error") or "sabab yo'q"),
                    branch=branch,
                    diff_stat="",
                )
                return {"ok": False, "reason": result.get("error") or "fixer xatosi"}

            files = changed_files(worktree)
            lines = changed_lines(worktree)
            ok, reason, extra = check_scope(files, lines, self.max_files, self.max_lines)
            if not files:
                ok, reason = False, "o'zgarish yo'q"
            if not ok:
                self._drop_worktree(worktree, branch)
                self._finish(incident, "failed", f"Taklif rad etildi: {reason}")
                return {"ok": False, "reason": reason}

            gate_ok, gate_detail = self._gate(worktree)
            if not gate_ok:
                self._drop_worktree(worktree, branch)
                self._finish(incident, "failed", f"Tekshiruv yiqildi: {gate_detail}")
                return {"ok": False, "reason": gate_detail}

            _git(["add", "-A"], worktree, timeout=120)
            code, _out, err = _git(
                [
                    "-c", "user.name=Yuna Fixer",
                    "-c", "user.email=fixer@yuna.local",
                    "commit", "-m", f"fix: {incident.get('summary', 'avtomatik tuzatish')}",
                ],
                worktree,
            )
            if code != 0:
                raise RuntimeError(f"commit xatosi: {err[:200]}")
            code, _out, err = _git(
                ["push", "origin", f"HEAD:refs/heads/{branch}"], worktree, timeout=300
            )
            if code != 0:
                raise RuntimeError(f"push xatosi: {err[:200]}")

            stat = f"{len(files)} fayl, {lines} satr"
            if extra:
                stat += "\n⚠️ requirements/render/migrations o'zgargan — qo'shimcha tasdiq kerak."
            updated = self.store.set_status(
                incident_id, "proposed",
                branch=branch,
                diff_stat=stat,
                result=f"{result.get('name')} tuzatdi",
            ) or incident
            self.store.record_action(
                incident.get("service", ""), "proposed", stat, incident_id
            )
            self.notifier(incident_text(updated), proposal_keyboard(incident_id))
            return {"ok": True, "branch": branch, "files": files, "lines": lines}
        except Exception as exc:  # noqa: BLE001 - hodisa holati yozilib qolsin
            logger.exception("Tuzatish taklifi xatosi")
            if worktree or branch:
                self._drop_worktree(worktree, branch)
            self._finish(incident, "failed", f"Xato: {str(exc)[:400]}")
            return {"ok": False, "reason": str(exc)}
        finally:
            if worktree:
                self._drop_worktree(worktree)

    # ---- tasdiq ----

    def apply(self, incident_id: str) -> dict:
        incident = self.store.get(incident_id)
        if not incident:
            return {"ok": False, "reason": "hodisa topilmadi"}
        branch = str(incident.get("branch") or "")
        if not branch:
            return {"ok": False, "reason": "branch yo'q"}
        if incident.get("status") not in ("proposed", "approved"):
            return {"ok": False, "reason": f"holat: {incident.get('status')}"}

        self.store.set_status(incident_id, "approved", approved_at=time.time())
        merge_dir = Path(tempfile.gettempdir()) / f"yuna-merge-{int(time.time())}"
        try:
            code, _out, err = _git(["fetch", "origin"], self.repo_root, timeout=300)
            if code != 0:
                raise RuntimeError(f"fetch xatosi: {err[:200]}")
            if merge_dir.exists():
                shutil.rmtree(merge_dir, ignore_errors=True)
            code, _out, err = _git(
                ["worktree", "add", str(merge_dir), "master"], self.repo_root
            )
            if code != 0:
                raise RuntimeError(f"merge worktree ochilmadi: {err[:200]}")
            code, _out, err = _git(
                ["merge", "--no-ff", "-m", f"Merge {branch}", f"origin/{branch}"],
                merge_dir, timeout=180,
            )
            if code != 0:
                _git(["merge", "--abort"], merge_dir, timeout=60)
                raise RuntimeError(f"merge konflikti: {err[:200]}")
            code, _out, err = _git(["push", "origin", "master"], merge_dir, timeout=300)
            if code != 0:
                raise RuntimeError(f"push xatosi: {err[:200]}")
            _git(["worktree", "remove", "--force", str(merge_dir)], self.repo_root)
            self.store.set_status(
                incident_id, "applied",
                result="master'ga qo'shildi, Render deploy boshlanadi",
            )
            self.store.record_action(
                incident.get("service", ""), "applied", branch, incident_id
            )
            self.notifier(f"✅ {branch} master'ga qo'shildi. Deploy kuzatilmoqda.")
            return {"ok": True, "branch": branch}
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(merge_dir, ignore_errors=True)
            _git(["worktree", "prune"], self.repo_root, timeout=60)
            self._finish(incident, "failed", f"Qo'llash xatosi: {str(exc)[:400]}")
            self.notifier(f"⚠️ {branch} qo'llanmadi: {str(exc)[:300]}")
            return {"ok": False, "reason": str(exc)}
        finally:
            shutil.rmtree(merge_dir, ignore_errors=True)

    def reject(self, incident_id: str) -> dict:
        incident = self.store.get(incident_id)
        if not incident:
            return {"ok": False, "reason": "hodisa topilmadi"}
        branch = str(incident.get("branch") or "")
        if branch:
            _git(["push", "origin", "--delete", branch], self.repo_root, timeout=120)
        self.store.set_status(incident_id, "rejected", result="Egasi rad etdi")
        self.store.record_action(
            incident.get("service", ""), "rejected", branch, incident_id
        )
        return {"ok": True}

    # ---- oqim ----

    def start(self) -> None:
        if not self.enabled or self._thread is not None:
            return

        def _loop() -> None:
            logger.info("Tuzatuvchi yoqilgan: %s (har %s soniya)",
                        self.fixers_available() or "CLI yo'q", self.poll_seconds)
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 - sikl to'xtamasin
                    logger.exception("Tuzatuvchi sikli xatosi")
                self._stop.wait(self.poll_seconds)

        self._thread = threading.Thread(target=_loop, name="repair", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

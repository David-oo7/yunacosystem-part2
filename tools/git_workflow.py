"""Git yordamchisi: yozish amallari, patch saqlash va rollback.

O'qish uchun avvalgi git_status/git_diff/git_log yetarli - bu modul ularni
takrorlamaydi, faqat yetishmayotgan qismlarni (commit, branch, push, pull,
stash, patch rollback) bitta `git_ops` tool'i ichida beradi. Bitta sxema
ko'p funciyani qamrab olgani uchun LLM so'rovi kichik qoladi.
"""
from __future__ import annotations

import time
from pathlib import Path

from tools import dev_common as dc

# Xavfsiz (faqat o'qiydigan) amallar ro'yxati core/safety.py da turadi -
# ular tasdiq so'lamaydi, yozuvchi amallar esa so'raydi.


def _paths(raw: str) -> list[str]:
    return [p for p in (raw or "").replace(",", " ").split() if p]


def _patches_dir(root: Path) -> Path:
    path = root / ".ai-agent" / "patches"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _current_branch(root: Path) -> str:
    out = dc.run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], root, timeout=15, limit=100)
    return out.strip() if not out.startswith("Xato") and "[exit" not in out else "HEAD"


def _is_repo(root: Path) -> bool:
    probe = dc.run_cmd(["git", "rev-parse", "--is-inside-work-tree"], root, timeout=15, limit=80)
    return "true" in probe


def patch_save(project_path: str, label: str = "") -> str:
    """Joriy o'zgarishlarni .diff fayliga saqlaydi - rollback nuqtasi."""
    root = dc.root_of(project_path)
    code, diff = dc.run_raw(["git", "diff", "--no-ext-diff", "HEAD"], root, timeout=60)
    if code != 0:
        return f"Xato: git diff olinmadi (exit {code})."
    if not diff.strip():
        return "Saqlanadigan o'zgarish yo'q (git diff bo'sh)."
    safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in (label or "patch"))[:40]
    patch_path = _patches_dir(root) / f"{int(time.time())}_{safe_label}.diff"
    # newline="" - qator tugash belgilari saqlanadi, aks holda patch buziladi
    with patch_path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(diff)
    stat = dc.run_cmd(["git", "diff", "--stat", "HEAD"], root, timeout=30, limit=700)
    return f"💾 Patch saqlandi: {dc.rel(patch_path, root)} ({len(diff)} belgi)\n{stat}"


def patch_list(project_path: str) -> str:
    root = dc.root_of(project_path)
    files = sorted(_patches_dir(root).glob("*.diff"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
    if not files:
        return "Saqlangan patch yo'q."
    return "\n".join(f"{dc.rel(f, root)} ({f.stat().st_size // 1024} KB)" for f in files)


def patch_apply(project_path: str, patch_name: str) -> str:
    """Saqlangan .diff faylini qayta qo'llaydi (rollback yo'li)."""
    root = dc.root_of(project_path)
    patch_path = (_patches_dir(root) / Path(patch_name).name).resolve()
    if not patch_path.exists() or _patches_dir(root).resolve() not in patch_path.parents:
        return "Xato: patch fayli .ai-agent/patches ichida topilmadi."
    check = dc.run_cmd(["git", "apply", "--check", str(patch_path)], root, timeout=45, limit=900)
    if "[exit" in check:
        return f"Xato: patch qo'llanilmaydi (kontent o'zgargan bo'lishi mumkin).\n{check[:600]}"
    applied = dc.run_cmd(["git", "apply", str(patch_path)], root, timeout=60, limit=700)
    return f"✅ Patch qo'llandi: {patch_path.name}\n{dc.run_cmd(['git', 'diff', '--stat'], root, timeout=30, limit=600)}" if "[exit" not in applied else applied


def git_ops(action: str, project_path: str, paths: str = "", message: str = "",
            target: str = "", mode: str = "") -> str:
    """Git yozish/rollback amallarini bitta nuqtadan bajaradi."""
    try:
        root = dc.root_of(project_path)
    except ValueError as exc:
        return f"Xato: {exc}"
    action = (action or "").strip().lower()
    mode = (mode or "").strip().lower()
    if action == "init":
        if (root / ".git").is_dir():
            return "Bu papka allaqachon Git repository."
        result = dc.run_cmd(["git", "init", "--initial-branch=main"], root, limit=400)
        return f"✅ Git repository yaratildi. {result}"
    if not _is_repo(root):
        return "Xato: bu papka Git repository emas - avval git_ops(action='init')."

    if action == "add":
        args = ["git", "add", "-A"] if not _paths(paths) else ["git", "add", "--", *_paths(paths)]
        result = dc.run_cmd(args, root, limit=600)
        return "✅ add bajarildi." if result == "(natija yo'q)" else result

    if action == "commit":
        if not message.strip():
            return "Xato: commit uchun message kerak."
        if mode == "all":
            dc.run_cmd(["git", "add", "-A"], root, limit=300)
        staged = dc.run_cmd(["git", "diff", "--cached", "--name-only"], root, timeout=30, limit=600)
        if staged == "(natija yo'q)":
            return "Xato: staged o'zgarish yo'q. Avval action='add' yoki mode='all' ishlat."
        result = dc.run_cmd(["git", "commit", "-m", message], root, timeout=60, limit=900)
        branch = _current_branch(root)
        return f"{result}\n[branch: {branch}]"

    if action == "branch_list":
        return dc.run_cmd(["git", "branch", "--list", "--format=%(refname:short)"], root, limit=800)

    if action == "branch_create":
        if not target.strip():
            return "Xato: branch_create uchun target (branch nomi) kerak."
        args = ["git", "branch", target.strip()]
        if mode == "checkout":
            args = ["git", "checkout", "-b", target.strip()]
        return dc.run_cmd(args, root, limit=600)

    if action == "checkout":
        if not target.strip():
            return "Xato: checkout uchun target kerak."
        return dc.run_cmd(["git", "checkout", target.strip()], root, limit=800)

    if action == "pull":
        args = ["git", "pull"]
        parts = _paths(target)
        if parts:
            args += parts[:2]
        return dc.run_cmd(args, root, timeout=90, limit=1200)

    if action == "push":
        branch = target.strip() or _current_branch(root)
        if not target.strip():
            args = ["git", "push"]
        elif mode == "upstream":
            args = ["git", "push", "-u", "origin", branch]
        else:
            args = ["git", "push", "origin", branch]
        return dc.run_cmd(args, root, timeout=90, limit=1200)

    if action == "stash":
        return dc.run_cmd(["git", "stash", "push", "-u"] + (["-m", message] if message.strip() else []), root, limit=700)

    if action == "stash_list":
        return dc.run_cmd(["git", "stash", "list"], root, limit=700)

    if action == "stash_pop":
        ref = target.strip() or "0"
        return dc.run_cmd(["git", "stash", "pop" if mode != "apply" else "apply", f"stash@{{{ref}}}"], root, limit=800)

    if action == "restore_files":
        files = _paths(paths)
        if not files:
            return "Xato: restore_files uchun paths kerak."
        return dc.run_cmd(["git", "restore", "--source=HEAD", "--", *files], root, limit=600)

    if action == "rollback_all":
        if mode == "hard":
            return dc.run_cmd(["git", "reset", "--hard", "HEAD"], root, timeout=60, limit=800)
        saved = patch_save(str(root), "before_rollback")
        result = dc.run_cmd(["git", "restore", "."], root, timeout=60, limit=600)
        return f"🛟 Rollback nuqtasi: {saved}\n{result}"

    if action == "revert_last_commit":
        head = dc.run_cmd(["git", "rev-parse", "--short", "HEAD"], root, timeout=20, limit=60)
        if mode == "soft":
            action_args = ["git", "reset", "--soft", "HEAD~1"]
            note = "commit o'chirildi, o'zgarishlar staged holatda qoldi"
        else:
            action_args = ["git", "revert", "--no-edit", "HEAD"]
            note = "yangi revert commit yaratildi"
        result = dc.run_cmd(action_args, root, timeout=60, limit=1000)
        return f"{result}\n[HEAD edi: {head} | {note}]"

    if action == "patch_save":
        return patch_save(str(root), message or target)

    if action == "patch_list":
        return patch_list(str(root))

    if action == "patch_apply":
        return patch_apply(str(root), target or paths)

    if action == "show":
        if not target.strip():
            return "Xato: show uchun target (commit ref) kerak."
        return dc.run_cmd(["git", "show", "--stat", "--oneline", target.strip()], root, limit=1500)

    if action == "remote":
        return dc.run_cmd(["git", "remote", "-v"], root, limit=500)

    if action == "tag_list":
        return dc.run_cmd(["git", "tag", "--list"], root, limit=700)

    return (
        "Xato: noma'lum action. Boralari: init, add, commit, branch_list, branch_create, "
        "checkout, pull, push, stash, stash_list, stash_pop, restore_files, rollback_all, "
        "revert_last_commit, patch_save, patch_list, patch_apply, show, remote, tag_list"
    )

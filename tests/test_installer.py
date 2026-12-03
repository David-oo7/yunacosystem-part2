"""Installer va kalit-sozlash skriptlari uchun offline testlar.

Tarmoq/Inno Setup talab qilinmaydi: fayl mazmuni va toza Python
funksiyalari tekshiriladi.
"""
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_key_setup():
    """scripts/key_setup.py ni moduldagi yo'llarni vaqtinchalik papkaga
    qarab ishlashini ta'minlab yuklaymiz."""
    path = ROOT / "scripts" / "key_setup.py"
    spec = importlib.util.spec_from_file_location("aelira_key_setup", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestKeySetupEnv(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.mod = _load_key_setup()
        self.env = self.dir / ".env"
        self.example = self.dir / ".env.example"
        self.patcher = patch.multiple(
            self.mod, ENV_PATH=self.env, TEMPLATE_PATH=self.example)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        for f in self.dir.rglob("*"):
            if f.is_file():
                f.unlink()
        for d in sorted(self.dir.rglob("*"), reverse=True):
            if d.is_dir():
                d.rmdir()
        self.dir.rmdir()

    def test_read_env_uses_existing_dotenv(self):
        self.env.write_text("GROQ_API_KEY=abc\n# izoh\nMUSIC_DIR=mus\n",
                            encoding="utf-8")
        data = self.mod.read_env()
        self.assertEqual(data["GROQ_API_KEY"], "abc")
        self.assertEqual(data["MUSIC_DIR"], "mus")

    def test_read_env_falls_back_to_template(self):
        self.example.write_text("TELEGRAM_BOT_TOKEN=\nAELIRA_ROLE=hub\n",
                                encoding="utf-8")
        data = self.mod.read_env()
        self.assertIn("AELIRA_ROLE", data)
        self.assertEqual(data["AELIRA_ROLE"], "hub")

    def test_write_env_keeps_comments_and_updates(self):
        self.env.write_text("# izoh qatori\nGROQ_API_KEY=eski\nBOSHQA=1\n",
                            encoding="utf-8")
        self.mod.write_env({"GROQ_API_KEY": "yangi"})
        text = self.env.read_text(encoding="utf-8")
        self.assertIn("# izoh qatori", text)
        self.assertIn("GROQ_API_KEY=yangi", text)
        self.assertIn("BOSHQA=1", text)
        self.assertNotIn("eski", text)

    def test_write_env_adds_missing_keys(self):
        self.env.write_text("A=1\n", encoding="utf-8")
        self.mod.write_env({"Z": "9"})
        self.assertIn("Z=9", self.env.read_text(encoding="utf-8"))

    def test_write_env_creates_from_template_when_absent(self):
        self.example.write_text("# shablon\nTELEGRAM_BOT_TOKEN=\n", encoding="utf-8")
        path = self.mod.write_env({"TELEGRAM_BOT_TOKEN": "123:AAxxx"})
        self.assertTrue(Path(path).is_file())
        text = self.env.read_text(encoding="utf-8")
        self.assertIn("# shablon", text)
        self.assertIn("TELEGRAM_BOT_TOKEN=123:AAxxx", text)

    def test_missing_required_for_hub(self):
        problems = self.mod.missing_required({"AELIRA_ROLE": "hub"})
        self.assertEqual(len(problems), 3, problems)
        joined = " ".join(problems)
        self.assertIn("TELEGRAM_BOT_TOKEN", joined)
        self.assertIn("LLM", joined)
        self.assertIn("ALLOWED_USER_IDS", joined)

    def test_complete_hub_config_has_no_problems(self):
        values = {
            "AELIRA_ROLE": "hub",
            "TELEGRAM_BOT_TOKEN": "123456:AAAAaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "ALLOWED_USER_IDS": "123456789",
            "GROQ_API_KEY": "gsk_xxx",
        }
        self.assertEqual(self.mod.missing_required(values), [])

    def test_agent_only_needs_hub_host(self):
        self.assertEqual(
            self.mod.missing_required({"AELIRA_ROLE": "agent", "HUB_HOST": "10.0.0.5"}),
            [])
        problems = self.mod.missing_required({"AELIRA_ROLE": "agent"})
        self.assertTrue(any("HUB_HOST" in p for p in problems), problems)

    def test_fields_cover_voice_and_music_keys(self):
        keys = {f[1] for f in self.mod.FIELDS}
        for expected in ("TELEGRAM_BOT_TOKEN", "GROQ_API_KEY",
                        "MUSIC_COOKIE_BROWSER", "COMPANION_PASSCODE",
                        "AGENT_TOKEN", "AELIRA_ROLE"):
            self.assertIn(expected, keys)


class TestMachineStamp(unittest.TestCase):
    """Har laptopning .env'ida o'z mashina belgisi bo'ladi (ko'chirib
    kelingan .env aniqlanishi uchun)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.mod = _load_key_setup()
        self.env = self.dir / ".env"
        self.example = self.dir / ".env.example"
        self.example.write_text("# shablon\nGROQ_API_KEY=\n", encoding="utf-8")
        patcher = patch.multiple(self.mod, ENV_PATH=self.env,
                                 TEMPLATE_PATH=self.example)
        patcher.start()
        self.addCleanup(patcher.stop)
        host = patch.dict(os.environ, {"COMPUTERNAME": "LAPTOP-TEST"}, clear=False)
        host.start()
        self.addCleanup(host.stop)

    def _cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def tearDown(self):
        self._cleanup()

    def test_write_env_creates_machine_stamp(self):
        self.mod.write_env({"GROQ_API_KEY": "gsk_yangi"})
        first = self.env.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first, "# aelira-machine=LAPTOP-TEST")

    def test_stamp_is_replaced_when_host_changes(self):
        self.env.write_text("# aelira-machine=ESKI-HOST\nGROQ_API_KEY=x\n",
                            encoding="utf-8")
        self.mod.write_env({"GROQ_API_KEY": "y"})
        text = self.env.read_text(encoding="utf-8")
        self.assertIn("# aelira-machine=LAPTOP-TEST", text)
        self.assertNotIn("ESKI-HOST", text)
        # kalit saqlangan, belgi esa yangilangan
        self.assertEqual(self.mod.env_machine_host(), "LAPTOP-TEST")

    def test_machine_note_flags_foreign_env(self):
        self.env.write_text("# aelira-machine=BOSHQA-LAPTOP\nGROQ_API_KEY=x\n",
                            encoding="utf-8")
        self.assertIn("DIQQAT", self.mod.machine_note())
        self.env.write_text("# aelira-machine=LAPTOP-TEST\nGROQ_API_KEY=x\n",
                            encoding="utf-8")
        self.assertNotIn("DIQQAT", self.mod.machine_note())


class TestFreshEnvOnNewMachine(unittest.TestCase):
    """setup_env.ps1 har yangi mashinaga alohida .env yaratishi kerak."""

    def setUp(self):
        self.setup_ps1 = (ROOT / "scripts" / "setup_env.ps1").read_text(
            encoding="utf-8")
        self.build_ps1 = (ROOT / "scripts" / "build_installer.ps1").read_text(
            encoding="utf-8")

    def test_setup_script_has_machine_marker_logic(self):
        for token in ("aelira-machine", "COMPUTERNAME", "Get-EnvMachine",
                      "New-EnvFile", ".bak", "ForceEnv", "KeepEnv"):
            self.assertIn(token, self.setup_ps1,
                          msg=f"setup_env.ps1'da {token} yo'q")

    def test_setup_script_clears_copied_companion_state(self):
        for token in ("Clear-MachineState", "reminders.json", "intruders.log",
                      ".lockscreen_active"):
            self.assertIn(token, self.setup_ps1,
                          msg=f"setup_env.ps1'da {token} yo'q")

    def test_stage_keeps_memory_python_modules(self):
        """memory/ - Python paketi; uni butunlay o'chirish yangi laptopda
        `import memory.db` ni buzadi."""
        self.assertIn("Extension -ne '.py'", self.build_ps1)
        self.assertNotIn("$memStage -Recurse -Force | Remove-Item",
                         self.build_ps1)

    def test_stage_neutralizes_machine_specific_files(self):
        for token in ("voice_enabled", "reminders.json", "local.properties",
                      "companion_desktop"):
            self.assertIn(token, self.build_ps1,
                          msg=f"build_installer.ps1'da {token} yo'q")

    def test_key_wizard_opens_without_task_option(self):
        """Kalitlar oynasi har o'rnatuvda ochilishi kerak (task tanlashga
        bog'liq bo'lmasin)."""
        iss = (ROOT / "installer" / "Yuna.iss").read_text(encoding="utf-8")
        self.assertNotIn("Tasks: keys", iss)
        self.assertNotIn('Name: "keys"', iss)
        self.assertIn("key_setup.bat", iss)
        self.assertIn("postinstall nowait", iss)


class TestTemplateHasNoSecrets(unittest.TestCase):
    """Shablon/o'rnatuvchi fayllarida haqiqiy kalit qolmasligi kerak."""

    SECRET_PATTERNS = [
        r"sk-or-v1-[A-Za-z0-9]{20,}",
        r"gsk_[A-Za-z0-9]{30,}",
        r"atr_[A-Za-z0-9]{20,}",
        r"\b\d{9,10}:AA[A-Za-z0-9_-]{25,}",
        r"AIza[0-9A-Za-z_\-]{25,}",
    ]
    FILES = [".env.example", "README.md", "config.yaml", "installer/Yuna.iss",
             "scripts/key_setup.py", "scripts/setup_env.ps1",
             "scripts/build_installer.ps1"]

    def test_no_secret_like_strings(self):
        for rel in self.FILES:
            path = ROOT / rel
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for pattern in self.SECRET_PATTERNS:
                self.assertIsNone(
                    re.search(pattern, text),
                    msg=f"{rel} ichida maxfiy kalitga o'xshash satr: {pattern}")

    def test_dotenv_example_has_all_key_names(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        for key in ("TELEGRAM_BOT_TOKEN", "ALLOWED_USER_IDS", "OPENROUTER_API_KEY",
                    "GROQ_API_KEY", "GEMINI_API_KEY",
                    "AELIRA_ROLE", "AGENT_TOKEN", "MUSIC_COOKIE_BROWSER",
                    "SUPABASE_URL", "OBSIDIAN_VAULT_PATH"):
            self.assertIn(f"{key}=", text, msg=f".env.example'da {key} yo'q")

    def test_dotenv_example_lists_no_values(self):
        """.env.example kalit qimatlari BO'SH bo'lishi shart."""
        for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            key = key.strip()
            # izohli qatori (.env ichidagilar) faqat kalit nomlarini tekshiramiz
            if key.endswith("_KEY") or key in ("TELEGRAM_BOT_TOKEN",
                                               "COMPANION_PASSCODE",
                                               "SUPABASE_SERVICE_ROLE_KEY"):
                self.assertEqual(value.strip(), "",
                                 msg=f"{key} qiymati to'ldirilgan - xavfli")


class TestInstallerFiles(unittest.TestCase):
    def test_iss_exists_and_wired(self):
        iss = ROOT / "installer" / "Yuna.iss"
        self.assertTrue(iss.is_file())
        text = iss.read_text(encoding="utf-8")
        self.assertIn("scripts\\setup_env.ps1", text)
        self.assertIn("scripts\\key_setup.bat", text)
        self.assertIn("PrivilegesRequired=admin", text)
        # Reja vazifalari o'chirishda ham tozalanadi
        self.assertIn("AI_Bot_Agent_Startup", text)

    def test_iss_uninstall_run_entries_have_run_once_id(self):
        """RunOnceId bo'lmasa ISCC ogohlantiradi va qator bir marta bajaril-
        ganini yodida ushlay olmaydi."""
        text = (ROOT / "installer" / "Yuna.iss").read_text(encoding="utf-8")
        section = text.split("[UninstallRun]")[1].split("[Code]")[0]
        lines = [ln for ln in section.splitlines()
                 if ln.strip() and not ln.strip().startswith(";")]
        self.assertGreaterEqual(len(lines), 3, lines)
        for ln in lines:
            self.assertIn("RunOnceId:", ln, msg=f"RunOnceId yo'q: {ln}")
        # Noyob identifikatorlar
        ids = re.findall(r'RunOnceId:\s*"([^"]+)"', section)
        self.assertEqual(len(ids), len(set(ids)), ids)

    def test_build_script_excludes_secrets_and_caches(self):
        ps1 = (ROOT / "scripts" / "build_installer.ps1").read_text(encoding="utf-8")
        for token in ("'.env'", "__pycache__", ".git", "secret", "ISCC.exe"):
            self.assertIn(token, ps1, msg=f"build_installer.ps1'da {token} yo'q")

    def test_build_script_excludes_junk_dirs(self):
        """Vaqtinchalik/scratch papkalar o'rnatuvchiga tushmasin."""
        ps1 = (ROOT / "scripts" / "build_installer.ps1").read_text(encoding="utf-8")
        for token in ("'.pytest_cache'", "'_tmp*'", "_tmp_qizasistent", "Join-Path"):
            self.assertIn(token, ps1, msg=f"build_installer.ps1'da {token} yo'q")

    def test_setup_script_steps(self):
        ps1 = (ROOT / "scripts" / "setup_env.ps1").read_text(encoding="utf-8")
        for token in ("requirements-desktop.txt", "edge-tts", ".env.example",
                      "install_autostart.ps1", "run_bot.bat", "key_setup.py"):
            self.assertIn(token, ps1, msg=f"setup_env.ps1'da {token} yo'q")

    def test_python_autostart_gets_absolute_path(self):
        """Reja vazifasi SYSTEM'da ishlaydi - per-user python topilmaydi."""
        ps1 = (ROOT / "scripts" / "install_autostart.ps1").read_text(encoding="utf-8")
        self.assertIn("PythonPath", ps1)
        setup = (ROOT / "scripts" / "setup_env.ps1").read_text(encoding="utf-8")
        self.assertIn("-PythonPath $pythonExe", setup)

    def test_bat_wrappers_exist(self):
        for name in ("key_setup.bat", "setup_env.bat", "run_bot.bat",
                     "autostart_all.bat"):
            self.assertTrue((ROOT / "scripts" / name).is_file(), msg=name)


class TestRequirementsVoice(unittest.TestCase):
    """Ovozli javob buzuqliğini qayta yutqazmaslik uchun qo'riq testlar."""

    def test_edge_tts_minimum_version_in_requirements(self):
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^edge-tts>=7\.3\.1")

    def test_old_broken_edge_tts_pin_removed(self):
        for name in ("requirements.txt", "requirements-desktop.txt"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("edge-tts==6.1.12", text,
                             msg=f"{name} eski (403 beradigan) versiyani ushlab turibdi")


if __name__ == "__main__":
    unittest.main(verbosity=2)

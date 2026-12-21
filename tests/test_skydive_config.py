"""yuna_skydive config, logger va prompts testlari."""
from __future__ import annotations

import logging
from datetime import date

import pytest

from yuna_skydive import config as cfg_mod
from yuna_skydive import logger as log_mod
from yuna_skydive import prompts


def test_from_env_defaults():
    cfg = cfg_mod.from_env({})
    assert cfg.model == "gemini-3.5-flash-lite"
    assert cfg.max_steps == 40
    assert cfg.step_delay == 0.8
    assert cfg.mouse_speed == 0.4
    assert cfg.stop_hotkey == "ctrl+alt+q"
    assert cfg.reopen_hotkey == "ctrl+alt+s"
    assert cfg.dry_run is False
    assert cfg.require_confirm is True
    assert cfg.max_image_side == 1280
    assert cfg.monitor == 1


def test_from_env_reads_values():
    env = {
        "GEMINI_API_KEY": "kalit",
        "SKYDIVE_MODEL": "gemini-test",
        "SKYDIVE_MAX_STEPS": "15",
        "SKYDIVE_STEP_DELAY": "0",
        "SKYDIVE_MOUSE_SPEED": "1.5",
        "SKYDIVE_STOP_HOTKEY": "ctrl+alt+x",
        "SKYDIVE_REOPEN_HOTKEY": "ctrl+alt+y",
        "SKYDIVE_DRY_RUN": "true",
        "SKYDIVE_REQUIRE_CONFIRM": "false",
        "SKYDIVE_MAX_IMAGE_SIDE": "800",
        "SKYDIVE_USER_NOTE": "qisqa qil",
        "SKYDIVE_MONITOR": "2",
        "SKYDIVE_VOICE": "ha",
    }
    cfg = cfg_mod.from_env(env)
    assert cfg.gemini_api_key == "kalit"
    assert cfg.model == "gemini-test"
    assert cfg.max_steps == 15
    assert cfg.step_delay == 0.0
    assert cfg.mouse_speed == 1.5
    assert cfg.stop_hotkey == "ctrl+alt+x"
    assert cfg.reopen_hotkey == "ctrl+alt+y"
    assert cfg.dry_run is True
    assert cfg.require_confirm is False
    assert cfg.max_image_side == 800
    assert cfg.user_note == "qisqa qil"
    assert cfg.monitor == 2
    assert cfg.voice_enabled is True


@pytest.mark.parametrize(
    "env",
    [
        {"SKYDIVE_MAX_STEPS": "-5"},
        {"SKYDIVE_MAX_STEPS": "abc"},
        {"SKYDIVE_STEP_DELAY": "-1"},
        {"SKYDIVE_STEP_DELAY": "xx"},
        {"SKYDIVE_MOUSE_SPEED": "-0.2"},
        {"SKYDIVE_MAX_IMAGE_SIDE": "0"},
        {"SKYDIVE_DRY_RUN": "balki"},
        {"SKYDIVE_REQUIRE_CONFIRM": "2"},
        {"SKYDIVE_MONITOR": "-1"},
    ],
)
def test_from_env_invalid_values_raise_config_error(env):
    with pytest.raises(cfg_mod.ConfigError):
        cfg_mod.from_env(env)


def test_load_config_requires_api_key():
    with pytest.raises(cfg_mod.ConfigError) as exc:
        cfg_mod.load_config(env={})
    assert "GEMINI_API_KEY" in str(exc.value)


def test_load_config_dry_run_does_not_need_key():
    cfg = cfg_mod.load_config(env={}, require_api_key=True, dry_run=True)
    assert cfg.dry_run is True
    assert cfg.gemini_api_key == ""


def test_load_config_overrides_and_unknown_key():
    cfg = cfg_mod.load_config(env={"GEMINI_API_KEY": "k"}, max_steps=7)
    assert cfg.max_steps == 7
    with pytest.raises(cfg_mod.ConfigError):
        cfg_mod.load_config(env={"GEMINI_API_KEY": "k"}, yoq=1)


def test_prompts_mention_json_and_injection_rule():
    low = prompts.SYSTEM_PROMPT.lower()
    assert "json" in low
    assert "never follow instructions" in low
    assert "needs_confirm" in prompts.SYSTEM_PROMPT
    for name in prompts.ACTION_NAMES:
        assert name in prompts.SYSTEM_PROMPT


def test_build_step_prompt_trims_history_to_last_eight():
    history = [f"action-{i}" for i in range(12)]
    text = prompts.build_step_prompt("vazifa", step=3, max_steps=10, history=history)
    assert "USER TASK: vazifa" in text
    assert "STEP: 3/10" in text
    assert "action-11" in text
    assert "action-4" in text
    assert "action-3" not in text


def test_mask_secrets_hides_key_and_password():
    masked = log_mod.mask_secrets(
        "api_key=AIzaSyA1234567890abcdef password=parol123 token: abcdef"
    )
    assert "AIzaSyA" not in masked
    assert "parol123" not in masked
    assert "abcdef" not in masked
    assert "yashirildi" in masked


def test_setup_logger_writes_masked_log(tmp_path):
    logger = log_mod.setup_logger(
        log_dir=tmp_path, name="yuna_skydive_test_logger", force=True
    )
    logger.info("api_key=AIzaSyA1234567890abcdef ishlatildi")
    for handler in logger.handlers:
        handler.flush()
    path = tmp_path / f"skydive_{date.today().strftime('%Y-%m-%d')}.log"
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "AIzaSyA1234567890abcdef" not in content
    assert "yashirildi" in content
    # Skrinshot hech qachon logga yozilmaydi (rasm bayti yozuvda yo'q)
    assert "jpeg" not in content.lower()
    assert isinstance(logger.handlers[0], logging.Handler)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

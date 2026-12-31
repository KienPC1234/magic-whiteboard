"""LLM configuration, `.env` loading, and API key masking helpers."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from .db import DATA_DIR, WORKSPACE_ROOT

logger = logging.getLogger(__name__)

LLM_CONFIG_PATH: Path = DATA_DIR / "llm_config.json"
ENV_FILE_PATH = Path(os.environ.get("WHITEBOARD_ENV_FILE") or WORKSPACE_ROOT / ".env").resolve()
RESPONSE_LANGUAGES = ("auto", "vi", "en")

DEFAULT_LLM_CONFIG: dict[str, Any] = {
    "provider": "agy",
    "baseUrl": "https://api.deepseek.com",
    "apiKey": "",
    "model": "deepseek-flash",
    "thinkingEnabled": True,
    "reasoningEffort": "high",
    "supportsVision": False,
    "temperature": 0.3,
    "maxSteps": 10,
    "adaptiveTools": True,
    "responseLanguage": "vi",
}


def load_dotenv_if_present() -> None:
    """Lightweight `.env` loader (no extra dependency); does not override existing env vars."""
    if not ENV_FILE_PATH.exists():
        return
    try:
        for raw_line in ENV_FILE_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ and val:
                os.environ[key] = val
    except OSError as exc:
        logger.warning("Failed to read %s: %s", ENV_FILE_PATH, exc)


def load_llm_config() -> dict[str, Any]:
    load_dotenv_if_present()
    cfg = dict(DEFAULT_LLM_CONFIG)
    if os.environ.get("LLM_PROVIDER"):
        cfg["provider"] = os.environ["LLM_PROVIDER"].strip()
    if os.environ.get("LLM_BASE_URL"):
        cfg["baseUrl"] = os.environ["LLM_BASE_URL"].strip()
    if os.environ.get("LLM_MODEL"):
        cfg["model"] = os.environ["LLM_MODEL"].strip()
    if os.environ.get("LLM_THINKING"):
        cfg["thinkingEnabled"] = os.environ["LLM_THINKING"].strip().lower() in ("1", "true", "yes", "on")
    if os.environ.get("LLM_REASONING_EFFORT"):
        cfg["reasoningEffort"] = os.environ["LLM_REASONING_EFFORT"].strip().lower()
    if os.environ.get("LLM_SUPPORTS_VISION"):
        cfg["supportsVision"] = os.environ["LLM_SUPPORTS_VISION"].strip().lower() in ("1", "true", "yes", "on")
    if LLM_CONFIG_PATH.exists():
        try:
            raw = json.loads(LLM_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg.update({k: v for k, v in raw.items() if k in DEFAULT_LLM_CONFIG})
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load LLM config from %s: %s", LLM_CONFIG_PATH, exc)
    if cfg["responseLanguage"] not in RESPONSE_LANGUAGES:
        cfg["responseLanguage"] = DEFAULT_LLM_CONFIG["responseLanguage"]
    return cfg


def save_llm_config(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_llm_config()
    for key in DEFAULT_LLM_CONFIG:
        if key not in patch:
            continue
        val = patch[key]
        if key == "apiKey" and isinstance(val, str) and ("****" in val):
            continue
        cur[key] = val
    LLM_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LLM_CONFIG_PATH.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur


def resolve_api_key(cfg: dict[str, Any]) -> str:
    load_dotenv_if_present()
    key = str(cfg.get("apiKey") or "").strip()
    if key:
        return key
    for env_name in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY"):
        env_val = os.environ.get(env_name, "").strip()
        if env_val:
            return env_val
    return ""


def mask_llm_config(cfg: dict[str, Any]) -> dict[str, Any]:
    out = dict(cfg)
    raw_key = resolve_api_key(cfg)
    if raw_key:
        out["apiKey"] = f"{raw_key[:4]}****{raw_key[-4:]}" if len(raw_key) > 10 else "****"
        out["hasApiKey"] = True
        out["apiKeySource"] = "config" if str(cfg.get("apiKey") or "").strip() else "env"
    else:
        out["apiKey"] = ""
        out["hasApiKey"] = False
        out["apiKeySource"] = "none"
    return out

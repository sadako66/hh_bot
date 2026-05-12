"""Слой настроек поверх config.py.

GUI редактирует только подмножество значений из config.py — они
сохраняются в data/settings.json. При запуске бота (и при старте GUI)
эти значения накатываются поверх констант модуля `config`.

Логика: config.py — дефолты, settings.json — пользовательские оверрайды.
Удалили settings.json -> вернулись к дефолтам.

ВАЖНО: чтобы оверрайды реально доходили до бэкенда, модули `ai.py`
и `auto_apply.py` должны использовать `import config` и обращаться
через `config.X`, а не делать `from config import X`. Это сделано.
"""

import json
import os
from typing import Any, Dict

import config

SETTINGS_PATH = "data/settings.json"

# Поля, которые редактируются через GUI и сохраняются в settings.json.
# Всё остальное в config.py остаётся «программным» и через GUI не правится.
EDITABLE_FIELDS = (
    "SEARCH_QUERIES",
    "VACANCY_LIMIT",
    "REMOTE_ONLY",
    "MATCH_THRESHOLD",
    "MIN_DELAY_BETWEEN_VACANCIES",
    "MAX_DELAY_BETWEEN_VACANCIES",
    "BLACKLIST_TITLE_KEYWORDS",
    "BLACKLIST_COMPANIES",
    "DRY_RUN",
    "AUTO_CONFIRM_FOREIGN_COUNTRY_WARNING",
    "PROFILE",
    # --- AI provider (новые имена) ---
    "AI_PROVIDER",
    "AI_BASE_URL",
    "AI_API_KEY",
    "AI_MODEL_FAST",
    "AI_MODEL_QUALITY",
    "AI_TIMEOUT",
    "QUALITY_MODEL_FROM_SCORE",
    "HEADLESS",
    "SLOW_MO",
    "THEME",  # 'dark' | 'light'  (используется только GUI)
)

# Старые ключи в settings.json — мигрируем в новые при загрузке.
LEGACY_FIELDS_MAP = {
    "OLLAMA_HOST": "AI_BASE_URL",
    "OLLAMA_MODEL_FAST": "AI_MODEL_FAST",
    "OLLAMA_MODEL_QUALITY": "AI_MODEL_QUALITY",
    "OLLAMA_TIMEOUT": "AI_TIMEOUT",
}

# THEME — единственное поле, которого нет в config.py. Дефолт здесь.
DEFAULTS_EXTRA = {"THEME": "dark"}


def get_defaults() -> Dict[str, Any]:
    """Текущие значения из config.py (плюс дополнительные дефолты)."""
    out: Dict[str, Any] = {}
    for key in EDITABLE_FIELDS:
        if key in DEFAULTS_EXTRA:
            out[key] = DEFAULTS_EXTRA[key]
        else:
            out[key] = getattr(config, key)
    return out


def load() -> Dict[str, Any]:
    """Загружает settings.json и мержит поверх дефолтов из config.py.

    Также мигрирует старые OLLAMA_* поля в новые AI_* (для совместимости
    с settings.json, сохранёнными до перехода на multi-provider)."""
    data = get_defaults()
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                user = json.load(f)
            for k, v in user.items():
                if k in LEGACY_FIELDS_MAP:
                    new_key = LEGACY_FIELDS_MAP[k]
                    if new_key not in user:  # новый ключ имеет приоритет
                        data[new_key] = v
                    continue
                if k in EDITABLE_FIELDS:
                    data[k] = v
        except (OSError, json.JSONDecodeError):
            pass
    return data


def save(values: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(SETTINGS_PATH) or ".", exist_ok=True)
    cleaned = {k: v for k, v in values.items() if k in EDITABLE_FIELDS}
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)


def apply_to_config(values: Dict[str, Any]) -> None:
    """Прокидывает оверрайды в модуль `config` — после этого новые
    значения видны бэкенду (если он использует import config + config.X)."""
    for key, value in values.items():
        if key == "THEME":
            continue
        if key in EDITABLE_FIELDS:
            setattr(config, key, value)


def load_and_apply() -> Dict[str, Any]:
    values = load()
    apply_to_config(values)
    return values

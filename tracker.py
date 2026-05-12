"""История откликов: чтобы не отправлять отклик в одну вакансию дважды."""

import json
import os
import re
from typing import Optional

from config import APPLIED_PATH


def load_applied() -> dict:
    if not os.path.exists(APPLIED_PATH):
        return {}
    try:
        with open(APPLIED_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def mark_applied(vacancy_id: str, info: dict) -> None:
    os.makedirs(os.path.dirname(APPLIED_PATH) or ".", exist_ok=True)
    data = load_applied()
    data[str(vacancy_id)] = info
    with open(APPLIED_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def extract_vacancy_id(url: str) -> Optional[str]:
    m = re.search(r"/vacancy/(\d+)", url)
    return m.group(1) if m else None

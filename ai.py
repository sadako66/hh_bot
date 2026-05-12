"""High-level обёртки над AI: анализ вакансии и генерация сопроводительного.

Сами LLM-вызовы вынесены в пакет `providers/` (см. providers/base.py).
Здесь — только промпты, парсинг ответа модели и fallback с QUALITY на
FAST модель, если QUALITY недоступна.

Публичный API не менялся: `analyze_vacancy()`, `generate_cover_letter()`,
`OllamaError`. Имя `OllamaError` оставлено как алиас для обратной
совместимости (его импортирует auto_apply.py); под капотом это
`providers.ProviderError`.
"""

import json
import re
from typing import Any, Dict, List, Tuple

import config
from providers import (
    ModelNotFoundError,
    ProviderError,
    get_provider,
)


# Backward-compat: auto_apply.py импортирует `OllamaError`.
OllamaError = ProviderError


# ----------------------------------------------------------------------------
# low-level
# ----------------------------------------------------------------------------


def _chat_with_fallback(
    system: str,
    user: str,
    preferred_model: str,
    temperature: float = 0.3,
) -> str:
    """Если preferred_model недоступна (ModelNotFoundError) — пробуем
    FAST. Это удобно когда QUALITY модели нет (не скачана / нет доступа)."""
    provider = get_provider()
    try:
        return provider.chat(system, user, preferred_model, temperature)
    except ModelNotFoundError:
        if preferred_model == config.AI_MODEL_FAST:
            raise
        print(
            f"  [ai] модель '{preferred_model}' не найдена у {provider.name}, "
            f"использую '{config.AI_MODEL_FAST}'."
        )
        return provider.chat(
            system, user, config.AI_MODEL_FAST, temperature
        )


def test_connection(model: str = "") -> str:
    """Health-check текущего провайдера. Используется кнопкой
    'Test Connection' в GUI. Возвращает человекочитаемую строку
    или бросает ProviderError."""
    provider = get_provider()
    return provider.test_connection(model or config.AI_MODEL_FAST)


# ----------------------------------------------------------------------------
# high-level
# ----------------------------------------------------------------------------


_ANALYZE_SYSTEM = """Ты HR-ассистент, который оценивает соответствие \
вакансии профилю кандидата. Отвечай ВСЕГДА строго в формате JSON одной \
строкой, без Markdown, без пояснений до или после JSON.

Шкала score:
  0-30   — почти не подходит (другой стек, другой уровень).
  31-60  — частично подходит, но много пробелов.
  61-80  — подходит, но есть отдельные нерелевантные требования.
  81-100 — практически идеально совпадает по стеку и уровню.
"""


def analyze_vacancy(title: str, description: str) -> Tuple[int, str]:
    """Возвращает (match_score 0-100, краткое резюме)."""
    user_msg = f"""ПРОФИЛЬ КАНДИДАТА:
{config.PROFILE}

ВАКАНСИЯ "{title}":
{description[:5000]}

Верни JSON ровно такого формата:
{{"score": <число 0-100>, "summary": "<1-2 предложения по-русски>"}}"""

    raw = _chat_with_fallback(
        system=_ANALYZE_SYSTEM,
        user=user_msg,
        preferred_model=config.AI_MODEL_FAST,
        temperature=0.2,
    )

    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if not match:
        return 0, raw[:200].replace("\n", " ")

    try:
        obj = json.loads(match.group(0))
        score = int(obj.get("score", 0))
        score = max(0, min(100, score))
        summary = str(obj.get("summary", "")).strip()
        return score, summary
    except (ValueError, json.JSONDecodeError):
        return 0, raw[:200].replace("\n", " ")


_LETTER_SYSTEM = """Ты пишешь сопроводительное письмо ОТ ИМЕНИ кандидата \
(от первого лица: "я", "мой", "мне").

СТРОГИЕ ПРАВИЛА:
1. Только первое лицо. Запрещено третье лицо ("кандидат имеет", \
"Илья обладает" — НЕЛЬЗЯ).
2. Не выдумывай факты. Используй ТОЛЬКО то, что есть в профиле кандидата.
3. Не упоминай города, переезды, готовность к командировкам, если \
этого нет в профиле.
4. Никаких английских слов в тексте, кроме общепринятых тех-терминов \
(Go, Kubernetes, gRPC, PostgreSQL и т.п.).
5. 4-7 предложений, по делу, без воды.
6. Подчеркни 2-3 пункта опыта, наиболее релевантных требованиям.
7. Без приветствия и подписи. Без Markdown, эмодзи и списков.
"""


def generate_cover_letter(
    title: str,
    description: str,
    company: str = "",
    quality: bool = False,
) -> str:
    """Генерирует короткое сопроводительное.

    quality=True — пробуем AI_MODEL_QUALITY (медленнее, обычно складнее).
    Если её нет — fallback на AI_MODEL_FAST.
    """
    user_msg = f"""ПРОФИЛЬ КАНДИДАТА:
{config.PROFILE}

ВАКАНСИЯ "{title}" в компании "{company}":
{description[:3000]}

Напиши тело письма."""

    model = (
        config.AI_MODEL_QUALITY if quality else config.AI_MODEL_FAST
    )
    text = _chat_with_fallback(
        system=_LETTER_SYSTEM,
        user=user_msg,
        preferred_model=model,
        temperature=0.2,
    )
    return text.strip()


# ----------------------------------------------------------------------------
# questionnaire (вопросы работодателя)
# ----------------------------------------------------------------------------


_QUIZ_SYSTEM = """Ты заполняешь анкету работодателя ОТ ИМЕНИ кандидата \
на основе его резюме. Отвечай ВСЕГДА строго в формате JSON одной строкой,
без Markdown, без пояснений до или после JSON.

Правила ответов:
1. Используй ТОЛЬКО факты из профиля кандидата. Не выдумывай.
2. Для radio-вопросов: выбери из options ОДНУ опцию, чьё value наиболее
   соответствует профилю. Возвращай именно value (строку).
3. Для checkbox-групп: верни МАССИВ строк-value тех вариантов, которые
   нужно отметить. Можно несколько; если нужно отметить только одно
   (например "Да" в группе "Да"/"Нет") — массив с одним value.
   ВАЖНО: вопросы вида "Подтверждаю достоверность сведений", "Согласен на
   обработку персональных данных", "Ознакомлен с условиями" — ВСЕГДА
   отвечай положительно (выбирай вариант "Да"/"Согласен"/"Подтверждаю").
   Без согласия отклик не отправится.
4. Для текстовых вопросов: краткий ответ 1-3 предложения, по делу,
   на русском языке. Если данных нет в профиле (Github, портфолио и т.п.) —
   честно напиши "не указан в резюме" или подобное (не выдумывай ссылки).
5. Никаких приветствий и подписей.

Формат ответа:
{
  "radio":    {"<name>": "<value>"},
  "checkbox": {"<group_name>": ["<value1>", ...]},
  "text":     {"<index>": "<ответ>"}
}
Любое из полей может быть пустым {}, если соответствующих вопросов нет.
"""


def answer_questionnaire(questions: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Спрашивает AI как ответить на вопросы работодателя.

    Вход:
        {
          "radios":     [{"name": "q1", "question": "...", "options": [...]}],
          "checkboxes": [{"name": "g1", "question": "...", "options": [...]}],
          "texts":      [{"index": 0, "question": "...", "placeholder": "..."}],
        }

    Выход:
        {
          "radio":    {"q1": "v1"},
          "checkbox": {"g1": ["v1", "v2"]},
          "text":     {"0": "ответ"},
        }
    """
    empty: Dict[str, Any] = {"radio": {}, "checkbox": {}, "text": {}}
    if (
        not questions.get("radios")
        and not questions.get("checkboxes")
        and not questions.get("texts")
    ):
        return empty

    user_msg = f"""ПРОФИЛЬ КАНДИДАТА:
{config.PROFILE}

ВОПРОСЫ ИЗ АНКЕТЫ:
{json.dumps(questions, ensure_ascii=False, indent=2)}

Верни JSON с ответами в формате:
{{"radio": {{"<name>": "<value>"}},
  "checkbox": {{"<group_name>": ["<value>", ...]}},
  "text": {{"<index>": "<ответ>"}}}}"""

    raw = _chat_with_fallback(
        system=_QUIZ_SYSTEM,
        user=user_msg,
        preferred_model=config.AI_MODEL_FAST,
        temperature=0.2,
    )

    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return empty
    try:
        obj = json.loads(match.group(0))
    except (ValueError, json.JSONDecodeError):
        return empty

    radio = obj.get("radio") or {}
    checkbox = obj.get("checkbox") or {}
    text = obj.get("text") or {}

    text = {str(k): str(v) for k, v in text.items()}
    radio = {str(k): str(v) for k, v in radio.items()}
    # checkbox: значения должны быть списком строк
    norm_cb: Dict[str, List[str]] = {}
    for k, v in checkbox.items():
        if isinstance(v, str):
            norm_cb[str(k)] = [v]
        elif isinstance(v, list):
            norm_cb[str(k)] = [str(x) for x in v]
        elif isinstance(v, bool):
            norm_cb[str(k)] = ["true"] if v else []
        else:
            norm_cb[str(k)] = []

    return {"radio": radio, "checkbox": norm_cb, "text": text}

# hh_bot

[![Python](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![AI](https://img.shields.io/badge/AI-OpenAI%2FGemini%2FOllama-orange.svg)]()
[![Platform](https://img.shields.io/badge/platform-Windows%2FLinux%2FmacOS-lightgrey.svg)]()

Десктоп-бот для автоматических откликов на hh.ru с AI-сопроводительными.

Бот сам ищет вакансии по твоим запросам, анализирует их через AI (локальную
Ollama или любую внешнюю — OpenAI / Anthropic / Gemini / OpenRouter / LM Studio
/ любой OpenAI-совместимый endpoint), пишет персональное сопроводительное и
отправляет отклик. Умеет заполнять анкеты работодателя (radio, checkbox,
текстовые поля), обходит модалку «вакансия в другой стране», фильтрует
мусор по чёрным спискам, помнит кому уже отправлял.

---

## Скриншоты
<img width="1247" height="820" alt="image" src="https://github.com/user-attachments/assets/89956d4c-8c9c-4c17-bd6e-b84527ace88f" />

---

<img width="1237" height="821" alt="image" src="https://github.com/user-attachments/assets/5dd5ef7d-2253-4027-ae37-afa6f777b03f" />

---

## Возможности

- Поиск по нескольким запросам с дедупликацией.
- AI-анализ вакансии с оценкой 0–100 и порогом отправки.
- Персональное сопроводительное (две модели: быстрая для всех, качественная
  для топовых вакансий).
- Автозаполнение анкет работодателя (radio + checkbox + textarea).
- Подтверждение модалки «отклик в другой стране».
- DRY_RUN — прогон без реальной отправки, письма копятся в `responses/`.
- История откликов в `data/applied.json` (повторно не отправит).
- Чёрные списки по ключевым словам в названии и по компаниям.
- Случайные паузы между действиями (имитация человека).
- Persistent-профиль браузера — логинишься один раз.
- GUI (PySide6) с тёмной/светлой темой, статистикой, логами, историей и
  настройками. Работает и из консоли (`auto_apply.py`).

---

## Установка

Нужен **Python 3.10+** и Windows / macOS / Linux.

```powershell
git clone <твой_репо> hh_bot
cd hh_bot

python -m venv venv
.\venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium
```

---

## Выбор AI

### Вариант A — локальная Ollama (бесплатно, приватно)

1. Поставь [Ollama](https://ollama.com/download).
2. Скачай модели:

   ```powershell
   ollama pull qwen2.5:7b
   ollama pull qwen2.5:14b
   ```

3. В настройках бота: `AI Provider = ollama`, ключ оставь пустым.

### Вариант B — облачный провайдер

В GUI на вкладке **Настройки → AI Provider** выбери провайдера и впиши API-ключ:

- `openai` — ключ с platform.openai.com, модель например `gpt-4o-mini`.
- `anthropic` — ключ с console.anthropic.com, модель `claude-3-5-sonnet-latest`.
- `gemini` — ключ с aistudio.google.com, модель `gemini-1.5-flash`.
- `openrouter` — ключ с openrouter.ai, любая модель из их каталога.
- `lmstudio` — локальный сервер LM Studio, ключ не нужен.
- `openai_compatible` — любой кастомный endpoint, нужно указать `Base URL`.

Кнопка **«Проверить подключение»** прогоняет health-check.

---

## Первый запуск

1. **Логин в hh.ru** (один раз):

   ```powershell
   .\venv\Scripts\python.exe login.py
   ```

   Откроется окно браузера. Залогинься вручную, нажми Enter в консоли.
   Профиль сохранится в `browser_data/`.

2. **Запусти GUI**:

   ```powershell
   .\venv\Scripts\python.exe gui.py
   ```

   Либо двойной клик по `run.bat` (запуск без консоли).
   Можно создать ярлык на рабочем столе:

   ```powershell
   .\venv\Scripts\python.exe create_shortcut.py
   ```

3. **На вкладке «Настройки»** выстави:
   - поисковые запросы (по одному в строке);
   - лимит вакансий за прогон;
   - порог match score (0–100);
   - чёрные списки по словам в названии и по компаниям;
   - провайдера AI и ключ.

4. **Сначала включи `DRY_RUN`** — бот всё пройдёт, но ничего не отправит,
   а письма сложит в `responses/`. Прочитай несколько — оцени качество.

5. Сними галку `DRY_RUN` и жми **«Запустить»**.

---

## Запуск из консоли (без GUI)

```powershell
.\venv\Scripts\python.exe auto_apply.py
```

Все настройки берутся из `data/settings.json` (создаётся GUI) или из
`config.py` по умолчанию.

---

## Структура

```
hh_bot/
├── gui.py              ← GUI (запускать его)
├── auto_apply.py       ← основная логика бота
├── ai.py               ← обёртки над AI: анализ, письма, ответы на анкеты
├── providers/          ← реализации AI-провайдеров (ollama, openai, ...)
├── config.py           ← дефолтные настройки
├── settings.py         ← загрузка пользовательских настроек
├── login.py            ← одноразовый логин на hh.ru
├── tracker.py          ← история откликов (data/applied.json)
├── bot_worker.py       ← QThread-обёртка для GUI
├── run.bat             ← запуск GUI без консоли
├── create_shortcut.py  ← ярлык на рабочий стол
├── browser_data/       ← profile браузера (создаётся login.py)
├── data/               ← settings.json, applied.json
├── responses/          ← сохранённые сопроводительные (DRY_RUN и не только)
├── logs/               ← логи прогонов
└── debug/              ← скриншоты + html на ошибках (создаётся при сбоях)
```

---

## Частые проблемы

- **«Не залогинен на hh.ru, останавливаюсь»** — перезапусти `login.py`,
  залогинься заново. Скорее всего сессия истекла или ты вышел в другом окне.
- **Ollama не отвечает / connection refused** — приложение Ollama должно
  быть запущено (иконка в трее). Проверь: `ollama list`.
- **«модель X не найдена»** — скачай её (`ollama pull <model>`) или поправь
  имя в настройках. Бот сам откатится на FAST-модель, если QUALITY нет.
- **Бот отправляет нерелевантные отклики** — повысь `MATCH_THRESHOLD`,
  расширь `BLACKLIST_TITLE_KEYWORDS`, поправь `PROFILE` в `config.py`
  (от качества профиля зависит качество анализа и писем).
- **Подозрительная активность / капча на hh.ru** — увеличь
  `MIN/MAX_DELAY_BETWEEN_VACANCIES`, уменьши `VACANCY_LIMIT` за один прогон.
- **Письма от лица «Илья» вместо «я»** — проверь `PROFILE`, не должно быть
  переводов от третьего лица. Если AI всё равно выдаёт ересь — попробуй
  модель помощнее (`qwen2.5:14b`, `gpt-4o-mini`, `claude-3-5-sonnet`).
- **Скрипты падают с `ModuleNotFoundError`** — ты запустил системный
  Python, а не из venv. Используй `.\venv\Scripts\python.exe` или
  активируй venv (`.\venv\Scripts\activate`).

---

## Безопасность

- Ключ AI хранится в `data/settings.json` в открытом виде —
  не коммить эту папку.
- Папка `browser_data/` содержит cookies hh.ru — тоже не коммить.
- В `.gitignore` уже должны быть: `venv/`, `browser_data/`, `data/`,
  `responses/`, `logs/`, `debug/`, `__pycache__/`.

---

## DRY_RUN — must read

Перед первым «боевым» прогоном **обязательно** запусти с `DRY_RUN=True` и
`VACANCY_LIMIT=3–5`. Прочитай сгенерированные письма в `responses/` —
если AI пишет глупости / врёт про опыт / путает города — поправь
`PROFILE` в `config.py` или возьми модель помощнее. Только потом
снимай галку DRY_RUN.

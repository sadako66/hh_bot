"""Главный пайплайн авто-отклика на hh.ru.

Логика:
  1. Открываем поиск, собираем ссылки на вакансии (с пагинацией).
  2. Для каждой:
        - пропускаем, если уже откликались (по data/applied.json или
          по подсказке hh.ru);
        - читаем заголовок + описание;
        - просим AI оценить match score;
        - если score < MATCH_THRESHOLD — пропускаем;
        - просим AI написать сопроводительное;
        - сохраняем письмо в responses/<id>.txt;
        - если DRY_RUN=False — жмём "Откликнуться" и отправляем.
  3. Каждый отправленный отклик пишем в data/applied.json.

Запускается двумя способами:
  * `python auto_apply.py` — CLI, всё печатается через print.
  * `run_session(observer, stop_flag)` — из GUI, события идут в observer
    (см. ниже), отмена — через stop_flag.

Все настройки читаются через `config.X` (а не `from config import X`),
чтобы оверрайды из GUI / settings.json применялись без перезапуска
интерпретатора.
"""

import os
import random
import time
import traceback
import urllib.parse
from datetime import datetime
from typing import List, Optional

from playwright.sync_api import (
    Page,
    TimeoutError as PWTimeoutError,
    sync_playwright,
)

import config
from ai import (
    OllamaError,
    analyze_vacancy,
    answer_questionnaire,
    generate_cover_letter,
)
from tracker import extract_vacancy_id, load_applied, mark_applied


# ----------------------------------------------------------------------------
# Observer: API для GUI / CLI
# ----------------------------------------------------------------------------


class BotObserver:
    """Базовый интерфейс наблюдателя. Переопределяется в GUI (там
    методы превращаются в Qt-сигналы) и в CLI (там просто print)."""

    def log(self, level: str, msg: str) -> None:
        """level: 'info' | 'warn' | 'error' | 'debug'."""
        pass

    def set_status(self, text: str) -> None:
        """Короткий статус (одна строка для UI)."""
        pass

    def set_stats(self, **kwargs) -> None:
        """Обновление счётчиков. Поля: found, sent, skipped, errors,
        in_history, current_model, current_query, total, current_index."""
        pass


class _PrintObserver(BotObserver):
    """Дефолтный наблюдатель для CLI — печатает всё в stdout."""

    _PREFIX = {
        "info": "",
        "warn": "[!] ",
        "error": "[ERROR] ",
        "debug": "[debug] ",
    }

    def log(self, level: str, msg: str) -> None:
        print(self._PREFIX.get(level, "") + msg)

    def set_status(self, text: str) -> None:
        print(f"=== {text} ===")


class StopFlag:
    """Минимальный интерфейс отмены. В GUI передаётся объект
    threading.Event (у него есть is_set), в CLI — этот заглушечный."""

    def is_set(self) -> bool:
        return False


_NOOP_STOP = StopFlag()


# ----------------------------------------------------------------------------
# blacklist
# ----------------------------------------------------------------------------


def blacklist_reason(title: str, company: str = "") -> Optional[str]:
    """Возвращает причину блокировки или None, если вакансия проходит фильтр.

    Сравнение регистронезависимое, по подстроке. Достаточно совпадения
    хотя бы одного стоп-слова, чтобы пропустить вакансию.
    """
    title_lower = title.lower()
    for kw in config.BLACKLIST_TITLE_KEYWORDS:
        if kw and kw.lower() in title_lower:
            return f"стоп-слово в заголовке: '{kw}'"

    company_lower = company.lower()
    for c in config.BLACKLIST_COMPANIES:
        if c and c.lower() in company_lower:
            return f"чёрный список компаний: '{c}'"

    return None


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------


def build_search_url(query: str, page_num: int = 0, per_page: int = 50) -> str:
    params = {
        "text": query,
        "items_on_page": per_page,
        "page": page_num,
    }
    if config.REMOTE_ONLY:
        params["schedule"] = "remote"
    return "https://hh.ru/search/vacancy?" + urllib.parse.urlencode(params)


def is_logged_in(page: Page) -> bool:
    """Проверяет, что в browser_data/ ещё живая сессия. hh.ru показывает
    кнопку 'Войти' с data-qa='login' для гостей и пункт 'Мои резюме'
    для авторизованных."""
    try:
        if page.locator('[data-qa="login"]').count() > 0:
            return False
    except Exception:
        pass
    try:
        if page.locator('[data-qa="mainmenu_applicantProfile"]').count() > 0:
            return True
    except Exception:
        pass
    try:
        if page.locator('[data-qa="mainmenu_myResumes"]').count() > 0:
            return True
    except Exception:
        pass
    return True


def safe_dump(page: Page, name: str, obs: BotObserver) -> None:
    """Скриншот + HTML страницы в logs/ для последующего разбора."""
    try:
        os.makedirs(config.LOGS_DIR, exist_ok=True)
        page.screenshot(path=f"{config.LOGS_DIR}/{name}.png", full_page=True)
        with open(
            f"{config.LOGS_DIR}/{name}.html", "w", encoding="utf-8"
        ) as f:
            f.write(page.content())
        obs.log("debug", f"{config.LOGS_DIR}/{name}.png, URL={page.url}")
    except Exception:
        pass


def _interruptible_sleep(seconds: float, stop: StopFlag) -> None:
    """time.sleep, который рано выходит при stop.is_set()."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if stop.is_set():
            return
        time.sleep(min(0.1, end - time.monotonic()))


# ----------------------------------------------------------------------------
# search
# ----------------------------------------------------------------------------


def collect_vacancy_urls(
    page: Page,
    queries: List[str],
    limit: int,
    obs: BotObserver,
    stop: StopFlag,
) -> List[str]:
    urls: List[str] = []
    seen_ids: set = set()
    auth_checked = False

    for query in queries:
        if stop.is_set():
            break
        if len(urls) >= limit:
            break

        obs.log("info", f"[search] запрос: '{query}'")
        obs.set_stats(current_query=query)
        page_num = 0

        while len(urls) < limit and page_num < 20:
            if stop.is_set():
                break

            page.goto(
                build_search_url(query, page_num),
                wait_until="domcontentloaded",
            )

            if not auth_checked:
                auth_checked = True
                if not is_logged_in(page):
                    safe_dump(page, "search_not_logged_in", obs)
                    raise RuntimeError(
                        "Сессия hh.ru протухла. Запусти `python login.py` "
                        "(или нажми кнопку 'Re-login' в GUI), чтобы "
                        "обновить профиль браузера."
                    )

            try:
                page.wait_for_selector(
                    '[data-qa="serp-item__title"]',
                    timeout=30000,
                )
            except PWTimeoutError:
                obs.log(
                    "warn",
                    f"[search] '{query}' page={page_num}: "
                    f"вакансии не загрузились",
                )
                safe_dump(page, f"search_{query}_p{page_num}_timeout", obs)
                break

            items = page.locator('[data-qa="serp-item__title"]')
            count = items.count()
            if count == 0:
                break

            added_on_this_page = 0
            for i in range(count):
                if stop.is_set():
                    break
                item = items.nth(i)
                href = item.get_attribute("href")
                if not href:
                    continue
                if href.startswith("/"):
                    href = "https://hh.ru" + href

                vid = extract_vacancy_id(href)
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)

                try:
                    card_title = item.inner_text()
                except Exception:
                    card_title = ""
                reason = blacklist_reason(card_title)
                if reason:
                    obs.log(
                        "info",
                        f"  [skip из поиска] "
                        f"{card_title.strip()[:60]} — {reason}",
                    )
                    continue

                urls.append(href)
                added_on_this_page += 1
                obs.set_stats(found=len(urls))
                if len(urls) >= limit:
                    break

            if added_on_this_page == 0:
                break
            page_num += 1

        obs.log(
            "info",
            f"  [search] '{query}': собрано всего {len(urls)} / {limit}",
        )

    return urls


# ----------------------------------------------------------------------------
# vacancy page
# ----------------------------------------------------------------------------


def already_applied_on_page(page: Page) -> bool:
    for text in ("Вы откликнулись", "Уже откликнулись"):
        try:
            if page.get_by_text(text, exact=False).count() > 0:
                return True
        except Exception:
            continue
    return False


def click_respond(page: Page) -> bool:
    selectors = [
        '[data-qa="vacancy-response-link-top"]',
        '[data-qa="vacancy-response-link-bottom"]',
        'a[data-qa*="vacancy-response"]',
        'button[data-qa*="vacancy-response"]',
    ]
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            loc.wait_for(timeout=3000, state="visible")
            loc.click()
            return True
        except Exception:
            continue
    try:
        btn = page.get_by_role("link", name="Откликнуться").first
        btn.wait_for(timeout=3000, state="visible")
        btn.click()
        return True
    except Exception:
        pass
    return False


# --- селекторы и помощники для модалки отклика ------------------------------

# Поле сопроводительного письма. Порядок важен: сначала самые точные.
_LETTER_SELECTORS = (
    '[data-qa="vacancy-response-popup-form-letter-input"]',
    '[data-qa="vacancy-response-letter-textarea"]',
    '[data-qa="vacancy-response-letter-informer"] textarea',
    '[data-qa="cover-letter-input"]',
    'textarea[name="text"]',
    'textarea[placeholder*="сопровод" i]',
    'textarea[placeholder*="Сопроводительное" i]',
)

# Кнопка отправки внутри модалки/страницы отклика.
_SUBMIT_SELECTORS = (
    '[data-qa="vacancy-response-submit-popup"]',
    '[data-qa="vacancy-response-letter-submit"]',
    'button[data-qa*="response-submit"]',
)


def _find_visible(page: Page, selectors, timeout: int = 4000):
    """Возвращает первый видимый локатор из списка, либо None."""
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            loc.wait_for(timeout=timeout, state="visible")
            return loc
        except Exception:
            continue
    return None


def _letter_is_required(page: Page) -> bool:
    """hh.ru пишет 'Сопроводительное письмо обязательное для этой
    вакансии' под полем, когда без письма откликнуться нельзя."""
    try:
        if page.get_by_text("обязательн", exact=False).count() > 0:
            return True
    except Exception:
        pass
    return False


def _wait_for_enabled(button, timeout_ms: int = 6000) -> bool:
    """Ждёт пока кнопка станет enabled. hh.ru держит submit disabled
    пока не выбрано резюме / не заполнено обязательное письмо."""
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        try:
            if button.is_enabled():
                return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def _fill_textarea(field, text: str, page: Page) -> bool:
    """Самый надёжный способ — fill(). Если не сработал (например,
    rich-text editor с contenteditable), пробуем кликнуть и набрать."""
    try:
        field.fill(text)
        return True
    except Exception:
        pass
    try:
        field.click()
        # На некоторых формах нужно явно очистить
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(text, delay=8)
        return True
    except Exception:
        return False


def handle_foreign_country_warning(page: Page, obs: BotObserver) -> bool:
    """Обрабатывает промежуточную модалку hh.ru:
    "Вы откликаетесь на вакансию в другой стране".

    Возвращает True, если можно продолжать сценарий отклика.
    Возвращает False, если пользовательские настройки запрещают
    подтверждать такие предупреждения или кнопку подтверждения не нашли.
    """
    warning_texts = (
        "Вы откликаетесь на вакансию в другой стране",
        "вакансию в другой стране",
        "Все равно откликнуться",
        "Всё равно откликнуться",
    )

    found = False
    for text in warning_texts:
        try:
            if page.get_by_text(text, exact=False).count() > 0:
                found = True
                break
        except Exception:
            continue

    if not found:
        return True

    obs.log(
        "info",
        "  обнаружено предупреждение hh.ru: вакансия в другой стране",
    )

    if not config.AUTO_CONFIRM_FOREIGN_COUNTRY_WARNING:
        obs.log(
            "info",
            "  [skip] настройка AUTO_CONFIRM_FOREIGN_COUNTRY_WARNING=False",
        )
        return False

    # На hh.ru текст может быть с ё или е, а элемент может быть button/a.
    confirm_names = (
        "Всё равно откликнуться",
        "Все равно откликнуться",
    )
    for name in confirm_names:
        for role in ("button", "link"):
            try:
                btn = page.get_by_role(role, name=name).first
                btn.wait_for(timeout=2500, state="visible")
                if not _wait_for_enabled(btn, timeout_ms=3000):
                    continue
                btn.click()
                obs.log("info", f"  нажал '{name}'")
                time.sleep(1.2)
                return True
            except Exception:
                continue

    # Fallback по тексту, если role/name у кнопки нестандартные.
    for name in confirm_names:
        try:
            btn = page.get_by_text(name, exact=False).first
            btn.wait_for(timeout=2500, state="visible")
            btn.click()
            obs.log("info", f"  нажал '{name}'")
            time.sleep(1.2)
            return True
        except Exception:
            continue

    obs.log(
        "warn",
        "  ! предупреждение о другой стране найдено, но кнопку "
        "'Всё равно откликнуться' найти не удалось",
    )
    return False


# --- вопросы работодателя (анкета) ------------------------------------------

# JS-сборщик: ходит по DOM, находит все радио-группы и текстовые поля
# в активной форме отклика, и возвращает их структурированно.
# Это надёжнее, чем пытаться парсить через локаторы Playwright —
# у hh.ru вёрстка анкет очень разная (legacy + новый дизайн).
_JS_EXTRACT_QUESTIONS = r"""
(skipFilledTextLength) => {
    function visible(el) {
        if (!el) return false;
        const r = el.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) return false;
        const cs = window.getComputedStyle(el);
        return cs.display !== 'none' && cs.visibility !== 'hidden';
    }

    function nearestText(el) {
        // Идём вверх по дереву и ищем ближайший предыдущий блок текста
        // (label / p / div). Игнорируем тексты, в которых сами есть поля ввода.
        let node = el;
        for (let depth = 0; depth < 6 && node; depth++) {
            let prev = node.previousElementSibling;
            while (prev) {
                if (!prev.querySelector('input, textarea, select, button')) {
                    const t = (prev.innerText || '').trim();
                    if (t && t.length > 4 && t.length < 400) return t;
                }
                prev = prev.previousElementSibling;
            }
            node = node.parentElement;
        }
        return '';
    }

    function labelOf(input) {
        let label = '';
        if (input.id) {
            const lbl = document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
            if (lbl) label = (lbl.innerText || '').trim();
        }
        if (!label) {
            const lbl = input.closest('label');
            if (lbl) label = (lbl.innerText || '').trim();
        }
        if (!label && input.parentElement) {
            label = (input.parentElement.innerText || '').trim();
        }
        return label.slice(0, 200);
    }

    const result = { radios: [], checkboxes: [], texts: [] };

    // ---- TEXTAREA (свободные поля) ----
    const textareas = Array.from(document.querySelectorAll('textarea'));
    textareas.forEach((ta, i) => {
        if (!visible(ta)) return;
        const cur = ta.value || '';
        if (cur.length >= (skipFilledTextLength || 30)) return; // уже заполнено
        const placeholder = ta.placeholder || '';
        let q = '';
        if (ta.id) {
            const lbl = document.querySelector(`label[for="${CSS.escape(ta.id)}"]`);
            if (lbl) q = (lbl.innerText || '').trim();
        }
        if (!q) q = nearestText(ta);
        result.texts.push({
            index: i,
            question: q,
            placeholder: placeholder,
        });
    });

    // ---- RADIO-группы ----
    const radios = Array.from(document.querySelectorAll('input[type=radio]'));
    const byName = {};
    radios.forEach(r => {
        if (!r.name || !visible(r)) return;
        if (!byName[r.name]) byName[r.name] = [];
        byName[r.name].push({ value: r.value, text: labelOf(r) });
    });
    Object.entries(byName).forEach(([name, options]) => {
        const first = document.querySelector(
            `input[type=radio][name="${CSS.escape(name)}"]`
        );
        const q = first
            ? nearestText(first.closest('fieldset') || first.parentElement)
            : '';
        result.radios.push({
            name: name,
            question: q || `Вопрос (${name})`,
            options: options,
        });
    });

    // ---- CHECKBOX группы ----
    // Группируем по ближайшему общему контейнеру: fieldset или ближайший
    // ancestor, в котором >1 видимого checkbox. Если такого нет —
    // одиночный чекбокс (типа согласия с условиями).
    const cbs = Array.from(
        document.querySelectorAll('input[type=checkbox]')
    ).filter(visible);

    function containerFor(cb) {
        let fs = cb.closest('fieldset');
        if (fs) return fs;
        let p = cb.parentElement;
        for (let depth = 0; depth < 8 && p; depth++) {
            const others = Array.from(
                p.querySelectorAll('input[type=checkbox]')
            ).filter(visible);
            if (others.length > 1) return p;
            p = p.parentElement;
        }
        return cb.parentElement;
    }

    const cbGroups = new Map();
    cbs.forEach(cb => {
        const cnt = containerFor(cb);
        if (!cbGroups.has(cnt)) cbGroups.set(cnt, []);
        cbGroups.get(cnt).push(cb);
    });

    let groupIdx = 0;
    cbGroups.forEach((items, container) => {
        const q = nearestText(container) || '';
        const options = items.map((cb, idx) => ({
            value: cb.value || `cb_${idx}`,
            text: labelOf(cb) || cb.value || `Вариант ${idx + 1}`,
            name: cb.name || '',
        }));
        const allSame = items.every(cb => cb.name && cb.name === items[0].name);
        const groupName = allSame ? items[0].name : `cb_group_${groupIdx++}`;
        result.checkboxes.push({
            name: groupName,
            question: q || `Чекбоксы (${groupName})`,
            options: options,
        });
    });

    return result;
}
"""


def extract_questions(page: Page) -> dict:
    """Возвращает структуру вопросов на странице/в модалке отклика:
        {"radios": [...], "checkboxes": [...], "texts": [...]}
    Пустые списки = вопросов нет."""
    try:
        data = page.evaluate(_JS_EXTRACT_QUESTIONS, 30) or {}
    except Exception:
        data = {}
    data.setdefault("radios", [])
    data.setdefault("checkboxes", [])
    data.setdefault("texts", [])
    return data


def apply_question_answers(
    page: Page,
    questions: dict,
    answers: dict,
    obs: BotObserver,
) -> int:
    """Применяет ответы AI к форме. Возвращает количество успешно
    заполненных пунктов (для логов)."""
    applied = 0

    # Radio: кликаем нужный input по name+value, либо по тексту опции.
    for radio in questions.get("radios") or []:
        name = radio["name"]
        chosen_value = (answers.get("radio") or {}).get(name)
        chosen_text = ""
        if chosen_value:
            for opt in radio.get("options") or []:
                if opt.get("value") == chosen_value:
                    chosen_text = opt.get("text", "")
                    break

        if not chosen_value:
            obs.log("warn", f"  ! AI не выбрал вариант для '{radio['question'][:60]}'")
            continue

        clicked = False
        # Сначала пробуем кликнуть через label (стабильнее для кастомных radio)
        sel_input = (
            f'input[type=radio][name="{name}"][value="{chosen_value}"]'
        )
        try:
            inp = page.locator(sel_input).first
            inp.scroll_into_view_if_needed(timeout=1500)
            # Если есть свой label[for=id] — кликаем по нему
            inp_id = inp.get_attribute("id")
            if inp_id:
                lbl = page.locator(f'label[for="{inp_id}"]').first
                if lbl.count() > 0:
                    lbl.click(timeout=2000)
                    clicked = True
            if not clicked:
                inp.check(timeout=2000, force=True)
                clicked = True
        except Exception:
            pass

        # Fallback — кликнуть по тексту варианта
        if not clicked and chosen_text:
            try:
                page.get_by_text(chosen_text, exact=False).first.click(timeout=2000)
                clicked = True
            except Exception:
                pass

        if clicked:
            applied += 1
            obs.log(
                "info",
                f"  ✓ ответил: {radio['question'][:60]} → {chosen_text or chosen_value}",
            )
        else:
            obs.log(
                "warn",
                f"  ! не удалось выбрать '{chosen_value}' для '{radio['question'][:60]}'",
            )

    # Checkbox-группы. AI возвращает {"checkbox": {"<group_name>": ["val1", ...]}}.
    checkbox_answers = answers.get("checkbox") or {}
    for cb_group in questions.get("checkboxes") or []:
        gname = cb_group.get("name") or ""
        chosen = checkbox_answers.get(gname) or checkbox_answers.get(str(gname)) or []
        if isinstance(chosen, str):
            chosen = [chosen]
        chosen_set = {str(v) for v in chosen}

        # Если AI ничего не выбрал, но в группе всего ОДИН чекбокс и в вопросе
        # есть слова про подтверждение/согласие — это однозначно "согласие":
        # отмечаем сам по себе. Иначе не трогаем.
        opts = cb_group.get("options") or []
        if not chosen_set and len(opts) == 1:
            q_lower = (cb_group.get("question") or "").lower()
            if any(
                kw in q_lower
                for kw in (
                    "соглас",
                    "подтвержда",
                    "ознаком",
                    "обработ",
                    "персональн",
                )
            ):
                chosen_set = {str(opts[0].get("value"))}

        if not chosen_set:
            obs.log(
                "warn",
                f"  ! AI не выбрал ни одного чекбокса для '{cb_group['question'][:60]}'",
            )
            continue

        for opt in opts:
            val = str(opt.get("value"))
            opt_name = opt.get("name") or gname
            should_check = val in chosen_set
            try:
                # Селектор: name+value, либо просто value (на случай синтетического имени).
                if opt_name and not opt_name.startswith("cb_group_"):
                    sel = (
                        f'input[type=checkbox][name="{opt_name}"]'
                        f'[value="{val}"]'
                    )
                else:
                    sel = f'input[type=checkbox][value="{val}"]'
                cb_inp = page.locator(sel).first
                cb_inp.scroll_into_view_if_needed(timeout=1500)
                cb_id = cb_inp.get_attribute("id")
                clicked = False
                # Кастомные чекбоксы часто перекрыты — кликаем по label.
                if cb_id:
                    lbl = page.locator(f'label[for="{cb_id}"]').first
                    if lbl.count() > 0:
                        is_checked = cb_inp.is_checked()
                        if should_check != is_checked:
                            lbl.click(timeout=2000)
                        clicked = True
                if not clicked:
                    if should_check:
                        cb_inp.check(timeout=2000, force=True)
                    else:
                        cb_inp.uncheck(timeout=2000, force=True)
                applied += 1
                if should_check:
                    obs.log(
                        "info",
                        f"  ✓ отметил: {cb_group['question'][:50]} → {opt.get('text') or val}",
                    )
            except Exception as e:
                obs.log(
                    "warn",
                    f"  ! не смог "
                    f"{'отметить' if should_check else 'снять'} чекбокс "
                    f"'{val}': {e}",
                )

    # Текстовые поля.
    text_answers = answers.get("text") or {}
    if text_answers and questions.get("texts"):
        textareas = page.locator("textarea")
        for t in questions["texts"]:
            idx = t["index"]
            ans = text_answers.get(str(idx))
            if not ans:
                continue
            try:
                ta = textareas.nth(idx)
                ta.scroll_into_view_if_needed(timeout=1500)
                ta.fill(ans)
                applied += 1
                obs.log(
                    "info",
                    f"  ✓ заполнил поле: {t['question'][:50]} → {ans[:60]}",
                )
            except Exception as e:
                obs.log(
                    "warn",
                    f"  ! не заполнил textarea[{idx}]: {e}",
                )

    return applied


def handle_questionnaire(page: Page, obs: BotObserver) -> None:
    """Если на странице/в модалке есть вопросы работодателя —
    спрашивает AI и заполняет ответы. Не бросает исключений —
    просто логирует и идёт дальше."""
    questions = extract_questions(page)
    n_radio = len(questions.get("radios") or [])
    n_check = len(questions.get("checkboxes") or [])
    n_text = len(questions.get("texts") or [])
    if n_radio == 0 and n_check == 0 and n_text == 0:
        return

    obs.log(
        "info",
        f"  обнаружена анкета работодателя: radio={n_radio}, "
        f"checkbox={n_check}, text={n_text}",
    )
    try:
        answers = answer_questionnaire(questions)
    except OllamaError as e:
        obs.log("warn", f"  ! AI не ответил на анкету: {e}")
        return
    except Exception as e:
        obs.log("warn", f"  ! ошибка при разборе анкеты: {e}")
        return

    applied = apply_question_answers(page, questions, answers, obs)
    obs.log("info", f"  заполнено пунктов анкеты: {applied}")
    # Дать UI среагировать, валидация формы / разблокировка submit
    time.sleep(0.6)


# ----------------------------------------------------------------------------


def fill_letter_and_submit(
    page: Page,
    cover_text: str,
    obs: BotObserver,
) -> bool:
    """После клика на 'Откликнуться' hh.ru открывает модалку 'Отклик
    на вакансию'. В ней может быть:
      - выбор резюме (если у тебя их несколько);
      - поле 'Сопроводительное письмо' (с подписью 'обязательное для
        этой вакансии', если без письма откликнуться нельзя);
      - кнопка 'Откликнуться' / 'Отправить', которая остаётся disabled
        пока не выполнены условия выше.

    Логика:
      1. Ждём появления модалки (любой submit-кнопки или textarea).
      2. Если есть выбор резюме — кликаем первое.
      3. Если есть textarea — вписываем письмо (т.к. оно либо обязательно,
         либо просто доступно — в обоих случаях лучше отправить).
      4. Ждём, пока кнопка submit станет enabled, затем кликаем.
      5. Если письмо обязательно, но textarea не нашлась —
         возвращаем False с дампом страницы, чтобы можно было разобрать.
    """
    page.wait_for_load_state("domcontentloaded")
    # Дать модалке время прорисоваться (на разных вакансиях открывается
    # с задержкой 200-1500мс).
    time.sleep(1.5)

    # 0. Иногда hh.ru сначала показывает промежуточное предупреждение
    # "Вы откликаетесь на вакансию в другой стране". Подтверждаем его
    # до поиска формы отклика / письма / анкеты.
    if not handle_foreign_country_warning(page, obs):
        return False

    # 1. Признак "форма отклика появилась" — наличие textarea ИЛИ submit.
    appeared = _find_visible(
        page,
        _LETTER_SELECTORS + _SUBMIT_SELECTORS,
        timeout=6000,
    )
    if appeared is None:
        # hh.ru мог сразу принять отклик без формы (для базовых вакансий).
        obs.log("debug", "  модалка отклика не появилась — считаем что отклик уже принят")
        return True

    # 2. Выбор резюме (если просят).
    try:
        resume_radio = page.locator('[data-qa^="resume-title"]').first
        if resume_radio.count() > 0 and resume_radio.is_visible():
            resume_radio.click()
            time.sleep(0.4)
    except Exception:
        pass

    # 3. Сопроводительное письмо.
    letter_field = _find_visible(page, _LETTER_SELECTORS, timeout=2500)
    letter_required = _letter_is_required(page)

    if letter_field is not None:
        if letter_required:
            obs.log("info", "  сопроводительное обязательно — заполняю")
        else:
            obs.log("debug", "  есть поле сопроводительного — заполняю")
        if not _fill_textarea(letter_field, cover_text, page):
            obs.log("warn", "  ! не удалось ввести текст в textarea")
            return False
        # Дать UI среагировать (валидация формы, разблокировка кнопки)
        time.sleep(0.6)
    elif letter_required:
        obs.log(
            "warn",
            "  ! сопроводительное обязательно, но textarea не нашлась — "
            "видимо новая вёрстка hh.ru",
        )
        return False
    else:
        obs.log("debug", "  поля сопроводительного нет — отправляем без письма")

    # 3.5. Анкета работодателя (если есть): radio-вопросы и/или
    # дополнительные текстовые поля. AI отвечает на основе профиля.
    handle_questionnaire(page, obs)

    # 4. Submit. Сначала пробуем по data-qa, потом по тексту/role.
    submit_btn = _find_visible(page, _SUBMIT_SELECTORS, timeout=3000)
    if submit_btn is None:
        for name in ("Откликнуться", "Отправить"):
            try:
                btn = page.get_by_role("button", name=name).first
                btn.wait_for(timeout=2000, state="visible")
                submit_btn = btn
                break
            except Exception:
                continue

    if submit_btn is None:
        obs.log("warn", "  ! кнопка отправки не найдена")
        return False

    if not _wait_for_enabled(submit_btn, timeout_ms=8000):
        obs.log(
            "warn",
            "  ! кнопка отправки осталась disabled (не хватает резюме / письма?)",
        )
        return False

    url_before = page.url
    try:
        submit_btn.click()
    except Exception as e:
        obs.log("warn", f"  ! клик по submit не удался: {e}")
        return False

    # Дать hh.ru время отправить запрос и закрыть модалку
    time.sleep(2.5)

    # Проверяем, что отправка реально состоялась.
    # Признаки успеха:
    #   - редирект (URL изменился, либо ушли со страницы vacancy_response);
    #   - на странице появился индикатор "Вы уже откликнулись" / "Отклик отправлен";
    #   - модалка/форма исчезла (submit-кнопки больше нет).
    # Признаки провала:
    #   - всё ещё на vacancy_response, форма видна, появились сообщения об ошибке
    #     ("обязательно", "укажите", "ответьте на вопросы" и т.п.).
    if _submit_succeeded(page, url_before):
        return True

    err = _detect_form_errors(page)
    if err:
        obs.log("warn", f"  ! форма не отправилась: {err}")
    else:
        obs.log("warn", "  ! форма осталась на экране — отправка, похоже, не прошла")
    safe_dump(page, "submit_failed", obs)
    return False


def _submit_succeeded(page: Page, url_before: str) -> bool:
    """Эвристика: реально ли отправился отклик после клика submit."""
    try:
        cur_url = page.url
        if cur_url != url_before:
            return True
        if "vacancy_response" not in cur_url and "negotiations" in cur_url:
            return True
        if already_applied_on_page(page):
            return True
        # Если submit-кнопок больше нет на странице (модалка/форма закрылась).
        for sel in _SUBMIT_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return False
            except Exception:
                continue
        return True
    except Exception:
        return False


_FORM_ERROR_SELECTORS = (
    '[data-qa="bloko-form-error"]',
    '[data-qa$="-error"]',
    '.bloko-form-error',
    '[role="alert"]',
)


def _detect_form_errors(page: Page) -> str:
    """Собирает видимые сообщения об ошибках валидации формы. Возвращает
    короткий текст или пустую строку, если ошибок не нашли."""
    msgs = []
    for sel in _FORM_ERROR_SELECTORS:
        try:
            loc = page.locator(sel)
            n = min(loc.count(), 5)
            for i in range(n):
                el = loc.nth(i)
                if not el.is_visible():
                    continue
                t = (el.inner_text() or "").strip()
                if t and t not in msgs:
                    msgs.append(t)
        except Exception:
            continue
    joined = " | ".join(msgs)[:300]
    return joined


def save_response_artifact(
    vacancy_id: str,
    title: str,
    company: str,
    url: str,
    score: int,
    summary: str,
    cover: str,
) -> None:
    os.makedirs(config.RESPONSES_DIR, exist_ok=True)
    path = os.path.join(config.RESPONSES_DIR, f"{vacancy_id}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            f"# {title}\n"
            f"# {company}\n"
            f"# {url}\n"
            f"# score={score}\n"
            f"# summary={summary}\n\n"
            f"{cover}\n"
        )


# ----------------------------------------------------------------------------
# core flow
# ----------------------------------------------------------------------------


def process_vacancy(
    page: Page,
    url: str,
    applied: dict,
    obs: BotObserver,
) -> Optional[dict]:
    vid = extract_vacancy_id(url)
    if not vid:
        obs.log("warn", "  ! не удалось извлечь id из URL")
        return None

    if vid in applied:
        obs.log("info", "  [skip] уже в истории")
        return None

    page.goto(url, wait_until="domcontentloaded")

    title_loc = page.locator('[data-qa="vacancy-title"]').first
    try:
        title_loc.wait_for(timeout=30000)
    except PWTimeoutError:
        obs.log("warn", "  ! заголовок не загрузился")
        safe_dump(page, f"vacancy_{vid}_no_title", obs)
        return None
    title = title_loc.inner_text().strip()

    company = ""
    company_loc = page.locator('[data-qa="vacancy-company-name"]').first
    if company_loc.count() > 0:
        try:
            company = company_loc.inner_text().strip()
        except Exception:
            pass

    desc_loc = page.locator('[data-qa="vacancy-description"]').first
    try:
        desc_loc.wait_for(timeout=15000)
        description = desc_loc.inner_text()
    except PWTimeoutError:
        obs.log("warn", "  ! описание не загрузилось")
        safe_dump(page, f"vacancy_{vid}_no_desc", obs)
        return None

    obs.log("info", f"  {title} — {company}")

    reason = blacklist_reason(title, company)
    if reason:
        obs.log("info", f"  [skip] {reason}")
        return None

    if already_applied_on_page(page):
        obs.log("info", "  [skip] на сайте уже стоит 'Вы откликнулись'")
        mark_applied(
            vid,
            {
                "title": title,
                "company": company,
                "url": url,
                "skipped": "already_on_site",
                "ts": datetime.now().isoformat(),
            },
        )
        return None

    obs.set_stats(current_model=config.AI_MODEL_FAST)
    obs.log("info", "  AI: анализ...")
    try:
        score, summary = analyze_vacancy(title, description)
    except OllamaError as e:
        obs.log("error", f"  ! Ollama: {e}")
        return None
    obs.log("info", f"  score={score} | {summary[:120]}")

    if score < config.MATCH_THRESHOLD:
        obs.log(
            "info", f"  [skip] score {score} < {config.MATCH_THRESHOLD}"
        )
        return {"applied": False, "score": score}

    use_quality = score >= config.QUALITY_MODEL_FROM_SCORE
    model_in_use = (
        config.AI_MODEL_QUALITY if use_quality else config.AI_MODEL_FAST
    )
    obs.set_stats(current_model=model_in_use)
    if use_quality:
        obs.log("info", "  AI: пишет сопроводительное (quality model)...")
    else:
        obs.log("info", "  AI: пишет сопроводительное...")

    try:
        cover = generate_cover_letter(
            title,
            description,
            company,
            quality=use_quality,
        )
    except OllamaError as e:
        obs.log("error", f"  ! Ollama: {e}")
        return None

    save_response_artifact(vid, title, company, url, score, summary, cover)

    if config.DRY_RUN:
        obs.log(
            "info",
            "  [DRY_RUN] письмо сохранено в responses/, отклик НЕ отправлен",
        )
        mark_applied(
            vid,
            {
                "title": title,
                "company": company,
                "url": url,
                "score": score,
                "summary": summary,
                "dry_run": True,
                "ts": datetime.now().isoformat(),
            },
        )
        return {"applied": False, "score": score, "dry_run": True}

    obs.log("info", "  Жмём 'Откликнуться'...")
    if not click_respond(page):
        obs.log("warn", "  ! кнопка 'Откликнуться' не найдена")
        safe_dump(page, f"vacancy_{vid}_no_button", obs)
        return None

    obs.log("info", "  Заполняем письмо и отправляем...")
    if not fill_letter_and_submit(page, cover, obs):
        obs.log("warn", "  ! не удалось отправить (форма не та или капча)")
        safe_dump(page, f"vacancy_{vid}_submit_failed", obs)
        return None

    obs.log("info", "  ✓ отклик отправлен")
    mark_applied(
        vid,
        {
            "title": title,
            "company": company,
            "url": url,
            "score": score,
            "summary": summary,
            "applied": True,
            "ts": datetime.now().isoformat(),
        },
    )
    return {"applied": True, "score": score}


# ----------------------------------------------------------------------------
# session entrypoint (общий для CLI и GUI)
# ----------------------------------------------------------------------------


def run_session(
    observer: Optional[BotObserver] = None,
    stop: Optional[StopFlag] = None,
) -> dict:
    """Запускает один прогон. Возвращает {sent, skipped, errors, found}."""
    obs = observer or _PrintObserver()
    stop = stop or _NOOP_STOP

    applied = load_applied()
    obs.set_stats(in_history=len(applied), found=0, sent=0, skipped=0, errors=0)
    obs.log("info", f"В истории {len(applied)} вакансий")
    obs.log(
        "info",
        f"DRY_RUN={config.DRY_RUN} | THRESHOLD={config.MATCH_THRESHOLD} "
        f"| LIMIT={config.VACANCY_LIMIT}",
    )
    obs.log("info", f"Запросы: {config.SEARCH_QUERIES}")

    if not os.path.isdir(config.BROWSER_DATA_DIR):
        msg = (
            f"папки '{config.BROWSER_DATA_DIR}' не существует. "
            f"Запусти login.py чтобы создать профиль браузера и войти в hh.ru."
        )
        obs.log("error", f"[FATAL] {msg}")
        obs.set_status("Не залогинен — нужен login.py")
        raise RuntimeError(msg)

    obs.set_status("Запускаю браузер...")
    sent = skipped = errors = 0

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=config.BROWSER_DATA_DIR,
            headless=config.HEADLESS,
            slow_mo=config.SLOW_MO,
            viewport={"width": 1400, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()

        try:
            obs.set_status("Собираю вакансии...")
            urls = collect_vacancy_urls(
                page,
                config.SEARCH_QUERIES,
                config.VACANCY_LIMIT,
                obs,
                stop,
            )
        except RuntimeError as e:
            obs.log("error", f"[FATAL] {e}")
            obs.set_status("Ошибка авторизации")
            try:
                context.close()
            except Exception:
                pass
            raise

        obs.log("info", f"\nВсего собрано уникальных ссылок: {len(urls)}")
        obs.set_stats(found=len(urls), total=len(urls))

        for i, url in enumerate(urls, 1):
            if stop.is_set():
                obs.log("warn", "[stop] остановлено пользователем")
                break

            obs.set_stats(current_index=i, total=len(urls))
            obs.set_status(f"Обработка {i}/{len(urls)}")
            obs.log("info", f"\n[{i}/{len(urls)}] {url}")

            try:
                result = process_vacancy(page, url, applied, obs)
                if result and result.get("applied"):
                    sent += 1
                else:
                    skipped += 1
            except Exception:
                errors += 1
                obs.log("error", "  ! необработанное исключение")
                obs.log("error", traceback.format_exc())

            applied = load_applied()
            obs.set_stats(
                sent=sent,
                skipped=skipped,
                errors=errors,
                in_history=len(applied),
            )

            if i < len(urls) and not stop.is_set():
                delay = random.uniform(
                    config.MIN_DELAY_BETWEEN_VACANCIES,
                    config.MAX_DELAY_BETWEEN_VACANCIES,
                )
                obs.log("debug", f"  ... пауза {delay:.1f}с")
                _interruptible_sleep(delay, stop)

        try:
            context.close()
        except Exception:
            pass

    obs.set_status("Готово")
    obs.log(
        "info",
        f"\n=== Итого: отправлено {sent}, пропущено {skipped}, "
        f"ошибок {errors} ===",
    )
    return {
        "sent": sent,
        "skipped": skipped,
        "errors": errors,
        "found": len(urls) if "urls" in locals() else 0,
    }


def main() -> None:
    """CLI-точка входа. GUI вызывает run_session() напрямую."""
    try:
        run_session()
    except RuntimeError:
        pass
    input("\nEnter чтобы закрыть...")


if __name__ == "__main__":
    main()

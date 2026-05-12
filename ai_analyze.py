from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError
import requests
import sys
import traceback

SEARCH_URL = (
    "https://hh.ru/search/vacancy?"
    "text=Go+developer"
)

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen2.5:7b"


def _dump_debug(page, tag: str) -> None:
    """Сохраняет скриншот и HTML при ошибке — чтобы было видно,
    что реально показал hh.ru (капча, логин, региональная заглушка и т.п.)."""
    try:
        png = f"logs/{tag}.png"
        html = f"logs/{tag}.html"
        page.screenshot(path=png, full_page=True)
        with open(html, "w", encoding="utf-8") as f:
            f.write(page.content())
        print(f"[debug] сохранено: {png}, {html}")
        print(f"[debug] текущий URL: {page.url}")
    except Exception as e:
        print(f"[debug] не удалось сохранить артефакты: {e}")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            slow_mo=300
        )

        context = browser.new_context(
            storage_state="state.json",
            viewport={"width": 1400, "height": 900}
        )

        page = context.new_page()

        try:
            print("Открываем поиск...")
            page.goto(SEARCH_URL, wait_until="domcontentloaded")

            page.wait_for_selector(
                '[data-qa="serp-item__title"]',
                timeout=60000
            )

            first_vacancy = page.locator(
                '[data-qa="serp-item__title"]'
            ).first

            vacancy_url = first_vacancy.get_attribute("href")
            if not vacancy_url:
                raise RuntimeError("У первой вакансии нет href")

            # На hh.ru href обычно абсолютный, но на всякий случай.
            if vacancy_url.startswith("/"):
                vacancy_url = "https://hh.ru" + vacancy_url

            print("\nURL вакансии:")
            print(vacancy_url)

            page.goto(vacancy_url, wait_until="domcontentloaded")

            # У вакансии hh.ru заголовок имеет конкретный data-qa,
            # он надёжнее голого h1 (на региональных поддоменах
            # вёрстка немного отличается).
            title_locator = page.locator(
                '[data-qa="vacancy-title"]'
            ).first
            title_locator.wait_for(timeout=60000)
            title = title_locator.inner_text()

            print("\nНазвание:")
            print(title)

            # ВАЖНО: на странице hh.ru несколько элементов с
            # data-qa="vacancy-description" (мобильная + десктоп вёрстка),
            # без .first Playwright кидает strict mode violation.
            description_locator = page.locator(
                '[data-qa="vacancy-description"]'
            ).first

            description_locator.wait_for(timeout=30000)
            description = description_locator.inner_text()

            print("\nОписание получено, длина:", len(description))

        except PWTimeoutError as e:
            print("\n[Playwright timeout] не дождались селектора:")
            print(e)
            _dump_debug(page, "ai_timeout")
            input("\nEnter чтобы выйти...")
            return
        except Exception:
            print("\n[Ошибка парсинга страницы]")
            traceback.print_exc()
            _dump_debug(page, "ai_error")
            input("\nEnter чтобы выйти...")
            return

        prompt = f"""
Ты HR-ассистент.

Проанализируй вакансию для Senior Go developer.

Верни:
1. Подходит ли вакансия
2. Match score 0-100
3. Основной стек
4. Краткий вывод

Вакансия:

{description[:5000]}
"""

        print("\nОтправляем в AI...\n")

        try:
            response = requests.post(
                OLLAMA_URL,
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False
                },
                timeout=300
            )
        except requests.exceptions.ConnectionError:
            print(
                f"[Ollama] не удалось подключиться к {OLLAMA_URL}.\n"
                "Запусти `ollama serve` и убедись что модель скачана: "
                f"`ollama pull {OLLAMA_MODEL}`."
            )
            input("\nEnter чтобы выйти...")
            return
        except requests.exceptions.Timeout:
            print("[Ollama] таймаут 300с. Модель слишком медленная или зависла.")
            input("\nEnter чтобы выйти...")
            return

        if response.status_code != 200:
            print(f"[Ollama] HTTP {response.status_code}: {response.text[:500]}")
            input("\nEnter чтобы выйти...")
            return

        data = response.json()

        # Ollama при ошибке возвращает {"error": "..."}, без ключа "response".
        if "error" in data:
            print(f"[Ollama] ошибка: {data['error']}")
            input("\nEnter чтобы выйти...")
            return

        result = data.get("response")
        if not result:
            print(f"[Ollama] неожиданный ответ: {data}")
            input("\nEnter чтобы выйти...")
            return

        print("\n========== AI АНАЛИЗ ==========\n")
        print(result)

        input("\nНажми Enter...")


if __name__ == "__main__":
    main()

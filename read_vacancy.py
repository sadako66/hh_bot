from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError
import traceback

SEARCH_URL = (
    "https://hh.ru/search/vacancy?"
    "text=Go+developer"
)

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        slow_mo=100
    )

    context = browser.new_context(
        storage_state="state.json"
    )

    page = context.new_page()

    try:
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

        if vacancy_url.startswith("/"):
            vacancy_url = "https://hh.ru" + vacancy_url

        print("\nURL:")
        print(vacancy_url)

        page.goto(vacancy_url, wait_until="domcontentloaded")

        title_locator = page.locator(
            '[data-qa="vacancy-title"]'
        ).first
        title_locator.wait_for(timeout=60000)
        title = title_locator.inner_text()
        print("\nНазвание:")
        print(title)

        # .first обязателен: на hh.ru data-qa="vacancy-description"
        # встречается несколько раз (десктоп + мобильная вёрстка),
        # без .first будет strict mode violation.
        description = page.locator(
            '[data-qa="vacancy-description"]'
        ).first.inner_text()

        print("\nОписание:\n")
        print(description[:3000])

    except PWTimeoutError as e:
        print("[Playwright timeout]:", e)
        try:
            page.screenshot(path="logs/read_timeout.png", full_page=True)
            print("[debug] скриншот: logs/read_timeout.png, URL:", page.url)
        except Exception:
            pass
    except Exception:
        print("[Ошибка]")
        traceback.print_exc()

    input("\nНажми Enter...")

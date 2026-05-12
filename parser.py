from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        slow_mo=100
    )

    context = browser.new_context(
        storage_state="state.json"
    )

    page = context.new_page()

    url = (
        "https://hh.ru/search/vacancy?"
        "text=Go+developer"
        "&remote_work=1"
    )

    page.goto(url)

    page.wait_for_timeout(5000)

    vacancies = page.locator('[data-qa="serp-item"]')

    count = vacancies.count()

    print(f"\nНайдено вакансий: {count}\n")

    for i in range(min(count, 10)):

        item = vacancies.nth(i)

        try:
            title = item.locator(
                '[data-qa="serp-item__title"]'
            ).inner_text()

            link = item.locator(
                '[data-qa="serp-item__title"]'
            ).get_attribute("href")

            company = item.locator(
                '[data-qa="vacancy-serp__vacancy-employer"]'
            ).inner_text()

            salary = "Не указана"

            salary_locator = item.locator(
                '[data-qa="vacancy-serp__vacancy-compensation"]'
            )

            if salary_locator.count() > 0:
                salary = salary_locator.inner_text()

            print("=" * 50)
            print("Название:", title)
            print("Компания:", company)
            print("Зарплата:", salary)
            print("Ссылка:", link)

        except Exception as e:
            print("Ошибка:", e)

    input("\nНажми Enter...")
"""Создаёт / обновляет persistent-профиль браузера для hh.ru.

Запускать ВСЕГДА, когда:
  - первый раз настраиваешь бота;
  - бот пишет '[FATAL] папки browser_data не существует';
  - bot говорит 'Сессия hh.ru протухла'.

Что делает:
  1. Открывает Chromium с папкой профиля BROWSER_DATA_DIR.
  2. Ждёт, пока ты вручную войдёшь в hh.ru.
  3. После твоего Enter — закрывает браузер. Все cookies/local storage
     остаются в browser_data/, при следующем запуске auto_apply.py
     hh.ru видит уже залогиненного пользователя.
"""

import os

from playwright.sync_api import sync_playwright

from config import BROWSER_DATA_DIR, SLOW_MO


def main() -> None:
    os.makedirs(BROWSER_DATA_DIR, exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=BROWSER_DATA_DIR,
            headless=False,
            slow_mo=SLOW_MO,
            viewport={"width": 1400, "height": 900},
        )

        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://hh.ru")

        print("Войди в аккаунт hh.ru вручную в открывшемся окне браузера.")
        print(f"Профиль будет сохранён в папку: {BROWSER_DATA_DIR}/")
        input("После успешного входа нажми Enter...")

        context.close()
        print("Готово. Теперь запусти `python auto_apply.py`.")


if __name__ == "__main__":
    main()

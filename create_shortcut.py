"""Создаёт ярлык 'hh_bot' на рабочем столе Windows.

Запуск:
    python create_shortcut.py

Двойной клик по получившемуся ярлыку запустит GUI в своём окне,
без чёрной консоли и без необходимости открывать терминал.

Под капотом — обычный COM-объект WScript.Shell через PowerShell,
никаких внешних зависимостей не требуется.
"""

import os
import subprocess
import sys
from pathlib import Path


def find_desktop() -> Path:
    """Возвращает путь к рабочему столу. На современных Windows это
    может быть как обычный Desktop, так и OneDrive\\Desktop."""
    candidates = [
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("OneDrive", "")) / "Desktop",
        Path(os.environ.get("OneDriveConsumer", "")) / "Desktop",
    ]
    for c in candidates:
        if c and c.exists():
            return c
    raise FileNotFoundError(
        "Не нашёл папку рабочего стола (Desktop / OneDrive\\Desktop)."
    )


def main() -> None:
    project_dir = Path(__file__).parent.absolute()

    # pythonw.exe лежит рядом с python.exe в венве
    python_exe = Path(sys.executable)
    pythonw_exe = python_exe.with_name("pythonw.exe")
    if not pythonw_exe.exists():
        print(
            "[!] pythonw.exe не найден в венве, использую python.exe — "
            "при запуске будет мелькать чёрное окно."
        )
        pythonw_exe = python_exe

    gui_path = project_dir / "gui.py"
    if not gui_path.exists():
        raise FileNotFoundError(f"gui.py не найден: {gui_path}")

    desktop = find_desktop()
    shortcut_path = desktop / "hh_bot.lnk"

    # PowerShell использует одиночные кавычки для строк, поэтому
    # пути просто подставляем как есть.
    ps_script = (
        "$WshShell = New-Object -ComObject WScript.Shell;"
        f"$Shortcut = $WshShell.CreateShortcut('{shortcut_path}');"
        f"$Shortcut.TargetPath = '{pythonw_exe}';"
        f"$Shortcut.Arguments = '\"{gui_path}\"';"
        f"$Shortcut.WorkingDirectory = '{project_dir}';"
        f"$Shortcut.IconLocation = '{pythonw_exe},0';"
        "$Shortcut.Description = 'hh_bot - auto reply for HeadHunter';"
        "$Shortcut.WindowStyle = 1;"
        "$Shortcut.Save();"
    )

    print("Создаю ярлык:")
    print(f"  Файл:        {shortcut_path}")
    print(f"  Цель:        {pythonw_exe}")
    print(f"  Аргументы:   {gui_path}")
    print(f"  Раб. папка:  {project_dir}")

    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("\n[ERROR] PowerShell не смог создать ярлык:")
        print(result.stderr or result.stdout)
        sys.exit(1)

    print(f"\nГотово. На рабочем столе появился ярлык: {shortcut_path.name}")
    print("Двойной клик по нему открывает GUI без консоли.")


if __name__ == "__main__":
    main()

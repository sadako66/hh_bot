"""Desktop-GUI для hh_bot на PySide6.

Запуск:  python gui.py

Архитектура:
  * MainWindow содержит боковое меню (QListWidget) + QStackedWidget
    с четырьмя экранами: Dashboard, Logs, Settings, History.
  * Бот крутится в QThread (см. bot_worker.py), общается с UI через
    сигналы log/status/stats. UI никогда не блокируется.
  * Тема (dark/light) и настройки бота хранятся в data/settings.json
    через модуль settings.py. Backend (auto_apply, ai) читает текущие
    значения через `import config` — оверрайды видны без перезапуска.
  * CLI-режим (`python auto_apply.py`) продолжает работать как раньше.
"""

import json
import os
import sys
import webbrowser
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QStandardItem, QStandardItemModel, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import settings as settings_mod
from bot_worker import BotWorker
from tracker import load_applied


# ============================================================================
# Темы (QSS)
# ============================================================================

DARK_QSS = """
QWidget {
    background: #1e1e2e;
    color: #cdd6f4;
    font-family: 'Segoe UI', sans-serif;
    font-size: 13px;
}
#sidebar {
    background: #11111b;
    border-right: 1px solid #313244;
}
#sidebarHeader {
    color: #89b4fa;
    font-size: 18px;
    font-weight: bold;
    padding: 22px 24px 6px 24px;
}
#sidebarSubtitle {
    color: #6c7086;
    font-size: 11px;
    padding: 0 24px 22px 24px;
}
QListWidget#nav {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget#nav::item {
    padding: 14px 24px;
    border-left: 3px solid transparent;
    color: #a6adc8;
}
QListWidget#nav::item:selected {
    background: #1e1e2e;
    border-left: 3px solid #89b4fa;
    color: #cdd6f4;
}
QListWidget#nav::item:hover {
    background: #181825;
    color: #cdd6f4;
}

#topbar {
    background: #181825;
    border-bottom: 1px solid #313244;
}
#pageTitle {
    font-size: 22px;
    font-weight: bold;
    color: #cdd6f4;
}
#pageSubtitle {
    color: #a6adc8;
    font-size: 12px;
}
#statusBadge {
    background: #45475a;
    color: #cdd6f4;
    padding: 6px 14px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: bold;
}
#statusBadgeRunning { background: #a6e3a1; color: #1e1e2e; }
#statusBadgeError   { background: #f38ba8; color: #1e1e2e; }
#statusBadgeDone    { background: #89b4fa; color: #1e1e2e; }

QFrame#card {
    background: #181825;
    border: 1px solid #313244;
    border-radius: 10px;
}
#statLabel {
    color: #a6adc8;
    font-size: 11px;
    font-weight: bold;
    text-transform: uppercase;
}
#statValue {
    color: #cdd6f4;
    font-size: 30px;
    font-weight: bold;
}
#statValueAccent { color: #89b4fa; }
#statValueGood   { color: #a6e3a1; }
#statValueWarn   { color: #f9e2af; }
#statValueBad    { color: #f38ba8; }

QPushButton {
    background: #313244;
    border: 1px solid #45475a;
    padding: 9px 18px;
    border-radius: 6px;
    color: #cdd6f4;
}
QPushButton:hover  { background: #45475a; }
QPushButton:pressed{ background: #585b70; }
QPushButton#primary {
    background: #89b4fa; color: #1e1e2e; font-weight: bold; border: none;
}
QPushButton#primary:hover  { background: #74c7ec; }
QPushButton#primary:disabled { background: #45475a; color: #6c7086; }
QPushButton#danger {
    background: #f38ba8; color: #1e1e2e; font-weight: bold; border: none;
}
QPushButton#danger:hover { background: #eb6f93; }
QPushButton#danger:disabled { background: #45475a; color: #6c7086; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background: #1e1e2e;
    border: 1px solid #313244;
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: #89b4fa;
    selection-color: #1e1e2e;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid #89b4fa;
}
QComboBox::drop-down { border: none; }

QProgressBar {
    background: #313244;
    border: none;
    border-radius: 6px;
    text-align: center;
    color: #cdd6f4;
    font-size: 11px;
    min-height: 14px;
}
QProgressBar::chunk { background: #89b4fa; border-radius: 6px; }

QTableView {
    background: #181825;
    gridline-color: #313244;
    selection-background-color: #45475a;
    selection-color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 8px;
}
QHeaderView::section {
    background: #11111b;
    color: #a6adc8;
    padding: 8px;
    border: none;
    border-bottom: 1px solid #313244;
    font-weight: bold;
}

QScrollBar:vertical, QScrollBar:horizontal {
    background: transparent;
    border: none;
}
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle {
    background: #45475a;
    border-radius: 5px;
    min-height: 30px;
    min-width: 30px;
}
QScrollBar::handle:hover { background: #585b70; }
QScrollBar::add-line, QScrollBar::sub-line { background: none; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 1px solid #45475a; border-radius: 3px; background: #1e1e2e;
}
QCheckBox::indicator:checked {
    background: #89b4fa; border: 1px solid #89b4fa;
}

QLabel#sectionTitle {
    color: #89b4fa;
    font-size: 14px;
    font-weight: bold;
    padding-top: 6px;
}
"""

LIGHT_QSS = """
QWidget {
    background: #f5f5f7;
    color: #1c1c1e;
    font-family: 'Segoe UI', sans-serif;
    font-size: 13px;
}
#sidebar {
    background: #ffffff;
    border-right: 1px solid #e5e5ea;
}
#sidebarHeader { color: #0a84ff; font-size: 18px; font-weight: bold; padding: 22px 24px 6px 24px; }
#sidebarSubtitle { color: #8e8e93; font-size: 11px; padding: 0 24px 22px 24px; }
QListWidget#nav { background: transparent; border: none; outline: none; }
QListWidget#nav::item { padding: 14px 24px; border-left: 3px solid transparent; color: #3a3a3c; }
QListWidget#nav::item:selected { background: #f5f5f7; border-left: 3px solid #0a84ff; color: #1c1c1e; }
QListWidget#nav::item:hover { background: #fafafa; color: #1c1c1e; }

#topbar { background: #ffffff; border-bottom: 1px solid #e5e5ea; }
#pageTitle { font-size: 22px; font-weight: bold; color: #1c1c1e; }
#pageSubtitle { color: #8e8e93; font-size: 12px; }
#statusBadge { background: #d1d1d6; color: #1c1c1e; padding: 6px 14px; border-radius: 12px; font-size: 12px; font-weight: bold; }
#statusBadgeRunning { background: #34c759; color: #ffffff; }
#statusBadgeError   { background: #ff3b30; color: #ffffff; }
#statusBadgeDone    { background: #0a84ff; color: #ffffff; }

QFrame#card { background: #ffffff; border: 1px solid #e5e5ea; border-radius: 10px; }
#statLabel { color: #8e8e93; font-size: 11px; font-weight: bold; text-transform: uppercase; }
#statValue { color: #1c1c1e; font-size: 30px; font-weight: bold; }
#statValueAccent { color: #0a84ff; }
#statValueGood   { color: #34c759; }
#statValueWarn   { color: #ff9500; }
#statValueBad    { color: #ff3b30; }

QPushButton { background: #ffffff; border: 1px solid #d1d1d6; padding: 9px 18px; border-radius: 6px; color: #1c1c1e; }
QPushButton:hover { background: #f0f0f0; }
QPushButton:pressed { background: #e5e5ea; }
QPushButton#primary { background: #0a84ff; color: #ffffff; font-weight: bold; border: none; }
QPushButton#primary:hover { background: #0066cc; }
QPushButton#primary:disabled { background: #d1d1d6; color: #8e8e93; }
QPushButton#danger { background: #ff3b30; color: #ffffff; font-weight: bold; border: none; }
QPushButton#danger:hover { background: #cc2e26; }
QPushButton#danger:disabled { background: #d1d1d6; color: #8e8e93; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background: #ffffff; border: 1px solid #d1d1d6; border-radius: 6px;
    padding: 6px 8px; selection-background-color: #0a84ff; selection-color: #ffffff;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid #0a84ff;
}
QComboBox::drop-down { border: none; }

QProgressBar { background: #e5e5ea; border: none; border-radius: 6px; text-align: center; color: #1c1c1e; min-height: 14px; }
QProgressBar::chunk { background: #0a84ff; border-radius: 6px; }

QTableView { background: #ffffff; gridline-color: #e5e5ea; selection-background-color: #d1e7ff; selection-color: #1c1c1e; border: 1px solid #e5e5ea; border-radius: 8px; }
QHeaderView::section { background: #fafafa; color: #3a3a3c; padding: 8px; border: none; border-bottom: 1px solid #e5e5ea; font-weight: bold; }

QScrollBar:vertical, QScrollBar:horizontal { background: transparent; border: none; }
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle { background: #c7c7cc; border-radius: 5px; min-height: 30px; min-width: 30px; }
QScrollBar::handle:hover { background: #aeaeb2; }
QScrollBar::add-line, QScrollBar::sub-line { background: none; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #d1d1d6; border-radius: 3px; background: #ffffff; }
QCheckBox::indicator:checked { background: #0a84ff; border: 1px solid #0a84ff; }

QLabel#sectionTitle { color: #0a84ff; font-size: 14px; font-weight: bold; padding-top: 6px; }
"""


# ============================================================================
# Виджеты-кирпичики
# ============================================================================


class StatCard(QFrame):
    """Карточка-счётчик: метрика + label."""

    def __init__(self, label: str, accent: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        self.setMinimumHeight(110)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)

        self._label = QLabel(label)
        self._label.setObjectName("statLabel")
        lay.addWidget(self._label)

        self._value = QLabel("0")
        if accent:
            self._value.setObjectName(accent)  # statValueAccent / Good / Bad
        else:
            self._value.setObjectName("statValue")
        lay.addWidget(self._value)

        lay.addStretch(1)

    def set_value(self, v: Any) -> None:
        self._value.setText(str(v))


class TopBar(QFrame):
    """Заголовок страницы + бейдж статуса."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("topbar")
        self.setFixedHeight(72)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(28, 14, 28, 14)
        lay.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.title = QLabel("Dashboard")
        self.title.setObjectName("pageTitle")
        self.subtitle = QLabel("Главная панель управления ботом")
        self.subtitle.setObjectName("pageSubtitle")
        title_box.addWidget(self.title)
        title_box.addWidget(self.subtitle)
        lay.addLayout(title_box)

        lay.addStretch(1)

        self.status = QLabel("Idle")
        self.status.setObjectName("statusBadge")
        lay.addWidget(self.status)

    def set_page(self, title: str, subtitle: str) -> None:
        self.title.setText(title)
        self.subtitle.setText(subtitle)

    def set_status_text(self, text: str, kind: str = "") -> None:
        self.status.setText(text)
        # kind: '' / 'Running' / 'Error' / 'Done'
        suffix = {"running": "Running", "error": "Error", "done": "Done"}.get(
            kind.lower(), ""
        )
        self.status.setObjectName(
            "statusBadge" + suffix if suffix else "statusBadge"
        )
        # форсим re-style
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)


# ============================================================================
# Dashboard
# ============================================================================


class DashboardView(QWidget):
    def __init__(self, on_start, on_stop) -> None:
        super().__init__()
        self._on_start = on_start
        self._on_stop = on_stop

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(18)

        # Карточки счётчиков (5 штук)
        cards_grid = QGridLayout()
        cards_grid.setSpacing(14)

        self.card_found = StatCard("Найдено вакансий", "statValueAccent")
        self.card_sent = StatCard("Отправлено откликов", "statValueGood")
        self.card_skipped = StatCard("Пропущено", "statValueWarn")
        self.card_errors = StatCard("Ошибок", "statValueBad")
        self.card_history = StatCard("В истории", "statValue")

        cards_grid.addWidget(self.card_found, 0, 0)
        cards_grid.addWidget(self.card_sent, 0, 1)
        cards_grid.addWidget(self.card_skipped, 0, 2)
        cards_grid.addWidget(self.card_errors, 0, 3)
        cards_grid.addWidget(self.card_history, 0, 4)
        root.addLayout(cards_grid)

        # Прогресс
        progress_card = QFrame()
        progress_card.setObjectName("card")
        pcl = QVBoxLayout(progress_card)
        pcl.setContentsMargins(18, 14, 18, 16)
        pcl.setSpacing(8)

        self.progress_label = QLabel("Прогресс: ожидание запуска")
        self.progress_label.setObjectName("statLabel")
        pcl.addWidget(self.progress_label)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        pcl.addWidget(self.progress)

        info_row = QHBoxLayout()
        info_row.setSpacing(24)
        self.lbl_model = QLabel("Модель: —")
        self.lbl_query = QLabel("Запрос: —")
        info_row.addWidget(self.lbl_model)
        info_row.addWidget(self.lbl_query)
        info_row.addStretch(1)
        pcl.addLayout(info_row)

        root.addWidget(progress_card)

        # Кнопки старт/стоп
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_start = QPushButton("▶  Запустить бота")
        self.btn_start.setObjectName("primary")
        self.btn_start.setMinimumHeight(42)
        self.btn_start.clicked.connect(self._on_start)
        self.btn_stop = QPushButton("◼  Остановить")
        self.btn_stop.setObjectName("danger")
        self.btn_stop.setMinimumHeight(42)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop)
        btn_row.addWidget(self.btn_start, 1)
        btn_row.addWidget(self.btn_stop, 1)
        root.addLayout(btn_row)

        # Мини-лог (последние строки)
        log_title = QLabel("Логи в реальном времени")
        log_title.setObjectName("sectionTitle")
        root.addWidget(log_title)

        self.live_log = QPlainTextEdit()
        self.live_log.setReadOnly(True)
        self.live_log.setMaximumBlockCount(500)
        font = QFont("Consolas, Courier New, monospace")
        font.setStyleHint(QFont.Monospace)
        font.setPointSize(10)
        self.live_log.setFont(font)
        root.addWidget(self.live_log, 1)

    def set_running(self, running: bool) -> None:
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)

    def append_log(self, level: str, msg: str) -> None:
        prefix = {"warn": "⚠ ", "error": "✕ ", "debug": "· "}.get(level, "  ")
        self.live_log.appendPlainText(prefix + msg)


# ============================================================================
# Logs
# ============================================================================


class LogsView(QWidget):
    LEVELS = ("all", "info", "warn", "error", "debug")

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        controls.addWidget(QLabel("Уровень:"))
        self.level = QComboBox()
        self.level.addItems(self.LEVELS)
        self.level.currentTextChanged.connect(self._refilter)
        controls.addWidget(self.level)
        controls.addStretch(1)
        clear_btn = QPushButton("Очистить")
        clear_btn.clicked.connect(self.clear)
        controls.addWidget(clear_btn)
        root.addLayout(controls)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(20000)
        font = QFont("Consolas, Courier New, monospace")
        font.setStyleHint(QFont.Monospace)
        font.setPointSize(10)
        self.view.setFont(font)
        root.addWidget(self.view, 1)

        self._all: List[tuple] = []  # (level, msg)

    def append(self, level: str, msg: str) -> None:
        self._all.append((level, msg))
        if self._matches(level):
            self.view.appendPlainText(self._format(level, msg))

    def clear(self) -> None:
        self._all.clear()
        self.view.clear()

    def _matches(self, level: str) -> bool:
        f = self.level.currentText()
        return f == "all" or f == level

    def _refilter(self) -> None:
        self.view.clear()
        for lvl, msg in self._all:
            if self._matches(lvl):
                self.view.appendPlainText(self._format(lvl, msg))

    def _format(self, level: str, msg: str) -> str:
        prefix = {
            "info": "[info]  ",
            "warn": "[warn]  ",
            "error": "[error] ",
            "debug": "[debug] ",
        }.get(level, "        ")
        return prefix + msg


# ============================================================================
# Settings
# ============================================================================


class SettingsView(QWidget):
    def __init__(self, on_save, on_reset, on_relogin, on_theme_changed) -> None:
        super().__init__()
        self._on_save = on_save
        self._on_reset = on_reset
        self._on_relogin = on_relogin
        self._on_theme_changed = on_theme_changed

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 22)
        outer.setSpacing(14)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll, 1)

        wrap = QWidget()
        scroll.setWidget(wrap)
        form = QVBoxLayout(wrap)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(18)

        # ----- ПОИСК -----
        form.addWidget(self._section("Поиск"))
        search_card = QFrame()
        search_card.setObjectName("card")
        sf = QFormLayout(search_card)
        sf.setContentsMargins(18, 14, 18, 14)
        sf.setSpacing(10)

        self.queries = QPlainTextEdit()
        self.queries.setPlaceholderText(
            "Каждый запрос с новой строки. Пример:\nGo developer\nGolang"
        )
        self.queries.setMaximumHeight(110)
        sf.addRow("Поисковые запросы:", self.queries)

        self.limit = QSpinBox()
        self.limit.setRange(1, 1000)
        sf.addRow("Лимит вакансий:", self.limit)

        self.remote = QCheckBox("только удалёнка")
        sf.addRow("Формат работы:", self.remote)

        self.threshold = QSpinBox()
        self.threshold.setRange(0, 100)
        sf.addRow("Порог match score:", self.threshold)

        self.min_delay = QDoubleSpinBox()
        self.min_delay.setRange(0, 60)
        self.min_delay.setSingleStep(0.5)
        sf.addRow("Мин. пауза (сек):", self.min_delay)

        self.max_delay = QDoubleSpinBox()
        self.max_delay.setRange(0, 120)
        self.max_delay.setSingleStep(0.5)
        sf.addRow("Макс. пауза (сек):", self.max_delay)
        form.addWidget(search_card)

        # ----- ФИЛЬТРЫ -----
        form.addWidget(self._section("Чёрные списки"))
        bl_card = QFrame()
        bl_card.setObjectName("card")
        blf = QFormLayout(bl_card)
        blf.setContentsMargins(18, 14, 18, 14)
        blf.setSpacing(10)
        self.bl_titles = QPlainTextEdit()
        self.bl_titles.setPlaceholderText(
            "Стоп-слова в заголовке вакансии (по одному в строке)"
        )
        self.bl_titles.setMaximumHeight(140)
        blf.addRow("Стоп-слова в заголовке:", self.bl_titles)

        self.bl_companies = QPlainTextEdit()
        self.bl_companies.setPlaceholderText(
            "Названия компаний для блокировки (по одному в строке)"
        )
        self.bl_companies.setMaximumHeight(100)
        blf.addRow("Стоп-список компаний:", self.bl_companies)
        form.addWidget(bl_card)

        # ----- ПРОФИЛЬ -----
        form.addWidget(self._section("Профиль кандидата (для AI)"))
        pf_card = QFrame()
        pf_card.setObjectName("card")
        pfl = QVBoxLayout(pf_card)
        pfl.setContentsMargins(18, 14, 18, 14)
        pfl.setSpacing(8)
        pfl.addWidget(
            QLabel(
                "Текстовое описание твоего опыта — будет использоваться "
                "для оценки вакансий и генерации сопроводительных писем."
            )
        )
        self.profile = QPlainTextEdit()
        self.profile.setMinimumHeight(280)
        pfl.addWidget(self.profile, 1)
        form.addWidget(pf_card)

        # ----- AI PROVIDER -----
        form.addWidget(self._section("AI Provider"))
        ai_card = QFrame()
        ai_card.setObjectName("card")
        af = QFormLayout(ai_card)
        af.setContentsMargins(18, 14, 18, 14)
        af.setSpacing(10)

        from providers import DEFAULT_BASE_URLS, DEFAULT_MODELS, list_providers
        self._provider_defaults = DEFAULT_BASE_URLS
        self._provider_models = DEFAULT_MODELS
        # Все "узнаваемые" имена моделей всех провайдеров — чтобы понимать,
        # правил ли юзер поле вручную или там остался дефолт от другого провайдера.
        self._known_default_models = {
            v
            for prov_defaults in DEFAULT_MODELS.values()
            for v in prov_defaults.values()
            if v
        }

        self.ai_provider = QComboBox()
        self.ai_provider.addItems(list_providers())
        self.ai_provider.currentTextChanged.connect(self._on_provider_changed)
        af.addRow("Провайдер:", self.ai_provider)

        self.ai_base_url = QLineEdit()
        self.ai_base_url.setPlaceholderText("пусто = дефолтный endpoint")
        af.addRow("Base URL:", self.ai_base_url)

        # API Key с masking + кнопка показать/скрыть.
        self.ai_api_key = QLineEdit()
        self.ai_api_key.setEchoMode(QLineEdit.Password)
        self.ai_api_key.setPlaceholderText(
            "не нужен для ollama / lmstudio"
        )
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        key_row.addWidget(self.ai_api_key, 1)
        toggle_key = QPushButton("show")
        toggle_key.setCheckable(True)
        toggle_key.setMaximumWidth(60)

        def _toggle_key(checked: bool) -> None:
            self.ai_api_key.setEchoMode(
                QLineEdit.Normal if checked else QLineEdit.Password
            )
            toggle_key.setText("hide" if checked else "show")

        toggle_key.toggled.connect(_toggle_key)
        key_row.addWidget(toggle_key)
        key_holder = QWidget()
        key_holder.setLayout(key_row)
        af.addRow("API key:", key_holder)

        self.model_fast = QLineEdit()
        self.model_fast.setPlaceholderText(
            "напр. qwen2.5:7b / gpt-4o-mini / claude-3-5-haiku"
        )
        af.addRow("Быстрая модель:", self.model_fast)

        self.model_quality = QLineEdit()
        self.model_quality.setPlaceholderText(
            "напр. qwen2.5:14b / gpt-4o / claude-3-5-sonnet"
        )
        af.addRow("Качественная модель:", self.model_quality)

        self.quality_from = QSpinBox()
        self.quality_from.setRange(0, 100)
        af.addRow("Quality model from score:", self.quality_from)

        self.ai_timeout = QSpinBox()
        self.ai_timeout.setRange(10, 3600)
        af.addRow("Таймаут (сек):", self.ai_timeout)

        # Test connection
        test_btn = QPushButton("Тестировать соединение")
        test_btn.clicked.connect(self._test_connection)
        af.addRow("", test_btn)

        form.addWidget(ai_card)

        # ----- БРАУЗЕР И БЕЗОПАСНОСТЬ -----
        form.addWidget(self._section("Браузер и режим"))
        br_card = QFrame()
        br_card.setObjectName("card")
        bf = QFormLayout(br_card)
        bf.setContentsMargins(18, 14, 18, 14)
        bf.setSpacing(10)
        self.dry_run = QCheckBox(
            "DRY RUN — генерировать письма, но не отправлять"
        )
        bf.addRow("Безопасный режим:", self.dry_run)

        self.foreign_country = QCheckBox(
            "автоматически подтверждать предупреждение о другой стране"
        )
        bf.addRow("Страна вакансии:", self.foreign_country)

        self.headless = QCheckBox("headless (без окна браузера)")
        bf.addRow("Браузер:", self.headless)
        self.slow_mo = QSpinBox()
        self.slow_mo.setRange(0, 5000)
        self.slow_mo.setSingleStep(50)
        bf.addRow("slow_mo (мс):", self.slow_mo)

        relogin_btn = QPushButton("Перелогин в hh.ru (запустить login.py)")
        relogin_btn.clicked.connect(self._on_relogin)
        bf.addRow("Сессия hh.ru:", relogin_btn)
        form.addWidget(br_card)

        # ----- ТЕМА -----
        form.addWidget(self._section("Внешний вид"))
        th_card = QFrame()
        th_card.setObjectName("card")
        tf = QFormLayout(th_card)
        tf.setContentsMargins(18, 14, 18, 14)
        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.theme.currentTextChanged.connect(self._on_theme_changed)
        tf.addRow("Тема:", self.theme)
        form.addWidget(th_card)

        form.addStretch(1)

        # ----- НИЖНЯЯ ПАНЕЛЬ КНОПОК -----
        actions = QHBoxLayout()
        actions.setSpacing(10)
        actions.addStretch(1)
        reset_btn = QPushButton("Сбросить к дефолтам")
        reset_btn.clicked.connect(self._on_reset)
        actions.addWidget(reset_btn)
        save_btn = QPushButton("Сохранить настройки")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self._on_save)
        actions.addWidget(save_btn)
        outer.addLayout(actions)

    def _section(self, title: str) -> QLabel:
        lbl = QLabel(title)
        lbl.setObjectName("sectionTitle")
        return lbl

    # --- provider helpers ---------------------------------------------------

    def _on_provider_changed(self, name: str) -> None:
        self._update_provider_hints(name)
        self._maybe_apply_default_models(name)

    def _update_provider_hints(self, name: str) -> None:
        default = self._provider_defaults.get(name, "")
        if default:
            self.ai_base_url.setPlaceholderText(f"пусто = {default}")
        else:
            self.ai_base_url.setPlaceholderText(
                "обязательно укажи URL вида https://your-host"
            )
        # placeholder с примерами моделей под выбранного провайдера
        mdl = self._provider_models.get(name, {})
        if mdl.get("fast"):
            self.model_fast.setPlaceholderText(f"напр. {mdl['fast']}")
        if mdl.get("quality"):
            self.model_quality.setPlaceholderText(f"напр. {mdl['quality']}")

    def _maybe_apply_default_models(self, name: str) -> None:
        """Если в поле модели стоит пустота ИЛИ дефолт другого провайдера —
        подставляем дефолты выбранного провайдера. Кастомные имена,
        которые юзер вписал руками, не трогаем."""
        mdl = self._provider_models.get(name, {})
        for line, key in (
            (self.model_fast, "fast"),
            (self.model_quality, "quality"),
        ):
            cur = line.text().strip()
            new = mdl.get(key, "")
            if not new:
                continue
            if cur == "" or cur in self._known_default_models:
                line.setText(new)

    def _test_connection(self) -> None:
        # Применяем текущие значения формы во временный config,
        # чтобы провайдер увидел их без необходимости жать Save.
        values = self.harvest()
        settings_mod.apply_to_config(values)

        try:
            from ai import test_connection
            from providers import ModelNotFoundError, ProviderError
        except Exception as e:
            QMessageBox.critical(
                self, "Test", f"Ошибка импорта провайдеров: {e}"
            )
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = test_connection(self.model_fast.text().strip())
        except ModelNotFoundError as e:
            QApplication.restoreOverrideCursor()
            prov = self.ai_provider.currentText()
            mdl = self._provider_models.get(prov, {})
            hint = ""
            if mdl.get("fast") or mdl.get("quality"):
                hint = (
                    f"\n\nДля провайдера '{prov}' попробуй такие модели:\n"
                    f"  Быстрая:     {mdl.get('fast', '')}\n"
                    f"  Качественная: {mdl.get('quality', '')}"
                )
            QMessageBox.critical(
                self, "Test connection", f"{e}{hint}"
            )
            return
        except ProviderError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Test connection", str(e))
            return
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(
                self, "Test connection", f"Неожиданная ошибка: {e}"
            )
            return
        finally:
            QApplication.restoreOverrideCursor()

        QMessageBox.information(self, "Test connection", result)

    # --- bind helpers -------------------------------------------------------

    def populate(self, values: Dict[str, Any]) -> None:
        self.queries.setPlainText(
            "\n".join(values.get("SEARCH_QUERIES", []))
        )
        self.limit.setValue(int(values.get("VACANCY_LIMIT", 50)))
        self.remote.setChecked(bool(values.get("REMOTE_ONLY", True)))
        self.threshold.setValue(int(values.get("MATCH_THRESHOLD", 40)))
        self.min_delay.setValue(
            float(values.get("MIN_DELAY_BETWEEN_VACANCIES", 3.0))
        )
        self.max_delay.setValue(
            float(values.get("MAX_DELAY_BETWEEN_VACANCIES", 7.0))
        )
        self.bl_titles.setPlainText(
            "\n".join(values.get("BLACKLIST_TITLE_KEYWORDS", []))
        )
        self.bl_companies.setPlainText(
            "\n".join(values.get("BLACKLIST_COMPANIES", []))
        )
        self.profile.setPlainText(values.get("PROFILE", ""))
        prov = values.get("AI_PROVIDER", "ollama")
        idx = self.ai_provider.findText(prov)
        if idx >= 0:
            self.ai_provider.setCurrentIndex(idx)
        self._update_provider_hints(prov)
        self.ai_base_url.setText(values.get("AI_BASE_URL", ""))
        self.ai_api_key.setText(values.get("AI_API_KEY", ""))
        self.model_fast.setText(values.get("AI_MODEL_FAST", ""))
        self.model_quality.setText(values.get("AI_MODEL_QUALITY", ""))
        self.quality_from.setValue(
            int(values.get("QUALITY_MODEL_FROM_SCORE", 80))
        )
        self.ai_timeout.setValue(int(values.get("AI_TIMEOUT", 300)))
        self.dry_run.setChecked(bool(values.get("DRY_RUN", True)))
        self.foreign_country.setChecked(
            bool(values.get("AUTO_CONFIRM_FOREIGN_COUNTRY_WARNING", True))
        )
        self.headless.setChecked(bool(values.get("HEADLESS", False)))
        self.slow_mo.setValue(int(values.get("SLOW_MO", 200)))
        idx = self.theme.findText(values.get("THEME", "dark"))
        if idx >= 0:
            self.theme.setCurrentIndex(idx)

    def harvest(self) -> Dict[str, Any]:
        def _lines(text: str) -> List[str]:
            return [s.strip() for s in text.splitlines() if s.strip()]

        return {
            "SEARCH_QUERIES": _lines(self.queries.toPlainText()),
            "VACANCY_LIMIT": self.limit.value(),
            "REMOTE_ONLY": self.remote.isChecked(),
            "MATCH_THRESHOLD": self.threshold.value(),
            "MIN_DELAY_BETWEEN_VACANCIES": self.min_delay.value(),
            "MAX_DELAY_BETWEEN_VACANCIES": self.max_delay.value(),
            "BLACKLIST_TITLE_KEYWORDS": _lines(self.bl_titles.toPlainText()),
            "BLACKLIST_COMPANIES": _lines(self.bl_companies.toPlainText()),
            "PROFILE": self.profile.toPlainText().strip(),
            "AI_PROVIDER": self.ai_provider.currentText(),
            "AI_BASE_URL": self.ai_base_url.text().strip(),
            "AI_API_KEY": self.ai_api_key.text(),
            "AI_MODEL_FAST": self.model_fast.text().strip(),
            "AI_MODEL_QUALITY": self.model_quality.text().strip(),
            "QUALITY_MODEL_FROM_SCORE": self.quality_from.value(),
            "AI_TIMEOUT": self.ai_timeout.value(),
            "DRY_RUN": self.dry_run.isChecked(),
            "AUTO_CONFIRM_FOREIGN_COUNTRY_WARNING": (
                self.foreign_country.isChecked()
            ),
            "HEADLESS": self.headless.isChecked(),
            "SLOW_MO": self.slow_mo.value(),
            "THEME": self.theme.currentText(),
        }


# ============================================================================
# History
# ============================================================================


class HistoryView(QWidget):
    HEADERS = ("Дата", "Score", "Статус", "Заголовок", "Компания", "URL")

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)

        controls = QHBoxLayout()
        self.summary = QLabel("История пуста")
        controls.addWidget(self.summary)
        controls.addStretch(1)
        refresh = QPushButton("Обновить")
        refresh.clicked.connect(self.reload)
        controls.addWidget(refresh)
        root.addLayout(controls)

        self.model = QStandardItemModel(0, len(self.HEADERS), self)
        self.model.setHorizontalHeaderLabels(self.HEADERS)

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setEditTriggers(QTableView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        self.table.doubleClicked.connect(self._open_url)
        root.addWidget(self.table, 1)

    def reload(self) -> None:
        data = load_applied()
        self.model.removeRows(0, self.model.rowCount())
        items = sorted(
            data.items(),
            key=lambda kv: kv[1].get("ts", ""),
            reverse=True,
        )
        sent = skipped = 0
        for vid, info in items:
            ts = info.get("ts", "")[:19].replace("T", " ")
            score = info.get("score", "")
            if info.get("applied"):
                status = "отправлено"
                sent += 1
            elif info.get("dry_run"):
                status = "dry_run"
            elif info.get("skipped"):
                status = info["skipped"]
                skipped += 1
            else:
                status = ""
            row = [
                QStandardItem(ts),
                QStandardItem(str(score)),
                QStandardItem(status),
                QStandardItem(info.get("title", "")),
                QStandardItem(info.get("company", "")),
                QStandardItem(info.get("url", "")),
            ]
            for it in row:
                it.setEditable(False)
            self.model.appendRow(row)

        self.summary.setText(
            f"Всего записей: {len(items)} · отправлено: {sent} · "
            f"пропущено: {skipped}"
        )
        self.table.resizeColumnsToContents()
        if self.model.columnCount() > 0:
            self.table.setColumnWidth(0, 150)
            self.table.setColumnWidth(1, 60)
            self.table.setColumnWidth(2, 110)

    def _open_url(self, index) -> None:
        if not index.isValid():
            return
        url_idx = self.model.index(index.row(), 5)
        url = self.model.data(url_idx)
        if url:
            webbrowser.open(url)


# ============================================================================
# MainWindow
# ============================================================================


class MainWindow(QMainWindow):
    PAGES = (
        ("Dashboard", "Главная панель управления ботом"),
        ("Logs", "Полный поток событий бота"),
        ("Settings", "Настройки поиска, AI и фильтров"),
        ("History", "История обработанных вакансий"),
    )

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("hh_bot — авто-отклик HeadHunter")
        self.resize(1240, 820)
        self.setMinimumSize(QSize(1000, 640))

        self._worker: BotWorker = None
        self._current_settings: Dict[str, Any] = settings_mod.load_and_apply()

        # ---- root layout: sidebar + (topbar + stacked) ---------------------
        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(0)
        header = QLabel("hh_bot")
        header.setObjectName("sidebarHeader")
        sub = QLabel("HeadHunter auto-reply")
        sub.setObjectName("sidebarSubtitle")
        sb.addWidget(header)
        sb.addWidget(sub)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        for title, _sub in self.PAGES:
            QListWidgetItem(title, self.nav)
        self.nav.setCurrentRow(0)
        self.nav.currentRowChanged.connect(self._switch_page)
        sb.addWidget(self.nav, 1)

        outer.addWidget(sidebar)

        # Right side
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right_w = QWidget()
        right_w.setLayout(right)
        outer.addWidget(right_w, 1)

        self.topbar = TopBar()
        right.addWidget(self.topbar)

        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)

        # ---- Pages ---------------------------------------------------------
        self.dashboard = DashboardView(
            on_start=self._start_bot, on_stop=self._stop_bot
        )
        self.logs = LogsView()
        self.settings = SettingsView(
            on_save=self._save_settings,
            on_reset=self._reset_settings,
            on_relogin=self._run_login,
            on_theme_changed=self._switch_theme,
        )
        self.history = HistoryView()

        for w in (self.dashboard, self.logs, self.settings, self.history):
            self.stack.addWidget(w)

        # Подгружаем актуальные настройки в форму
        self.settings.populate(self._current_settings)

        # Применяем тему
        self._apply_theme(self._current_settings.get("THEME", "dark"))

        # Стартуем на Dashboard
        self._switch_page(0)
        self.history.reload()
        self._update_history_card()

    # ---- navigation / theme ------------------------------------------------

    def _switch_page(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.PAGES):
            return
        title, sub = self.PAGES[idx]
        self.topbar.set_page(title, sub)
        self.stack.setCurrentIndex(idx)
        if idx == 3:
            self.history.reload()

    def _apply_theme(self, name: str) -> None:
        app = QApplication.instance()
        app.setStyleSheet(DARK_QSS if name == "dark" else LIGHT_QSS)

    def _switch_theme(self, name: str) -> None:
        self._apply_theme(name)

    # ---- settings ----------------------------------------------------------

    def _save_settings(self) -> None:
        values = self.settings.harvest()
        settings_mod.save(values)
        settings_mod.apply_to_config(values)
        self._current_settings = values
        QMessageBox.information(
            self, "Настройки", "Сохранены и применены."
        )

    def _reset_settings(self) -> None:
        if QMessageBox.question(
            self,
            "Сброс",
            "Удалить settings.json и вернуться к дефолтам из config.py?",
        ) != QMessageBox.Yes:
            return
        try:
            if os.path.exists(settings_mod.SETTINGS_PATH):
                os.remove(settings_mod.SETTINGS_PATH)
        except OSError:
            pass
        self._current_settings = settings_mod.load_and_apply()
        self.settings.populate(self._current_settings)
        self._apply_theme(self._current_settings.get("THEME", "dark"))

    def _run_login(self) -> None:
        import subprocess
        try:
            subprocess.Popen(
                [sys.executable, "login.py"],
                cwd=os.path.dirname(os.path.abspath(__file__)),
            )
        except Exception as e:
            QMessageBox.critical(self, "login.py", f"Не удалось запустить: {e}")
            return
        QMessageBox.information(
            self,
            "login.py",
            "Открыто отдельное окно. Войди в hh.ru и нажми Enter в "
            "консоли login.py. После этого можно жать 'Запустить бота'.",
        )

    # ---- bot lifecycle -----------------------------------------------------

    def _start_bot(self) -> None:
        if self._worker and self._worker.isRunning():
            return

        # Применим самые свежие значения из формы (на случай, если
        # пользователь забыл нажать Save)
        values = self.settings.harvest()
        settings_mod.apply_to_config(values)

        self.dashboard.set_running(True)
        self.dashboard.live_log.clear()
        self.logs.clear()
        self._reset_stats()
        self.topbar.set_status_text("Running", "running")

        self._worker = BotWorker(self)
        self._worker.log.connect(self._on_log)
        self._worker.status.connect(self._on_status)
        self._worker.stats.connect(self._on_stats)
        self._worker.finished_with_result.connect(self._on_finished_ok)
        self._worker.finished_with_error.connect(self._on_finished_error)
        self._worker.start()

    def _stop_bot(self) -> None:
        if not self._worker:
            return
        self._worker.request_stop()
        self.topbar.set_status_text("Stopping...", "")
        self.dashboard.btn_stop.setEnabled(False)

    def _on_log(self, level: str, msg: str) -> None:
        self.logs.append(level, msg)
        self.dashboard.append_log(level, msg)

    def _on_status(self, text: str) -> None:
        self.dashboard.progress_label.setText(text)

    def _on_stats(self, data: dict) -> None:
        if "found" in data:
            self.dashboard.card_found.set_value(data["found"])
        if "sent" in data:
            self.dashboard.card_sent.set_value(data["sent"])
        if "skipped" in data:
            self.dashboard.card_skipped.set_value(data["skipped"])
        if "errors" in data:
            self.dashboard.card_errors.set_value(data["errors"])
        if "in_history" in data:
            self.dashboard.card_history.set_value(data["in_history"])
        if "current_model" in data:
            self.dashboard.lbl_model.setText(
                f"Модель: {data['current_model']}"
            )
        if "current_query" in data:
            self.dashboard.lbl_query.setText(
                f"Запрос: {data['current_query']}"
            )
        if "total" in data:
            total = max(int(data["total"]), 1)
            self.dashboard.progress.setRange(0, total)
        if "current_index" in data:
            self.dashboard.progress.setValue(int(data["current_index"]))

    def _on_finished_ok(self, result: dict) -> None:
        self.dashboard.set_running(False)
        self.topbar.set_status_text("Done", "done")
        self.dashboard.progress_label.setText(
            f"Готово. Отправлено {result.get('sent', 0)}, "
            f"пропущено {result.get('skipped', 0)}, "
            f"ошибок {result.get('errors', 0)}."
        )
        self.history.reload()
        self._update_history_card()

    def _on_finished_error(self, msg: str) -> None:
        self.dashboard.set_running(False)
        self.topbar.set_status_text("Error", "error")
        self.dashboard.progress_label.setText(f"Ошибка: {msg}")
        QMessageBox.critical(self, "Ошибка бота", msg)

    def _reset_stats(self) -> None:
        for c in (
            self.dashboard.card_found,
            self.dashboard.card_sent,
            self.dashboard.card_skipped,
            self.dashboard.card_errors,
        ):
            c.set_value(0)
        self.dashboard.progress.setRange(0, 1)
        self.dashboard.progress.setValue(0)
        self.dashboard.lbl_model.setText("Модель: —")
        self.dashboard.lbl_query.setText("Запрос: —")

    def _update_history_card(self) -> None:
        try:
            data = load_applied()
        except Exception:
            data = {}
        self.dashboard.card_history.set_value(len(data))


# ============================================================================
# entrypoint
# ============================================================================


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("hh_bot")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

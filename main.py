import sys
import json
import time
import os
import ctypes
from pathlib import Path
from datetime import datetime

import requests

os.environ.setdefault("QT_QPA_PLATFORMTHEME", "generic")

from PySide6.QtCore import Qt, QTimer, QSettings, QUrl
from PySide6.QtGui import QPixmap, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QLineEdit,
    QTextEdit, QSpinBox, QVBoxLayout, QHBoxLayout, QStackedWidget,
    QListWidget, QListWidgetItem, QFileDialog, QMessageBox, QComboBox,
    QFrame, QFormLayout, QDialog, QDialogButtonBox, QCheckBox
)

APP_NAME = "CustomPresence"
APP_ID = "1576730250266546318"
DATA_FILE = Path(__file__).resolve().parent / "activities.json"
IMGBB_UPLOAD_URL = "https://api.imgbb.com/1/upload"


def find_bridge_library():
    override = os.getenv("CUSTOMPRESENCE_BRIDGE_PATH")
    names = ("discord_bridge.dll", "libdiscord_bridge.so") if os.name == "nt" else ("libdiscord_bridge.so", "discord_bridge.dll")
    candidates = []
    if override:
        candidates.append(Path(override))
    candidates.extend([
        Path(sys.executable).resolve().parent,
        Path(__file__).resolve().parent,
        Path.cwd(),
    ])
    for base in candidates:
        if base.is_file():
            continue
        for name in names:
            candidate = base / name
            if candidate.is_file():
                return candidate
    return None


BRIDGE_PATH = find_bridge_library()

try:
    if BRIDGE_PATH is None:
        raise OSError("Библиотека Discord bridge не найдена рядом с приложением")
    discord_bridge = ctypes.CDLL(str(BRIDGE_PATH))

    discord_bridge.discord_start.argtypes = [ctypes.c_uint64]
    discord_bridge.discord_start.restype = ctypes.c_bool

    discord_bridge.discord_update.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64
    ]
    discord_bridge.discord_update.restype = ctypes.c_bool

    discord_bridge.discord_clear.argtypes = []
    discord_bridge.discord_stop.argtypes = []

except OSError as exc:
    discord_bridge = None
    DISCORD_BRIDGE_ERROR = str(exc)
else:
    DISCORD_BRIDGE_ERROR = None


def upload_image(image_path, api_key):
    if not api_key:
        raise RuntimeError("API-ключ ImgBB не указан. Укажи его в настройках.")

    image_file = Path(image_path)
    if not image_file.is_file():
        raise FileNotFoundError(f"Изображение не найдено: {image_file}")

    try:
        with image_file.open("rb") as image:
            response = requests.post(
                IMGBB_UPLOAD_URL,
                params={"key": api_key},
                files={"image": image},
                timeout=60
            )
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Не удалось связаться с ImgBB ({type(exc).__name__})"
        ) from None

    if not response.ok:
        raise RuntimeError(f"ImgBB вернул ошибку HTTP {response.status_code}")

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("ImgBB вернул некорректный ответ") from None

    if not isinstance(result, dict) or result.get("success") is not True:
        raise RuntimeError("ImgBB не смог загрузить изображение")

    data = result.get("data")
    image_url = data.get("url") if isinstance(data, dict) else None
    if not isinstance(image_url, str) or not image_url:
        raise RuntimeError("ImgBB не смог загрузить изображение")

    return image_url


def load_activities():
    try:
        if DATA_FILE.exists():
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
    except Exception:
        pass
    return []


def save_activities(items):
    try:
        DATA_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, TypeError) as exc:
        QMessageBox.warning(None, "Помилка збереження", f"Не вдалося зберегти активності:\n{exc}")
        return False
    return True


class ActivityDialog(QDialog):
    def __init__(self, parent=None, activity=None):
        super().__init__(parent)
        self.setWindowTitle("Активність")
        self.setMinimumWidth(420)
        self.avatar_path = activity.get("image", "") if activity else ""

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(activity.get("name", "") if activity else "")
        self.description = QLineEdit(activity.get("description", "") if activity else "")
        self.hours = QSpinBox()
        self.hours.setRange(0, 999)
        self.hours.setValue(int(activity.get("hours", 0)) if activity else 0
        )
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 59)
        self.minutes.setValue(int(activity.get("minutes", 0)) if activity else 0)
        form.addRow("Назва:", self.name)
        form.addRow("Опис:", self.description)
        form.addRow("Початковий час (год):", self.hours)
        form.addRow("Початковий час (хв):", self.minutes)
        layout.addLayout(form)

        image_row = QHBoxLayout()
        self.image_label = QLabel(Path(self.avatar_path).name if self.avatar_path else "Зображення не вибране")
        image_btn = QPushButton("Вибрати зображення")
        image_btn.clicked.connect(self.choose_image)
        image_row.addWidget(self.image_label, 1)
        image_row.addWidget(image_btn)
        layout.addLayout(image_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Вибрати зображення", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self.avatar_path = path
            self.image_label.setText(Path(path).name)

    def get_activity(self):
        return {
            "name": self.name.text().strip(),
            "description": self.description.text().strip(),
            "hours": self.hours.value(),
            "minutes": self.minutes.value(),
            "image": self.avatar_path
        }


class CustomPresenceWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CustomPresence")
        self.resize(1020, 700)
        self.settings = QSettings("CustomPresence", "CustomPresence")
        self.activities = load_activities()
        self.current_activity = None
        self.elapsed_before_run = 0
        self.run_started_at = None
        self.paused = False
        self.rpc = None
        self.connected = False
        self.last_rpc_payload = None
        self.theme = self.settings.value("theme", "Dark")
        self.saved_app_id = self.settings.value("application_id", APP_ID)
        self.imgbb_api_key = str(self.settings.value("imgbb_api_key", "") or "")
        self.image_upload_enabled = self.settings.value("image_upload_enabled", True, type=bool)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.update_clock)

        self.build_ui()
        self.apply_theme()
        self.refresh_activity_list()
        self.update_dashboard()
        QTimer.singleShot(700, self.connect_discord)

    def build_ui(self):
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(230)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 20, 18, 18)
        side.setSpacing(12)

        brand_row = QHBoxLayout()
        brand_icon = QLabel("CP")
        brand_icon.setObjectName("BrandIcon")
        brand_icon.setAlignment(Qt.AlignCenter)
        brand_icon.setFixedSize(44, 44)
        brand_title = QLabel("CustomPresence")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("DISCORD ACTIVITY")
        brand_sub.setObjectName("BrandSub")
        brand_text = QVBoxLayout()
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_sub)
        brand_row.addWidget(brand_icon)
        brand_row.addLayout(brand_text)
        side.addLayout(brand_row)
        side.addSpacing(18)
        section = QLabel("WORKSPACE")
        section.setObjectName("SectionLabel")
        side.addWidget(section)

        self.nav_home = QPushButton("⌂   Главная")
        self.nav_activities = QPushButton("▦   Активности")
        self.nav_tracked = QPushButton("◉   Отслеживаемые")
        for btn in (self.nav_home, self.nav_activities, self.nav_tracked):
            btn.setObjectName("NavButton")
            btn.setMinimumHeight(42)
            side.addWidget(btn)
        side.addSpacing(16)
        app_section = QLabel("APP")
        app_section.setObjectName("SectionLabel")
        side.addWidget(app_section)
        self.nav_settings = QPushButton("⚙   Настройки")
        self.nav_settings.setObjectName("NavButton")
        self.nav_settings.setMinimumHeight(42)
        side.addWidget(self.nav_settings)
        side.addStretch()

        self.sidebar_status = QLabel("●  Discord: перевірка...")
        self.sidebar_status.setObjectName("StatusBox")
        side.addWidget(self.sidebar_status)

        self.pages = QStackedWidget()
        self.home_page = self.create_home_page()
        self.activities_page = self.create_activities_page()
        self.tracked_page = self.create_tracked_page()
        self.settings_page = self.create_settings_page()
        for page in (self.home_page, self.activities_page, self.tracked_page, self.settings_page):
            self.pages.addWidget(page)

        self.nav_home.clicked.connect(lambda: self.switch_page(0))
        self.nav_activities.clicked.connect(lambda: self.switch_page(1))
        self.nav_tracked.clicked.connect(lambda: self.switch_page(2))
        self.nav_settings.clicked.connect(lambda: self.switch_page(3))

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

    def make_card(self, title=None):
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        if title:
            label = QLabel(title)
            label.setObjectName("CardTitle")
            layout.addWidget(label)
        return card, layout

    def create_home_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(16)

        top = QHBoxLayout()
        titlebox = QVBoxLayout()
        title = QLabel("Главная")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Управляй своим Discord-присутствием")
        subtitle.setObjectName("Muted")
        titlebox.addWidget(title)
        titlebox.addWidget(subtitle)
        top.addLayout(titlebox)
        top.addStretch()
        self.top_status = QLabel("● Discord: проверка")
        self.top_status.setObjectName("Pill")
        top.addWidget(self.top_status, alignment=Qt.AlignTop)
        layout.addLayout(top)

        current_card, current_layout = self.make_card()
        hero = QHBoxLayout()
        info = QVBoxLayout()
        cap = QLabel("CURRENT PRESENCE")
        cap.setObjectName("SectionLabel")
        info.addWidget(cap)
        self.current_name = QLabel("Активность не запущена")
        self.current_name.setObjectName("HeroTitle")
        self.current_desc = QLabel("Создай активность на странице «Активности»")
        self.current_desc.setObjectName("Muted")
        self.current_desc.setWordWrap(True)
        info.addWidget(self.current_name)
        info.addWidget(self.current_desc)
        hero.addLayout(info, 1)
        self.current_image = QLabel("◇")
        self.current_image.setObjectName("ImagePreview")
        self.current_image.setFixedSize(92, 92)
        self.current_image.setAlignment(Qt.AlignCenter)
        hero.addWidget(self.current_image)
        current_layout.addLayout(hero)

        time_label = QLabel("ВРЕМЯ АКТИВНОСТИ")
        time_label.setObjectName("SectionLabel")
        current_layout.addWidget(time_label)
        self.time_display = QLabel("00:00:00")
        self.time_display.setObjectName("TimeDisplay")
        current_layout.addWidget(self.time_display)
        self.run_status = QLabel("● Активність не запущена")
        self.run_status.setObjectName("Muted")
        current_layout.addWidget(self.run_status)

        controls = QHBoxLayout()
        self.start_btn = QPushButton("▶  Запустить")
        self.pause_btn = QPushButton("Ⅱ  Пауза")
        self.stop_btn = QPushButton("■  Стоп")
        for b in (self.start_btn, self.pause_btn, self.stop_btn):
            b.setMinimumHeight(42)
        self.start_btn.setObjectName("Primary")
        self.pause_btn.setObjectName("Secondary")
        self.stop_btn.setObjectName("Secondary")
        self.start_btn.clicked.connect(self.start_activity)
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.stop_btn.clicked.connect(self.stop_activity)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.pause_btn)
        controls.addWidget(self.stop_btn)
        current_layout.addLayout(controls)
        layout.addWidget(current_card)

        stats = QHBoxLayout()
        saved_card, saved_layout = self.make_card("SAVED ACTIVITIES")
        self.saved_count = QLabel("0")
        self.saved_count.setObjectName("StatNumber")
        saved_layout.addWidget(self.saved_count)
        saved_layout.addWidget(QLabel("Збережені шаблони"))
        rpc_card, rpc_layout = self.make_card("DISCORD RPC")
        self.rpc_stat = QLabel("Відключено")
        self.rpc_stat.setObjectName("StatNumber")
        rpc_layout.addWidget(self.rpc_stat)
        rpc_layout.addWidget(QLabel("Зв'язок із Discord"))
        stats.addWidget(saved_card)
        stats.addWidget(rpc_card)
        layout.addLayout(stats)

        actions = QHBoxLayout()
        choose_btn = QPushButton("▣  Выбрать сохранённую активность")
        choose_btn.setObjectName("Primary")
        choose_btn.clicked.connect(lambda: self.switch_page(1))
        self.home_connect_btn = QPushButton("●  Подключить Discord")
        self.home_connect_btn.setObjectName("Secondary")
        self.home_connect_btn.clicked.connect(self.connect_discord)
        actions.addWidget(choose_btn, 1)
        actions.addWidget(self.home_connect_btn, 1)
        layout.addLayout(actions)
        layout.addStretch()
        return page

    def create_activities_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(14)
        title = QLabel("Активности")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel("Создавай шаблоны, сохраняй и запускай их в один клик")
        subtitle.setObjectName("Muted")
        layout.addWidget(subtitle)

        editor_card, editor_layout = self.make_card("НОВАЯ / РЕДАКТИРУЕМАЯ АКТИВНОСТЬ")
        form = QFormLayout()
        self.activity_name = QLineEdit()
        self.activity_name.setPlaceholderText("Например, GTA 6")
        self.activity_desc = QLineEdit()
        self.activity_desc.setPlaceholderText("Например, прохожу сюжет")
        self.activity_hours = QSpinBox()
        self.activity_hours.setRange(0, 999)
        self.activity_minutes = QSpinBox()
        self.activity_minutes.setRange(0, 59)
        duration_row = QHBoxLayout()
        duration_row.addWidget(self.activity_hours)
        duration_row.addWidget(QLabel("ч"))
        duration_row.addWidget(self.activity_minutes)
        duration_row.addWidget(QLabel("мин"))
        duration_widget = QWidget()
        duration_widget.setLayout(duration_row)
        form.addRow("Название:", self.activity_name)
        form.addRow("Описание:", self.activity_desc)
        form.addRow("Начальное время:", duration_widget)
        editor_layout.addLayout(form)
        image_row = QHBoxLayout()
        self.activity_image_path = ""
        self.activity_image_url = ""
        self.activity_image_label = QLabel("Изображение не выбрано")
        choose_image = QPushButton("Выбрать изображение")
        choose_image.clicked.connect(self.choose_activity_image)
        image_row.addWidget(self.activity_image_label, 1)
        image_row.addWidget(choose_image)
        editor_layout.addLayout(image_row)
        editor_buttons = QHBoxLayout()
        save_btn = QPushButton("Сохранить активность")
        save_btn.setObjectName("Primary")
        clear_btn = QPushButton("Очистить форму")
        save_btn.clicked.connect(self.save_activity_from_form)
        clear_btn.clicked.connect(self.clear_activity_form)
        editor_buttons.addWidget(save_btn)
        editor_buttons.addWidget(clear_btn)
        editor_layout.addLayout(editor_buttons)
        layout.addWidget(editor_card)

        list_card, list_layout = self.make_card("СОХРАНЁННЫЕ")
        self.activity_list = QListWidget()
        self.activity_list.setMinimumHeight(170)
        list_layout.addWidget(self.activity_list)
        buttons = QHBoxLayout()
        load_btn = QPushButton("Загрузить / редактировать")
        run_saved_btn = QPushButton("Запустить выбранную")
        delete_btn = QPushButton("Удалить")
        run_saved_btn.setObjectName("Primary")
        load_btn.clicked.connect(self.load_selected_activity)
        run_saved_btn.clicked.connect(self.run_selected_activity)
        delete_btn.clicked.connect(self.delete_selected_activity)
        buttons.addWidget(load_btn)
        buttons.addWidget(run_saved_btn)
        buttons.addWidget(delete_btn)
        list_layout.addLayout(buttons)
        layout.addWidget(list_card, 1)
        return page

    def create_tracked_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        title = QLabel("Отслеживаемые приложения")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        card, card_layout = self.make_card("В РАЗРАБОТКЕ")
        note = QLabel("Автоматическое обнаружение запущенных приложений добавим позже. Сейчас CustomPresence управляет активностями вручную.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        card_layout.addWidget(note)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def create_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 26)
        title = QLabel("Настройки")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        card, card_layout = self.make_card("ПРИЛОЖЕНИЕ")
        form = QFormLayout()
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light"])
        self.theme_combo.setCurrentText(self.theme)
        self.theme_combo.currentTextChanged.connect(self.set_theme)
        self.app_id_field = QLineEdit(str(self.saved_app_id or APP_ID))
        self.app_id_field.setReadOnly(True)
        form.addRow("Тема:", self.theme_combo)
        form.addRow("Discord Application ID:", self.app_id_field)
        card_layout.addLayout(form)
        save_id_btn = QPushButton("Использовать встроенный Application ID")
        save_id_btn.setObjectName("Primary")
        save_id_btn.clicked.connect(self.use_default_app_id)
        card_layout.addWidget(save_id_btn)
        self.settings_connection_label = QLabel("Discord: проверка...")
        card_layout.addWidget(self.settings_connection_label)
        settings_connect_btn = QPushButton("Подключить / переподключить Discord")
        settings_connect_btn.clicked.connect(self.connect_discord)
        card_layout.addWidget(settings_connect_btn)
        disconnect_btn = QPushButton("Отключить Discord")
        disconnect_btn.clicked.connect(self.disconnect_discord)
        card_layout.addWidget(disconnect_btn)

        image_card, image_layout = self.make_card("IMAGE HOSTING")
        self.image_upload_checkbox = QCheckBox("Разрешить загрузку изображений")
        self.image_upload_checkbox.setChecked(self.image_upload_enabled)
        self.image_upload_checkbox.toggled.connect(self.toggle_image_upload)
        image_layout.addWidget(self.image_upload_checkbox)

        self.imgbb_key_field = QLineEdit(self.imgbb_api_key)
        self.imgbb_key_field.setEchoMode(QLineEdit.Password)
        self.imgbb_key_field.setPlaceholderText("Вставь личный API-ключ ImgBB")
        self.imgbb_key_field.setEnabled(self.image_upload_enabled)
        image_form = QFormLayout()
        api_key_row = QHBoxLayout()
        api_key_row.addWidget(self.imgbb_key_field, 1)
        get_key_btn = QPushButton("Получить API-ключ")
        get_key_btn.clicked.connect(self.open_imgbb_api_page)
        api_key_row.addWidget(get_key_btn)
        api_key_widget = QWidget()
        api_key_widget.setLayout(api_key_row)
        image_form.addRow("API Key:", api_key_widget)
        image_layout.addLayout(image_form)

        image_buttons = QHBoxLayout()
        test_key_btn = QPushButton("Проверить подключение")
        save_key_btn = QPushButton("Сохранить")
        save_key_btn.setObjectName("Primary")
        test_key_btn.clicked.connect(self.test_imgbb_connection)
        save_key_btn.clicked.connect(self.save_imgbb_settings)
        image_buttons.addWidget(test_key_btn)
        image_buttons.addWidget(save_key_btn)
        image_layout.addLayout(image_buttons)

        self.imgbb_status_label = QLabel()
        self.imgbb_status_label.setWordWrap(True)
        self.update_imgbb_status()
        image_layout.addWidget(self.imgbb_status_label)
        layout.addWidget(image_card)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def switch_page(self, index):
        self.pages.setCurrentIndex(index)
        navs = [self.nav_home, self.nav_activities, self.nav_tracked, self.nav_settings]
        for i, btn in enumerate(navs):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def choose_activity_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбрать изображение", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            if path != self.activity_image_path:
                self.activity_image_url = ""
            self.activity_image_path = path
            self.activity_image_label.setText(Path(path).name)

    def clear_activity_form(self):
        self.activity_name.clear()
        self.activity_desc.clear()
        self.activity_hours.setValue(0)
        self.activity_minutes.setValue(0)
        self.activity_image_path = ""
        self.activity_image_url = ""
        self.activity_image_label.setText("Изображение не выбрано")
        self.activity_list.clearSelection()

    def save_activity_from_form(self):
        name = self.activity_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Не указано название", "Введи название активности.")
            return

        image_path = self.activity_image_path
        image_url = self.activity_image_url
        if image_path and not image_path.startswith(("http://", "https://")) and not image_url:
            if not self.image_upload_enabled:
                QMessageBox.warning(
                    self,
                    "Загрузка отключена",
                    "Загрузка изображений отключена в настройках."
                )
                return
            try:
                image_url = upload_image(image_path, self.imgbb_api_key)
            except (FileNotFoundError, OSError, RuntimeError) as exc:
                QMessageBox.warning(self, "Ошибка загрузки изображения", str(exc))
                return

        self.activity_image_url = image_url
        new_activity = {
            "name": name,
            "description": self.activity_desc.text().strip(),
            "hours": self.activity_hours.value(),
            "minutes": self.activity_minutes.value(),
            "image": image_path,
            "image_url": image_url
        }

        selected = self.activity_list.currentRow()
        updated_activities = list(self.activities)
        if selected >= 0 and getattr(self, "editing_activity", False):
            updated_activities[selected] = new_activity
        else:
            updated_activities.append(new_activity)

        if not save_activities(updated_activities):
            return

        self.activities = updated_activities
        self.editing_activity = False
        self.refresh_activity_list()
        self.clear_activity_form()
        self.update_dashboard()
        QMessageBox.information(self, "Сохранено", "Активность сохранена.")

    def refresh_activity_list(self):
        if not hasattr(self, "activity_list"):
            return
        self.activity_list.clear()
        for activity in self.activities:
            dur = f'{int(activity.get("hours", 0)):02d}:{int(activity.get("minutes", 0)):02d}'
            item = QListWidgetItem(f'{activity.get("name", "Без названия")}  ·  {dur}')
            item.setData(Qt.UserRole, activity)
            self.activity_list.addItem(item)

    def selected_activity(self):
        item = self.activity_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def load_selected_activity(self):
        activity = self.selected_activity()
        if not activity:
            QMessageBox.information(self, "Выбери активность", "Сначала выбери сохранённую активность в списке.")
            return
        self.activity_name.setText(activity.get("name", ""))
        self.activity_desc.setText(activity.get("description", ""))
        self.activity_hours.setValue(int(activity.get("hours", 0)))
        self.activity_minutes.setValue(int(activity.get("minutes", 0)))
        self.activity_image_path = activity.get("image", "")
        self.activity_image_url = activity.get("image_url", "")
        self.activity_image_label.setText(Path(self.activity_image_path).name if self.activity_image_path else "Изображение не выбрано")
        self.editing_activity = True

    def run_selected_activity(self):
        activity = self.selected_activity()
        if not activity:
            QMessageBox.information(self, "Выбери активность", "Выбери активность из списка.")
            return
        self.current_activity = dict(activity)
        self.elapsed_before_run = int(activity.get("hours", 0)) * 3600 + int(activity.get("minutes", 0)) * 60
        self.run_started_at = time.monotonic()
        self.paused = False
        self.timer.start()
        self.send_presence()
        self.switch_page(0)
        self.update_dashboard()

    def delete_selected_activity(self):
        row = self.activity_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "Выбери активность", "Сначала выбери сохранённую активность в списке.")
            return

        activity = self.activities[row]
        name = activity.get("name", "Без названия")
        answer = QMessageBox.question(
            self,
            "Удалить активность",
            f"Удалить активность «{name}»?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        updated_activities = list(self.activities)
        updated_activities.pop(row)
        if not save_activities(updated_activities):
            return

        self.activities = updated_activities
        self.editing_activity = False
        self.refresh_activity_list()
        self.clear_activity_form()
        self.update_dashboard()

    def start_activity(self):
        if not self.current_activity:
            QMessageBox.information(self, "Нет активности", "Сначала выбери или создай активность на странице «Активности».")
            self.switch_page(1)
            return
        if self.paused:
            # Resume from the frozen elapsed value.
            self.run_started_at = time.monotonic()
            self.paused = False
            self.timer.start()
            self.send_presence()
        else:
            # Start/restart: reset to the activity's configured starting duration.
            self.elapsed_before_run = int(self.current_activity.get("hours", 0)) * 3600 + int(self.current_activity.get("minutes", 0)) * 60
            self.run_started_at = time.monotonic()
            self.timer.start()
            self.send_presence()
        self.update_dashboard()

    def toggle_pause(self):
        if not self.current_activity or self.run_started_at is None:
            return
        if self.paused:
            self.run_started_at = time.monotonic()
            self.paused = False
            self.timer.start()
            self.send_presence()
        else:
            self.elapsed_before_run = self.get_elapsed()
            self.run_started_at = None
            self.paused = True
            self.timer.stop()
            self.send_presence(paused=True)
        self.update_dashboard()

    def stop_activity(self):
        self.timer.stop()
        self.current_activity = None
        self.elapsed_before_run = 0
        self.run_started_at = None
        self.paused = False
        self.clear_presence()
        self.update_dashboard()

    def get_elapsed(self):
        if self.run_started_at is None:
            return max(0, int(self.elapsed_before_run))
        return max(0, int(self.elapsed_before_run + (time.monotonic() - self.run_started_at)))

    def format_time(self, seconds):
        seconds = max(0, int(seconds))
        hours, rem = divmod(seconds, 3600)
        minutes, seconds = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def update_clock(self):
        if self.current_activity and self.run_started_at is not None and not self.paused:
            # Update the local UI once per second. Discord's own timestamp counts up
            # automatically, so RPC updates are only sent on start/pause/resume/switch.
            self.update_dashboard()

    def update_dashboard(self):
        if not hasattr(self, "time_display"):
            return
        self.saved_count.setText(str(len(self.activities)))
        if self.current_activity:
            self.current_name.setText(self.current_activity.get("name", "Активность"))
            self.current_desc.setText(self.current_activity.get("description", ""))
            image_path = self.current_activity.get("image", "")
            pix = QPixmap(image_path) if image_path and Path(image_path).exists() else QPixmap()
            if not pix.isNull():
                self.current_image.setPixmap(pix.scaled(84, 84, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.current_image.setText("")
            else:
                self.current_image.setPixmap(QPixmap())
                self.current_image.setText("◇")
            self.time_display.setText(self.format_time(self.get_elapsed()))
            if self.paused:
                self.run_status.setText("● Активность на паузе")
            elif self.run_started_at is not None:
                self.run_status.setText(f'● Активность запущена: {self.current_activity.get("name", "")}')
            else:
                self.run_status.setText("● Активность готова к запуску")
        else:
            self.current_name.setText("Активность не запущена")
            self.current_desc.setText("Создай активность на странице «Активности»")
            self.current_image.setPixmap(QPixmap())
            self.current_image.setText("◇")
            self.time_display.setText("00:00:00")
            self.run_status.setText("● Активность не запущена")

        running = bool(self.current_activity and self.run_started_at is not None and not self.paused)
        paused = bool(self.current_activity and self.paused)
        ready = bool(self.current_activity and self.run_started_at is None and not self.paused)
        self.start_btn.setText("↻  Перезапустить" if running else ("▶  Продолжить" if paused else "▶  Запустить"))
        self.start_btn.setEnabled(bool(self.current_activity))
        self.pause_btn.setEnabled(running or paused)
        self.pause_btn.setText("Ⅱ  Пауза" if running else "▶  Продолжить")
        self.stop_btn.setEnabled(bool(self.current_activity))
        self.rpc_stat.setText("Подключён" if self.connected else "Не подключён")
        self.home_connect_btn.setText("●  Discord подключён" if self.connected else "●  Подключить Discord")

    def connect_discord(self):
        if discord_bridge is None:
            QMessageBox.warning(
                self,
                "Discord SDK",
                f"Не удалось загрузить библиотеку:\n\n{DISCORD_BRIDGE_ERROR}"
            )
            self.set_connection_status(False, "Ошибка загрузки SDK")
            return

        if self.connected:
            self.update_dashboard()
            return

        try:
            try:
                application_id = int(str(self.saved_app_id or APP_ID))
            except (TypeError, ValueError):
                application_id = int(APP_ID)

            if not discord_bridge.discord_start(application_id):
                raise RuntimeError("Не удалось запустить Discord SDK")

            self.rpc = discord_bridge
            self.connected = True
            self.set_connection_status(True, "Discord SDK запущен")

            if self.current_activity:
                if self.run_started_at is not None and not self.paused:
                    self.send_presence()
                elif self.paused:
                    self.send_presence(paused=True)

        except Exception as exc:
            self.rpc = None
            self.connected = False
            self.set_connection_status(False, f"Ошибка: {exc}")

            QMessageBox.warning(
                self,
                "Discord SDK",
                f"Не удалось запустить SDK:\n\n{exc}"
            )

    def set_connection_status(self, connected, text):
        if hasattr(self, "sidebar_status"):
            self.sidebar_status.setText(("●  " if connected else "●  ") + text)
        if hasattr(self, "top_status"):
            self.top_status.setText("● Discord подключён" if connected else "● Discord не подключён")
        if hasattr(self, "settings_connection_label"):
            self.settings_connection_label.setText(text)
        if hasattr(self, "rpc_stat"):
            self.rpc_stat.setText("Подключён" if connected else "Не подключён")
        if hasattr(self, "home_connect_btn"):
            self.home_connect_btn.setText("●  Discord подключён" if connected else "●  Подключить Discord")
        self.update_dashboard()

    def send_presence(self, paused=False):
        if not self.connected or not self.current_activity:
            return

        try:
            name = self.current_activity.get("name", "CustomPresence")
            description = self.current_activity.get("description", "")

            elapsed = self.get_elapsed()

            if paused:
                start_time = 0
                state = description or "На паузе"
            else:
                start_time = int((time.time() - elapsed) * 1000)
                state = description or "CustomPresence"

            state = state.strip()
            if len(state) < 2:
                state = "CustomPresence"

            image_url = self.current_activity.get("image_url", "")
            if not isinstance(image_url, str):
                image_url = ""
            if not image_url:
                image = self.current_activity.get("image", "")
                if isinstance(image, str) and image.startswith(("http://", "https://")):
                    image_url = image

            image_url = image_url.encode("utf-8")

            result = discord_bridge.discord_update(
                name[:128].encode("utf-8"),
                state[:128].encode("utf-8"),
                image_url,
                start_time
            )

            if not result:
                raise RuntimeError("SDK не принял активность")

            self.last_rpc_payload = {
                "name": name,
                "description": state,
                "paused": paused
            }

        except Exception as exc:
            # A failed update must not disable an otherwise working SDK session.
            # Retry will happen on the next start/pause/resume action.
            self.set_connection_status(True, f"Ошибка Discord: {exc}")

    def clear_presence(self):
        if self.connected and discord_bridge:
            try:
                discord_bridge.discord_clear()
            except Exception:
                pass

    def disconnect_discord(self):
        if discord_bridge:
            try:
                discord_bridge.discord_stop()
            except Exception:
                pass

        self.rpc = None
        self.connected = False
        self.set_connection_status(False, "Discord отключён")

    def closeEvent(self, event):
        if discord_bridge:
            try:
                discord_bridge.discord_clear()
                discord_bridge.discord_stop()
            except Exception:
                pass
        event.accept()

    def use_default_app_id(self):
        self.saved_app_id = APP_ID
        self.app_id_field.setText(APP_ID)
        self.settings.setValue("application_id", APP_ID)
        QMessageBox.information(self, "Application ID", "Используется встроенный ID CustomPresence.")

    def toggle_image_upload(self, enabled):
        self.image_upload_enabled = enabled
        self.settings.setValue("image_upload_enabled", enabled)
        self.imgbb_key_field.setEnabled(enabled)
        self.update_imgbb_status()

    def save_imgbb_settings(self):
        api_key = self.imgbb_key_field.text().strip()
        self.imgbb_api_key = api_key
        if api_key:
            self.settings.setValue("imgbb_api_key", api_key)
        else:
            self.settings.remove("imgbb_api_key")
        self.settings.setValue("image_upload_enabled", self.image_upload_enabled)
        self.update_imgbb_status()
        QMessageBox.information(self, "Настройки ImgBB", "Настройки сохранены.")

    def open_imgbb_api_page(self):
        QDesktopServices.openUrl(QUrl("https://api.imgbb.com/"))

    def update_imgbb_status(self):
        if not self.image_upload_enabled:
            self.imgbb_status_label.setText("Статус: загрузка изображений отключена")
        elif not self.imgbb_api_key:
            self.imgbb_status_label.setText("Статус: API-ключ не указан")
        else:
            self.imgbb_status_label.setText("Статус: ключ сохранён")

    def test_imgbb_connection(self):
        api_key = self.imgbb_key_field.text().strip()
        if not self.image_upload_enabled:
            QMessageBox.warning(self, "ImgBB", "Сначала включи загрузку изображений.")
            return
        if not api_key:
            self.imgbb_status_label.setText("Статус: API-ключ не указан")
            QMessageBox.warning(self, "ImgBB", "Укажи API-ключ перед проверкой.")
            return

        try:
            response = requests.post(
                IMGBB_UPLOAD_URL,
                params={"key": api_key},
                data={"image": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="},
                timeout=30,
            )
            if response.ok:
                result = response.json()
                if isinstance(result, dict) and result.get("success") is True:
                    self.imgbb_status_label.setText("Статус: подключение успешно")
                    QMessageBox.information(self, "ImgBB", "Подключение успешно.")
                    return
            self.imgbb_status_label.setText("Статус: ключ отклонён или сервис недоступен")
            QMessageBox.warning(self, "ImgBB", "Не удалось подтвердить ключ ImgBB.")
        except (requests.RequestException, ValueError):
            self.imgbb_status_label.setText("Статус: ошибка подключения")
            QMessageBox.warning(self, "ImgBB", "Не удалось связаться с сервисом ImgBB.")

    def set_theme(self, theme):
        self.theme = theme
        self.settings.setValue("theme", theme)
        self.apply_theme()

    def apply_theme(self):
        dark = self.theme == "Dark"
        if dark:
            bg, card, sidebar, text, muted, border = "#171923", "#222637", "#191c29", "#f0f1f7", "#a1a6bd", "#343a50"
            input_bg = "#1b2030"
        else:
            bg, card, sidebar, text, muted, border = "#f2f4fa", "#ffffff", "#ffffff", "#20243b", "#6c7390", "#dfe3f0"
            input_bg = "#ffffff"
        self.setStyleSheet(f"""
            QWidget {{ background:{bg}; color:{text}; font-family:'Ubuntu','Noto Sans',sans-serif; font-size:10pt; }}
            QWidget#Sidebar {{ background:{sidebar}; border-right:1px solid {border}; }}
            QLabel#BrandIcon {{ background:#6754e8; color:white; border-radius:12px; font-weight:bold; font-size:16pt; }}
            QLabel#BrandTitle {{ font-weight:700; font-size:12pt; }}
            QLabel#BrandSub, QLabel#SectionLabel, QLabel#CardTitle {{ color:{muted}; font-size:8pt; letter-spacing:1px; }}
            QLabel#SectionLabel {{ margin-top:6px; }}
            QLabel#PageTitle {{ font-size:23pt; font-weight:700; }}
            QLabel#HeroTitle {{ font-size:18pt; font-weight:700; }}
            QLabel#Muted {{ color:{muted}; }}
            QLabel#TimeDisplay {{ color:#6855ec; font-size:27pt; font-weight:700; }}
            QLabel#StatNumber {{ color:#6855ec; font-size:21pt; font-weight:700; }}
            QLabel#Pill {{ background:{card}; border:1px solid {border}; border-radius:16px; padding:8px 14px; color:{muted}; }}
            QLabel#StatusBox {{ background:{card}; border:1px solid {border}; border-radius:12px; padding:12px; color:{muted}; }}
            QLabel#ImagePreview {{ background:{input_bg}; border:1px solid {border}; border-radius:15px; color:#6855ec; font-size:25pt; }}
            QFrame#Card {{ background:{card}; border:1px solid {border}; border-radius:17px; }}
            QPushButton {{ background:{card}; border:1px solid {border}; border-radius:10px; padding:10px 12px; font-weight:600; }}
            QPushButton:hover {{ border-color:#6855ec; }}
            QPushButton:disabled {{ color:{muted}; }}
            QPushButton#Primary {{ background:#6855ec; color:white; border:0; }}
            QPushButton#Primary:hover {{ background:#7968f2; }}
            QPushButton#Secondary {{ background:{input_bg}; }}
            QPushButton#NavButton {{ background:transparent; border:0; text-align:left; color:{muted}; }}
            QPushButton#NavButton[active="true"] {{ background:#e8e4ff; color:#6855ec; }}
            QLineEdit, QTextEdit, QSpinBox, QComboBox, QListWidget {{ background:{input_bg}; border:1px solid {border}; border-radius:8px; padding:8px; }}
            QListWidget::item {{ padding:8px; }}
            QListWidget::item:selected {{ background:#6855ec; color:white; border-radius:6px; }}
            QScrollBar:vertical {{ width:8px; background:transparent; }}
        """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = CustomPresenceWindow()
    window.show()
    sys.exit(app.exec())

import sys
import os
import random
import datetime
import math
import time
import json
import psutil
import zipfile
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QMenu, 
                             QMessageBox, QSystemTrayIcon, QInputDialog, QDialog, QLineEdit, QCheckBox, QPushButton, QFormLayout, QVBoxLayout, QHBoxLayout)
from PyQt6.QtCore import Qt, QPoint, QTimer, QSize, QRect, QPointF, QRectF, QThread, pyqtSignal, QEvent
from PyQt6.QtGui import (QPixmap, QPainter, QColor, QFont, QAction, 
                         QDragEnterEvent, QDropEvent, QPen, QBrush, QPolygon, QRegion, QIcon, QPainterPath, QCursor)
from send2trash import send2trash

from pet_core import Pet, PetState, FishingSystem
from ai_client import AIClient
import config

class AIRequestThread(QThread):
    result_ready = pyqtSignal(str)
    finished_no_result = pyqtSignal()

    def __init__(self, ai_client: AIClient, state: str, hunger: float, happiness: float, energy: float):
        super().__init__()
        self._ai_client = ai_client
        self._state = state
        self._hunger = hunger
        self._happiness = happiness
        self._energy = energy

    def run(self):
        text = self._ai_client.generate_dialogue(
            self._state,
            int(self._hunger),
            int(self._happiness),
            int(self._energy),
        )
        if text:
            self.result_ready.emit(text)
        else:
            self.finished_no_result.emit()

class AIBranchThread(QThread):
    result_ready = pyqtSignal(dict)
    finished_no_result = pyqtSignal()

    def __init__(self, ai_client: AIClient, persona: str, state: str, hunger: float, happiness: float, energy: float, favor: float, history_messages):
        super().__init__()
        self._ai_client = ai_client
        self._persona = persona
        self._state = state
        self._hunger = hunger
        self._happiness = happiness
        self._energy = energy
        self._favor = favor
        self._history_messages = history_messages

    def run(self):
        data = self._ai_client.generate_branch_dialogue(
            self._persona,
            self._state,
            self._hunger,
            self._happiness,
            self._energy,
            self._favor,
            self._history_messages,
        )
        if data:
            self.result_ready.emit(data)
        else:
            self.finished_no_result.emit()

class AIEffectThread(QThread):
    result_ready = pyqtSignal(dict)
    finished_no_result = pyqtSignal()

    def __init__(self, ai_client: AIClient, persona: str, state: str, hunger: float, happiness: float, energy: float, favor: float, pet_say: str, user_reply: str):
        super().__init__()
        self._ai_client = ai_client
        self._persona = persona
        self._state = state
        self._hunger = hunger
        self._happiness = happiness
        self._energy = energy
        self._favor = favor
        self._pet_say = pet_say
        self._user_reply = user_reply

    def run(self):
        data = self._ai_client.evaluate_user_reply(
            self._persona,
            self._state,
            self._hunger,
            self._happiness,
            self._energy,
            self._favor,
            self._pet_say,
            self._user_reply,
        )
        if data:
            self.result_ready.emit(data)
        else:
            self.finished_no_result.emit()

class FishingPetUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.pet = Pet()
        self.fishing = FishingSystem()
        self.ai = AIClient()
        
        self.init_variables()
        self.init_ui()
        self.init_timers()
        if self.ai.enabled:
            self.schedule_next_ai_talk()
        self.setAcceptDrops(True)

    def init_variables(self):
        self.is_dragging = False
        self.drag_pos = QPoint()
        self.anim_frame = 0
        self.walk_dir = 1
        self.walk_steps = 0
        self.idle_timer = 0
        self.bubble_timer = 0
        self.caught_file = None
        self.is_locked = False
        self.is_modal_open = False
        self.last_interaction_ts = time.monotonic()
        self.face_mode = 0
        self.pet_name = getattr(config, "PET_NAME", "FishingPet")
        self.persona = getattr(config, "PET_PERSONA", "你是一只桌面宠物，说话简短可爱。")
        self.name_timer = 0
        self.drowsy_triggered = False
        self.play_check_timer = 0
        self.play_timer = 0
        self.virtual_apple_timer = 0
        self.invis_timer = 0
        self.is_invisible = False

        self.scale_timer = 0
        self.scale_factor = 1.0
        self.spin_timer = 0
        self.spin_total = 0
        self.stars_timer = 0
        self.rainbow_timer = 0
        self.rainbow_particles = []

        self.tickle_last_x = None
        self.tickle_last_ts = 0.0
        self.tickle_swaps = 0
        self.tickle_dir = 0
        self.tickle_cooldown = 0
        self.double_click_consumed = False
        self.drag_started = False
        self.drag_feedback_shown = False
        self.press_global = QPoint()

        self.drop_active = False
        self.drop_vy = 0.0
        self.drop_ground_y = 0
        self.impact_shake_timer = 0
        self.impact_shake_dir = 1
        self.last_goodbye_ts = 0.0
        
        # Asset tracking
        self.current_pet_img = config.DEFAULT_PET_IMAGE
        self.current_rod_img = config.DEFAULT_ROD_IMAGE

        os.makedirs(config.ASSETS_DIR, exist_ok=True)
        os.makedirs(config.PETS_DIR, exist_ok=True)
        os.makedirs(config.RODS_DIR, exist_ok=True)

        self.pet_state_path = getattr(config, "PET_STATE_FILE", os.path.join(config.ASSETS_DIR, "pet_state.json"))
        self.load_pet_state()
        
        # M3: Long press support
        self.press_timer = QTimer(self)
        self.press_timer.setSingleShot(True)
        self.press_timer.timeout.connect(self.on_long_press)
        
        # S1: Shake detection
        self.last_pos = QPoint()
        self.shake_count = 0
        
        # F2: Hat effect
        self.hat_pixmap = None
        self.hat_timer = 0
        
        self.ai_request_in_flight = False
        self.ai_thread = None
        self.ai_random_timer = QTimer(self)
        self.ai_random_timer.setSingleShot(True)
        self.ai_random_timer.timeout.connect(self.start_ai_conversation)
        self.ai_convo_active = False
        self.ai_convo_history = []
        self.ai_convo_turns = 0
        self.ai_branch_thread = None
        self.ai_effect_thread = None
        self.ai_last_say = ""
        self.ai_next_user_choice = None
        self.ai_pending_user_reply = None

        self.auto_fishing_enabled = False
        self.fishing_auto_cast = False
        self.auto_fishing_timer = QTimer(self)
        self.auto_fishing_timer.setSingleShot(True)
        self.auto_fishing_timer.timeout.connect(self._auto_fishing_tick)
        
        # UI Scaling
        self.w = config.PET_WIDTH
        self.h = config.PET_HEIGHT + 250 

        # Initial Load
        self.load_assets()

    def load_assets(self):
        # Load Pet Image
        if os.path.exists(self.current_pet_img):
            self.pet_pixmap = QPixmap(self.current_pet_img).scaled(
                120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        else:
            self.pet_pixmap = QPixmap() # Empty

        # Load Rod Image
        if os.path.exists(self.current_rod_img):
            self.rod_pixmap = QPixmap(self.current_rod_img).scaled(
                80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        else:
            self.rod_pixmap = QPixmap()

    def load_pet_state(self):
        try:
            if not self.pet_state_path or not os.path.exists(self.pet_state_path):
                return
            with open(self.pet_state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.pet.import_state(data)
            ai_data = data.get("ai", {}) if isinstance(data, dict) else {}
            if isinstance(ai_data, dict):
                api_key = ai_data.get("api_key", None)
                api_url = ai_data.get("api_url", None)
                model = ai_data.get("model", None)
                enabled = ai_data.get("enabled", None)
                self.ai.configure(api_key=api_key, api_url=api_url, model=model, enabled=enabled)
        except Exception:
            return

    def save_pet_state(self):
        try:
            os.makedirs(os.path.dirname(self.pet_state_path), exist_ok=True)
            tmp_path = f"{self.pet_state_path}.tmp"
            data = self.pet.export_state()
            data["ai"] = {
                "enabled": bool(self.ai.enabled),
                "api_key": str(getattr(self.ai, "api_key", "") or ""),
                "api_url": str(getattr(self.ai, "api_url", "") or ""),
                "model": str(getattr(self.ai, "model", "") or ""),
            }
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            try:
                os.replace(tmp_path, self.pet_state_path)
            except Exception:
                with open(self.pet_state_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            return

    def init_ui(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # Rescue: Ensure initial position is safe
        screen = QApplication.primaryScreen().geometry()
        self.w = config.PET_WIDTH
        self.h = config.PET_HEIGHT + 250 
        self.setFixedSize(self.w, self.h)
        self.move(screen.width() - self.w - 100, screen.height() - self.h - 100)
        
        # Main Pet Label - moved down to 250
        self.pet_label = QLabel(self)
        self.pet_label.setGeometry(0, 250, config.PET_WIDTH, config.PET_HEIGHT)
        self.setMouseTracking(True)
        self.pet_label.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.pet_label.installEventFilter(self)
        
        # Bubble Label - Improved visibility and wrap
        self.bubble = QLabel(self)
        self.bubble.setWordWrap(True)
        self.bubble.setFixedWidth(self.w - 20)
        self.bubble.setStyleSheet("""
            background-color: white;
            border: 3px solid #000;
            border-radius: 12px;
            padding: 10px;
            font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            font-size: 14px;
            font-weight: 900;
            color: #000;
        """)
        self.bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bubble.hide()

        # System Tray Icon
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(QIcon(config.DEFAULT_PET_IMAGE))
        self.tray_icon.setContextMenu(self.create_menu())
        self.tray_icon.show()
        
        self.show()
        # Initial mask update
        QTimer.singleShot(500, self.update_mask)
        QTimer.singleShot(600, self.setFocus)

    def create_menu(self):
        menu = QMenu()
        menu.setStyleSheet("""
            QMenu { background-color: #ffffff; color: #000000; border: 2px solid #000000; font-family: "Microsoft YaHei"; font-size: 14px; }
            QMenu::item:selected { background-color: #0078d7; color: #ffffff; }
        """)

        shop_menu = menu.addMenu("商店 / 背包")
        shop_menu.addAction("打开商店", self.open_shop)
        shop_menu.addAction("打开背包", self.open_backpack)
        shop_menu.addAction("打开文件背包", self.open_file_bag)
        shop_menu.addAction("清空文件背包", self.clear_file_bag)
        shop_menu.addSeparator()
        a = shop_menu.addAction(f"当前积分: {int(self.pet.points)}")
        a.setEnabled(False)

        status_menu = menu.addMenu("状态")
        for text in [
            f"好感度: {int(self.pet.favor)}/100",
            f"饥饿值: {int(self.pet.hunger)}/100",
            f"快乐值: {int(self.pet.happiness)}/100",
            f"精力值: {int(self.pet.energy)}/100",
            f"积分: {int(self.pet.points)}",
        ]:
            a = status_menu.addAction(text)
            a.setEnabled(False)
        status_menu.addSeparator()
        status_menu.addAction("打开状态面板", self.show_status_panel)
        status_menu.addAction("打开统计面板", self.show_action_stats_panel)
        
        # Core Actions
        menu.addAction("开始钓鱼", self.start_fishing_action).setEnabled(not self.fishing.is_active)
        menu.addAction(f"自动钓鱼: {'开启' if self.auto_fishing_enabled else '关闭'}", self.toggle_auto_fishing)
        menu.addAction("取消固定" if self.is_locked else "固定位置", self.toggle_lock)
        menu.addAction("召唤桌宠", self.summon_pet)
        
        # AI Menu
        ai_menu = menu.addMenu("AI 互动")
        ai_status = "已开启" if self.ai.enabled else "已关闭"
        ai_toggle = ai_menu.addAction(f"AI 聊天: {ai_status}")
        ai_toggle.triggered.connect(self.toggle_ai)
        ai_menu.addAction("AI 设置", self.show_ai_settings)
        ai_menu.addAction("开始对话", self.start_ai_conversation).setEnabled(self.ai.enabled)
        ai_menu.addAction("设置个性", self.set_persona)

        # Assets Menu
        asset_menu = menu.addMenu("外观切换")
        
        # Pets submenu
        pets_menu = asset_menu.addMenu("更换桌宠")
        pet_files = [f for f in os.listdir(config.PETS_DIR) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
        pets_menu.addAction("默认桌宠", lambda: self.switch_pet(config.DEFAULT_PET_IMAGE))
        for f in pet_files:
            full_path = os.path.join(config.PETS_DIR, f)
            pets_menu.addAction(f, lambda p=full_path: self.switch_pet(p))

        # Rods submenu
        rods_menu = asset_menu.addMenu("更换鱼竿")
        rod_files = [f for f in os.listdir(config.RODS_DIR) if f.lower().endswith(('.png', '.jpg', '.jpeg'))]
        rods_menu.addAction("默认鱼竿", lambda: self.switch_rod(config.DEFAULT_ROD_IMAGE))
        for f in rod_files:
            full_path = os.path.join(config.RODS_DIR, f)
            rods_menu.addAction(f, lambda p=full_path: self.switch_rod(p))

        menu.addSeparator()
        menu.addAction("退出程序", QApplication.instance().quit)
        return menu

    def toggle_ai(self):
        api_key = str(getattr(self.ai, "api_key", "") or "").strip()
        if not api_key or api_key == "YOUR_DEEPSEEK_API_KEY":
            QMessageBox.warning(self, "API Key 缺失", "请在右键菜单的“AI 互动 → AI 设置”里填入 API Key 后再开启 AI。")
            return
        self.ai.configure(enabled=not bool(self.ai.enabled))
        self.save_pet_state()
        self.say(f"AI 对话已{'开启' if self.ai.enabled else '关闭'}")
        if self.ai.enabled:
            self.schedule_next_ai_talk()
        else:
            self.ai_random_timer.stop()

    def schedule_next_ai_talk(self):
        if not self.ai.enabled:
            return
        delay_ms = random.randint(60_000, 180_000)
        self.ai_random_timer.start(delay_ms)

    def set_persona(self):
        self.is_modal_open = True
        try:
            text, ok = QInputDialog.getMultiLineText(self, "桌宠个性", "输入桌宠人设/个性：", self.persona)
        finally:
            self.is_modal_open = False
        if ok and text.strip():
            self.persona = text.strip()
            self.say("个性更新啦！", 30)

    def build_ai_state_summary(self):
        def _clamp_int(v, lo=0, hi=100):
            try:
                n = int(float(v))
            except Exception:
                n = 0
            return max(lo, min(hi, n))

        def _truncate(s, limit=420):
            s = str(s or "").strip()
            if len(s) <= limit:
                return s
            return s[: max(0, limit - 1)] + "…"

        def _pick_top_items(inv, limit=3):
            if not isinstance(inv, dict):
                return []
            items = []
            for k, v in inv.items():
                key = str(k).strip()
                try:
                    cnt = int(v)
                except Exception:
                    cnt = 0
                if key and cnt > 0:
                    items.append((cnt, key))
            items.sort(reverse=True)
            return [f"{name}x{cnt}" for cnt, name in items[:limit]]

        def _pick_action_counts(ac):
            if not isinstance(ac, dict):
                return []
            keys = [
                "pat",
                "fishing_cast",
                "fish_catch_file",
                "fish_catch_virtual",
                "fish_catch_process",
                "shop_buy",
                "item_use",
            ]
            out = []
            for k in keys:
                try:
                    v = int(ac.get(k, 0))
                except Exception:
                    v = 0
                if v:
                    out.append(f"{k}={v}")
            return out[:6]

        hunger = _clamp_int(getattr(self.pet, "hunger", 0))
        happiness = _clamp_int(getattr(self.pet, "happiness", 0))
        energy = _clamp_int(getattr(self.pet, "energy", 0))
        favor = _clamp_int(getattr(self.pet, "favor", 0))
        points = 0
        try:
            points = int(getattr(self.pet, "points", 0))
        except Exception:
            points = 0

        state = getattr(getattr(self.pet, "state", None), "value", None) or str(getattr(self.pet, "state", "idle"))
        mood = "平静"
        if happiness >= 85:
            mood = "超开心"
        elif happiness >= 65:
            mood = "开心"
        elif happiness <= 15:
            mood = "委屈"
        elif happiness <= 30:
            mood = "有点难过"

        hungry_desc = "不饿"
        if hunger >= 85:
            hungry_desc = "饿到发抖"
        elif hunger >= 65:
            hungry_desc = "有点饿"
        elif hunger <= 10:
            hungry_desc = "吃撑了"
        elif hunger <= 25:
            hungry_desc = "刚吃饱"

        tired_desc = "精神"
        if energy <= 15:
            tired_desc = "快没电了"
        elif energy <= 35:
            tired_desc = "有点困"
        elif energy >= 85:
            tired_desc = "元气满满"

        fishing_active = bool(getattr(getattr(self, "fishing", None), "is_active", False))
        fishing_hooked = bool(getattr(getattr(self, "fishing", None), "is_hooked", False))
        has_bait = bool(getattr(getattr(self, "fishing", None), "has_bait", None))
        auto_fishing = bool(getattr(self, "auto_fishing_enabled", False))

        inv = getattr(self.pet, "inventory", {})
        inv_total = 0
        if isinstance(inv, dict):
            for v in inv.values():
                try:
                    inv_total += max(0, int(v))
                except Exception:
                    pass
        inv_top = _pick_top_items(inv, 3)

        file_bag_count = 0
        fb = getattr(self.pet, "file_bag", [])
        if isinstance(fb, list):
            file_bag_count = len([x for x in fb if str(x).strip()])

        ac = getattr(self.pet, "action_counts", {})
        ac_top = _pick_action_counts(ac)

        hour = time.localtime().tm_hour
        flags = []
        if bool(getattr(self, "is_locked", False)):
            flags.append("已固定")
        if bool(getattr(self, "is_invisible", False)):
            flags.append("隐身中")
        if bool(getattr(self.pet, "is_overfed", False)):
            flags.append("过饱")
        if fishing_active:
            flags.append("钓鱼中")
        if auto_fishing:
            flags.append("自动钓鱼")
        if fishing_hooked:
            flags.append("上钩了")
        if has_bait:
            flags.append("有鱼饵")

        parts = [
            f"状态={state}",
            f"心情={mood}",
            f"饥饿感觉={hungry_desc}",
            f"精神状态={tired_desc}",
            f"好感={favor}/100",
            f"积分={points}",
            f"背包={inv_total}件",
            f"文件背包={file_bag_count}个",
            f"时间={hour}点",
        ]
        if inv_top:
            parts.append("背包要点=" + "、".join(inv_top))
        if ac_top:
            parts.append("近期动作=" + "、".join(ac_top))
        if flags:
            parts.append("附加状态=" + "、".join(flags))
        return _truncate("；".join(parts), 520)

    def start_ai_conversation(self):
        if not self.ai.enabled:
            return
        if self.ai_request_in_flight or self.ai_convo_active or self.is_modal_open:
            self.schedule_next_ai_talk()
            return
        self.ai_convo_active = True
        self.ai_convo_history = []
        self.ai_convo_turns = 0
        self.request_ai_conversation_step(user_choice=None)

    def request_ai_conversation_step(self, user_choice):
        if not self.ai.enabled or not self.ai_convo_active:
            return
        if self.ai_request_in_flight:
            return
        if user_choice:
            uc = str(user_choice).strip()
            if uc.startswith("+ ") or uc.startswith("- "):
                uc = uc[2:].strip()
            self.ai_convo_history.append({"role": "user", "content": uc})
        self.ai_convo_turns += 1
        if self.ai_convo_turns > 8:
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return

        self.ai_request_in_flight = True
        self.ai_branch_thread = AIBranchThread(
            self.ai,
            self.persona,
            self.build_ai_state_summary(),
            self.pet.hunger,
            self.pet.happiness,
            self.pet.energy,
            self.pet.favor,
            list(self.ai_convo_history),
        )
        self.ai_branch_thread.result_ready.connect(self.on_ai_branch)
        self.ai_branch_thread.finished_no_result.connect(self.on_ai_branch_fail)
        self.ai_branch_thread.finished.connect(self.on_ai_branch_finished)
        self.ai_branch_thread.start()

    def on_ai_branch(self, data):
        say = data.get("say", "")
        options = data.get("options", [])
        end = bool(data.get("end", False))
        self.ai_convo_history.append({"role": "assistant", "content": say})
        self.ai_last_say = str(say)
        self.say(say, 80)

        self.is_modal_open = True
        try:
            box = QMessageBox(self)
            box.setWindowTitle("桌宠对话")
            box.setText(say)
            btn1 = None
            btn2 = None
            if isinstance(options, list) and len(options) >= 2:
                btn1 = box.addButton(str(options[0]), QMessageBox.ButtonRole.ActionRole)
                btn2 = box.addButton(str(options[1]), QMessageBox.ButtonRole.ActionRole)
            btn_custom = box.addButton("自定义回答…", QMessageBox.ButtonRole.ActionRole)
            btn_end = box.addButton("结束对话", QMessageBox.ButtonRole.ActionRole)
            box.setStandardButtons(QMessageBox.StandardButton.Cancel)
            box.exec()
            clicked = box.clickedButton()
        finally:
            self.is_modal_open = False

        if clicked is None or box.standardButton(clicked) == QMessageBox.StandardButton.Cancel:
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return

        if clicked == btn_custom:
            self.is_modal_open = True
            try:
                text, ok = QInputDialog.getMultiLineText(self, "自定义回答", "输入你的回答：", "")
            finally:
                self.is_modal_open = False
            if not ok or not text.strip():
                self.ai_convo_active = False
                self.schedule_next_ai_talk()
                return
            self.start_ai_effect_evaluation(text.strip()[:200])
            return

        if clicked == btn_end:
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return

        if not btn1 or not btn2:
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return

        choice = btn1.text() if clicked == btn1 else btn2.text()
        if choice == "结束对话":
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return
        self.start_ai_effect_evaluation(choice)

    def on_ai_branch_fail(self):
        self.say("AI 暂时想不出选项，你来回复吧", 40)
        self.is_modal_open = True
        try:
            text, ok = QInputDialog.getMultiLineText(self, "自定义回答", "输入你的回答：", "")
        finally:
            self.is_modal_open = False
        if not ok or not text.strip():
            self.ai_convo_active = False
            self.schedule_next_ai_talk()
            return
        self.ai_pending_user_reply = text.strip()[:200]

    def on_ai_branch_finished(self):
        self.ai_request_in_flight = False
        self.ai_branch_thread = None
        pending = getattr(self, "ai_pending_user_reply", None)
        self.ai_pending_user_reply = None
        if pending and self.ai_convo_active:
            if not self.ai_last_say:
                self.ai_last_say = "…"
            self.start_ai_effect_evaluation(pending)

    def apply_branch_choice_effect(self, choice_text):
        c = str(choice_text).strip()
        if c.startswith("+ "):
            self.pet.favor = min(100, self.pet.favor + 5)
            self.pet.happiness = min(100, self.pet.happiness + 2)
        elif c.startswith("- "):
            self.pet.favor = max(0, self.pet.favor - 5)
            self.pet.happiness = max(0, self.pet.happiness - 2)

    def apply_effects(self, effects):
        if not isinstance(effects, dict):
            return

        def _int_delta(v):
            try:
                return int(v)
            except Exception:
                return 0

        favor_d = _int_delta(effects.get("favor", 0))
        hunger_d = _int_delta(effects.get("hunger", 0))
        happy_d = _int_delta(effects.get("happiness", 0))
        energy_d = _int_delta(effects.get("energy", 0))

        self.pet.favor = max(0, min(100, self.pet.favor + favor_d))
        self.pet.hunger = max(0, min(100, self.pet.hunger + hunger_d))
        self.pet.happiness = max(0, min(100, self.pet.happiness + happy_d))
        self.pet.energy = max(0, min(100, self.pet.energy + energy_d))

    def start_ai_effect_evaluation(self, user_reply):
        if not self.ai.enabled or not self.ai_convo_active:
            return
        if self.ai_request_in_flight:
            return
        self.ai_next_user_choice = str(user_reply).strip()
        self.ai_request_in_flight = True
        self.ai_effect_thread = AIEffectThread(
            self.ai,
            self.persona,
            self.build_ai_state_summary(),
            self.pet.hunger,
            self.pet.happiness,
            self.pet.energy,
            self.pet.favor,
            self.ai_last_say,
            self.ai_next_user_choice,
        )
        self.ai_effect_thread.result_ready.connect(self.on_ai_effect)
        self.ai_effect_thread.finished_no_result.connect(self.on_ai_effect_fail)
        self.ai_effect_thread.finished.connect(self.on_ai_effect_finished)
        self.ai_effect_thread.start()

    def on_ai_effect(self, data):
        pet_reply = str(data.get("pet_reply", "")).strip()
        effects = data.get("effects", {})
        self.apply_effects(effects)
        if pet_reply:
            self.say(pet_reply, 60)

    def on_ai_effect_fail(self):
        self.say("我没看懂…", 25)

    def on_ai_effect_finished(self):
        self.ai_request_in_flight = False
        self.ai_effect_thread = None
        next_choice = getattr(self, "ai_next_user_choice", None)
        self.ai_next_user_choice = None
        if next_choice and self.ai_convo_active:
            self.request_ai_conversation_step(next_choice)

    def switch_pet(self, path):
        self.current_pet_img = path
        self.load_assets()
        self.say("换身衣服，精神抖擞！")

    def switch_rod(self, path):
        self.current_rod_img = path
        self.load_assets()
        self.say("这根杆子看起来能钓大鱼！")

    def summon_pet(self):
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.width() - self.w - 100, screen.height() - self.h - 100)
        self.show()
        self.raise_()
        self.activateWindow()
        self.is_locked = True
        self.pet.change_state(PetState.IDLE)
        self.say("我回来啦！")

    def toggle_lock(self):
        self.is_locked = not self.is_locked
        status = "已固定位置" if self.is_locked else "已恢复自由行动"
        self.say(status)
        if self.is_locked:
            self.pet.change_state(PetState.IDLE)

    def show_status_panel(self):
        self.is_modal_open = True
        try:
            box = QMessageBox(self)
            box.setWindowTitle("桌宠状态")
            box.setText(
                "\n".join(
                    [
                        f"好感度: {int(self.pet.favor)}/100",
                        f"饥饿值: {int(self.pet.hunger)}/100",
                        f"快乐值: {int(self.pet.happiness)}/100",
                        f"精力值: {int(self.pet.energy)}/100",
                        f"积分: {int(self.pet.points)}",
                    ]
                )
            )
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()
        finally:
            self.is_modal_open = False

    def show_ai_settings(self):
        self.is_modal_open = True
        try:
            dlg = QDialog(self)
            dlg.setWindowTitle("AI 设置")
            layout = QVBoxLayout(dlg)

            status_text = "已开启" if bool(getattr(self.ai, "enabled", False)) else "已关闭"
            status = QLabel(f"AI 状态: {status_text}")
            layout.addWidget(status)

            form = QFormLayout()

            key_edit = QLineEdit()
            key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            key_edit.setText(str(getattr(self.ai, "api_key", "") or ""))

            show_key_btn = QPushButton("显示")
            def _toggle_key():
                if key_edit.echoMode() == QLineEdit.EchoMode.Password:
                    key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
                    show_key_btn.setText("隐藏")
                else:
                    key_edit.setEchoMode(QLineEdit.EchoMode.Password)
                    show_key_btn.setText("显示")
            show_key_btn.clicked.connect(_toggle_key)

            key_row = QHBoxLayout()
            key_row.addWidget(key_edit)
            key_row.addWidget(show_key_btn)

            url_edit = QLineEdit()
            url_edit.setText(str(getattr(self.ai, "api_url", "") or ""))

            model_edit = QLineEdit()
            model_edit.setText(str(getattr(self.ai, "model", "") or ""))

            form.addRow("API Key", key_row)
            form.addRow("API URL", url_edit)
            form.addRow("模型", model_edit)
            layout.addLayout(form)

            btn_row = QHBoxLayout()
            save_btn = QPushButton("保存")
            close_btn = QPushButton("关闭")
            btn_row.addWidget(save_btn)
            btn_row.addWidget(close_btn)
            layout.addLayout(btn_row)

            def _save():
                self.ai.configure(
                    api_key=key_edit.text().strip(),
                    api_url=url_edit.text().strip(),
                    model=model_edit.text().strip(),
                    enabled=None,
                )
                self.save_pet_state()
                QMessageBox.information(dlg, "已保存", "AI 设置已保存。")

            save_btn.clicked.connect(_save)
            close_btn.clicked.connect(dlg.close)
            dlg.exec()
        finally:
            self.is_modal_open = False

    def get_shop_items(self):
        return [
            {"id": "food_cake", "name": "小蛋糕", "category": "食物", "cost": 30, "effects": {"hunger": -40, "favor": 5, "happiness": 10, "energy": 5}},
            {"id": "food_leek", "name": "葱（经典款）", "category": "食物", "cost": 15, "effects": {"hunger": -25, "favor": 8, "happiness": 5, "energy": 0}},
            {"id": "food_cookie", "name": "音符饼干", "category": "食物", "cost": 20, "effects": {"hunger": -30, "favor": 3, "happiness": 15, "energy": 5}},
            {"id": "food_icecream", "name": "冰淇淋", "category": "食物", "cost": 25, "effects": {"hunger": -35, "favor": 5, "happiness": 12, "energy": -5}},
            {"id": "food_dafu", "name": "草莓大福", "category": "食物", "cost": 40, "effects": {"hunger": -45, "favor": 10, "happiness": 15, "energy": 5}},
            {"id": "toy_teaser", "name": "逗猫棒（虚拟）", "category": "玩具", "cost": 20, "effects": {"hunger": 0, "favor": 5, "happiness": 20, "energy": 5}},
            {"id": "toy_speaker", "name": "小音响（播歌）", "category": "玩具", "cost": 50, "effects": {"hunger": 0, "favor": 10, "happiness": 25, "energy": 10}},
            {"id": "toy_mic", "name": "麦克风玩具", "category": "玩具", "cost": 35, "effects": {"hunger": 0, "favor": 8, "happiness": 30, "energy": -5}},
            {"id": "toy_glow", "name": "荧光棒", "category": "玩具", "cost": 15, "effects": {"hunger": 0, "favor": 3, "happiness": 12, "energy": 0}},
            {"id": "rest_pillow", "name": "小枕头", "category": "休息", "cost": 25, "effects": {"hunger": 0, "favor": 5, "happiness": 5, "energy": 30}},
            {"id": "rest_musicbox", "name": "音乐盒（安眠曲）", "category": "休息", "cost": 45, "effects": {"hunger": 0, "favor": 10, "happiness": 10, "energy": 45}},
            {"id": "rest_lamp", "name": "暖光灯", "category": "休息", "cost": 30, "effects": {"hunger": 0, "favor": 5, "happiness": 5, "energy": 25}},
            {"id": "gift_hair", "name": "小发饰", "category": "礼物", "cost": 50, "effects": {"hunger": 0, "favor": 25, "happiness": 15, "energy": 0}},
            {"id": "gift_letter", "name": "手写感谢信", "category": "礼物", "cost": 20, "effects": {"hunger": 0, "favor": 15, "happiness": 10, "energy": 0}},
            {"id": "gift_badge", "name": "限定版徽章", "category": "礼物", "cost": 80, "effects": {"hunger": 0, "favor": 40, "happiness": 20, "energy": 0}},
            {"id": "gift_playlist", "name": "定制歌单卡片", "category": "礼物", "cost": 60, "effects": {"hunger": 0, "favor": 30, "happiness": 20, "energy": 5}},
        ]

    def _apply_item_effects(self, effects, times=1):
        if not isinstance(effects, dict):
            return
        t = max(1, int(times))

        def _d(k):
            try:
                return int(effects.get(k, 0)) * t
            except Exception:
                return 0

        hunger_d = _d("hunger")
        favor_d = _d("favor")
        happy_d = _d("happiness")
        energy_d = _d("energy")

        self.pet.hunger = max(0, min(100, self.pet.hunger + hunger_d))
        self.pet.favor = max(0, min(100, self.pet.favor + favor_d))
        self.pet.happiness = max(0, min(100, self.pet.happiness + happy_d))
        self.pet.energy = max(0, min(100, self.pet.energy + energy_d))

    def open_shop(self):
        items = self.get_shop_items()
        label_map = {}
        labels = []
        for it in items:
            label = f"{it['category']}｜{it['name']}（{it['cost']}积分）"
            labels.append(label)
            label_map[label] = it

        self.is_modal_open = True
        try:
            choice, ok = QInputDialog.getItem(self, "商店", f"当前积分：{int(self.pet.points)}\n选择要购买的商品：", labels, 0, False)
        finally:
            self.is_modal_open = False
        if not ok or not choice:
            return

        item = label_map.get(choice)
        if not item:
            return

        max_afford = int(self.pet.points) // int(item["cost"])
        if max_afford <= 0:
            self.say("积分不够啦…", 30)
            return

        self.is_modal_open = True
        try:
            qty, ok = QInputDialog.getInt(self, "购买数量", f"最多可买 {max_afford} 个：", 1, 1, max_afford, 1)
        finally:
            self.is_modal_open = False
        if not ok:
            return

        total_cost = int(item["cost"]) * int(qty)
        if self.pet.points < total_cost:
            self.say("积分不够啦…", 30)
            return

        self.pet.points -= total_cost
        inv = self.pet.inventory if isinstance(self.pet.inventory, dict) else {}
        inv[item["id"]] = int(inv.get(item["id"], 0)) + int(qty)
        self.pet.inventory = inv
        self.pet.action_counts["shop_buy"] = int(self.pet.action_counts.get("shop_buy", 0)) + 1
        self.save_pet_state()
        self.say(f"买到啦：{item['name']} x{qty}", 40)

    def open_backpack(self):
        inv = self.pet.inventory if isinstance(self.pet.inventory, dict) else {}
        if not inv:
            self.say("背包空空的~", 30)
            return

        items = {it["id"]: it for it in self.get_shop_items()}
        labels = []
        label_to_id = {}
        for item_id, count in inv.items():
            it = items.get(item_id, None)
            name = it["name"] if it else str(item_id)
            label = f"{name} x{int(count)}"
            labels.append(label)
            label_to_id[label] = item_id

        self.is_modal_open = True
        try:
            choice, ok = QInputDialog.getItem(self, "背包", "选择要使用的物品：", labels, 0, False)
        finally:
            self.is_modal_open = False
        if not ok or not choice:
            return

        item_id = label_to_id.get(choice)
        if not item_id:
            return

        count = int(inv.get(item_id, 0))
        if count <= 0:
            return

        it = items.get(item_id, {"name": str(item_id), "effects": {}})
        self.is_modal_open = True
        try:
            qty, ok = QInputDialog.getInt(self, "使用数量", f"最多可用 {count} 个：", 1, 1, count, 1)
        finally:
            self.is_modal_open = False
        if not ok:
            return

        self._apply_item_effects(it.get("effects", {}), times=qty)
        remain = count - int(qty)
        if remain > 0:
            inv[item_id] = remain
        else:
            inv.pop(item_id, None)
        self.pet.inventory = inv
        self.pet.action_counts["item_use"] = int(self.pet.action_counts.get("item_use", 0)) + 1
        self.save_pet_state()
        self.say(f"使用了：{it['name']} x{qty}", 40)

    def open_file_bag(self):
        bag = self.pet.file_bag if isinstance(self.pet.file_bag, list) else []
        if not bag:
            self.say("文件背包是空的~", 30)
            return

        label_map = {}
        labels = []
        for p in list(bag)[-100:]:
            name = os.path.basename(p)
            label = f"{name}｜{p}"
            labels.append(label)
            label_map[label] = p

        self.is_modal_open = True
        try:
            choice, ok = QInputDialog.getItem(self, "文件背包", "选择一个文件路径（会复制到剪贴板）：", labels, 0, False)
        finally:
            self.is_modal_open = False
        if not ok or not choice:
            return
        p = label_map.get(choice)
        if not p:
            return
        QApplication.clipboard().setText(p)
        self.say("已复制文件路径", 30)

    def clear_file_bag(self):
        bag = self.pet.file_bag if isinstance(self.pet.file_bag, list) else []
        if not bag:
            self.say("文件背包本来就是空的~", 30)
            return

        self.is_modal_open = True
        try:
            reply = QMessageBox.question(
                self,
                "清空文件背包",
                f"确定清空文件背包吗？\n将移除 {len(bag)} 条文件路径记录。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
        finally:
            self.is_modal_open = False

        if reply != QMessageBox.StandardButton.Yes:
            return

        self.pet.file_bag = []
        self.save_pet_state()
        self.say("文件背包已清空", 30)

    def show_action_stats_panel(self):
        ac = self.pet.action_counts if isinstance(self.pet.action_counts, dict) else {}
        lines = [
            f"摸摸头次数: {int(ac.get('pat', 0))}",
            f"钓鱼抛竿次数: {int(ac.get('fishing_cast', 0))}",
            f"虚拟鱼次数: {int(ac.get('fish_catch_virtual', 0))}",
            f"文件鱼次数: {int(ac.get('fish_catch_file', 0))}",
            f"进程鱼次数: {int(ac.get('fish_catch_process', 0))}",
            f"自动钓鱼抛竿次数: {int(ac.get('auto_fishing_cast', 0))}",
            f"自动钓鱼入包文件数: {int(ac.get('auto_fishing_file_saved', 0))}",
            f"商店购买次数: {int(ac.get('shop_buy', 0))}",
            f"背包使用次数: {int(ac.get('item_use', 0))}",
        ]
        self.is_modal_open = True
        try:
            box = QMessageBox(self)
            box.setWindowTitle("操作统计")
            box.setText("\n".join(lines))
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()
        finally:
            self.is_modal_open = False

    def mark_interaction(self):
        self.last_interaction_ts = time.monotonic()
        self.drowsy_triggered = False

    def init_timers(self):
        self.main_timer = QTimer(self)
        self.main_timer.timeout.connect(self.update_loop)
        self.main_timer.start(config.TICK_RATE)

        self.state_save_timer = QTimer(self)
        self.state_save_timer.timeout.connect(self.save_pet_state)
        self.state_save_timer.start(5000)

    def update_loop(self):
        self.pet.update()
        self.anim_frame = (self.anim_frame + 1) % 100
        if self.is_modal_open:
            return

        now = time.monotonic()
        idle_seconds = now - self.last_interaction_ts
        if idle_seconds >= 30 and not self.drowsy_triggered and self.pet.state == PetState.IDLE:
            self.pet.change_state(PetState.DROWSY)
            self.say("好困…", 40)
            self.drowsy_triggered = True

        self.play_check_timer += 1
        if self.play_check_timer >= 1200 and self.pet.state == PetState.IDLE:
            self.play_check_timer = 0
            if random.random() < 0.1:
                self.pet.change_state(PetState.PLAYING)
                self.play_timer = 80
                self.pet.happiness = min(100, self.pet.happiness + 3)
                self.pet.energy = max(0, self.pet.energy - 5)
                self.say(random.choice(["我来玩自己！", "追尾巴！", "抓空气蝴蝶~"]), 40)

        if self.pet.state == PetState.PLAYING:
            self.play_timer -= 1
            if self.play_timer <= 0:
                self.pet.change_state(PetState.IDLE)
        
        # T3: Idle behavior decay (handled in pet.update)
        # S3: Mouse chasing logic (S3)
        self.check_mouse_chase()
        
        # State Logic
        if self.pet.state == PetState.SLEEPING:
            if random.random() < 0.01: self.say("Zzz...")
        elif self.pet.state == PetState.DIZZY:
            pass # Stay dizzy
        elif self.fishing.is_active:
            if self.fishing.tick():
                self.on_hook()
        elif self.pet.state == PetState.WALKING:
            self.update_walking()
        else:
            self.update_idle()

        # F4: Hunger alert
        if self.pet.hunger > 80 and self.anim_frame == 0:
            self.say("我饿了～肚子扁扁的")

        # Hat timer
        if self.hat_timer > 0:
            self.hat_timer -= 1
            if self.hat_timer == 0:
                self.hat_pixmap = None
                self.say("哎呀，帽子掉了")

        if self.name_timer > 0:
            self.name_timer -= 1

        if self.virtual_apple_timer > 0:
            self.virtual_apple_timer -= 1

        if self.invis_timer > 0:
            self.invis_timer -= 1
            if self.invis_timer == 0 and self.is_invisible:
                self.is_invisible = False
                self.setWindowOpacity(1.0)

        if self.scale_timer > 0:
            self.scale_timer -= 1
            if self.scale_timer == 0:
                self.scale_factor = 1.0

        if self.spin_timer > 0:
            self.spin_timer -= 1
            if self.spin_timer == 0:
                self.pet.change_state(PetState.DIZZY)
                self.stars_timer = 60

        if self.stars_timer > 0:
            self.stars_timer -= 1
            if self.stars_timer == 0 and self.pet.state == PetState.DIZZY:
                self.pet.change_state(PetState.IDLE)

        if self.pet.happiness > 80 and random.random() < 0.05:
            self.rainbow_timer = 25
            for _ in range(3):
                self.rainbow_particles.append({
                    "x": random.randint(30, 60),
                    "y": random.randint(120, 160),
                    "vy": random.uniform(-1.5, -0.5),
                    "vx": random.uniform(-0.8, 0.8),
                    "life": 25,
                    "c": QColor(random.randint(0,255), random.randint(0,255), random.randint(0,255)),
                })
        for p in list(self.rainbow_particles):
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            p["vy"] += 0.08
            p["life"] -= 1
            if p["life"] <= 0:
                self.rainbow_particles.remove(p)

        if self.drop_active:
            self.drop_vy += 1.2
            ny = int(self.y() + self.drop_vy)
            if ny >= self.drop_ground_y:
                ny = self.drop_ground_y
                self.drop_active = False
                self.drop_vy = 0.0
                self.stars_timer = 40
                self.impact_shake_timer = 10
                self.say("砰！", 25)
                for _ in range(10):
                    self.rainbow_particles.append({
                        "x": random.randint(70, 130),
                        "y": random.randint(70, 130),
                        "vy": random.uniform(-2.0, -0.8),
                        "vx": random.uniform(-1.5, 1.5),
                        "life": 30,
                        "c": QColor(255, 215, 0),
                    })
            self.move(self.x(), ny)

        if self.impact_shake_timer > 0:
            self.impact_shake_timer -= 1
            dx = 4 * self.impact_shake_dir
            self.impact_shake_dir *= -1
            self.move(self.x() + dx, self.y())

        if self.tickle_cooldown > 0:
            self.tickle_cooldown -= 1

        self.draw_pet()
        
        if self.bubble_timer > 0:
            self.bubble_timer -= 1
            if self.bubble_timer == 0:
                self.bubble.hide()
                self.update_mask()

    def check_mouse_chase(self):
        # S3: Chasing mouse logic - Fixed for PyQt6
        cursor_pos = self.mapFromGlobal(QCursor.pos())
        if self.pet_label.geometry().contains(cursor_pos):
            # Mouse is over pet, might be chasing/摇头
            if self.pet.state == PetState.IDLE:
                self.pet.happiness = min(100, self.pet.happiness + 0.02)
                self.pet.energy = max(0, self.pet.energy - 0.01)

    def update_idle(self):
        self.idle_timer += 1
        if self.idle_timer > 50:
            r = random.random()
            # A1: Random walking
            if r < 0.3 and not self.is_locked:
                self.start_walking()
            # A2: Singing/Dancing if happy
            elif self.pet.happiness > 80 and r < 0.5:
                self.say(random.choice(["啦啦啦~", "心情真好！", "转圈圈~"]))
                self.pet.change_state(PetState.HAPPY)
                QTimer.singleShot(2000, lambda: self.pet.change_state(PetState.IDLE))
            # A3: Crying if sad (handled in pet.update)
            elif self.pet.state == PetState.CRYING:
                self.say("呜呜...没人理我", 20)
            elif r < 0.7:
                self.say(random.choice(["看我！", "嘿咻", "走两步？", "今天天气不错"]))
            self.idle_timer = 0

    def start_walking(self):
        if self.is_locked:
            return
        self.pet.change_state(PetState.WALKING)
        self.walk_dir = 1 if random.random() > 0.5 else -1
        self.walk_steps = random.randint(30, 70) # 3-7 seconds of walking
        self.say("出去散散步~", 20)

    def update_walking(self):
        if not hasattr(self, "walk_steps"):
            self.walk_steps = 0
        self.walk_steps -= 1
        if self.walk_steps <= 0:
            self.pet.change_state(PetState.IDLE)
            return

        screen = QApplication.primaryScreen().availableGeometry()
        new_x = self.x() + (self.walk_dir * config.WALK_SPEED)
        
        # Bounce off edges
        if new_x < screen.x() or new_x > screen.x() + screen.width() - self.w:
            self.walk_dir *= -1
            new_x = self.x() + (self.walk_dir * config.WALK_SPEED)
            
        self.move(new_x, self.y())

    def on_hook(self):
        self.pet.change_state(PetState.PULLING)
        self.say("！！上钩了！！", 20)
        QTimer.singleShot(1500, self.resolve_fishing)

    def _pick_random_catch_file(self):
        files = []
        for path in config.SEARCH_PATHS:
            if os.path.exists(path):
                try:
                    files.extend(
                        [
                            os.path.join(path, f)
                            for f in os.listdir(path)
                            if os.path.isfile(os.path.join(path, f))
                        ]
                    )
                except Exception:
                    continue
        if not files:
            return None
        return random.choice(files)

    def _add_file_to_bag(self, path):
        p = str(path).strip()
        if not p:
            return False
        bag = self.pet.file_bag if isinstance(self.pet.file_bag, list) else []
        if p in bag:
            return False
        bag.append(p)
        self.pet.file_bag = bag
        return True

    def resolve_fishing(self):
        catch_type = self.fishing.determine_catch()
        
        if catch_type == "file":
            caught = self._pick_random_catch_file()
            if not caught:
                self.say("水下好像空空的...")
                self.finish_action()
                return

            self.pet.action_counts["fish_catch_file"] = int(self.pet.action_counts.get("fish_catch_file", 0)) + 1
            self.pet.points += 3

            if self.fishing_auto_cast:
                saved = self._add_file_to_bag(caught)
                if saved:
                    self.pet.action_counts["auto_fishing_file_saved"] = int(self.pet.action_counts.get("auto_fishing_file_saved", 0)) + 1
                self.say(f"自动钓到文件鱼！+3积分\n{os.path.basename(caught)}", 50)
                self.save_pet_state()
                self.finish_action()
                return

            self.handle_file_catch(caught)
        elif catch_type == "process":
            self.handle_process_catch()
        else:
            self.pet.action_counts["fish_catch_virtual"] = int(self.pet.action_counts.get("fish_catch_virtual", 0)) + 1
            self.pet.points += 1
            self.pet.happiness = min(100, self.pet.happiness + 5)
            self.say(f"钓到了虚拟鱼！\n积分: {self.pet.points}")
            self.finish_action()

    def handle_file_catch(self, caught):
        self.caught_file = caught
        
        if caught.lower().endswith('.zip'):
            self.say(f"钓到了神秘宝箱！+3积分\n{os.path.basename(caught)}")
            QTimer.singleShot(1000, lambda: self.show_zip_preview(caught))
        else:
            self.say(f"钓到了真实文件！+3积分\n{os.path.basename(caught)}")
            QTimer.singleShot(1000, lambda: self.show_file_dialog(caught))

    def handle_process_catch(self):
        procs = [p.info['name'] for p in psutil.process_iter(['name'])]
        if procs:
            pname = random.choice(procs)
            self.pet.action_counts["fish_catch_process"] = int(self.pet.action_counts.get("fish_catch_process", 0)) + 1
            self.pet.points += 2
            self.pet.happiness = min(100, self.pet.happiness + 15)
            self.say(f"钓到了进程鱼：{pname}\n+2积分  积分: {self.pet.points}", 55)
        self.finish_action()

    def finish_action(self):
        self.fishing.reset()
        self.pet.change_state(PetState.IDLE)
        self.fishing_auto_cast = False
        if self.auto_fishing_enabled:
            delay_ms = random.randint(3000, 8000)
            self.auto_fishing_timer.start(delay_ms)

    def say(self, text, duration=40):
        self.bubble.setText(text)
        # Adjust height based on text content
        self.bubble.adjustSize()
        # Ensure it stays within our fixed width
        self.bubble.setFixedWidth(self.w - 20)
        self.bubble.adjustSize()
        
        # Position bubble above the pet (pet is at y=250)
        # We leave a small gap (10px) between bubble and pet
        self.bubble.move(10, 240 - self.bubble.height())
        self.bubble.show()
        self.bubble_timer = duration
        self.update_mask()

    def draw_pet(self):
        # Create a pixmap for the pet drawing (200x200)
        draw_w, draw_h = config.PET_WIDTH, config.PET_HEIGHT
        pixmap = QPixmap(draw_w, draw_h)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        bob = int(abs(self.anim_frame % 20 - 10) / 2)
        
        # 1. Draw Shadow
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(50, 160, 100, 20)
        
        pet_layer = None
        pet_w = 120 if not self.pet_pixmap.isNull() else self.pet_pixmap.width()
        pet_h = 120 if not self.pet_pixmap.isNull() else self.pet_pixmap.height()
        pet_layer = QPixmap(pet_w, pet_h)
        pet_layer.fill(Qt.GlobalColor.transparent)
        p2 = QPainter(pet_layer)
        p2.setRenderHint(QPainter.RenderHint.Antialiasing)

        if not self.pet_pixmap.isNull():
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, 0, pet_w, pet_h), 20, 20)
            p2.setClipPath(clip)
            p2.drawPixmap(0, 0, self.pet_pixmap)
            p2.setClipping(False)
            border_color = Qt.GlobalColor.black
            if self.pet.state == PetState.HAPPY:
                border_color = Qt.GlobalColor.red
            elif self.pet.state == PetState.CRYING:
                border_color = Qt.GlobalColor.blue
            elif self.pet.state == PetState.ANGRY:
                border_color = Qt.GlobalColor.black
            p2.setPen(QPen(border_color, 2))
            p2.drawRoundedRect(QRectF(0, 0, pet_w, pet_h), 20, 20)
        else:
            p2.setBrush(QColor(100, 150, 255))
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawRoundedRect(0, 0, pet_w, pet_h, 30, 30)

        if self.hat_pixmap:
            p2.drawPixmap(pet_w // 2 - 30, -20, self.hat_pixmap)

        p2.setFont(QFont("Arial", 16, QFont.Weight.Bold))
        if self.pet.state == PetState.SLEEPING:
            p2.setPen(QPen(Qt.GlobalColor.red, 3))
            p2.drawText(pet_w - 40, 25, "Zzz")
        elif self.pet.state == PetState.DROWSY:
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawText(pet_w - 40, 25, "…")
        elif self.pet.state == PetState.CRYING:
            p2.setPen(QPen(Qt.GlobalColor.blue, 3))
            p2.drawText(pet_w - 40, 25, "T T")
        elif self.pet.state == PetState.DIZZY:
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawText(pet_w - 40, 25, "@ @")
        elif self.pet.state == PetState.HAPPY:
            p2.setPen(QPen(Qt.GlobalColor.red, 3))
            p2.drawText(pet_w - 40, 25, "❤")
        elif self.pet.state == PetState.ANGRY:
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawText(pet_w - 40, 25, "!")
        elif self.pet.state == PetState.DEAD:
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawText(pet_w - 55, 25, "X X")

        if self.face_mode == 1:
            p2.setPen(QPen(Qt.GlobalColor.red, 3))
            p2.drawText(10, 25, ":-)")
        elif self.face_mode == 2:
            p2.setPen(QPen(Qt.GlobalColor.black, 3))
            p2.drawText(10, 25, "-_-")
        elif self.face_mode == 3:
            p2.setPen(QPen(Qt.GlobalColor.blue, 3))
            p2.drawText(10, 25, "T_T")

        p2.end()

        sway = 0
        if self.pet.state == PetState.HAPPY and self.stars_timer > 0:
            sway = int(4 * math.sin(self.anim_frame / 2))
        pet_x = (draw_w - pet_w) // 2 + sway
        pet_y = 60 + bob

        angle = 0.0
        if self.spin_total > 0 and self.spin_timer > 0:
            progress = (self.spin_total - self.spin_timer) / float(self.spin_total)
            angle = progress * 1080.0

        painter.save()
        cx = pet_x + pet_w / 2.0
        cy = pet_y + pet_h / 2.0
        painter.translate(cx, cy)
        if angle != 0.0:
            painter.rotate(angle)
        if self.scale_factor != 1.0:
            painter.scale(self.scale_factor, self.scale_factor)
        painter.translate(-cx, -cy)
        painter.drawPixmap(int(pet_x), int(pet_y), pet_layer)
        painter.restore()

        if self.virtual_apple_timer > 0:
            painter.setBrush(QColor(220, 20, 60))
            painter.setPen(QPen(Qt.GlobalColor.black, 2))
            painter.drawEllipse(int(pet_x + pet_w * 0.72), int(pet_y + pet_h * 0.62), 14, 14)

        if self.name_timer > 0:
            painter.setPen(QPen(Qt.GlobalColor.black, 2))
            painter.setFont(QFont("Microsoft YaHei", 12, QFont.Weight.Bold))
            painter.drawText(int(pet_x), int(pet_y - 10), self.pet_name)

        if self.stars_timer > 0:
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(self.anim_frame * 12)
            painter.translate(-cx, -cy)
            painter.setBrush(QColor(255, 215, 0))
            painter.setPen(QPen(Qt.GlobalColor.black, 1))
            for i in range(4):
                a = (self.anim_frame * 0.5) + i * 90
                rx = cx + 55 * math.cos(math.radians(a))
                ry = cy - 55 * math.sin(math.radians(a))
                r = 7
                star = QPolygon([
                    QPoint(int(rx), int(ry - r)),
                    QPoint(int(rx + r * 0.6), int(ry - r * 0.2)),
                    QPoint(int(rx + r), int(ry + r * 0.2)),
                    QPoint(int(rx + r * 0.2), int(ry + r * 0.2)),
                    QPoint(int(rx), int(ry + r)),
                    QPoint(int(rx - r * 0.2), int(ry + r * 0.2)),
                    QPoint(int(rx - r), int(ry + r * 0.2)),
                    QPoint(int(rx - r * 0.6), int(ry - r * 0.2)),
                ])
                painter.drawPolygon(star)
            painter.restore()

        for p in self.rainbow_particles:
            painter.setBrush(p["c"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(int(p["x"]), int(p["y"]), 6, 6)

        # 4. Rod & Line
        if self.fishing.is_active:
            if not self.rod_pixmap.isNull():
                rod_x = 120
                rod_y = 20 + bob
                painter.drawPixmap(rod_x, rod_y, self.rod_pixmap)
                line_start_x = rod_x + 60
                line_start_y = rod_y + 10
            else:
                painter.setPen(QPen(QColor(139, 69, 19), 5))
                painter.drawLine(130, 110 + bob, 190, 40)
                line_start_x = 190
                line_start_y = 40
            
            painter.setPen(QPen(Qt.GlobalColor.white, 2))
            line_end_y = 180
            if self.pet.state == PetState.PULLING:
                line_end_y = 140 + (self.anim_frame % 5) * 4
            painter.drawLine(line_start_x, line_start_y, line_start_x, line_end_y)
            painter.setBrush(Qt.GlobalColor.red)
            painter.setPen(QPen(Qt.GlobalColor.black, 1))
            painter.drawEllipse(line_start_x - 6, line_end_y, 12, 12)
            
        painter.end()
        self.pet_label.setPixmap(pixmap)
        # We don't call update_mask every frame anymore to prevent flickering/disappearing
        # Only call it when the bubble state changes or at initialization
        self.update() # Force window update

    def update_mask(self):
        # F1: Robust visibility logic
        full_mask = QRegion()
        
        # 1. Pet area (200x200 area starting at y=250)
        pet_region = QRect(0, 250, self.w, 200)
        full_mask = full_mask.united(QRegion(pet_region))
        
        # 2. Bubble area (if visible)
        if self.bubble.isVisible():
            full_mask = full_mask.united(QRegion(self.bubble.geometry()))
            
        self.setMask(full_mask)

    # Mouse Event Handlers
    def mousePressEvent(self, event):
        self.mark_interaction()
        self.activateWindow()
        self.setFocus()
        if self.pet.state == PetState.DROWSY:
            self.pet.change_state(PetState.IDLE)
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                if self.spin_timer <= 0:
                    self.spin_total = 30
                    self.spin_timer = 30
                return
            # M3: Start long press timer
            self.press_timer.start(1000)
            
            self.is_dragging = True
            self.drag_started = False
            self.drag_feedback_shown = False
            self.double_click_consumed = False
            self.shake_count = 0
            self.press_global = event.globalPosition().toPoint()
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.last_pos = event.globalPosition().toPoint()
                
        elif event.button() == Qt.MouseButton.RightButton:
            self.show_menu(event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event):
        self.mark_interaction()
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_click_consumed = True
            self.press_timer.stop()
            self.is_dragging = False
            self.drag_started = False
            self.scale_factor = 0.9
            self.scale_timer = 12
            self.pet.change_state(PetState.ANGRY)
            self.say("喂！", 20)
            QTimer.singleShot(1200, lambda: self.pet.change_state(PetState.IDLE))

    def on_long_press(self):
        # M3: Long press reaction
        if self.is_dragging:
            self.say("？？？", 20)

    def mouseMoveEvent(self, event):
        if self.is_dragging:
            current_pos = event.globalPosition().toPoint()
            if not self.drag_started:
                if (current_pos - self.press_global).manhattanLength() >= 6:
                    self.drag_started = True
                    if not self.drag_feedback_shown:
                        self.drag_feedback_shown = True
                        r = random.random()
                        if r < 0.12:
                            self.say("飞起来咯~", 25)
                        elif r < 0.24:
                            self.pet.change_state(PetState.STRUGGLING)
                            self.say("哎呀！放开我！", 25)
                else:
                    return
            # S1: Shake detection
            dist = (current_pos - self.last_pos).manhattanLength()
            if dist > 50:
                self.shake_count += 1
                if self.shake_count > 10:
                    self.pet.change_state(PetState.DIZZY)
                    self.pet.happiness = max(0, self.pet.happiness - 10)
                    self.say("头好晕... @ @")
                    QTimer.singleShot(3000, self.recover_from_dizzy)
            
            self.move(current_pos - self.drag_pos)
            self.last_pos = current_pos
            
            # S2: Screen edge check
            screen = QApplication.primaryScreen().geometry()
            if current_pos.x() < 50 or current_pos.x() > screen.width() - 50:
                self.pet.change_state(PetState.STRUGGLING)
                self.say("要掉下去啦！帮帮我！")

    def recover_from_dizzy(self):
        self.pet.change_state(PetState.IDLE)
        self.shake_count = 0

    def mouseReleaseEvent(self, event):
        self.mark_interaction()
        self.is_dragging = False
        self.press_timer.stop()
        self.tickle_last_x = None
        self.tickle_swaps = 0
        self.tickle_dir = 0
        if self.pet.state in [PetState.STRUGGLING, PetState.DIZZY]:
            pass # Keep dizzy for a bit
        else:
            self.pet.change_state(PetState.IDLE)

        screen = QApplication.primaryScreen().availableGeometry()
        self.drop_ground_y = screen.y() + screen.height() - self.h
        if self.drag_started and self.y() <= screen.y() + 10:
            self.drop_active = True
            self.drop_vy = 0.0
        
        # M1: Simple click (if not dragged and not double click)
        if (not self.drag_started) and (not self.double_click_consumed) and self.shake_count < 2:
            self.pet.action_counts["pat"] = int(self.pet.action_counts.get("pat", 0)) + 1
            self.pet.happiness = min(100, self.pet.happiness + 5)
            self.say("摸摸头~ 嘿嘿")
            self.pet.change_state(PetState.HAPPY)
            QTimer.singleShot(1500, lambda: self.pet.change_state(PetState.IDLE))
        self.double_click_consumed = False
        self.drag_started = False

    def leaveEvent(self, event):
        # M5: Mouse leave
        self.mark_interaction()
        now = time.monotonic()
        if self.pet.state == PetState.IDLE:
            self.pet.happiness = min(100, self.pet.happiness + 1)
            if now - self.last_goodbye_ts >= 15 and random.random() < 0.06:
                self.last_goodbye_ts = now
                self.say("拜拜~ 下次再见")

    def eventFilter(self, obj, event):
        if obj is self.pet_label and event.type() == QEvent.Type.MouseMove:
            if self.is_dragging or self.tickle_cooldown > 0:
                return False
            pos = event.position().toPoint()
            now = time.monotonic()
            x = pos.x()
            if self.tickle_last_x is not None:
                dx = x - self.tickle_last_x
                dt = now - self.tickle_last_ts
                if dt <= 0.25 and abs(dx) >= 10:
                    nd = 1 if dx > 0 else -1
                    if self.tickle_dir != 0 and nd != self.tickle_dir:
                        self.tickle_swaps += 1
                    self.tickle_dir = nd
                    if self.tickle_swaps >= 4:
                        self.tickle_swaps = 0
                        self.tickle_cooldown = 25
                        self.pet.change_state(PetState.HAPPY)
                        self.pet.happiness = min(100, self.pet.happiness + 5)
                        self.say("哈哈哈", 25)
                        self.stars_timer = 30
                        QTimer.singleShot(1200, lambda: self.pet.change_state(PetState.IDLE))
            self.tickle_last_x = x
            self.tickle_last_ts = now
            return False
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        self.save_pet_state()
        try:
            if getattr(self, "tray_icon", None):
                self.tray_icon.hide()
        except Exception:
            pass
        event.accept()

    def keyPressEvent(self, event):
        self.mark_interaction()
        if self.pet.state == PetState.DEAD:
            self.pet.change_state(PetState.IDLE)
            self.say("复活！", 25)
            return

        key = event.key()
        if key == Qt.Key.Key_F:
            if not self.pet.is_overfed:
                self.virtual_apple_timer = 25
                self.pet.hunger = max(0, self.pet.hunger - 10)
                self.say("苹果真甜~", 30)
            else:
                self.say("我吃撑啦…", 30)
        elif key == Qt.Key.Key_H:
            self.pet.happiness = min(100, self.pet.happiness + 5)
            self.pet.change_state(PetState.HAPPY)
            self.stars_timer = 20
            self.say("被安慰到了", 30)
            QTimer.singleShot(1200, lambda: self.pet.change_state(PetState.IDLE))
        elif key == Qt.Key.Key_N:
            self.name_timer = 40
            self.say("叫我干嘛~", 25)
        elif key == Qt.Key.Key_D:
            self.pet.change_state(PetState.DEAD)
            self.say("装死中…", 30)
        elif key == Qt.Key.Key_V:
            self.is_invisible = not self.is_invisible
            self.setWindowOpacity(0.35 if self.is_invisible else 1.0)
            if self.is_invisible:
                self.invis_timer = 50
        elif key == Qt.Key.Key_M:
            self.is_modal_open = True
            try:
                text, ok = QInputDialog.getText(self, "学舌", "你想让我说什么？")
            finally:
                self.is_modal_open = False
            if ok and text:
                self.say(text[:60], 60)
        elif key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
            self.face_mode = {Qt.Key.Key_1: 1, Qt.Key.Key_2: 2, Qt.Key.Key_3: 3}[key]
            self.stars_timer = 15

    def show_menu(self, pos):
        # Create menu dynamically to reflect state
        menu = self.create_menu()
        menu.exec(pos)

    def start_fishing_action(self, auto=False):
        if self.fishing.is_active:
            return
        if self.is_modal_open:
            return
        self.fishing_auto_cast = bool(auto)
        self.pet.action_counts["fishing_cast"] = int(self.pet.action_counts.get("fishing_cast", 0)) + 1
        if self.fishing_auto_cast:
            self.pet.action_counts["auto_fishing_cast"] = int(self.pet.action_counts.get("auto_fishing_cast", 0)) + 1

        self.fishing.cast()
        self.pet.change_state(PetState.FISHING)
        self.say("自动抛竿~" if self.fishing_auto_cast else "抛竿！等待中...")

    def toggle_auto_fishing(self):
        self.auto_fishing_enabled = not self.auto_fishing_enabled
        if self.auto_fishing_enabled:
            self.say("自动钓鱼开启啦~", 30)
            self.auto_fishing_timer.start(800)
        else:
            self.say("自动钓鱼关闭啦~", 30)
            self.auto_fishing_timer.stop()

    def _auto_fishing_tick(self):
        if not self.auto_fishing_enabled:
            return
        if self.is_modal_open:
            self.auto_fishing_timer.start(1500)
            return
        if self.fishing.is_active:
            self.auto_fishing_timer.start(1500)
            return
        self.start_fishing_action(auto=True)

    # Drag & Drop
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            ext = os.path.splitext(path)[1].lower()
            
            # Proximity check
            drop_pos = event.position()
            is_near_rod = drop_pos.x() > self.w * 0.6 and drop_pos.y() < self.h * 0.5
            
            if is_near_rod:
                self.set_bait(path)
            elif ext in ['.jpg', '.jpeg', '.png', '.bmp']:
                # F2: Hat effect
                self.hat_pixmap = QPixmap(path).scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio)
                self.hat_timer = 300 # 30 seconds
                self.pet.happiness = min(100, self.pet.happiness + 15)
                self.say("看我的新帽子！漂亮吗？")
            elif ext == '.txt':
                # F3: Read text
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        line = f.readline().strip()
                        if line:
                            self.say(f"他在书里写着：\n“{line[:30]}...”")
                        else:
                            self.say("这是一本无字天书？")
                    self.pet.happiness = min(100, self.pet.happiness + 10)
                except:
                    self.say("我不识字...")
            else:
                # F1: Normal feed
                self.feed_pet(path)
                
            event.acceptProposedAction()

    def set_bait(self, path):
        self.fishing.has_bait = path
        self.say(f"鱼饵已就绪：\n{os.path.basename(path)}")

    def feed_pet(self, path):
        self.is_modal_open = True
        try:
            reply = QMessageBox.question(
                self,
                '喂食',
                f"要把 {os.path.basename(path)} 喂给它吗？\n(文件将移至回收站)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
        finally:
            self.is_modal_open = False
        if reply == QMessageBox.StandardButton.Yes:
            try:
                send2trash(path)
                self.pet.hunger = max(0, self.pet.hunger - 20)
                self.pet.happiness = min(100, self.pet.happiness + 5)
                self.pet.change_state(PetState.EATING)
                self.say("好吃！谢谢主人！")
                QTimer.singleShot(2000, lambda: self.pet.change_state(PetState.IDLE))
            except Exception as e:
                self.say("吃坏肚子了...")

    def show_file_dialog(self, path):
        self.is_modal_open = True
        try:
            msg = QMessageBox(self)
            msg.setWindowTitle("钓到好东西了！")
            msg.setText(f"这是一条【文件鱼】：\n{os.path.basename(path)}")
            btn_release = msg.addButton("放生", QMessageBox.ButtonRole.ActionRole)
            btn_eat = msg.addButton("喂掉它", QMessageBox.ButtonRole.ActionRole)
            btn_bait = msg.addButton("当鱼饵", QMessageBox.ButtonRole.ActionRole)
            btn_copy = msg.addButton("复制路径", QMessageBox.ButtonRole.ActionRole)
            msg.exec()
            if msg.clickedButton() == btn_release:
                self.say("游走吧~")
            elif msg.clickedButton() == btn_eat:
                self.feed_pet(path)
            elif msg.clickedButton() == btn_bait:
                self.set_bait(path)
            elif msg.clickedButton() == btn_copy:
                QApplication.clipboard().setText(path)
                self.say("已复制文件路径", 30)
        finally:
            self.is_modal_open = False
            self.finish_action()

    def show_zip_preview(self, path):
        try:
            with zipfile.ZipFile(path, 'r') as z:
                files = z.namelist()[:3]
                self.say(f"宝箱里有：\n{', '.join(files)}...")
        except:
            self.say("宝箱好像锁住了...")
        self.show_file_dialog(path)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Global stylesheet to ensure all UI elements (including QMessageBox) have visible text
    app.setStyleSheet("""
        QWidget {
            font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
        }
        QMessageBox {
            background-color: #ffffff;
        }
        QMessageBox QLabel {
            color: #000000;
            font-size: 14px;
            font-weight: bold;
        }
        QPushButton {
            padding: 5px 15px;
            background-color: #f0f0f0;
            border: 1px solid #999;
            color: #000;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #e0e0e0;
        }
    """)
    
    pet = FishingPetUI()
    sys.exit(app.exec())

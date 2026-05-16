import sys
import os
import random
import datetime
import psutil
import zipfile
from PyQt6.QtWidgets import (QApplication, QMainWindow, QLabel, QMenu, 
                             QMessageBox, QSystemTrayIcon)
from PyQt6.QtCore import Qt, QPoint, QTimer, QSize, QRect, QPointF, QRectF
from PyQt6.QtGui import (QPixmap, QPainter, QColor, QFont, QAction, 
                         QDragEnterEvent, QDropEvent, QPen, QBrush, QPolygon, QRegion, QIcon, QPainterPath, QCursor)
from send2trash import send2trash

from pet_core import Pet, PetState, FishingSystem
import config

class FishingPetUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.pet = Pet()
        self.fishing = FishingSystem()
        
        self.init_variables()
        self.init_ui()
        self.init_timers()
        self.setAcceptDrops(True)

    def init_variables(self):
        self.is_dragging = False
        self.drag_pos = QPoint()
        self.anim_frame = 0
        self.walk_dir = 1
        self.idle_timer = 0
        self.bubble_timer = 0
        self.caught_file = None
        self.is_locked = False
        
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
        
        # UI Scaling
        self.w = config.PET_WIDTH
        self.h = config.PET_HEIGHT + 250 

        # Load Assets
        self.pet_pixmap = QPixmap(config.PET_IMAGE_PATH).scaled(
            120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.rod_pixmap = QPixmap(config.ROD_IMAGE_PATH).scaled(
            80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )

    def init_ui(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus # Click through background better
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
        self.tray_icon.setIcon(QIcon(config.PET_IMAGE_PATH))
        self.tray_icon.setContextMenu(self.create_menu())
        self.tray_icon.show()
        
        self.show()
        # Initial mask update
        QTimer.singleShot(500, self.update_mask)

    def create_menu(self):
        menu = QMenu()
        # Explicitly set background and text colors to avoid system theme conflicts
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                color: #000000;
                border: 2px solid #000000;
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
                font-size: 14px;
                font-weight: bold;
            }
            QMenu::item {
                padding: 8px 25px;
                background-color: transparent;
            }
            QMenu::item:selected {
                background-color: #0078d7;
                color: #ffffff;
            }
            QMenu::separator {
                height: 1px;
                background: #cccccc;
                margin: 5px 0px;
            }
        """)
        
        act_fish = menu.addAction("开始钓鱼")
        act_fish.setEnabled(not self.fishing.is_active)
        act_fish.triggered.connect(self.start_fishing_action)
        
        act_lock = menu.addAction("取消固定" if self.is_locked else "固定位置")
        act_lock.triggered.connect(self.toggle_lock)

        act_summon = menu.addAction("召唤桌宠")
        act_summon.triggered.connect(self.summon_pet)

        act_wake = menu.addAction("唤醒")
        act_wake.setVisible(self.pet.state == PetState.SLEEPING)
        act_wake.triggered.connect(lambda: self.pet.change_state(PetState.IDLE))
        
        menu.addSeparator()
        act_exit = menu.addAction("退出程序")
        act_exit.triggered.connect(QApplication.instance().quit)
        return menu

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

    def init_timers(self):
        self.main_timer = QTimer(self)
        self.main_timer.timeout.connect(self.update_loop)
        self.main_timer.start(config.TICK_RATE)

    def update_loop(self):
        self.pet.update()
        self.anim_frame = (self.anim_frame + 1) % 100
        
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
        self.walk_steps -= 1
        if self.walk_steps <= 0:
            self.pet.change_state(PetState.IDLE)
            return

        screen = QApplication.primaryScreen().geometry()
        new_x = self.x() + (self.walk_dir * config.WALK_SPEED)
        
        # Bounce off edges
        if new_x < 0 or new_x > screen.width() - self.w:
            self.walk_dir *= -1
            new_x = self.x() + (self.walk_dir * config.WALK_SPEED)
            
        self.move(new_x, self.y())

    def on_hook(self):
        self.pet.change_state(PetState.PULLING)
        self.say("！！上钩了！！", 20)
        QTimer.singleShot(1500, self.resolve_fishing)

    def resolve_fishing(self):
        catch_type = self.fishing.determine_catch()
        
        if catch_type == "file":
            self.handle_file_catch()
        elif catch_type == "process":
            self.handle_process_catch()
        else:
            self.pet.points += 1
            self.pet.fun = min(100, self.pet.fun + 5)
            self.say(f"钓到了虚拟鱼！\n积分: {self.pet.points}")
            self.finish_action()

    def handle_file_catch(self):
        files = []
        for path in config.SEARCH_PATHS:
            if os.path.exists(path):
                files.extend([os.path.join(path, f) for f in os.listdir(path) 
                            if os.path.isfile(os.path.join(path, f))])
        
        if not files:
            self.say("水下好像空空的...")
            self.finish_action()
            return

        caught = random.choice(files)
        self.caught_file = caught
        
        if caught.lower().endswith('.zip'):
            self.say(f"钓到了神秘宝箱！\n{os.path.basename(caught)}")
            QTimer.singleShot(1000, lambda: self.show_zip_preview(caught))
        else:
            self.say(f"钓到了真实文件！\n{os.path.basename(caught)}")
            QTimer.singleShot(1000, lambda: self.show_file_dialog(caught))

    def handle_process_catch(self):
        procs = [p.info['name'] for p in psutil.process_iter(['name'])]
        if procs:
            pname = random.choice(procs)
            self.say(f"哇！钓到了进程鱼：\n{pname}")
            self.pet.fun = min(100, self.pet.fun + 15)
        self.finish_action()

    def finish_action(self):
        self.fishing.reset()
        self.pet.change_state(PetState.IDLE)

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
        
        # 2. Draw Pet Image or Fallback
        pet_x = (draw_w - self.pet_pixmap.width()) // 2
        pet_y = 60 + bob
        
        if not self.pet_pixmap.isNull():
            path = QPainterPath()
            path.addRoundedRect(QRectF(pet_x, pet_y, self.pet_pixmap.width(), self.pet_pixmap.height()), 20, 20)
            painter.setClipPath(path)
            painter.drawPixmap(pet_x, pet_y, self.pet_pixmap)
            painter.setClipping(False)
            
            # Border changes color based on emotion
            border_color = Qt.GlobalColor.black
            if self.pet.state == PetState.HAPPY: border_color = Qt.GlobalColor.red
            elif self.pet.state == PetState.CRYING: border_color = Qt.GlobalColor.blue
            
            painter.setPen(QPen(border_color, 2))
            painter.drawRoundedRect(QRectF(pet_x, pet_y, self.pet_pixmap.width(), self.pet_pixmap.height()), 20, 20)
        else:
            painter.setBrush(QColor(100, 150, 255))
            painter.setPen(QPen(Qt.GlobalColor.black, 3))
            painter.drawRoundedRect(50, 60 + bob, 100, 100, 30, 30)
            
        # 2.5 Draw Hat (F2)
        if self.hat_pixmap:
            painter.drawPixmap(pet_x + 30, pet_y - 30, self.hat_pixmap)
        
        # 3. Status Overlay
        if self.pet.state == PetState.SLEEPING:
            painter.setPen(QPen(Qt.GlobalColor.red, 3))
            painter.setFont(QFont("Arial", 16, QFont.Weight.Bold))
            painter.drawText(pet_x + 80, pet_y + 20, "Zzz")
        elif self.pet.state == PetState.CRYING:
            painter.setPen(QPen(Qt.GlobalColor.blue, 3))
            painter.drawText(pet_x + 80, pet_y + 20, "T T")
        elif self.pet.state == PetState.DIZZY:
            painter.setPen(QPen(Qt.GlobalColor.black, 3))
            painter.drawText(pet_x + 80, pet_y + 20, "@ @")
        elif self.pet.state == PetState.HAPPY:
            painter.setPen(QPen(Qt.GlobalColor.red, 3))
            painter.drawText(pet_x + 80, pet_y + 20, "❤")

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
            
        # Stats Display (Top left of the pet drawing area)
        painter.setPen(QPen(Qt.GlobalColor.black, 1))
        painter.setFont(QFont("Arial", 8))
        painter.drawText(5, 15, f"Hunger: {int(self.pet.hunger)}")
        painter.drawText(5, 25, f"Happy: {int(self.pet.happiness)}")
        painter.drawText(5, 35, f"Energy: {int(self.pet.energy)}")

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
        if event.button() == Qt.MouseButton.LeftButton:
            # M3: Start long press timer
            self.press_timer.start(1000)
            
            self.is_dragging = True
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.last_pos = event.globalPosition().toPoint()
            
            # M4: Dragging state
            if random.random() > 0.5:
                self.pet.change_state(PetState.STRUGGLING)
                self.say("哎呀！放开我！")
            else:
                self.say("飞起来咯~")
                
        elif event.button() == Qt.MouseButton.RightButton:
            self.show_menu(event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event):
        # M2: Double click
        if event.button() == Qt.MouseButton.LeftButton:
            self.pet.happiness = min(100, self.pet.happiness + 10)
            self.pet.energy = max(0, self.pet.energy - 5)
            self.pet.change_state(PetState.HAPPY)
            self.say("转圈圈！开心！")
            QTimer.singleShot(2000, lambda: self.pet.change_state(PetState.IDLE))

    def on_long_press(self):
        # M3: Long press reaction
        if self.is_dragging:
            self.say("？？？", 20)

    def mouseMoveEvent(self, event):
        if self.is_dragging:
            current_pos = event.globalPosition().toPoint()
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
        self.is_dragging = False
        self.press_timer.stop()
        if self.pet.state in [PetState.STRUGGLING, PetState.DIZZY]:
            pass # Keep dizzy for a bit
        else:
            self.pet.change_state(PetState.IDLE)
        
        # M1: Simple click (if not dragged much)
        if self.shake_count < 2:
            self.pet.happiness = min(100, self.pet.happiness + 5)
            self.say("摸摸头~ 嘿嘿")
            self.pet.change_state(PetState.HAPPY)
            QTimer.singleShot(1500, lambda: self.pet.change_state(PetState.IDLE))

    def leaveEvent(self, event):
        # M5: Mouse leave
        if self.pet.state == PetState.IDLE:
            self.pet.happiness = min(100, self.pet.happiness + 1)
            if random.random() < 0.3:
                self.say("拜拜~ 下次再见")

    def show_menu(self, pos):
        # Create menu dynamically to reflect state
        menu = self.create_menu()
        menu.exec(pos)

    def start_fishing_action(self):
        self.fishing.cast()
        self.pet.change_state(PetState.FISHING)
        self.say("抛竿！等待中...")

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
        reply = QMessageBox.question(self, '喂食', 
                                    f"要把 {os.path.basename(path)} 喂给它吗？\n(文件将移至回收站)",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                send2trash(path)
                self.pet.hunger = min(100, self.pet.hunger + 30)
                self.pet.change_state(PetState.EATING)
                self.say("好吃！谢谢主人！")
                QTimer.singleShot(2000, lambda: self.pet.change_state(PetState.IDLE))
            except Exception as e:
                self.say("吃坏肚子了...")

    def show_file_dialog(self, path):
        msg = QMessageBox(self)
        msg.setWindowTitle("钓到好东西了！")
        msg.setText(f"这是一条【文件鱼】：\n{os.path.basename(path)}")
        btn_release = msg.addButton("放生", QMessageBox.ButtonRole.ActionRole)
        btn_eat = msg.addButton("喂掉它", QMessageBox.ButtonRole.ActionRole)
        btn_bait = msg.addButton("当鱼饵", QMessageBox.ButtonRole.ActionRole)
        
        msg.exec()
        if msg.clickedButton() == btn_release:
            self.say("游走吧~")
        elif msg.clickedButton() == btn_eat:
            self.feed_pet(path)
        elif msg.clickedButton() == btn_bait:
            self.set_bait(path)
        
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

# Configuration for FishingPet
import os

# UI Settings
PET_WIDTH = 200
PET_HEIGHT = 200
BUBBLE_OFFSET_X = 50
BUBBLE_OFFSET_Y = -30

# Physics & Timing
TICK_RATE = 100 # ms
WALK_SPEED = 5
GRAVITY = 1

# Fishing Odds
BASE_CATCH_CHANCE = 0.2
REAL_FILE_CHANCE = 0.4
PROCESS_FISH_CHANCE = 0.1

# Paths
SEARCH_PATHS = [
    os.path.expanduser("~/Desktop"),
    os.path.expanduser("~/Documents"),
    os.path.expanduser("~/Downloads")
]

# Assets Directories
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
PETS_DIR = os.path.join(ASSETS_DIR, "pets")
RODS_DIR = os.path.join(ASSETS_DIR, "rods")
PET_STATE_FILE = os.path.join(ASSETS_DIR, "pet_state.json")

# Default Assets (User provided)
DEFAULT_PET_IMAGE = r"D:\zhuochong\405143d4a048711994213fac120d87e6.jpeg"
DEFAULT_ROD_IMAGE = r"D:\zhuochong\d800ae51a8af9790-4c57e396a75b7c1f-c3fe0b23b7dc8af7d071eba521b39123.jpg"

# AI API Settings (DeepSeek style)
AI_API_KEY = "00000000000000000000000000000" # 用户在此处填入 API Key
AI_API_URL = "https://api.deepseek.com/v1/chat/completions"
AI_MODEL = "deepseek-chat"
AI_ENABLED = False # 默认关闭，填入 Key 后可开启

PET_NAME = "FishingPet"
PET_PERSONA = "你是一只桌面钓鱼宠物，性格可爱但有点嘴硬，喜欢吐槽，偶尔撒娇。说话简短、口语化。"

# States & Colors
COLORS = {
    "idle": (100, 150, 255),
    "fishing": (100, 255, 150),
    "pulling": (255, 100, 100),
    "walking": (200, 150, 255),
    "eating": (255, 200, 50),
    "sleeping": (50, 50, 100)
}

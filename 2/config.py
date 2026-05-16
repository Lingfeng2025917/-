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

# Assets
PET_IMAGE_PATH = r"D:\zhuochong\405143d4a048711994213fac120d87e6.jpeg"
ROD_IMAGE_PATH = r"D:\zhuochong\d800ae51a8af9790-4c57e396a75b7c1f-c3fe0b23b7dc8af7d071eba521b39123.jpg"

# States & Colors
COLORS = {
    "idle": (100, 150, 255),
    "fishing": (100, 255, 150),
    "pulling": (255, 100, 100),
    "walking": (200, 150, 255),
    "eating": (255, 200, 50),
    "sleeping": (50, 50, 100)
}

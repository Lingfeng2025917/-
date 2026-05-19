import random
from enum import Enum
import time

class PetState(Enum):
    IDLE = "idle"
    EATING = "eating"
    SLEEPING = "sleeping"
    WALKING = "walking"
    HAPPY = "happy"
    ANGRY = "angry"
    CRYING = "crying"
    DROWSY = "drowsy"
    PLAYING = "playing"
    DIZZY = "dizzy"
    STRUGGLING = "struggling"
    DEAD = "dead"
    CHASING = "chasing" # Mouse chasing
    FISHING = "fishing"
    PULLING = "pulling"

class Pet:
    def __init__(self):
        self.state = PetState.IDLE
        self.hunger = 50      # 0 (full) - 100 (starving)
        self.happiness = 50   # 0-100
        self.energy = 100     # 0-100
        self.favor = 50       # 0-100
        self.points = 0
        self.inventory = {}
        self.file_bag = []
        self.action_counts = {
            "pat": 0,
            "fishing_cast": 0,
            "fish_catch_virtual": 0,
            "fish_catch_file": 0,
            "fish_catch_process": 0,
            "auto_fishing_cast": 0,
            "auto_fishing_file_saved": 0,
            "shop_buy": 0,
            "item_use": 0,
        }
        self.is_overfed = False
        
        self.last_update = time.time()
        self.idle_time = 0

    def export_state(self):
        return {
            "state": self.state.value if isinstance(self.state, PetState) else str(self.state),
            "hunger": float(self.hunger),
            "happiness": float(self.happiness),
            "energy": float(self.energy),
            "favor": float(self.favor),
            "points": int(self.points),
            "inventory": dict(self.inventory) if isinstance(self.inventory, dict) else {},
            "file_bag": list(self.file_bag) if isinstance(self.file_bag, list) else [],
            "action_counts": dict(self.action_counts) if isinstance(self.action_counts, dict) else {},
        }

    def import_state(self, data):
        if not isinstance(data, dict):
            return
        try:
            state_value = str(data.get("state", self.state.value))
            self.state = PetState(state_value) if state_value in {s.value for s in PetState} else PetState.IDLE
        except Exception:
            self.state = PetState.IDLE

        def _clamp(v, lo, hi):
            try:
                v = float(v)
            except Exception:
                return None
            return max(lo, min(hi, v))

        hunger = _clamp(data.get("hunger", self.hunger), 0, 100)
        happiness = _clamp(data.get("happiness", self.happiness), 0, 100)
        energy = _clamp(data.get("energy", self.energy), 0, 100)
        favor = _clamp(data.get("favor", self.favor), 0, 100)
        if hunger is not None:
            self.hunger = hunger
        if happiness is not None:
            self.happiness = happiness
        if energy is not None:
            self.energy = energy
        if favor is not None:
            self.favor = favor
        try:
            self.points = int(data.get("points", self.points))
        except Exception:
            pass

        inv = data.get("inventory", None)
        if isinstance(inv, dict):
            clean = {}
            for k, v in inv.items():
                key = str(k).strip()
                if not key:
                    continue
                try:
                    n = int(v)
                except Exception:
                    continue
                if n > 0:
                    clean[key] = n
            self.inventory = clean

        fb = data.get("file_bag", None)
        if isinstance(fb, list):
            out = []
            for x in fb:
                s = str(x).strip()
                if s:
                    out.append(s)
            self.file_bag = out

        ac = data.get("action_counts", None)
        if isinstance(ac, dict):
            clean = {}
            for k, v in ac.items():
                key = str(k).strip()
                if not key:
                    continue
                try:
                    n = int(v)
                except Exception:
                    n = 0
                if n < 0:
                    n = 0
                clean[key] = n
            for k, v in clean.items():
                self.action_counts[k] = v
        
    def update(self):
        if self.state == PetState.DEAD:
            return
        now = time.time()
        dt = now - self.last_update
        self.last_update = now
        
        # 1. Attributes natural decay
        # Hunger increases (getting hungrier)
        self.hunger = min(100, self.hunger + 0.1 * dt)
        # Happiness decreases
        self.happiness = max(0, self.happiness - 0.05 * dt)
        # Energy decreases
        energy_decay = 0.05
        # T1: Night energy decay
        hour = time.localtime().tm_hour
        if hour >= 22: energy_decay *= 2
        
        if self.state == PetState.SLEEPING:
            self.energy = min(100, self.energy + 0.5 * dt) # Recovery
        else:
            self.energy = max(0, self.energy - energy_decay * dt)
            
        # 2. State Auto-transitions
        # T2: Auto sleep
        if self.energy < 30 and (hour >= 23 or hour < 6) and self.state != PetState.SLEEPING:
            self.state = PetState.SLEEPING
            
        # A3: Crying if unhappy
        if self.happiness < 20 and self.state == PetState.IDLE:
            self.state = PetState.CRYING
        elif self.happiness >= 20 and self.state == PetState.CRYING:
            self.state = PetState.IDLE
            
        # A4: Overfed logic
        self.is_overfed = self.hunger < 10 # Hunger near 0 means full

    def change_state(self, new_state: PetState):
        if self.state == PetState.SLEEPING and new_state != PetState.IDLE:
            return # Must wake up first
        self.state = new_state

class FishingSystem:
    def __init__(self):
        self.is_active = False
        self.has_bait = None # Path to bait file
        self.wait_timer = 0
        self.bite_chance = 0.05
        self.is_hooked = False
        self.fish_type = None # "virtual", "file", "process", "rarity"
        
    def cast(self, bait=None):
        self.is_active = True
        self.has_bait = bait
        self.wait_timer = random.randint(30, 80) # Frames (3-8 seconds)
        self.is_hooked = False
        
    def tick(self):
        if not self.is_active or self.is_hooked:
            return False
            
        if self.wait_timer > 0:
            self.wait_timer -= 1
            if self.wait_timer == 0:
                self.is_hooked = True
                return True
        return False

    def determine_catch(self, real_file_chance=0.4):
        # Determine what kind of fish we got
        r = random.random()
        if self.has_bait:
            real_file_chance += 0.3 # Bait significantly increases real file chance
            
        if r < 0.1: return "process"
        if r < real_file_chance: return "file"
        return "virtual"

    def reset(self):
        self.is_active = False
        self.is_hooked = False
        self.has_bait = None

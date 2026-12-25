import array
from datetime import datetime
import heapq
import json
import math
import os
import random
import pygame

# Попытка подключить нативную вибрацию Android (если запущено на телефоне)
try:
  from jnius import autoclass
  PythonActivity = autoclass("org.kivy.android.PythonActivity")
  Context = autoclass("android.content.Context")
  vibrator = PythonActivity.mActivity.getSystemService(
      Context.VIBRATOR_SERVICE
  )
  HAS_VIBRATOR = True
except Exception:
  vibrator = None
  HAS_VIBRATOR = False


def vibrate_phone(ms=40):
  if HAS_VIBRATOR and vibrator:
    try:
      vibrator.vibrate(int(ms))
    except Exception:
      pass


pygame.mixer.pre_init(22050, -16, 1, 512)
pygame.init()

# Базовое виртуальное разрешение (альбомная ориентация), Pygame сам масштабирует под любой экран телефона!
WIDTH, HEIGHT = 1280, 720
MAP_W, MAP_H = 1480, 1040
PIXEL_SCALE = 2
sfx_volume = 0.65
music_volume = 0.45

screen = pygame.display.set_mode(
    (WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED
)
pygame.display.set_caption("Richi If You Up")
clock = pygame.time.Clock()


# На Android лучше использовать системный шрифт с кириллицей или fallback на встроенный
def get_ru_font(size):
  for name in ["Roboto", "Noto Sans", "DejaVu Sans", "arial", None]:
    try:
      f = pygame.font.SysFont(name, size, bold=True) if name else pygame.font.Font(None, size)
      if f.render("АБВ", True, (255, 255, 255)).get_width() > 5:
        return f
    except Exception:
      pass
  return pygame.font.Font(None, size)


font = get_ru_font(20)
small_font = get_ru_font(15)
big_font = get_ru_font(34)
title_font = get_ru_font(54)
px_font = get_ru_font(12)

OUTSIDE_COLOR = (12, 14, 20)
WALL_COLOR = (58, 62, 76)
WALL_TOP_COLOR = (84, 90, 108)
WALL_BORDER = (30, 32, 42)
CONE_COLOR = (255, 245, 140, 80)
ALERT_CONE_COLOR = (255, 90, 70, 105)


# --- 8-БИТНЫЙ СИНТЕЗАТОР МУЗЫКИ И ЗВУКОВ ---
def make_8bit_sound(freq_start, freq_end, duration, wave="square", vol=0.25):
  try:
    sample_rate = 22050
    n_samples = int(sample_rate * duration)
    buf = array.array("h")
    phase = 0.0
    for i in range(n_samples):
      t = i / max(1, n_samples)
      freq = freq_start + (freq_end - freq_start) * t
      phase += 2.0 * math.pi * freq / sample_rate
      env = 1.0 - t
      if wave == "square":
        val = 1.0 if math.sin(phase) >= 0 else -1.0
      elif wave == "triangle":
        val = 2.0 * abs(2.0 * ((phase / (2 * math.pi)) % 1.0) - 1.0) - 1.0
      elif wave == "noise":
        val = random.uniform(-1.0, 1.0)
      else:
        val = math.sin(phase)
      buf.append(int(max(-32767, min(32767, val * env * vol * 32767))))
    return pygame.mixer.Sound(buffer=buf)
  except Exception:
    return None


def make_music_loop(notes, note_len=0.22, wave="triangle", vol=0.16):
  try:
    sample_rate = 22050
    buf = array.array("h")
    for freq in notes:
      n_samples = int(sample_rate * note_len)
      phase = 0.0
      for i in range(n_samples):
        if freq <= 0:
          buf.append(0)
          continue
        t = i / max(1, n_samples)
        phase += 2.0 * math.pi * freq / sample_rate
        env = min(1.0, t * 12) * (1.0 - t * 0.4)
        if wave == "square":
          val = 1.0 if math.sin(phase) >= 0 else -1.0
        else:
          val = 2.0 * abs(2.0 * ((phase / (2 * math.pi)) % 1.0) - 1.0) - 1.0
        buf.append(int(max(-32767, min(32767, val * env * vol * 32767))))
    return pygame.mixer.Sound(buffer=buf)
  except Exception:
    return None


SOUNDS = {
    "pickup": make_8bit_sound(520, 980, 0.14, "square", 0.22),
    "drop": make_8bit_sound(320, 160, 0.12, "square", 0.2),
    "search_tick": make_8bit_sound(180, 240, 0.05, "noise", 0.12),
    "door": make_8bit_sound(140, 210, 0.18, "square", 0.22),
    "secret": make_8bit_sound(380, 760, 0.35, "triangle", 0.26),
    "hide": make_8bit_sound(260, 180, 0.18, "triangle", 0.24),
    "buy": make_8bit_sound(440, 880, 0.2, "square", 0.25),
    "huh": make_8bit_sound(330, 520, 0.24, "triangle", 0.28),
    "spotted": make_8bit_sound(580, 860, 0.25, "square", 0.3),
    "cooldown": make_8bit_sound(640, 150, 0.75, "triangle", 0.28),
    "caught": make_8bit_sound(420, 95, 0.65, "square", 0.34),
    "angry": make_8bit_sound(190, 120, 0.35, "square", 0.28),
    "event": make_8bit_sound(290, 440, 0.3, "triangle", 0.25),
    "step": make_8bit_sound(105, 75, 0.03, "noise", 0.07),
}

MUSIC_TRACKS = {
    "CALM": make_music_loop(
        [130.8, 0, 164.8, 196.0, 146.8, 0, 174.6, 196.0], 0.28, "triangle", 0.16
    ),
    "SUSPICION": make_music_loop(
        [185.0, 196.0, 185.0, 207.6, 185.0, 196.0, 220.0, 207.6],
        0.20,
        "triangle",
        0.18,
    ),
    "CHASE": make_music_loop(
        [261.6, 311.1, 349.2, 392.0, 349.2, 311.1, 293.7, 246.9],
        0.12,
        "square",
        0.15,
    ),
}

current_music_state = None
music_channel = None


def update_dynamic_music(target_state):
  global current_music_state, music_channel
  if music_volume <= 0:
    if music_channel:
      music_channel.stop()
    current_music_state = None
    return
  if target_state != current_music_state:
    if music_channel:
      music_channel.stop()
    current_music_state = target_state
    track = MUSIC_TRACKS.get(target_state)
    if track:
      track.set_volume(music_volume)
      music_channel = track.play(loops=-1)
  elif music_channel:
    music_channel.set_volume(music_volume)


def play_sfx(name):
  snd = SOUNDS.get(name)
  if snd and sfx_volume > 0:
    snd.set_volume(sfx_volume)
    snd.play()
  if name in ("spotted", "secret"):
    vibrate_phone(65)
  elif name == "caught":
    vibrate_phone(250)
  elif name == "pickup":
    vibrate_phone(25)


# --- БЕЗОПАСНЫЙ ПУТЬ СОХРАНЕНИЯ ДЛЯ ANDROID И ПК ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAVE_FILE = os.path.join(BASE_DIR, "richi_save.json")

CLASSES = [
    {
        "id": "PICKPOCKET",
        "name": "Карманник",
        "desc": "Сбалансированный старт: 3 слота, обычная скорость.",
        "cost": 0,
        "speed_bonus": 0.0,
        "bag_bonus": 0,
        "stealth_bonus": 0,
        "noise_mult": 1.0,
    },
    {
        "id": "SPRINTER",
        "name": "Спринтер",
        "desc": "+25% к скорости ходьбы, но на 1 слот меньше в рюкзаке.",
        "cost": 300,
        "speed_bonus": 0.65,
        "bag_bonus": -1,
        "stealth_bonus": 0,
        "noise_mult": 1.15,
    },
    {
        "id": "SHADOW",
        "name": "Тень",
        "desc": "Тихие шаги (-40% шума) и охрана хуже замечает.",
        "cost": 500,
        "speed_bonus": 0.15,
        "bag_bonus": 0,
        "stealth_bonus": 2,
        "noise_mult": 0.6,
    },
    {
        "id": "SAFECRACKER",
        "name": "Медвежатник",
        "desc": "+2 слота рюкзака со старта и быстрый обыск мебели.",
        "cost": 750,
        "speed_bonus": -0.15,
        "bag_bonus": 2,
        "stealth_bonus": 0,
        "noise_mult": 1.0,
    },
]

MODIFIERS = [
    {
        "id": "NONE",
        "name": "Обычная вылазка",
        "desc": "Стандартные правила. Множитель репутации x1.0",
        "rep_mult": 1.0,
    },
    {
        "id": "BLACKOUT",
        "name": "Блэкаут (Темнота)",
        "desc": "Обзор короче, но охрана быстрее бегает. Репутация x1.4",
        "rep_mult": 1.4,
    },
    {
        "id": "HARDCORE",
        "name": "Хардкор: Высшая тревога",
        "desc": "Больше охраны и строгий слух. Репутация x1.8",
        "rep_mult": 1.8,
    },
]

RISKY_PERKS = [
    {
        "id": "GREED",
        "name": "Жадность (+50% цены лута)",
        "desc": "Весь лут дороже на 50%, но шаги слышны дальше.",
    },
    {
        "id": "ADRENALINE",
        "name": "Адреналин (Бесконечный рывок)",
        "desc": "Стамина не тратится при погоне, но нельзя прятаться в шкафах.",
    },
    {
        "id": "EAGLE_EYE",
        "name": "Острый глаз (Мгновенное опознание)",
        "desc": "Все тайные свертки сразу опознаны, но слотов на 1 меньше.",
    },
]

KNOWLEDGE_BOOK = [
    "1. ТУМАН ВОЙНЫ: Неизведанные комнаты скрыты черным туманом. После выхода и закрытия двери остается серый туман (без NPC).",
    "2. ПОЭТАЖНЫЙ РОСТ: На 1-м этаже лежит простой лут. Чем выше этаж, тем дороже добыча — решай сам, уйти или рискнуть!",
    "3. ОПОЗНАНИЕ ПРЕДМЕТОВ: Редкие свертки ($???) можно опознать на Верстаке в комнате охраны или вынести с этажа.",
    "4. СЕКРЕТНЫЕ КОМНАТЫ: Ищи треснувшие фальш-стены (кнопка [E]), за ними спрятаны тайники без охраны.",
    "5. БОСС-ЭТАЖА: На каждом 3-м этаже патрулирует Начальник охраны в фуражке — у него широкий обзор.",
    "6. СЕНСОРНЫЙ СТЕЛС: Слева — джойстик ходьбы. Справа — кнопки [E] (действие), [БЕГ] (рывок) и [СТЕЛС] (тихий присед).",
]

LOCATIONS = [
    {
        "id": "APARTMENT",
        "name": "Жилой дом (Квартиры)",
        "rooms": ["ГОСТИНАЯ", "КУХНЯ", "ВАННАЯ", "СПАЛЬНЯ", "КАБИНЕТ"],
        "base_mult": 1.0,
        "desc": "Низкий риск. На 1 этаже — бытовуха, выше — тайники жильцов.",
    },
    {
        "id": "JEWELRY",
        "name": "Ювелирный салон",
        "rooms": ["ЗАЛ_ВИТРИН", "СЕЙФОВАЯ", "МАСТЕРСКАЯ", "ОХРАНА", "ЗАЛ_ВИТРИН"],
        "base_mult": 1.4,
        "desc": "Кольца, ожерелья и диадемы. Много витрин и бдительная охрана.",
    },
    {
        "id": "BANK",
        "name": "Центральный Банк",
        "rooms": ["КАССЫ", "ХРАНИЛИЩЕ", "КАБИНЕТ", "ОХРАНА", "АРХИВ"],
        "base_mult": 1.75,
        "desc": "Пачки купюр и золотые слитки в хранилище. Высокая цена ошибки.",
    },
    {
        "id": "MUSEUM",
        "name": "Ночной Музей",
        "rooms": ["ГАЛЕРЕЯ", "ЗАЛ_СТАТУЙ", "АРХИВ", "ОХРАНА", "ГАЛЕРЕЯ"],
        "base_mult": 2.0,
        "desc": "Картины Ренессанса и античные статуи. Много неопознанных реликвий.",
    },
    {
        "id": "MANSION",
        "name": "Особняк Олигарха",
        "rooms": ["ГАРАЖ", "ГОСТИНАЯ", "СПАЛЬНЯ", "КАБИНЕТ", "ВАННАЯ"],
        "base_mult": 2.35,
        "desc": "Элитный объект: спорткары в гараже, техника, часы и ювелирка.",
    },
]

ROOM_LOOT = {
    "СПАЛЬНЯ": [
        ("Старый будильник", 90, "ALARM", 1),
        ("Смартфон", 230, "PHONE", 2),
        ("Швейцарские часы", 420, "WATCH", 3),
    ],
    "ВАННАЯ": [
        ("Рулон бумаги", 65, "TP", 1),
        ("Элитный шампунь", 150, "SHAMPOO", 2),
        ("Золотой ершик", 350, "BRUSH", 3),
    ],
    "КУХНЯ": [
        ("Губка для посуды", 60, "SPONGE", 1),
        ("Лопатка шефа", 130, "SPATULA", 2),
        ("Огурцы 1998 года", 290, "PICKLES", 3),
    ],
    "ГОСТИНАЯ": [
        ("Пульт от ТВ", 110, "PHONE", 1),
        ("Игровая консоль", 320, "GPU", 2),
        ("Золотая статуэтка", 480, "STATUE", 3),
    ],
    "КАБИНЕТ": [
        ("Папка с отчетом", 140, "TICKET", 1),
        ("Пачка купюр", 340, "CASH", 2),
        ("Видеокарта 4090", 560, "GPU", 3),
    ],
    "ЗАЛ_ВИТРИН": [
        ("Серебряное кольцо", 180, "RING", 1),
        ("Золотое ожерелье", 410, "NECKLACE", 2),
        ("Королевская диадема", 680, "CROWN", 3),
    ],
    "СЕЙФОВАЯ": [
        ("Шкатулка камней", 250, "RING", 1),
        ("Рубиновое колье", 490, "NECKLACE", 2),
        ("Слиток платины", 760, "GOLD_BAR", 3),
    ],
    "МАСТЕРСКАЯ": [
        ("Оправа с камнем", 190, "RING", 1),
        ("Ювелирные часы", 430, "WATCH", 2),
        ("Алмаз 'Слеза'", 690, "RING", 3),
    ],
    "КАССЫ": [
        ("Мешок мелочи", 160, "CASH", 1),
        ("Пачка долларов", 380, "CASH", 2),
        ("Кейс с валютой", 640, "CASH", 3),
    ],
    "ХРАНИЛИЩЕ": [
        ("Банковский вексель", 260, "TICKET", 1),
        ("Брикет евро", 520, "CASH", 2),
        ("Золотой слиток", 820, "GOLD_BAR", 3),
    ],
    "ГАЛЕРЕЯ": [
        ("Эскиз художника", 210, "PAINTING", 1),
        ("Редкий портрет", 470, "PAINTING", 2),
        ("Шедевр Ренессанса", 790, "PAINTING", 3),
    ],
    "ЗАЛ_СТАТУЙ": [
        ("Глиняная амфора", 220, "STATUE", 1),
        ("Античный бюст", 510, "STATUE", 2),
        ("Золотой идол", 850, "CROWN", 3),
    ],
    "ГАРАЖ": [
        ("Набор ключей", 200, "CAR_KEY", 1),
        ("Титановый диск", 480, "GPU", 2),
        ("Ключи от спорткара", 920, "CAR_KEY", 3),
    ],
    "ОХРАНА": [
        ("Рация охраны", 150, "PHONE", 1),
        ("Планшет камер", 310, "GPU", 2),
        ("Мастер-ключ", 500, "CAR_KEY", 3),
    ],
    "АРХИВ": [
        ("Старая газета", 130, "TICKET", 1),
        ("Раритетный фолиант", 390, "TICKET", 2),
        ("Императорская печать", 660, "GOLD_BAR", 3),
    ],
}

ROOM_THEMES = {
    "ГОСТИНАЯ": {
        "color": (62, 46, 36),
        "items": [
            ("Диван", 125, 55, (135, 48, 58), "WALL_LONG", False),
            ("Тумба ТВ", 105, 38, (42, 44, 52), "WALL_LONG", False),
            ("Столик", 70, 50, (120, 85, 50), "CENTER", False),
        ],
    },
    "КУХНЯ": {
        "color": (52, 56, 64),
        "items": [
            ("Холод.", 56, 56, (195, 205, 215), "WALL_LONG", False),
            ("Плита", 115, 44, (130, 135, 145), "WALL_LONG", False),
            ("Стол", 95, 60, (125, 85, 50), "CENTER", False),
        ],
    },
    "ВАННАЯ": {
        "color": (42, 62, 72),
        "items": [
            ("Ванна", 125, 56, (210, 230, 245), "WALL_LONG", False),
            ("Раковина", 65, 38, (180, 205, 220), "WALL_LONG", False),
            ("Унитаз", 42, 52, (235, 240, 245), "WALL_HEAD", False),
        ],
    },
    "СПАЛЬНЯ": {
        "color": (58, 42, 52),
        "items": [
            ("Кровать", 96, 116, (65, 95, 145), "WALL_HEAD", True),
            ("Шкаф", 125, 46, (95, 65, 40), "WALL_LONG", True),
            ("Тумбочка", 48, 38, (110, 75, 45), "WALL_LONG", False),
        ],
    },
    "КАБИНЕТ": {
        "color": (48, 54, 44),
        "items": [
            ("Шкаф", 120, 46, (85, 58, 35), "WALL_LONG", True),
            ("Стол ПК", 96, 56, (105, 70, 42), "CENTER", False),
            ("Диван", 110, 50, (90, 65, 50), "WALL_LONG", False),
        ],
    },
    "ЗАЛ_ВИТРИН": {
        "color": (48, 44, 62),
        "items": [
            ("Витрина", 120, 48, (90, 165, 210), "CENTER", False),
            ("Сейф", 64, 54, (75, 82, 95), "WALL_LONG", False),
            ("Шкаф", 115, 46, (85, 60, 45), "WALL_LONG", True),
        ],
    },
    "СЕЙФОВАЯ": {
        "color": (42, 46, 54),
        "items": [
            ("Сейф", 75, 60, (80, 88, 102), "WALL_LONG", False),
            ("Стеллаж", 120, 44, (110, 115, 125), "WALL_LONG", False),
            ("Витрина", 110, 48, (95, 175, 215), "CENTER", False),
        ],
    },
    "МАСТЕРСКАЯ": {
        "color": (56, 50, 44),
        "items": [
            ("Верстак", 105, 54, (135, 95, 55), "CENTER", False),
            ("Шкаф", 120, 46, (90, 62, 38), "WALL_LONG", True),
            ("Сейф", 62, 52, (75, 82, 95), "WALL_LONG", False),
        ],
    },
    "КАССЫ": {
        "color": (46, 54, 58),
        "items": [
            ("Банкомат", 62, 48, (50, 130, 180), "WALL_LONG", False),
            ("Стойка", 130, 46, (100, 75, 55), "CENTER", False),
            ("Шкаф", 115, 46, (80, 60, 45), "WALL_LONG", True),
        ],
    },
    "ХРАНИЛИЩЕ": {
        "color": (38, 42, 50),
        "items": [
            ("Золотой поддон", 105, 65, (215, 175, 45), "CENTER", False),
            ("Сейф", 76, 58, (85, 92, 108), "WALL_LONG", False),
            ("Стеллаж", 120, 44, (105, 110, 120), "WALL_LONG", False),
        ],
    },
    "ГАЛЕРЕЯ": {
        "color": (64, 42, 46),
        "items": [
            ("Картина-стенд", 125, 44, (165, 125, 55), "WALL_LONG", False),
            ("Постамент", 64, 64, (195, 195, 205), "CENTER", False),
            ("Шкаф", 115, 46, (85, 58, 38), "WALL_LONG", True),
        ],
    },
    "ЗАЛ_СТАТУЙ": {
        "color": (52, 50, 60),
        "items": [
            ("Постамент", 68, 68, (205, 205, 215), "CENTER", False),
            ("Витрина", 120, 48, (95, 170, 210), "WALL_LONG", False),
            ("Шкаф", 115, 46, (85, 58, 38), "WALL_LONG", True),
        ],
    },
    "ГАРАЖ": {
        "color": (44, 46, 50),
        "items": [
            ("Спорткар", 155, 82, (210, 45, 55), "CENTER", False),
            ("Стеллаж", 120, 44, (95, 100, 110), "WALL_LONG", False),
            ("Шкаф", 115, 46, (75, 80, 90), "WALL_LONG", True),
        ],
    },
    "ОХРАНА": {
        "color": (42, 48, 56),
        "items": [
            ("Верстак", 105, 54, (75, 95, 120), "CENTER", False),
            ("Шкаф", 115, 46, (75, 82, 95), "WALL_LONG", True),
            ("Диван", 110, 50, (80, 60, 65), "WALL_LONG", False),
        ],
    },
    "АРХИВ": {
        "color": (54, 48, 40),
        "items": [
            ("Стеллаж", 125, 44, (110, 80, 50), "WALL_LONG", False),
            ("Шкаф", 120, 46, (90, 62, 38), "WALL_LONG", True),
            ("Верстак", 85, 50, (125, 90, 52), "CENTER", False),
        ],
    },
}

GUARD_SKINS = ["GRANNY", "TINFOIL", "GAMER", "DED"]


def load_save():
  default_data = {
      "reputation": 0,
      "unlocked_classes": ["PICKPOCKET"],
      "meta_speed": 0,
      "meta_bag": 0,
      "meta_stealth": 0,
      "loc_records": {loc["id"]: {"floor": 0, "cash": 0} for loc in LOCATIONS},
      "history": [],
  }
  if os.path.exists(SAVE_FILE):
    try:
      with open(SAVE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
      for k, v in default_data.items():
        if k not in data:
          data[k] = v
      for loc in LOCATIONS:
        if loc["id"] not in data["loc_records"]:
          data["loc_records"][loc["id"]] = {"floor": 0, "cash": 0}
      return data
    except Exception:
      return default_data
  return default_data


def write_save(data):
  try:
    with open(SAVE_FILE, "w", encoding="utf-8") as f:
      json.dump(data, f, ensure_ascii=False, indent=2)
  except Exception:
    pass


save_data = load_save()


def record_run_result(loc_obj, floor_num, total_cash, rep_earned):
  save_data["reputation"] += rep_earned
  rec = save_data["loc_records"][loc_obj["id"]]
  if floor_num > rec["floor"]:
    rec["floor"] = floor_num
  if total_cash > rec["cash"]:
    rec["cash"] = total_cash

  save_data["history"].append({
      "loc_name": loc_obj["name"],
      "floor": floor_num,
      "cash": total_cash,
      "rep": rep_earned,
      "date": datetime.now().strftime("%d.%m.%Y %H:%M"),
  })
  save_data["history"].sort(key=lambda x: (x["floor"], x["cash"]), reverse=True)
  save_data["history"] = save_data["history"][:8]
  write_save(save_data)


def make_wall_with_door(x1, y1, x2, y2, door_size=88):
  thickness = 16
  if x1 == x2:
    door_pos = random.randint(y1 + 35, y2 - door_size - 35)
    wall_parts = [
        pygame.Rect(x1 - thickness // 2, y1, thickness, door_pos - y1),
        pygame.Rect(
            x1 - thickness // 2,
            door_pos + door_size,
            thickness,
            y2 - (door_pos + door_size),
        ),
    ]
    door_obj = {
        "rect": pygame.Rect(x1 - 7, door_pos, 14, door_size),
        "zone": pygame.Rect(x1 - 45, door_pos - 10, 90, door_size + 20),
        "open": False,
        "vertical": True,
        "is_secret": False,
    }
    return wall_parts, door_obj
  else:
    door_pos = random.randint(x1 + 35, x2 - door_size - 35)
    wall_parts = [
        pygame.Rect(x1, y1 - thickness // 2, door_pos - x1, thickness),
        pygame.Rect(
            door_pos + door_size,
            y1 - thickness // 2,
            x2 - (door_pos + door_size),
            thickness,
        ),
    ]
    door_obj = {
        "rect": pygame.Rect(door_pos, y1 - 7, door_size, 14),
        "zone": pygame.Rect(door_pos - 10, y1 - 45, door_size + 20, 90),
        "open": False,
        "vertical": False,
        "is_secret": False,
    }
    return wall_parts, door_obj


GRID_CELL = 24
GRID_COLS = MAP_W // GRID_CELL
GRID_ROWS = MAP_H // GRID_CELL


def build_nav_grid(solid_obstacles):
  grid = [[False] * GRID_COLS for _ in range(GRID_ROWS)]
  for r in range(GRID_ROWS):
    for c in range(GRID_COLS):
      cell_rect = pygame.Rect(
          c * GRID_CELL + 2, r * GRID_CELL + 2, GRID_CELL - 4, GRID_CELL - 4
      )
      if any(cell_rect.colliderect(obs) for obs in solid_obstacles):
        grid[r][c] = True
  return grid


def find_path_astar(start_pos, goal_pos, nav_grid):
  sc = max(1, min(GRID_COLS - 2, int(start_pos[0] // GRID_CELL)))
  sr = max(1, min(GRID_ROWS - 2, int(start_pos[1] // GRID_CELL)))
  gc = max(1, min(GRID_COLS - 2, int(goal_pos[0] // GRID_CELL)))
  gr = max(1, min(GRID_ROWS - 2, int(goal_pos[1] // GRID_CELL)))

  if nav_grid[gr][gc]:
    found = False
    for rad in range(1, 5):
      for dr in range(-rad, rad + 1):
        for dc in range(-rad, rad + 1):
          nr, nc = gr + dr, gc + dc
          if 0 <= nr < GRID_ROWS and 0 <= nc < GRID_COLS and not nav_grid[nr][nc]:
            gr, gc = nr, nc
            found = True
            break
        if found:
          break
      if found:
        break

  if nav_grid[sr][sc]:
    for dr in range(-2, 3):
      for dc in range(-2, 3):
        nr, nc = sr + dr, sc + dc
        if 0 <= nr < GRID_ROWS and 0 <= nc < GRID_COLS and not nav_grid[nr][nc]:
          sr, sc = nr, nc
          break

  start = (sr, sc)
  goal = (gr, gc)
  if start == goal:
    return [goal_pos]

  open_heap = [(0, start)]
  came_from = {}
  g_score = {start: 0}

  neighbors = [
      (-1, 0, 1.0),
      (1, 0, 1.0),
      (0, -1, 1.0),
      (0, 1, 1.0),
      (-1, -1, 1.41),
      (-1, 1, 1.41),
      (1, -1, 1.41),
      (1, 1, 1.41),
  ]

  steps = 0
  while open_heap and steps < 1400:
    steps += 1
    _, current = heapq.heappop(open_heap)
    if current == goal:
      path = []
      while current in came_from:
        pr, pc = current
        path.append(
            (pc * GRID_CELL + GRID_CELL // 2, pr * GRID_CELL + GRID_CELL // 2)
        )
        current = came_from[current]
      path.reverse()
      return path

    cr, cc = current
    for dr, dc, cost in neighbors:
      nr, nc = cr + dr, cc + dc
      if 0 <= nr < GRID_ROWS and 0 <= nc < GRID_COLS and not nav_grid[nr][nc]:
        if dr != 0 and dc != 0:
          if nav_grid[cr + dr][cc] or nav_grid[cr][cc + dc]:
            continue
        tentative_g = g_score[current] + cost
        if tentative_g < g_score.get((nr, nc), 999999):
          came_from[(nr, nc)] = current
          g_score[(nr, nc)] = tentative_g
          h = math.hypot(gr - nr, gc - nc)
          heapq.heappush(open_heap, (tentative_g + h, (nr, nc)))

  return [goal_pos]


def generate_level(loc_obj, floor, stealth_lvl, mod_id, has_eagle_eye):
  pad = 40
  left, top = pad, pad
  right, bottom = MAP_W - pad, MAP_H - pad

  layout = random.choice(["LONG_CORRIDOR", "T_CORRIDOR", "SIX_ROOMS"])
  interior_doors = []

  if layout == "LONG_CORRIDOR":
    cy1 = random.randint(370, 420)
    cy2 = cy1 + random.randint(155, 185)
    vx1 = random.randint(460, 520)
    vx2 = random.randint(920, 1000)
    hall_rect = pygame.Rect(left, cy1, right - left, cy2 - cy1)
    other_rects = [
        pygame.Rect(left, top, vx1 - left, cy1 - top),
        pygame.Rect(vx1, top, vx2 - vx1, cy1 - top),
        pygame.Rect(vx2, top, right - vx2, cy1 - top),
        pygame.Rect(left, cy2, vx1 - left, bottom - cy2),
        pygame.Rect(vx1, cy2, vx2 - vx1, bottom - cy2),
        pygame.Rect(vx2, cy2, right - vx2, bottom - cy2),
    ]
    connections = [
        (left, cy1, vx1, cy1),
        (vx1, cy1, vx2, cy1),
        (vx2, cy1, right, cy1),
        (left, cy2, vx1, cy2),
        (vx1, cy2, vx2, cy2),
        (vx2, cy2, right, cy2),
    ]
    solid_dividers = [
        (vx1, top, vx1, cy1),
        (vx2, top, vx2, cy1),
        (vx1, cy2, vx1, bottom),
        (vx2, cy2, vx2, bottom),
    ]
  elif layout == "T_CORRIDOR":
    cx1 = random.randint(600, 650)
    cx2 = cx1 + random.randint(155, 185)
    hy1 = random.randint(340, 390)
    hy2 = random.randint(640, 690)
    hall_rect = pygame.Rect(cx1, top, cx2 - cx1, bottom - top)
    other_rects = [
        pygame.Rect(left, top, cx1 - left, hy1 - top),
        pygame.Rect(left, hy1, cx1 - left, hy2 - hy1),
        pygame.Rect(left, hy2, cx1 - left, bottom - hy2),
        pygame.Rect(cx2, top, right - cx2, hy1 - top),
        pygame.Rect(cx2, hy1, right - cx2, hy2 - hy1),
        pygame.Rect(cx2, hy2, right - cx2, bottom - hy2),
    ]
    connections = [
        (cx1, top, cx1, hy1),
        (cx1, hy1, cx1, hy2),
        (cx1, hy2, cx1, bottom),
        (cx2, top, cx2, hy1),
        (cx2, hy1, cx2, hy2),
        (cx2, hy2, cx2, bottom),
    ]
    solid_dividers = [
        (left, hy1, cx1, hy1),
        (left, hy2, cx1, hy2),
        (cx2, hy1, right, hy1),
        (cx2, hy2, right, hy2),
    ]
  else:
    vx1 = random.randint(450, 510)
    vx2 = random.randint(930, 1000)
    hy = random.randint(480, 550)
    hall_rect = pygame.Rect(left, top, vx1 - left, hy - top)
    other_rects = [
        pygame.Rect(vx1, top, vx2 - vx1, hy - top),
        pygame.Rect(vx2, top, right - vx2, hy - top),
        pygame.Rect(left, hy, vx1 - left, bottom - hy),
        pygame.Rect(vx1, hy, vx2 - vx1, bottom - hy),
        pygame.Rect(vx2, hy, right - vx2, bottom - hy),
    ]
    connections = [
        (vx1, top, vx1, hy),
        (left, hy, vx1, hy),
        (vx2, top, vx2, hy),
        (vx1, hy, vx2, hy),
        (vx2, hy, right, hy),
    ]
    solid_dividers = [
        (vx1, hy, vx1, bottom),
        (vx2, hy, vx2, bottom),
    ]

  door_w = 80
  door_x = hall_rect.left + 30
  exit_door = {
      "rect": pygame.Rect(door_x, top - 20, door_w, 20),
      "escape_zone": pygame.Rect(door_x, top - 34, door_w, 24),
      "open": False,
  }

  walls = [
      pygame.Rect(left - 20, top - 20, (door_x - (left - 20)), 20),
      pygame.Rect(
          door_x + door_w, top - 20, (right + 20) - (door_x + door_w), 20
      ),
      pygame.Rect(left - 20, bottom, (right - left) + 40, 20),
      pygame.Rect(left - 20, top, 20, bottom - top),
      pygame.Rect(right, top, 20, bottom - top),
  ]

  for x1, y1, x2, y2 in solid_dividers:
    if x1 == x2:
      walls.append(pygame.Rect(x1 - 8, y1, 16, y2 - y1))
    else:
      walls.append(pygame.Rect(x1, y1 - 8, x2 - x1, 16))

  for x1, y1, x2, y2 in connections:
    w_parts, d_obj = make_wall_with_door(x1, y1, x2, y2)
    walls.extend(w_parts)
    interior_doors.append(d_obj)

  r_pool = loc_obj["rooms"]
  rooms = [("КОРИДОР", hall_rect, (54, 44, 38), "CORRIDOR")]
  for idx, rect in enumerate(other_rects):
    t_name = r_pool[idx % len(r_pool)]
    role = "SECRET" if idx == len(other_rects) - 1 else "NORMAL"
    rooms.append((t_name, rect, ROOM_THEMES[t_name]["color"], role))

  secret_rect = rooms[-1][1]
  for d_obj in interior_doors:
    if secret_rect.inflate(24, 24).colliderect(d_obj["rect"]):
      d_obj["is_secret"] = True
      break

  spawn_pos = (door_x + door_w // 2 - 12, top + 24)
  safe_zone = pygame.Rect(door_x - 60, top, door_w + 120, 145)

  furniture = []
  door_zones = [d["zone"] for d in interior_doors]
  forbidden_zones = door_zones + [safe_zone]

  for r_name, r_rect, _, r_role in rooms[1:]:
    in_left = r_rect.left + (0 if r_rect.left == left else 8)
    in_right = r_rect.right - (0 if r_rect.right == right else 8)
    in_top = r_rect.top + (0 if r_rect.top == top else 8)
    in_bottom = r_rect.bottom - (0 if r_rect.bottom == bottom else 8)

    for item_name, length, depth, icol, place_type, is_hide in ROOM_THEMES[
        r_name
    ]["items"]:
      for _ in range(55):
        if place_type == "CENTER":
          side = "CENTER"
          w, h = (
              (length, depth)
              if random.choice([True, False])
              else (depth, length)
          )
          if (in_right - in_left) - w < 70 or (in_bottom - in_top) - h < 70:
            continue
          fx = random.randint(in_left + 35, in_right - w - 35)
          fy = random.randint(in_top + 35, in_bottom - h - 35)
        else:
          side = random.choice(["TOP", "BOTTOM", "LEFT", "RIGHT"])
          if side in ["TOP", "BOTTOM"]:
            w, h = length, depth
            if (in_right - in_left) - w < 20:
              continue
            fx = random.randint(in_left + 8, in_right - w - 8)
            fy = (in_top + 2) if side == "TOP" else (in_bottom - h - 2)
          else:
            w, h = depth, length
            if (in_bottom - in_top) - h < 20:
              continue
            fx = (in_left + 2) if side == "LEFT" else (in_right - w - 2)
            fy = random.randint(in_top + 8, in_bottom - h - 8)

        f_rect = pygame.Rect(fx, fy, w, h)
        existing_furn = [f["rect"].inflate(24, 24) for f in furniture]

        if (
            not any(f_rect.colliderect(w_obj) for w_obj in walls)
            and not any(f_rect.colliderect(fz) for fz in forbidden_zones)
            and not any(f_rect.colliderect(ef) for ef in existing_furn)
        ):
          can_search = item_name not in (
              "Унитаз",
              "Раковина",
              "Постамент",
              "Спорткар",
              "Верстак",
          )
          furniture.append({
              "rect": f_rect,
              "name": item_name,
              "room": r_name,
              "color": icol,
              "side": side,
              "searchable": can_search,
              "searched": False,
              "hide_spot": is_hide,
              "is_workbench": (item_name == "Верстак"),
          })
          break

  solid_obstacles = walls + [f["rect"] for f in furniture]

  floor_decor = [{
      "type": "DOORMAT",
      "rect": pygame.Rect(door_x, top + 2, door_w, 24),
      "solid": False,
  }]

  for r_name, r_rect, _, _ in rooms[1:]:
    if r_name in ("ГОСТИНАЯ", "СПАЛЬНЯ", "КАБИНЕТ", "ГАЛЕРЕЯ", "ЗАЛ_ВИТРИН"):
      rw = min(150, r_rect.w - 70)
      rh = min(100, r_rect.h - 70)
      if rw > 60 and rh > 50:
        rug_rect = pygame.Rect(
            r_rect.centerx - rw // 2, r_rect.centery - rh // 2, rw, rh
        )
        rug_col = (
            (135, 42, 52)
            if r_name in ("ГОСТИНАЯ", "ГАЛЕРЕЯ")
            else ((95, 52, 115) if r_name == "СПАЛЬНЯ" else (48, 92, 68))
        )
        floor_decor.append({
            "type": "RUG",
            "rect": rug_rect,
            "color": rug_col,
            "solid": False,
        })
    elif r_name == "ВАННАЯ":
      floor_decor.append({
          "type": "BATH_MAT",
          "rect": pygame.Rect(r_rect.centerx - 40, r_rect.centery - 25, 80, 50),
          "solid": False,
      })

    for d_type, is_solid in [
        (random.choice(["LAMP", "VASE", "BOX", "PLANT"]), True),
        (random.choice(["MAGAZINE", "SLIPPERS"]), False),
    ]:
      for _ in range(20):
        dx = random.randint(r_rect.left + 26, r_rect.right - 48)
        dy = random.randint(r_rect.top + 26, r_rect.bottom - 48)
        d_rect = pygame.Rect(dx, dy, 24, 24)
        if (
            not any(d_rect.colliderect(obs) for obs in solid_obstacles)
            and not any(d_rect.colliderect(dz) for dz in forbidden_zones)
            and not any(
                d_rect.colliderect(fd["rect"].inflate(14, 14))
                for fd in floor_decor
                if fd.get("solid")
            )
        ):
          floor_decor.append({"type": d_type, "rect": d_rect, "solid": is_solid})
          if is_solid:
            solid_obstacles.append(d_rect)
          break

  nav_grid = build_nav_grid(solid_obstacles)

  loot_items = []
  max_tier = 1 if floor == 1 else (2 if floor == 2 else 3)
  floor_mult = loc_obj["base_mult"] * (1.0 + (floor - 1) * 0.25)

  for r_name, r_rect, _, r_role in rooms[1:]:
    pool = ROOM_LOOT.get(r_name, ROOM_LOOT["ГОСТИНАЯ"])
    if r_role == "SECRET":
      valid_pool = [it for it in pool if it[3] == 3] or pool
    else:
      valid_pool = [it for it in pool if it[3] <= max_tier] or pool

    for _ in range(25):
      lx = random.randint(r_rect.left + 25, r_rect.right - 45)
      ly = random.randint(r_rect.top + 25, r_rect.bottom - 45)
      l_rect = pygame.Rect(lx, ly, 24, 24)
      if (
          not any(l_rect.colliderect(fz) for fz in forbidden_zones)
          and not any(l_rect.colliderect(obs) for obs in solid_obstacles)
          and not any(l_rect.colliderect(it["rect"]) for it in loot_items)
      ):
        name, base_price, sprite_id, tier = random.choice(valid_pool)
        price = int(base_price * floor_mult)
        unidentified = (tier >= 3) and (not has_eagle_eye)
        loot_items.append({
            "rect": l_rect,
            "name": name,
            "price": price,
            "sprite": sprite_id,
            "unidentified": unidentified,
        })
        break

  base_guards = 2 + (floor - 1) // 2 + (1 if mod_id == "HARDCORE" else 0)
  num_guards = min(base_guards, 5)
  vision_reduction = stealth_lvl * 14
  fov_reduction = stealth_lvl * 3

  normal_rooms = [r for r in rooms[1:] if r[3] != "SECRET"]
  guards = []
  for i in range(num_guards):
    is_boss = (floor % 3 == 0) and (i == 0)
    schedule_rooms = random.sample(normal_rooms, min(4, len(normal_rooms)))
    schedule_pts = []
    for _, sr_rect, _, _ in schedule_rooms:
      for _ in range(25):
        tx = random.randint(sr_rect.left + 35, sr_rect.right - 35)
        ty = random.randint(sr_rect.top + 35, sr_rect.bottom - 35)
        g_box = pygame.Rect(tx - 15, ty - 15, 30, 30)
        if not g_box.colliderect(safe_zone) and not any(
            g_box.colliderect(obs) for obs in solid_obstacles
        ):
          schedule_pts.append((float(tx), float(ty)))
          break
    if not schedule_pts:
      schedule_pts = [(float(rooms[0][1].centerx), float(rooms[0][1].centery))]

    gx, gy = schedule_pts[0]
    dist_val = max(95, min(195 + floor * 7, 265) - vision_reduction)
    if mod_id == "BLACKOUT":
      dist_val = int(dist_val * 0.72)
    if is_boss:
      dist_val = int(dist_val * 1.25)

    spd_mult = 1.25 if mod_id in ("BLACKOUT", "HARDCORE") else 1.0
    guards.append({
        "pos": [gx, gy],
        "angle": float(random.randint(0, 359)),
        "schedule": schedule_pts,
        "sched_idx": 0,
        "path": [],
        "repath_timer": 0,
        "state": "PATROL",
        "alert_timer": 0,
        "investigate_pos": None,
        "wait_timer": random.randint(25, 65),
        "walk_speed": (1.4 + min(floor * 0.05, 0.7)) * spd_mult,
        "chase_speed": (2.9 + min(floor * 0.06, 0.8)) * spd_mult,
        "dist": dist_val,
        "fov": max(26, (58 if is_boss else 50) - fov_reduction),
        "skin": "BOSS" if is_boss else GUARD_SKINS[(i + floor) % len(GUARD_SKINS)],
        "is_boss": is_boss,
    })

  return (
      rooms,
      walls,
      interior_doors,
      furniture,
      loot_items,
      guards,
      exit_door,
      spawn_pos,
      floor_decor,
      nav_grid,
  )


def angle_diff(target, current):
  return (target - current + 180) % 360 - 180


def check_line_of_sight(p1, p2, walls, closed_doors):
  for w in walls:
    if w.clipline(p1, p2):
      return False
  for d in closed_doors:
    if d.clipline(p1, p2):
      return False
  return True


def check_guard_sees_player(
    guard, p_rect, player_hidden, walls, closed_doors, crouching=False
):
  if player_hidden:
    return False
  px, py = p_rect.center
  gx, gy = guard["pos"]
  dx, dy = px - gx, py - gy
  dist = math.hypot(dx, dy)
  eff_dist = guard["dist"] * (0.70 if crouching else 1.0)
  if dist > eff_dist:
    return False
  ang = math.degrees(math.atan2(dy, dx))
  if abs(angle_diff(ang, guard["angle"])) >= guard["fov"] / 2:
    return False
  return check_line_of_sight((gx, gy), (px, py), walls, closed_doors)


def s_rect(x, y, w, h):
  return pygame.Rect(
      int(x // PIXEL_SCALE),
      int(y // PIXEL_SCALE),
      max(1, int(w // PIXEL_SCALE)),
      max(1, int(h // PIXEL_SCALE)),
  )


def draw_loot_2d_model(
    surface, sprite_id, cx, cy, show_glow=True, is_hud=False, unid=False
):
  if is_hud:
    px, py = int(cx), int(cy)
    sc = 2
  else:
    px = int(cx // PIXEL_SCALE)
    py = int(cy // PIXEL_SCALE)
    sc = 1

  if show_glow and not is_hud:
    pygame.draw.circle(surface, (255, 235, 130), (px, py), 8, 1)

  if unid:
    pygame.draw.rect(
        surface, (135, 75, 185), (px - 5 * sc, py - 4 * sc, 10 * sc, 8 * sc)
    )
    pygame.draw.rect(
        surface, (220, 175, 255), (px - 5 * sc, py - 4 * sc, 10 * sc, 8 * sc), 1
    )
    q = px_font.render("?", False, (255, 245, 130))
    surface.blit(q, (px - q.get_width() // 2, py - q.get_height() // 2))
    return

  if sprite_id == "BRUSH":
    pygame.draw.line(
        surface,
        (255, 225, 60),
        (px - 4 * sc, py - 4 * sc),
        (px + sc, py + sc),
        2 * sc,
    )
    pygame.draw.circle(
        surface, (255, 190, 0), (px + 3 * sc, py + 3 * sc), 3 * sc
    )
  elif sprite_id == "PICKLES":
    pygame.draw.rect(
        surface, (90, 215, 105), (px - 4 * sc, py - 4 * sc, 8 * sc, 9 * sc)
    )
    pygame.draw.rect(
        surface, (220, 65, 65), (px - 4 * sc, py - 6 * sc, 8 * sc, 2 * sc)
    )
  elif sprite_id == "TICKET":
    pygame.draw.rect(
        surface, (245, 235, 195), (px - 6 * sc, py - 3 * sc, 12 * sc, 7 * sc)
    )
    pygame.draw.rect(
        surface, (70, 150, 90), (px - 6 * sc, py - 3 * sc, 12 * sc, 7 * sc), 1
    )
  elif sprite_id == "GPU":
    pygame.draw.rect(
        surface, (38, 44, 54), (px - 6 * sc, py - 4 * sc, 12 * sc, 8 * sc)
    )
    pygame.draw.circle(surface, (0, 235, 255), (px - 3 * sc, py), 2 * sc)
    pygame.draw.circle(surface, (0, 235, 255), (px + 3 * sc, py), 2 * sc)
  elif sprite_id == "ALARM":
    pygame.draw.circle(surface, (225, 65, 65), (px, py + sc), 4 * sc)
    pygame.draw.circle(surface, (245, 245, 250), (px, py + sc), 2 * sc)
  elif sprite_id == "PHONE":
    pygame.draw.rect(
        surface, (30, 35, 45), (px - 3 * sc, py - 5 * sc, 6 * sc, 10 * sc)
    )
    pygame.draw.rect(
        surface, (90, 195, 255), (px - 2 * sc, py - 4 * sc, 4 * sc, 7 * sc)
    )
  elif sprite_id == "WATCH":
    pygame.draw.rect(
        surface, (110, 75, 45), (px - 2 * sc, py - 6 * sc, 4 * sc, 12 * sc)
    )
    pygame.draw.circle(surface, (255, 215, 70), (px, py), 3 * sc)
  elif sprite_id == "TP":
    pygame.draw.rect(
        surface, (240, 242, 248), (px - 4 * sc, py - 3 * sc, 8 * sc, 7 * sc)
    )
  elif sprite_id == "SHAMPOO":
    pygame.draw.rect(
        surface, (95, 210, 185), (px - 3 * sc, py - 3 * sc, 6 * sc, 8 * sc)
    )
  elif sprite_id == "SPATULA":
    pygame.draw.line(
        surface, (190, 195, 205), (px - 4 * sc, py + 4 * sc), (px, py), 2 * sc
    )
    pygame.draw.rect(
        surface, (60, 65, 75), (px - sc, py - 5 * sc, 5 * sc, 5 * sc)
    )
  elif sprite_id == "SPONGE":
    pygame.draw.rect(
        surface, (255, 225, 50), (px - 5 * sc, py - 3 * sc, 10 * sc, 6 * sc)
    )
    pygame.draw.rect(
        surface, (75, 175, 85), (px - 5 * sc, py + 2 * sc, 10 * sc, 2 * sc)
    )
  elif sprite_id == "RING":
    pygame.draw.circle(
        surface, (255, 215, 60), (px, py + sc), 4 * sc, max(1, sc)
    )
    pygame.draw.circle(surface, (110, 240, 255), (px, py - 3 * sc), 2 * sc)
  elif sprite_id == "NECKLACE":
    pygame.draw.circle(
        surface, (255, 215, 60), (px, py), 4 * sc, max(1, sc)
    )
    pygame.draw.circle(surface, (255, 65, 95), (px, py + 4 * sc), 2 * sc)
  elif sprite_id == "CROWN":
    pts = [
        (px - 5 * sc, py + 3 * sc),
        (px - 5 * sc, py - 3 * sc),
        (px, py - 4 * sc),
        (px + 5 * sc, py - 3 * sc),
        (px + 5 * sc, py + 3 * sc),
    ]
    pygame.draw.polygon(surface, (255, 215, 50), pts)
  elif sprite_id == "GOLD_BAR":
    pts = [
        (px - 4 * sc, py - 3 * sc),
        (px + 4 * sc, py - 3 * sc),
        (px + 6 * sc, py + 3 * sc),
        (px - 6 * sc, py + 3 * sc),
    ]
    pygame.draw.polygon(surface, (255, 205, 40), pts)
  elif sprite_id == "CASH":
    pygame.draw.rect(
        surface, (75, 185, 95), (px - 6 * sc, py - 3 * sc, 12 * sc, 7 * sc)
    )
    pygame.draw.rect(
        surface, (235, 240, 235), (px - sc, py - 3 * sc, 2 * sc, 7 * sc)
    )
  elif sprite_id == "PAINTING":
    pygame.draw.rect(
        surface, (180, 130, 50), (px - 5 * sc, py - 6 * sc, 10 * sc, 12 * sc)
    )
    pygame.draw.rect(
        surface, (65, 115, 185), (px - 3 * sc, py - 4 * sc, 6 * sc, 8 * sc)
    )
  elif sprite_id == "STATUE":
    pygame.draw.rect(
        surface, (150, 155, 165), (px - 4 * sc, py + 2 * sc, 8 * sc, 3 * sc)
    )
    pygame.draw.circle(surface, (225, 225, 235), (px, py - 2 * sc), 3 * sc)
  else:
    pygame.draw.circle(surface, (40, 45, 55), (px - 2 * sc, py), 3 * sc)
    pygame.draw.line(
        surface, (210, 215, 225), (px + sc, py), (px + 6 * sc, py), 2 * sc
    )


def draw_room_floor_and_decor(surface, rooms, floor_decor, cx_int, cy_int):
  for r_name, r_rect, r_col, _ in rooms:
    draw_r = s_rect(r_rect.x - cx_int, r_rect.y - cy_int, r_rect.w, r_rect.h)
    pygame.draw.rect(surface, r_col, draw_r)

    if r_name in ("КУХНЯ", "ВАННАЯ", "ЗАЛ_ВИТРИН", "СЕЙФОВАЯ", "ХРАНИЛИЩЕ"):
      tile = 14
      alt_col = (
          min(255, r_col[0] + 14),
          min(255, r_col[1] + 14),
          min(255, r_col[2] + 14),
      )
      for ix, tx in enumerate(range(draw_r.left, draw_r.right, tile)):
        for iy, ty in enumerate(range(draw_r.top, draw_r.bottom, tile)):
          if (ix + iy) % 2 == 0:
            tw = min(tile, draw_r.right - tx)
            th = min(tile, draw_r.bottom - ty)
            pygame.draw.rect(surface, alt_col, (tx, ty, tw, th))
    else:
      plank_h = 8
      plank_w = 28
      seam_col = (
          max(0, r_col[0] - 12),
          max(0, r_col[1] - 12),
          max(0, r_col[2] - 12),
      )
      for row_idx, ty in enumerate(range(draw_r.top, draw_r.bottom, plank_h)):
        pygame.draw.line(
            surface, seam_col, (draw_r.left, ty), (draw_r.right, ty), 1
        )
        offset = (row_idx % 2) * (plank_w // 2)
        for tx in range(draw_r.left + offset, draw_r.right, plank_w):
          pygame.draw.line(
              surface,
              seam_col,
              (tx, ty),
              (tx, min(draw_r.bottom, ty + plank_h)),
              1,
          )

    if r_name == "КОРИДОР":
      runner = (
          draw_r.inflate(-16, -24)
          if draw_r.w > draw_r.h
          else draw_r.inflate(-24, -16)
      )
      if runner.w > 10 and runner.h > 10:
        pygame.draw.rect(surface, (115, 38, 45), runner)
        pygame.draw.rect(surface, (215, 175, 75), runner.inflate(-4, -4), 1)

  for dec in floor_decor:
    dr = s_rect(
        dec["rect"].x - cx_int,
        dec["rect"].y - cy_int,
        dec["rect"].w,
        dec["rect"].h,
    )
    dtype = dec["type"]
    if dtype == "RUG":
      pygame.draw.rect(surface, dec["color"], dr)
      pygame.draw.rect(surface, (220, 180, 80), dr.inflate(-4, -4), 1)
    elif dtype == "BATH_MAT":
      pygame.draw.rect(surface, (110, 175, 195), dr)
    elif dtype == "DOORMAT":
      pygame.draw.rect(surface, (95, 70, 48), dr)
    elif dtype == "PLANT":
      cx, cy = dr.center
      pygame.draw.circle(surface, (16, 18, 24), (cx + 1, cy + 3), 6)
      pygame.draw.circle(surface, (150, 80, 45), (cx, cy + 1), 5)
      pygame.draw.circle(surface, (45, 145, 65), (cx - 3, cy - 2), 4)
      pygame.draw.circle(surface, (65, 175, 80), (cx + 3, cy - 2), 4)
    elif dtype == "LAMP":
      cx, cy = dr.center
      pygame.draw.circle(surface, (255, 215, 110), (cx, cy - 1), 6)
      pygame.draw.circle(surface, (255, 245, 200), (cx, cy - 1), 3)
    elif dtype == "VASE":
      cx, cy = dr.center
      pygame.draw.circle(surface, (235, 240, 250), (cx, cy - 1), 5)
      pygame.draw.circle(surface, (55, 110, 200), (cx, cy - 1), 3, 1)
    elif dtype == "BOX":
      pygame.draw.rect(surface, (135, 95, 50), dr)
      pygame.draw.rect(surface, (175, 130, 75), dr.move(0, -3))
    elif dtype == "MAGAZINE":
      pygame.draw.rect(surface, (230, 230, 235), (dr.x + 2, dr.y + 3, 9, 7))
    elif dtype == "SLIPPERS":
      pygame.draw.ellipse(surface, (190, 85, 95), (dr.x + 2, dr.y + 3, 4, 7))
      pygame.draw.ellipse(surface, (190, 85, 95), (dr.x + 8, dr.y + 4, 4, 7))


def draw_25d_furniture(surface, f, cam_x, cam_y):
  base = s_rect(
      f["rect"].x - cam_x, f["rect"].y - cam_y, f["rect"].w, f["rect"].h
  )
  name = f["name"]
  col = f["color"]

  pygame.draw.rect(surface, (16, 18, 24), base.move(2, 3))
  front_col = (max(0, col[0] - 28), max(0, col[1] - 28), max(0, col[2] - 28))
  top_r = base.move(0, -5)

  pygame.draw.rect(surface, front_col, base)
  pygame.draw.rect(surface, (22, 24, 30), base, 1)
  pygame.draw.rect(surface, col, top_r)
  pygame.draw.rect(surface, (28, 30, 38), top_r, 1)

  if name == "Кровать":
    pygame.draw.rect(
        surface, (235, 235, 240), (top_r.x + 4, top_r.y + 3, 14, 8)
    )
    pygame.draw.rect(
        surface, (235, 235, 240), (top_r.right - 18, top_r.y + 3, 14, 8)
    )
  elif name == "Плита":
    for kx in [top_r.x + top_r.w * 0.3, top_r.x + top_r.w * 0.7]:
      for ky in [top_r.y + top_r.h * 0.35, top_r.y + top_r.h * 0.65]:
        pygame.draw.circle(surface, (35, 35, 40), (int(kx), int(ky)), 3)
  elif name == "Ванна":
    pygame.draw.rect(surface, (170, 215, 240), top_r.inflate(-6, -6))
  elif name == "Унитаз":
    pygame.draw.ellipse(surface, (185, 210, 225), top_r.inflate(-6, -7))
  elif name == "Верстак":
    pygame.draw.rect(surface, (110, 210, 255), top_r.inflate(-8, -8), 1)
  elif name in ("Витрина", "Сейф", "Банкомат"):
    pygame.draw.rect(surface, (165, 235, 255), top_r.inflate(-6, -6), 1)
  elif name == "Спорткар":
    pygame.draw.rect(surface, (30, 38, 55), top_r.inflate(-16, -8))
  elif name == "Постамент":
    pygame.draw.circle(surface, (245, 215, 70), top_r.center, 5)

  if f.get("searchable") and not f.get("searched"):
    pygame.draw.rect(surface, (255, 215, 70), top_r, 1)


def draw_player_model(
    surface, rect, facing_angle, bag_ratio, cam_x, cam_y, crouching=False
):
  cx = int((rect.centerx - cam_x) // PIXEL_SCALE)
  cy = int((rect.centery - cam_y) // PIXEL_SCALE)
  rad = math.radians(facing_angle)
  perp = rad + math.pi / 2
  sh_w = 4.0 if crouching else 5.5

  if crouching:
    pygame.draw.circle(surface, (70, 165, 255), (cx, cy), 8, 1)

  pygame.draw.circle(surface, (18, 18, 24), (cx + 1, cy + 2), 6)
  bag_r = int(3 + min(bag_ratio, 1.2) * 3)
  bx = cx - math.cos(rad) * sh_w
  by = cy - math.sin(rad) * sh_w
  pygame.draw.circle(surface, (155, 115, 65), (int(bx), int(by)), bag_r)

  s1 = (cx + math.cos(perp) * sh_w, cy + math.sin(perp) * sh_w)
  s2 = (cx - math.cos(perp) * sh_w, cy - math.sin(perp) * sh_w)
  pygame.draw.line(surface, (30, 30, 36), s1, s2, 6)
  pygame.draw.line(surface, (230, 230, 235), s1, s2, 2)
  pygame.draw.circle(surface, (18, 18, 22), (cx, cy), 5)

  ex1 = cx + math.cos(rad) * 2.5 + math.cos(perp) * 1.8
  ey1 = cy + math.sin(rad) * 2.5 + math.sin(perp) * 1.8
  ex2 = cx + math.cos(rad) * 2.5 - math.cos(perp) * 1.8
  ey2 = cy + math.sin(rad) * 2.5 - math.sin(perp) * 1.8
  surface.set_at((int(ex1), int(ey1)), (255, 255, 255))
  surface.set_at((int(ex2), int(ey2)), (255, 255, 255))


def draw_guard_model(surface, guard, cam_x, cam_y):
  cx = int((guard["pos"][0] - cam_x) // PIXEL_SCALE)
  cy = int((guard["pos"][1] - cam_y) // PIXEL_SCALE)
  rad = math.radians(guard["angle"])
  perp = rad + math.pi / 2
  skin = guard.get("skin", "GRANNY")

  pygame.draw.circle(surface, (18, 18, 24), (cx + 1, cy + 2), 6)
  s1 = (cx + math.cos(perp) * 6, cy + math.sin(perp) * 6)
  s2 = (cx - math.cos(perp) * 6, cy - math.sin(perp) * 6)

  if skin == "BOSS":
    pygame.draw.line(surface, (25, 35, 75), s1, s2, 7)
    pygame.draw.circle(surface, (45, 65, 130), (cx, cy), 6)
    pygame.draw.circle(surface, (255, 215, 60), (cx, cy), 3)
  elif skin == "GRANNY":
    pygame.draw.line(surface, (130, 80, 140), s1, s2, 6)
    pygame.draw.circle(surface, (180, 130, 195), (cx, cy), 6)
    pygame.draw.circle(surface, (235, 195, 165), (cx, cy), 4)
  elif skin == "TINFOIL":
    pygame.draw.line(surface, (70, 110, 85), s1, s2, 6)
    pygame.draw.circle(surface, (200, 210, 225), (cx, cy), 5)
  elif skin == "GAMER":
    pygame.draw.line(surface, (35, 35, 45), s1, s2, 6)
    pygame.draw.circle(surface, (230, 190, 160), (cx, cy), 5)
  else:
    pygame.draw.line(surface, (100, 75, 55), s1, s2, 6)
    pygame.draw.circle(surface, (125, 95, 65), (cx, cy), 6)

  ex1 = cx + math.cos(rad) * 3 + math.cos(perp) * 1.8
  ey1 = cy + math.sin(rad) * 3 + math.sin(perp) * 1.8
  ex2 = cx + math.cos(rad) * 3 - math.cos(perp) * 1.8
  ey2 = cy + math.sin(rad) * 3 - math.sin(perp) * 1.8
  surface.set_at((int(ex1), int(ey1)), (255, 50, 50))
  surface.set_at((int(ex2), int(ey2)), (255, 50, 50))

  if guard["state"] == "SUSPICIOUS":
    q_lbl = px_font.render("?", False, (255, 225, 70))
    surface.blit(q_lbl, (cx - q_lbl.get_width() // 2, cy - 16))
  elif guard["state"] == "CHASE":
    e_lbl = px_font.render("!", False, (255, 65, 65))
    surface.blit(e_lbl, (cx - e_lbl.get_width() // 2, cy - 16))


def draw_button(surface, rect, text, pointer_pos, active=False):
  hovered = rect.collidepoint(pointer_pos)
  bg = (65, 95, 75) if active else ((55, 70, 95) if hovered else (35, 42, 58))
  border = (
      (120, 255, 160)
      if active
      else ((120, 210, 255) if hovered else (80, 95, 120))
  )
  pygame.draw.rect(surface, bg, rect, border_radius=10)
  pygame.draw.rect(surface, border, rect, 2, border_radius=10)
  lbl = font.render(text, True, (255, 255, 255))
  surface.blit(
      lbl,
      (
          rect.centerx - lbl.get_width() // 2,
          rect.centery - lbl.get_height() // 2,
      ),
  )
  return hovered


# --- СЕНСОРНОЕ УПРАВЛЕНИЕ ДЛЯ ANDROID (МУЛЬТИТАЧ ДЖОЙСТИК + КНОПКИ) ---
JOY_BASE_DEFAULT = (135, HEIGHT - 145)
JOY_RADIUS = 72
joy_finger_id = None
joy_center = list(JOY_BASE_DEFAULT)
joy_knob = list(JOY_BASE_DEFAULT)
joy_vec = [0.0, 0.0]

BTN_ACT_RECT = pygame.Rect(WIDTH - 135, HEIGHT - 165, 105, 105)
BTN_RUN_RECT = pygame.Rect(WIDTH - 255, HEIGHT - 125, 95, 85)
BTN_SNEAK_RECT = pygame.Rect(WIDTH - 245, HEIGHT - 230, 90, 80)
BTN_PAUSE_RECT = pygame.Rect(WIDTH - 75, 12, 58, 46)
touch_act_fingers = set()
touch_run_fingers = set()
touch_act_just_pressed = False

# --- ИГРОВОЕ СОСТОЯНИЕ ---
selected_loc_idx = 0
selected_class_idx = 0
selected_mod_idx = 0

floor = 1
wallet = 0
total_run_cash = 0
inventory = []
active_perks = []

speed_lvl = 0
bag_lvl = 0
stealth_lvl = 0

(
    rooms,
    walls,
    interior_doors,
    furniture,
    loot_items,
    guards,
    exit_door,
    spawn_pos,
    floor_decor,
    nav_grid,
) = generate_level(LOCATIONS[0], 1, 0, "NONE", False)

player = pygame.Rect(spawn_pos[0], spawn_pos[1], 24, 24)
vel_x, vel_y = 0.0, 0.0
player_angle = 0.0
player_hidden = False
is_crouching = False
explored_rooms = {0}
stamina = 100.0
step_timer = 0
search_tick_timer = 0
caught_timer = 0
caught_pos = (0, 0)
event_banner = ""
event_timer = 0

cam_x, cam_y = 0.0, 0.0
bg_timer = 0.0
search_progress = 0.0
nearby_furniture = None
nearby_int_door = None
near_exit_door = False
floating_pickups = []

state = "MENU"
prev_state = "MENU"
message = "Добро пожаловать в RICHI IF YOU UP!"


def get_cur_loc():
  return LOCATIONS[selected_loc_idx]


def get_cur_class():
  return CLASSES[selected_class_idx]


def get_cur_mod():
  return MODIFIERS[selected_mod_idx]


def get_bag_capacity():
  cls = get_cur_class()
  cap = 3 + save_data["meta_bag"] + cls["bag_bonus"] + bag_lvl
  if "EAGLE_EYE" in active_perks:
    cap -= 1
  return max(2, min(6, cap))


def emit_noise(noise_x, noise_y, base_radius):
  cls = get_cur_class()
  mult = cls["noise_mult"] * (1.35 if "GREED" in active_perks else 1.0)
  radius = base_radius * mult
  for g in guards:
    if g["state"] == "CHASE":
      continue
    if math.hypot(g["pos"][0] - noise_x, g["pos"][1] - noise_y) <= radius:
      if g["state"] == "PATROL":
        play_sfx("huh")
      g["state"] = "SUSPICIOUS"
      g["alert_timer"] = 180
      g["investigate_pos"] = (noise_x, noise_y)
      g["path"] = find_path_astar(g["pos"], (noise_x, noise_y), nav_grid)


def trigger_dynamic_event():
  global event_banner, event_timer
  ev = random.choice(["BLACKOUT_SURGE", "EXTRA_PATROL", "BONUS_DROP"])
  play_sfx("event")
  event_timer = 240
  if ev == "BLACKOUT_SURGE":
    event_banner = "СОБЫТИЕ: Сбой сети! Обзор охраны снижен."
    for g in guards:
      g["dist"] = max(75, int(g["dist"] * 0.72))
  elif ev == "EXTRA_PATROL":
    event_banner = "СОБЫТИЕ: Внеплановый обход! Прибыл охранник."
    sr_rect = rooms[1][1]
    guards.append({
        "pos": [float(sr_rect.centerx), float(sr_rect.centery)],
        "angle": 0.0,
        "schedule": [
            (float(r[1].centerx), float(r[1].centery)) for r in rooms[1:4]
        ],
        "sched_idx": 0,
        "path": [],
        "repath_timer": 0,
        "state": "PATROL",
        "alert_timer": 0,
        "investigate_pos": None,
        "wait_timer": 30,
        "walk_speed": 1.6,
        "chase_speed": 3.1,
        "dist": 170,
        "fov": 48,
        "skin": "TINFOIL",
        "is_boss": False,
    })
  else:
    event_banner = "СОБЫТИЕ: Инкассация! На этаже тайный слиток."
    r_rect = rooms[random.randint(1, len(rooms) - 1)][1]
    loot_items.append({
        "rect": pygame.Rect(r_rect.centerx - 12, r_rect.centery - 12, 24, 24),
        "name": "Бонусный слиток",
        "price": int(550 * get_cur_loc()["base_mult"]),
        "sprite": "GOLD_BAR",
        "unidentified": "EAGLE_EYE" not in active_perks,
    })


def spawn_pickup_popup(world_x, world_y, sprite_id, price, unid=False):
  floating_pickups.append({
      "x": world_x,
      "y": world_y,
      "sprite": sprite_id,
      "price": price,
      "unid": unid,
      "timer": 55,
  })


def drop_inventory_slot(slot_idx):
  global message
  if 0 <= slot_idx < len(inventory):
    dropped = inventory.pop(slot_idx)
    drop_rect = pygame.Rect(player.centerx - 12, player.centery - 12, 24, 24)
    loot_items.append({
        "rect": drop_rect,
        "name": dropped["name"],
        "price": dropped["price"],
        "sprite": dropped["sprite"],
        "unidentified": dropped.get("unidentified", False),
        "pickup_delay": 45,
    })
    play_sfx("drop")
    lbl = "Свёрток ($???)" if dropped.get("unidentified") else dropped["name"]
    message = f"Выброшено: {lbl}"


def start_new_run():
  global floor, wallet, total_run_cash, inventory, active_perks
  global speed_lvl, bag_lvl, stealth_lvl, explored_rooms
  global rooms, walls, interior_doors, furniture, loot_items, guards, exit_door, spawn_pos, floor_decor, nav_grid
  global player_angle, state, message, search_progress, floating_pickups, stamina, vel_x, vel_y, player_hidden, is_crouching, event_timer
  global joy_finger_id, joy_vec, touch_act_fingers, touch_run_fingers

  floor = 1
  wallet = 0
  total_run_cash = 0
  inventory = []
  active_perks = []
  speed_lvl = 0
  bag_lvl = 0
  stealth_lvl = 0
  stamina = 100.0
  vel_x, vel_y = 0.0, 0.0
  player_hidden = False
  is_crouching = False
  explored_rooms = {0}
  search_progress = 0.0
  floating_pickups = []
  event_timer = 0
  joy_finger_id = None
  joy_vec = [0.0, 0.0]
  touch_act_fingers.clear()
  touch_run_fingers.clear()

  loc = get_cur_loc()
  cls = get_cur_class()
  mod = get_cur_mod()
  tot_stealth = save_data["meta_stealth"] + cls["stealth_bonus"] + stealth_lvl

  (
      rooms,
      walls,
      interior_doors,
      furniture,
      loot_items,
      guards,
      exit_door,
      spawn_pos,
      floor_decor,
      nav_grid,
  ) = generate_level(loc, floor, tot_stealth, mod["id"], False)
  player.topleft = spawn_pos
  player_angle = 0.0
  state = "PLAY"
  message = f"{loc['name']} — Этаж 1: жми [E], чтобы открыть двери!"


def handle_ui_click(pos):
  global state, prev_state, selected_loc_idx, selected_class_idx, selected_mod_idx
  global sfx_volume, music_volume, wallet, speed_lvl, bag_lvl, stealth_lvl, floor
  global search_progress, floating_pickups, player_hidden, is_crouching, explored_rooms, vel_x, vel_y, message
  global rooms, walls, interior_doors, furniture, loot_items, guards, exit_door, spawn_pos, floor_decor, nav_grid

  cx_scr = WIDTH // 2
  btn_w, btn_h = 360, 48
  btn_play = pygame.Rect(cx_scr - btn_w // 2, 195, btn_w, btn_h)
  btn_meta = pygame.Rect(cx_scr - btn_w // 2, 255, btn_w, btn_h)
  btn_hist = pygame.Rect(cx_scr - btn_w // 2, 315, btn_w, btn_h)
  btn_know = pygame.Rect(cx_scr - btn_w // 2, 375, btn_w, btn_h)
  btn_sett = pygame.Rect(cx_scr - btn_w // 2, 435, btn_w, btn_h)
  btn_back = pygame.Rect(cx_scr - 150, HEIGHT - 72, 300, 50)

  if state == "MENU":
    if btn_play.collidepoint(pos):
      state = "PREP"
    elif btn_meta.collidepoint(pos):
      state = "META_SHOP"
    elif btn_hist.collidepoint(pos):
      state = "HISTORY"
    elif btn_know.collidepoint(pos):
      state = "KNOWLEDGE"
    elif btn_sett.collidepoint(pos):
      prev_state = "MENU"
      state = "SETTINGS"
  elif state == "PREP":
    for idx in range(len(LOCATIONS)):
      if pygame.Rect(50, 130 + idx * 62, 370, 52).collidepoint(pos):
        selected_loc_idx = idx
        play_sfx("pickup")
    for idx, cls in enumerate(CLASSES):
      if pygame.Rect(455, 130 + idx * 72, 370, 62).collidepoint(pos):
        if cls["id"] in save_data["unlocked_classes"]:
          selected_class_idx = idx
          play_sfx("pickup")
        elif save_data["reputation"] >= cls["cost"]:
          save_data["reputation"] -= cls["cost"]
          save_data["unlocked_classes"].append(cls["id"])
          selected_class_idx = idx
          write_save(save_data)
          play_sfx("buy")
    for idx in range(len(MODIFIERS)):
      if pygame.Rect(860, 130 + idx * 82, 370, 72).collidepoint(pos):
        selected_mod_idx = idx
        play_sfx("pickup")
    if pygame.Rect(cx_scr - 190, HEIGHT - 140, 380, 54).collidepoint(pos):
      start_new_run()
    elif btn_back.collidepoint(pos):
      state = "MENU"
  elif state == "META_SHOP":
    c_spd = 200 + save_data["meta_speed"] * 250
    c_bag = 300 + save_data["meta_bag"] * 350
    c_stl = 200 + save_data["meta_stealth"] * 250
    if (
        pygame.Rect(cx_scr - 260, 190, 520, 60).collidepoint(pos)
        and save_data["reputation"] >= c_spd
    ):
      save_data["reputation"] -= c_spd
      save_data["meta_speed"] += 1
      write_save(save_data)
      play_sfx("buy")
    elif (
        pygame.Rect(cx_scr - 260, 270, 520, 60).collidepoint(pos)
        and save_data["reputation"] >= c_bag
        and save_data["meta_bag"] < 2
    ):
      save_data["reputation"] -= c_bag
      save_data["meta_bag"] += 1
      write_save(save_data)
      play_sfx("buy")
    elif (
        pygame.Rect(cx_scr - 260, 350, 520, 60).collidepoint(pos)
        and save_data["reputation"] >= c_stl
    ):
      save_data["reputation"] -= c_stl
      save_data["meta_stealth"] += 1
      write_save(save_data)
      play_sfx("buy")
    elif btn_back.collidepoint(pos):
      state = "MENU"
  elif state == "PAUSE":
    if pygame.Rect(cx_scr - 180, 220, 360, 56).collidepoint(pos):
      state = "PLAY"
    elif pygame.Rect(cx_scr - 180, 295, 360, 56).collidepoint(pos):
      prev_state = "PAUSE"
      state = "SETTINGS"
    elif pygame.Rect(cx_scr - 180, 370, 360, 56).collidepoint(pos):
      state = "MENU"
  elif state == "SETTINGS":
    if pygame.Rect(cx_scr - 200, 230, 400, 58).collidepoint(pos):
      sfx_volume = round((sfx_volume + 0.2) % 1.2, 1)
      if sfx_volume > 1.0:
        sfx_volume = 0.0
      play_sfx("pickup")
    elif pygame.Rect(cx_scr - 200, 310, 400, 58).collidepoint(pos):
      music_volume = round((music_volume + 0.15) % 1.05, 2)
      if music_volume > 0.95:
        music_volume = 0.0
    elif btn_back.collidepoint(pos):
      state = prev_state
  elif state in ("HISTORY", "KNOWLEDGE"):
    if btn_back.collidepoint(pos):
      state = "MENU"
  elif state == "PERK_CHOICE":
    for idx, pk in enumerate(RISKY_PERKS):
      if pygame.Rect(cx_scr - 310, 185 + idx * 95, 620, 80).collidepoint(pos):
        if pk["id"] not in active_perks:
          active_perks.append(pk["id"])
        play_sfx("buy")

        state = "SHOP"
        return
    if pygame.Rect(cx_scr - 200, HEIGHT - 120, 400, 54).collidepoint(pos):
      state = "SHOP"
  elif state == "SHOP":
    speed_cost = 250 + speed_lvl * 200
    bag_cost = 300 + bag_lvl * 250
    stealth_cost = 250 + stealth_lvl * 200
    if (
        pygame.Rect(cx_scr - 270, 210, 540, 52).collidepoint(pos)
        and wallet >= speed_cost
    ):
      wallet -= speed_cost
      speed_lvl += 1
      play_sfx("buy")
    elif (
        pygame.Rect(cx_scr - 270, 275, 540, 52).collidepoint(pos)
        and wallet >= bag_cost
        and get_bag_capacity() < 6
    ):
      wallet -= bag_cost
      bag_lvl += 1
      play_sfx("buy")
    elif (
        pygame.Rect(cx_scr - 270, 340, 540, 52).collidepoint(pos)
        and wallet >= stealth_cost
    ):
      wallet -= stealth_cost
      stealth_lvl += 1
      play_sfx("buy")
    elif pygame.Rect(cx_scr - 270, 430, 540, 56).collidepoint(pos):
      rep = int(
          (total_run_cash * 0.25 + floor * 60) * get_cur_mod()["rep_mult"]
      )
      record_run_result(get_cur_loc(), floor, total_run_cash, rep)
      play_sfx("buy")
      message = f"Забег завершён! +{rep} Репутации!"
      state = "MENU"
    elif pygame.Rect(cx_scr - 270, 505, 540, 60).collidepoint(pos):
      floor += 1
      search_progress = 0.0
      floating_pickups = []
      player_hidden = False
      is_crouching = False
      explored_rooms = {0}
      vel_x, vel_y = 0.0, 0.0
      loc = get_cur_loc()
      cls = get_cur_class()
      mod = get_cur_mod()
      tot_stealth = (
          save_data["meta_stealth"] + cls["stealth_bonus"] + stealth_lvl
      )
      (
          rooms,
          walls,
          interior_doors,
          furniture,
          loot_items,
          guards,
          exit_door,
          spawn_pos,
          floor_decor,
          nav_grid,
      ) = generate_level(
          loc, floor, tot_stealth, mod["id"], "EAGLE_EYE" in active_perks
      )
      player.topleft = spawn_pos
      state = "PLAY"
      if random.random() < 0.55:
        trigger_dynamic_event()
      message = f"{loc['name']} — Этаж {floor}! Добыча дороже!"
  elif state == "GAMEOVER":
    if pygame.Rect(cx_scr - 220, HEIGHT // 2 + 40, 200, 56).collidepoint(pos):
      start_new_run()
    elif pygame.Rect(cx_scr + 20, HEIGHT // 2 + 40, 200, 56).collidepoint(pos):
      state = "MENU"


running = True
while running:
  clock.tick(60)
  mouse_pos = pygame.mouse.get_pos()
  touch_act_just_pressed = False

  if state == "PLAY":
    if any(g["state"] == "CHASE" for g in guards):
      update_dynamic_music("CHASE")
    elif any(g["state"] == "SUSPICIOUS" for g in guards):
      update_dynamic_music("SUSPICION")
    else:
      update_dynamic_music("CALM")
  elif state in ("MENU", "PREP", "META_SHOP", "SHOP", "PERK_CHOICE"):
    update_dynamic_music("CALM")
  else:
    update_dynamic_music(None)

  for event in pygame.event.get():
    if event.type == pygame.QUIT:
      running = False

    # --- МУЛЬТИТАЧ ДЛЯ ANDROID (FINGERDOWN / FINGERMOTION / FINGERUP) ---
    if event.type == pygame.FINGERDOWN:
      fx = event.x * WIDTH
      fy = event.y * HEIGHT
      fpos = (fx, fy)
      if state == "PLAY":
        if BTN_PAUSE_RECT.collidepoint(fpos):
          state = "PAUSE"
        elif BTN_ACT_RECT.collidepoint(fpos):
          touch_act_fingers.add(event.finger_id)
          touch_act_just_pressed = True
        elif BTN_RUN_RECT.collidepoint(fpos):
          touch_run_fingers.add(event.finger_id)
        elif BTN_SNEAK_RECT.collidepoint(fpos):
          is_crouching = not is_crouching
          vibrate_phone(20)
        elif fx < WIDTH * 0.45 and fy > HEIGHT * 0.35 and joy_finger_id is None:
          joy_finger_id = event.finger_id
          joy_center = [fx, fy]
          joy_knob = [fx, fy]
          joy_vec = [0.0, 0.0]
        else:
          cap = get_bag_capacity()
          slot_size, gap = 54, 8
          total_w = cap * slot_size + (cap - 1) * gap
          start_x = WIDTH // 2 - total_w // 2
          slot_y = HEIGHT - 96
          for s_idx in range(cap):
            sr = pygame.Rect(
                start_x + s_idx * (slot_size + gap),
                slot_y,
                slot_size,
                slot_size,
            )
            if sr.collidepoint(fpos) and not player_hidden:
              drop_inventory_slot(s_idx)
      else:
        handle_ui_click(fpos)

    elif event.type == pygame.FINGERMOTION:
      fx = event.x * WIDTH
      fy = event.y * HEIGHT
      if event.finger_id == joy_finger_id:
        dx = fx - joy_center[0]
        dy = fy - joy_center[1]
        dist = math.hypot(dx, dy)
        if dist > JOY_RADIUS:
          dx = (dx / dist) * JOY_RADIUS
          dy = (dy / dist) * JOY_RADIUS
        joy_knob = [joy_center[0] + dx, joy_center[1] + dy]
        joy_vec = [dx / JOY_RADIUS, dy / JOY_RADIUS]

    elif event.type == pygame.FINGERUP:
      if event.finger_id == joy_finger_id:
        joy_finger_id = None
        joy_center = list(JOY_BASE_DEFAULT)
        joy_knob = list(JOY_BASE_DEFAULT)
        joy_vec = [0.0, 0.0]
      touch_act_fingers.discard(event.finger_id)
      touch_run_fingers.discard(event.finger_id)

    # --- ПОДДЕРЖКА МЫШИ И КЛАВИАТУРЫ (ДЛЯ ТЕСТА НА ПК) ---
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
      if state == "PLAY":
        if BTN_PAUSE_RECT.collidepoint(mouse_pos):
          state = "PAUSE"
        elif BTN_ACT_RECT.collidepoint(mouse_pos):
          touch_act_just_pressed = True
        elif BTN_SNEAK_RECT.collidepoint(mouse_pos):
          is_crouching = not is_crouching
        else:
          cap = get_bag_capacity()
          slot_size, gap = 54, 8
          total_w = cap * slot_size + (cap - 1) * gap
          start_x = WIDTH // 2 - total_w // 2
          slot_y = HEIGHT - 96
          for s_idx in range(cap):
            sr = pygame.Rect(
                start_x + s_idx * (slot_size + gap),
                slot_y,
                slot_size,
                slot_size,
            )
            if sr.collidepoint(mouse_pos) and not player_hidden:
              drop_inventory_slot(s_idx)
      else:
        handle_ui_click(mouse_pos)

    if event.type == pygame.KEYDOWN:
      if state == "PLAY":
        if event.key == pygame.K_ESCAPE:
          state = "PAUSE"
        elif event.key == pygame.K_e:
          touch_act_just_pressed = True
        elif event.key in (pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_c):
          is_crouching = not is_crouching
        elif event.key == pygame.K_q and inventory and not player_hidden:
          cheapest_idx = min(
              range(len(inventory)), key=lambda i: inventory[i]["price"]
          )
          drop_inventory_slot(cheapest_idx)
      elif state == "PAUSE" and event.key == pygame.K_ESCAPE:
        state = "PLAY"

  if state == "PLAY" and touch_act_just_pressed:
    if player_hidden:
      player_hidden = False
      play_sfx("hide")
      message = "Ты выбрался из укрытия."
    elif near_exit_door and not exit_door["open"]:
      exit_door["open"] = True
      play_sfx("door")
      emit_noise(exit_door["rect"].centerx, exit_door["rect"].centery, 160)
      message = "Входная дверь открыта! Шагни наружу!"
    elif nearby_int_door:
      if nearby_int_door.get("is_secret") and not nearby_int_door["open"]:
        play_sfx("secret")
        message = "Тайный проход открыт! Внутри ценная добыча!"
      else:
        play_sfx("door")
      nearby_int_door["open"] = not nearby_int_door["open"]
      emit_noise(
          nearby_int_door["rect"].centerx,
          nearby_int_door["rect"].centery,
          140,
      )
    elif nearby_furniture and nearby_furniture.get("is_workbench"):
      unid_count = sum(1 for it in inventory if it.get("unidentified"))
      if unid_count > 0:
        for it in inventory:
          it["unidentified"] = False
        play_sfx("buy")
        message = f"Верстак: опознано предметов ({unid_count})!"
      else:
        message = "В рюкзаке нет неопознанных свёртков."
    elif nearby_furniture and nearby_furniture.get("hide_spot"):
      if "ADRENALINE" in active_perks:
        message = "Перк 'Адреналин' запрещает прятаться!"
      elif any(g["state"] == "CHASE" for g in guards):
        message = "Тебя видят! Оторвись за углом, чтобы спрятаться!"
      else:
        player_hidden = True
        vel_x, vel_y = 0.0, 0.0
        play_sfx("hide")
        message = f"Ты спрятался ({nearby_furniture['name']})! Жми [E] выйти."

  closed_doors_rects = [d["rect"] for d in interior_doors if not d["open"]]

  # --- ИИ ЖИЛЬЦОВ ---
  if state not in ("PAUSE", "CAUGHT"):
    if event_timer > 0:
      event_timer -= 1

    solid_for_guards = (
        walls
        + [f["rect"] for f in furniture]
        + [d["rect"] for d in floor_decor if d.get("solid")]
        + ([exit_door["rect"]] if not exit_door["open"] else [])
    )

    for g in guards:
      sees = False
      if state == "PLAY":
        sees = check_guard_sees_player(
            g, player, player_hidden, walls, closed_doors_rects, is_crouching
        )

      if sees:
        if g["state"] != "CHASE":
          play_sfx("spotted")
          g["repath_timer"] = 0
        g["state"] = "CHASE"
        g["alert_timer"] = 210
        g["investigate_pos"] = player.center
      elif g["state"] == "CHASE":
        g["alert_timer"] -= 1
        if g["alert_timer"] <= 0:
          g["state"] = "SUSPICIOUS"
          g["alert_timer"] = 120
          play_sfx("cooldown")
      elif g["state"] == "SUSPICIOUS":
        g["alert_timer"] -= 1
        if g["alert_timer"] <= 0:
          g["state"] = "PATROL"
          g["investigate_pos"] = None
          g["path"] = []

      g["repath_timer"] -= 1
      if g["state"] == "CHASE":
        spd = g["chase_speed"]
        if g["repath_timer"] <= 0 or not g["path"]:
          g["path"] = find_path_astar(g["pos"], player.center, nav_grid)
          g["repath_timer"] = 22
      elif g["state"] == "SUSPICIOUS" and g["investigate_pos"]:
        spd = g["walk_speed"] * 1.15
        if not g["path"]:
          g["path"] = find_path_astar(g["pos"], g["investigate_pos"], nav_grid)
      else:
        spd = g["walk_speed"]
        if not g["path"] and g["wait_timer"] <= 0:
          goal_pt = g["schedule"][g["sched_idx"]]
          g["path"] = find_path_astar(g["pos"], goal_pt, nav_grid)

      if g["path"]:
        wx, wy = g["path"][0]
        dx = wx - g["pos"][0]
        dy = wy - g["pos"][1]
        dist = math.hypot(dx, dy)
        if dist < 10:
          g["path"].pop(0)
          if not g["path"] and g["state"] == "PATROL":
            g["sched_idx"] = (g["sched_idx"] + 1) % len(g["schedule"])
            g["wait_timer"] = random.randint(45, 110)
        else:
          desired_angle = math.degrees(math.atan2(dy, dx))
          g["angle"] = (
              g["angle"] + angle_diff(desired_angle, g["angle"]) * 0.16
          ) % 360
          vx = (dx / dist) * spd
          vy = (dy / dist) * spd

          g_door_check = pygame.Rect(
              g["pos"][0] + vx - 20, g["pos"][1] + vy - 20, 40, 40
          )
          for d in interior_doors:
            if (
                not d["open"]
                and not d.get("is_secret")
                and g_door_check.colliderect(d["rect"])
            ):
              d["open"] = True
              play_sfx("door")

          rect_x = pygame.Rect(
              g["pos"][0] + vx - 11, g["pos"][1] - 11, 22, 22
          )
          if not any(rect_x.colliderect(obs) for obs in solid_for_guards):
            g["pos"][0] += vx
          rect_y = pygame.Rect(
              g["pos"][0] - 11, g["pos"][1] + vy - 11, 22, 22
          )
          if not any(rect_y.colliderect(obs) for obs in solid_for_guards):
            g["pos"][1] += vy
      else:
        if g["state"] == "PATROL":
          g["wait_timer"] -= 1
          g["angle"] = (g["angle"] + 1.1) % 360
        elif g["state"] == "SUSPICIOUS":
          g["angle"] = (g["angle"] + 2.5) % 360

    for fp in floating_pickups[:]:
      fp["y"] -= 0.7
      fp["timer"] -= 1
      if fp["timer"] <= 0:
        floating_pickups.remove(fp)

  # --- ФИЗИКА ИГРОКА (ДЖОЙСТИК + КЛАВИАТУРА) ---
  if state == "PLAY":
    keys = pygame.key.get_pressed()
    mouse_btns = pygame.mouse.get_pressed()
    cls = get_cur_class()

    if not player_hidden:
      ix = joy_vec[0]
      iy = joy_vec[1]
      if abs(ix) < 0.08 and abs(iy) < 0.08:
        ix = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (
            keys[pygame.K_a] or keys[pygame.K_LEFT]
        )
        iy = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (
            keys[pygame.K_w] or keys[pygame.K_UP]
        )
        if ix != 0 and iy != 0:
          ix *= 0.7071
          iy *= 0.7071

      is_moving = math.hypot(ix, iy) > 0.08
      in_chase = any(g["state"] == "CHASE" for g in guards)
      inf_stam = ("ADRENALINE" in active_perks) and in_chase

      run_held = (
          len(touch_run_fingers) > 0
          or keys[pygame.K_LSHIFT]
          or keys[pygame.K_RSHIFT]
          or (mouse_btns[0] and BTN_RUN_RECT.collidepoint(mouse_pos))
      )
      is_sprinting = is_moving and run_held and (stamina > 2 or inf_stam)
      if is_sprinting:
        is_crouching = False

      base_spd = (
          2.75
          + save_data["meta_speed"] * 0.25
          + cls["speed_bonus"]
          + speed_lvl * 0.35
      )
      if is_sprinting:
        if not inf_stam:
          stamina = max(0.0, stamina - 0.85)
        max_spd = base_spd * 1.52
      elif is_crouching:
        stamina = min(100.0, stamina + 0.55)
        max_spd = base_spd * 0.55
      else:
        stamina = min(100.0, stamina + 0.45)
        max_spd = base_spd

      target_vx = ix * max_spd
      target_vy = iy * max_spd
      accel = 0.24 if is_moving else 0.20
      vel_x += (target_vx - vel_x) * accel
      vel_y += (target_vy - vel_y) * accel

      if math.hypot(vel_x, vel_y) > 0.15:
        desired_p_ang = math.degrees(math.atan2(vel_y, vel_x))
        player_angle = (
            player_angle + angle_diff(desired_p_ang, player_angle) * 0.25
        ) % 360
        step_timer -= 1
        if step_timer <= 0:
          if not is_crouching:
            play_sfx("step")
            if is_sprinting:
              emit_noise(player.centerx, player.centery, 155)
              step_timer = 13
            else:
              step_timer = 21
          else:
            step_timer = 28

      solid_obstacles = (
          walls
          + [f["rect"] for f in furniture]
          + [d["rect"] for d in floor_decor if d.get("solid")]
          + closed_doors_rects
          + ([exit_door["rect"]] if not exit_door["open"] else [])
      )

      player.x += round(vel_x)
      for obs in solid_obstacles:
        if player.colliderect(obs):
          if vel_x > 0:
            player.right = obs.left
          if vel_x < 0:
            player.left = obs.right
          vel_x = 0.0

      player.y += round(vel_y)
      for obs in solid_obstacles:
        if player.colliderect(obs):
          if vel_y > 0:
            player.bottom = obs.top
          if vel_y < 0:
            player.top = obs.bottom
          vel_y = 0.0

      for g in guards:
        if g["state"] == "CHASE":
          if (
              math.hypot(
                  g["pos"][0] - player.centerx, g["pos"][1] - player.centery
              )
              < 28
          ):
            play_sfx("caught")
            play_sfx("angry")
            state = "CAUGHT"
            caught_timer = 85
            caught_pos = player.center
            rep = int(
                (total_run_cash * 0.1 + (floor - 1) * 35)
                * get_cur_mod()["rep_mult"]
            )
            record_run_result(get_cur_loc(), floor, total_run_cash, rep)
            break

      near_exit_door = player.inflate(28, 28).colliderect(exit_door["rect"])
      if exit_door["open"] and player.colliderect(exit_door["escape_zone"]):
        greed_mult = 1.5 if "GREED" in active_perks else 1.0
        sold_sum = int(sum(it["price"] for it in inventory) * greed_mult)
        wallet += sold_sum
        total_run_cash += sold_sum
        inventory.clear()
        play_sfx("buy")
        state = "PERK_CHOICE" if (floor % 2 == 0) else "SHOP"

      nearby_int_door = None
      for d in interior_doors:
        if player.inflate(26, 26).colliderect(d["rect"]):
          nearby_int_door = d
          break

      nearby_furniture = None
      search_reach = player.inflate(24, 24)
      for f in furniture:
        if search_reach.colliderect(f["rect"]) and (
            (f.get("searchable") and not f.get("searched"))
            or f.get("hide_spot")
            or f.get("is_workbench")
        ):
          nearby_furniture = f
          break

      act_held = (
          len(touch_act_fingers) > 0
          or keys[pygame.K_e]
          or (mouse_btns[0] and BTN_ACT_RECT.collidepoint(mouse_pos))
      )
      if (
          nearby_furniture
          and nearby_furniture.get("searchable")
          and not nearby_furniture.get("searched")
          and act_held
          and not nearby_int_door
          and not near_exit_door
      ):
        if len(inventory) >= get_bag_capacity():
          message = "Рюкзак полон! Нажми на слот внизу, чтобы выбросить вещь."
          search_progress = 0.0
        else:
          spd_search = 0.032 if cls["id"] == "SAFECRACKER" else 0.018
          search_progress += spd_search
          search_tick_timer -= 1
          if search_tick_timer <= 0:
            play_sfx("search_tick")
            search_tick_timer = 14
          if search_progress >= 1.0:
            nearby_furniture["searched"] = True
            search_progress = 0.0
            pool = ROOM_LOOT.get(
                nearby_furniture["room"], ROOM_LOOT["ГОСТИНАЯ"]
            )
            max_t = 1 if floor == 1 else (2 if floor == 2 else 3)
            valid = [it for it in pool if it[3] <= max_t] or pool
            name, base_price, sprite_id, tier = random.choice(valid)
            price = int(
                base_price
                * get_cur_loc()["base_mult"]
                * (1.0 + (floor - 1) * 0.25)
            )
            unid = (tier >= 3) and ("EAGLE_EYE" not in active_perks)
            inventory.append({
                "name": name,
                "price": price,
                "sprite": sprite_id,
                "unidentified": unid,
            })
            play_sfx("pickup")
            lbl = (
                "Неопознанный свёрток ($???)" if unid else f"{name} (${price})"
            )
            message = f"Найдено: {lbl}!"
            spawn_pickup_popup(
                player.centerx, player.top - 10, sprite_id, price, unid
            )
      else:
        search_progress = 0.0

      for item in loot_items[:]:
        if item.get("pickup_delay", 0) > 0:
          item["pickup_delay"] -= 1
          continue
        if player.inflate(10, 10).colliderect(item["rect"]):
          if len(inventory) < get_bag_capacity():
            unid = item.get("unidentified", False)
            inventory.append({
                "name": item["name"],
                "price": item["price"],
                "sprite": item["sprite"],
                "unidentified": unid,
            })
            play_sfx("pickup")
            lbl = (
                "Неопознанный свёрток ($???)"
                if unid
                else f"{item['name']} (${item['price']})"
            )
            message = f"Взято в рюкзак: {lbl}"
            spawn_pickup_popup(
                item["rect"].centerx,
                item["rect"].centery,
                item["sprite"],
                item["price"],
                unid,
            )
            loot_items.remove(item)
          else:
            message = "Рюкзак полон! Нажми на слот внизу, чтобы выбросить вещь."

  elif state == "CAUGHT":
    caught_timer -= 1
    if caught_timer <= 0:
      state = "GAMEOVER"

  if state in ("MENU", "PREP", "META_SHOP", "SETTINGS", "HISTORY", "KNOWLEDGE"):
    bg_timer += 0.008
    max_cx = max(0, MAP_W - WIDTH)
    max_cy = max(0, MAP_H - HEIGHT)
    cam_x = (math.sin(bg_timer) * 0.5 + 0.5) * max_cx
    cam_y = (math.cos(bg_timer * 0.7) * 0.5 + 0.5) * max_cy
  elif state != "PAUSE":
    max_cx = max(0, MAP_W - WIDTH)
    max_cy = max(0, MAP_H - HEIGHT)
    target_cam_x = max(0, min(player.centerx - WIDTH // 2, max_cx))
    target_cam_y = max(0, min(player.centery - HEIGHT // 2, max_cy))
    cam_x += (target_cam_x - cam_x) * 0.14
    cam_y += (target_cam_y - cam_y) * 0.14

  cx_int, cy_int = int(cam_x), int(cam_y)

  # --- ПИКСЕЛЬ-АРТ РЕНДЕР ---
  PW, PH = WIDTH // PIXEL_SCALE, HEIGHT // PIXEL_SCALE
  pixel_surf = pygame.Surface((PW, PH))
  pixel_surf.fill(OUTSIDE_COLOR)

  draw_room_floor_and_decor(pixel_surf, rooms, floor_decor, cx_int, cy_int)

  dr_door = exit_door["rect"]
  if not exit_door["open"]:
    d_draw = s_rect(dr_door.x - cx_int, dr_door.y - cy_int, dr_door.w, dr_door.h)
    pygame.draw.rect(pixel_surf, (130, 82, 42), d_draw)
    pygame.draw.circle(
        pixel_surf, (240, 200, 70), (d_draw.right - 5, d_draw.centery), 2
    )
  else:
    open_draw = s_rect(dr_door.x - cx_int, dr_door.y - 38 - cy_int, 12, 42)
    pygame.draw.rect(pixel_surf, (130, 82, 42), open_draw)

  for d in interior_doors:
    dr = d["rect"]
    if not d["open"]:
      dd = s_rect(dr.x - cx_int, dr.y - cy_int, dr.w, dr.h)
      if d.get("is_secret"):
        pygame.draw.rect(pixel_surf, WALL_COLOR, dd)
        pygame.draw.line(
            pixel_surf, (25, 25, 32), dd.topleft, dd.bottomright, 1
        )
      else:
        pygame.draw.rect(pixel_surf, (145, 95, 50), dd)
        pygame.draw.rect(pixel_surf, (80, 48, 22), dd, 1)
    else:
      od = (
          s_rect(dr.x - cx_int, dr.y - cy_int, 36, 10)
          if d["vertical"]
          else s_rect(dr.x - cx_int, dr.y - cy_int, 10, 36)
      )
      pygame.draw.rect(pixel_surf, (145, 95, 50), od)

  for f in furniture:
    draw_25d_furniture(pixel_surf, f, cx_int, cy_int)

  for w in walls:
    draw_w = s_rect(w.x - cx_int, w.y - cy_int, w.w, w.h)
    pygame.draw.rect(pixel_surf, WALL_COLOR, draw_w)
    pygame.draw.rect(pixel_surf, WALL_TOP_COLOR, draw_w.move(0, -4))
    pygame.draw.rect(pixel_surf, WALL_BORDER, draw_w.move(0, -4), 1)

  for item in loot_items:
    draw_loot_2d_model(
        pixel_surf,
        item["sprite"],
        item["rect"].centerx - cx_int,
        item["rect"].centery - cy_int,
        show_glow=True,
        unid=item.get("unidentified", False),
    )

  visible_room_indices = set()
  for r_idx, (_, r_rect, _, _) in enumerate(rooms):
    player_inside = r_rect.collidepoint(player.center)
    expanded = r_rect.inflate(24, 24)
    has_open_door = any(
        d["open"] and expanded.colliderect(d["rect"]) for d in interior_doors
    )
    if player_inside:
      explored_rooms.add(r_idx)
    if (
        player_inside
        or has_open_door
        or state not in ("PLAY", "PAUSE", "CAUGHT")
    ):
      visible_room_indices.add(r_idx)

  cone_surf = pygame.Surface((PW, PH), pygame.SRCALPHA)
  for g in guards:
    g_in_visible_room = any(
        rooms[r_idx][1].collidepoint(g["pos"]) for r_idx in visible_room_indices
    )
    if not g_in_visible_room:
      continue
    can_see_npc = state not in (
        "PLAY",
        "PAUSE",
        "CAUGHT",
    ) or check_line_of_sight(
        player.center, g["pos"], walls, closed_doors_rects
    )
    if can_see_npc:
      gx = (g["pos"][0] - cx_int) / PIXEL_SCALE
      gy = (g["pos"][1] - cy_int) / PIXEL_SCALE
      gdist = g["dist"] / PIXEL_SCALE
      p1 = (gx, gy)
      rad1 = math.radians(g["angle"] - g["fov"] / 2)
      rad2 = math.radians(g["angle"] + g["fov"] / 2)
      p2 = (gx + math.cos(rad1) * gdist, gy + math.sin(rad1) * gdist)
      p3 = (gx + math.cos(rad2) * gdist, gy + math.sin(rad2) * gdist)
      c_col = ALERT_CONE_COLOR if g["state"] == "CHASE" else CONE_COLOR
      pygame.draw.polygon(cone_surf, c_col, [p1, p2, p3])
      draw_guard_model(pixel_surf, g, cx_int, cy_int)
  pixel_surf.blit(cone_surf, (0, 0))

  if state in ("PLAY", "PAUSE", "SHOP", "PERK_CHOICE") and not player_hidden:
    bag_fill = len(inventory) / max(1, get_bag_capacity())
    draw_player_model(
        pixel_surf, player, player_angle, bag_fill, cx_int, cy_int, is_crouching
    )

  if state == "CAUGHT":
    cx_p = int((caught_pos[0] - cx_int) // PIXEL_SCALE)
    cy_p = int((caught_pos[1] - cy_int) // PIXEL_SCALE)
    t_anim = (85 - caught_timer) * 0.35
    for k in range(6):
      ang = t_anim + k * 1.05
      ox = cx_p + math.cos(ang) * 9
      oy = cy_p + math.sin(ang) * 7
      pygame.draw.circle(pixel_surf, (235, 235, 240), (int(ox), int(oy)), 7)
    star_x = cx_p + math.cos(t_anim * 1.5) * 14
    star_y = cy_p - 12 + math.sin(t_anim * 2) * 3
    pygame.draw.circle(pixel_surf, (255, 225, 60), (int(star_x), int(star_y)), 2)

  if state in ("PLAY", "PAUSE", "CAUGHT"):
    fog_surf = pygame.Surface((PW, PH), pygame.SRCALPHA)
    for r_idx, (_, r_rect, _, _) in enumerate(rooms):
      if r_idx not in visible_room_indices:
        fr = s_rect(r_rect.x - cx_int, r_rect.y - cy_int, r_rect.w, r_rect.h)
        if r_idx in explored_rooms:
          pygame.draw.rect(fog_surf, (18, 22, 30, 185), fr)
        else:
          pygame.draw.rect(fog_surf, (6, 8, 12, 255), fr)
    pixel_surf.blit(fog_surf, (0, 0))

  for fp in floating_pickups:
    fx_scr = fp["x"] - cx_int
    fy_scr = fp["y"] - cy_int
    draw_loot_2d_model(
        pixel_surf,
        fp["sprite"],
        fx_scr,
        fy_scr,
        show_glow=False,
        unid=fp.get("unid", False),
    )
    txt_p = "+$???" if fp.get("unid") else f"+${fp['price']}"
    val_lbl = px_font.render(txt_p, False, (120, 255, 140))
    pixel_surf.blit(
        val_lbl,
        (
            int(fx_scr // PIXEL_SCALE) - val_lbl.get_width() // 2,
            int(fy_scr // PIXEL_SCALE) - 16,
        ),
    )

  pygame.transform.scale(pixel_surf, (WIDTH, HEIGHT), screen)

  # --- HUD И СЕНСОРНЫЙ ИНТЕРФЕЙС ANDROID ---
  if state in ("PLAY", "PAUSE", "SHOP", "PERK_CHOICE", "GAMEOVER", "CAUGHT"):
    if state == "PLAY":
      px_scr = player.centerx - cx_int
      py_scr = player.top - cy_int
      if player_hidden:
        hint_h = small_font.render(
            "Ты в укрытии! Жми [E] выйти", True, (120, 255, 170)
        )
        screen.blit(hint_h, (px_scr - hint_h.get_width() // 2, py_scr - 26))
      elif near_exit_door and not exit_door["open"]:
        hint_d = small_font.render(
            "[E] Открыть дверь и уйти", True, (130, 220, 255)
        )
        screen.blit(hint_d, (px_scr - hint_d.get_width() // 2, py_scr - 26))
      elif nearby_int_door:
        if nearby_int_door.get("is_secret") and not nearby_int_door["open"]:
          hint_id = small_font.render(
              "[E] Фальш-стена", True, (255, 180, 255)
          )
        else:
          act = "Закрыть" if nearby_int_door["open"] else "Открыть"
          hint_id = small_font.render(
              f"[E] {act} дверь", True, (210, 225, 255)
          )
        screen.blit(hint_id, (px_scr - hint_id.get_width() // 2, py_scr - 26))
      elif nearby_furniture:
        if search_progress > 0:
          bar_bg = pygame.Rect(px_scr - 28, py_scr - 24, 56, 8)
          bar_fill = pygame.Rect(
              px_scr - 27, py_scr - 23, int(54 * search_progress), 6
          )
          pygame.draw.rect(screen, (20, 20, 28), bar_bg)
          pygame.draw.rect(screen, (255, 215, 70), bar_fill)
        else:
          parts = []
          if nearby_furniture.get("is_workbench"):
            parts.append("[E] Опознать")
          if nearby_furniture.get("searchable") and not nearby_furniture.get(
              "searched"
          ):
            parts.append("Зажми [E] Обыск")
          if nearby_furniture.get("hide_spot"):
            parts.append("[E] Спрятаться")
          hint_e = small_font.render(" | ".join(parts), True, (255, 235, 110))
          screen.blit(hint_e, (px_scr - hint_e.get_width() // 2, py_scr - 26))

      touch_ui = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
      pygame.draw.circle(
          touch_ui,
          (255, 255, 255, 45),
          (int(joy_center[0]), int(joy_center[1])),
          JOY_RADIUS,
      )
      pygame.draw.circle(
          touch_ui,
          (140, 215, 255, 120),
          (int(joy_center[0]), int(joy_center[1])),
          JOY_RADIUS,
          3,
      )
      pygame.draw.circle(
          touch_ui,
          (255, 255, 255, 150),
          (int(joy_knob[0]), int(joy_knob[1])),
          28,
      )

      act_col = (
          (255, 215, 65, 175)
          if (
              nearby_furniture
              or nearby_int_door
              or near_exit_door
              or player_hidden
          )
          else (70, 85, 115, 110)
      )
      pygame.draw.ellipse(touch_ui, act_col, BTN_ACT_RECT)
      pygame.draw.ellipse(
          touch_ui, (255, 255, 255, 160), BTN_ACT_RECT, 3
      )
      lbl_e = big_font.render("E", True, (255, 255, 255))
      touch_ui.blit(
          lbl_e,
          (
              BTN_ACT_RECT.centerx - lbl_e.get_width() // 2,
              BTN_ACT_RECT.centery - lbl_e.get_height() // 2,
          ),
      )

      run_col = (
          (70, 185, 255, 165)
          if len(touch_run_fingers) > 0
          else (55, 95, 145, 110)
      )
      pygame.draw.ellipse(touch_ui, run_col, BTN_RUN_RECT)
      pygame.draw.ellipse(
          touch_ui, (140, 220, 255, 160), BTN_RUN_RECT, 2
      )
      lbl_r = small_font.render("БЕГ", True, (255, 255, 255))
      touch_ui.blit(
          lbl_r,
          (
              BTN_RUN_RECT.centerx - lbl_r.get_width() // 2,
              BTN_RUN_RECT.centery - lbl_r.get_height() // 2,
          ),
      )

      snk_col = (
          (75, 215, 130, 175) if is_crouching else (55, 85, 75, 110)
      )
      pygame.draw.ellipse(touch_ui, snk_col, BTN_SNEAK_RECT)
      pygame.draw.ellipse(
          touch_ui, (140, 255, 175, 160), BTN_SNEAK_RECT, 2
      )
      lbl_s = small_font.render("СТЕЛС", True, (255, 255, 255))
      touch_ui.blit(
          lbl_s,
          (
              BTN_SNEAK_RECT.centerx - lbl_s.get_width() // 2,
              BTN_SNEAK_RECT.centery - lbl_s.get_height() // 2,
          ),
      )

      pygame.draw.rect(
          touch_ui, (40, 48, 65, 160), BTN_PAUSE_RECT, border_radius=8
      )
      pygame.draw.rect(
          touch_ui, (150, 170, 200, 180), BTN_PAUSE_RECT, 2, border_radius=8
      )
      lbl_p = font.render("||", True, (255, 255, 255))
      touch_ui.blit(
          lbl_p,
          (
              BTN_PAUSE_RECT.centerx - lbl_p.get_width() // 2,
              BTN_PAUSE_RECT.centery - lbl_p.get_height() // 2,
          ),
      )
      screen.blit(touch_ui, (0, 0))

    if state == "CAUGHT":
      shout = big_font.render("А НУ СТОЯТЬ, ВОРЮГА!", True, (255, 95, 95))
      screen.blit(
          shout,
          (
              player.centerx - cx_int - shout.get_width() // 2,
              player.top - cy_int - 58,
          ),
      )

    if event_timer > 0:
      ev_lbl = font.render(event_banner, True, (255, 160, 90))
      screen.blit(ev_lbl, (WIDTH // 2 - ev_lbl.get_width() // 2, 46))

    known_sum = sum(
        it["price"] for it in inventory if not it.get("unidentified")
    )
    unid_cnt = sum(1 for it in inventory if it.get("unidentified"))
    unid_str = f" + {unid_cnt} тайных" if unid_cnt > 0 else ""
    top_bar = font.render(
        f"{get_cur_loc()['name']} — Этаж {floor} | Рюкзак:"
        f" ${known_sum}{unid_str} ({len(inventory)}/{get_bag_capacity()}) |"
        f" Кошелёк: ${wallet}",
        True,
        (255, 255, 255),
    )
    screen.blit(top_bar, (20, 14))

    stam_bg = pygame.Rect(WIDTH // 2 - 90, HEIGHT - 116, 180, 10)
    stam_fill = pygame.Rect(
        WIDTH // 2 - 89, HEIGHT - 115, int(178 * (stamina / 100.0)), 8
    )
    pygame.draw.rect(screen, (20, 24, 34), stam_bg, border_radius=4)
    pygame.draw.rect(screen, (70, 185, 255), stam_fill, border_radius=4)

    cap = get_bag_capacity()
    slot_size = 54
    gap = 8
    total_w = cap * slot_size + (cap - 1) * gap
    start_x = WIDTH // 2 - total_w // 2
    slot_y = HEIGHT - 96

    for s_idx in range(cap):
      s_rect_hud = pygame.Rect(
          start_x + s_idx * (slot_size + gap), slot_y, slot_size, slot_size
      )
      pygame.draw.rect(screen, (25, 28, 38), s_rect_hud, border_radius=6)
      pygame.draw.rect(screen, (95, 105, 130), s_rect_hud, 2, border_radius=6)

      if s_idx < len(inventory):
        item_in_bag = inventory[s_idx]
        unid = item_in_bag.get("unidentified", False)
        draw_loot_2d_model(
            screen,
            item_in_bag["sprite"],
            s_rect_hud.centerx,
            s_rect_hud.centery - 4,
            show_glow=False,
            is_hud=True,
            unid=unid,
        )
        p_txt = "$???" if unid else f"${item_in_bag['price']}"
        p_col = (220, 160, 255) if unid else (120, 255, 140)
        p_lbl = small_font.render(p_txt, True, p_col)
        screen.blit(
            p_lbl,
            (
                s_rect_hud.centerx - p_lbl.get_width() // 2,
                s_rect_hud.bottom - 17,
            ),
        )

    bottom_bar = small_font.render(message, True, (255, 230, 120))
    screen.blit(
        bottom_bar, (WIDTH // 2 - bottom_bar.get_width() // 2, HEIGHT - 32)
    )

  # --- СЕНСОРНЫЕ ЭКРАНЫ МЕНЮ ---
  cx_scr = WIDTH // 2
  btn_back = pygame.Rect(cx_scr - 150, HEIGHT - 72, 300, 50)

  if state == "MENU":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 175))
    screen.blit(overlay, (0, 0))

    logo = title_font.render("RICHI IF YOU UP", True, (255, 215, 70))
    sub = font.render(
        f"Репутация вора: {save_data['reputation']}   |   Мобильная версия",
        True,
        (200, 215, 235),
    )
    screen.blit(logo, (cx_scr - logo.get_width() // 2, 55))
    screen.blit(sub, (cx_scr - sub.get_width() // 2, 125))

    btn_w, btn_h = 360, 48
    draw_button(
        screen,
        pygame.Rect(cx_scr - btn_w // 2, 195, btn_w, btn_h),
        "ВЫБОР ЛОКАЦИИ И СТАРТ",
        mouse_pos,
        active=True,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - btn_w // 2, 255, btn_w, btn_h),
        "ЛОГОВО ВОРА (ПРОКАЧКА)",
        mouse_pos,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - btn_w // 2, 315, btn_w, btn_h),
        "РЕЙТИНГ ЛОКАЦИЙ",
        mouse_pos,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - btn_w // 2, 375, btn_w, btn_h),
        "ЭНЦИКЛОПЕДИЯ МЕХАНИК",
        mouse_pos,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - btn_w // 2, 435, btn_w, btn_h),
        "НАСТРОЙКИ ЗВУКА",
        mouse_pos,
    )

  elif state == "PREP":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 225))
    screen.blit(overlay, (0, 0))

    t_prep = big_font.render(
        f"ПОДГОТОВКА К ДЕЛУ   (Репутация: {save_data['reputation']})",
        True,
        (255, 215, 70),
    )
    screen.blit(t_prep, (cx_scr - t_prep.get_width() // 2, 25))

    screen.blit(font.render("1. ЛОКАЦИЯ:", True, (130, 210, 255)), (50, 95))
    for idx, loc in enumerate(LOCATIONS):
      rec = save_data["loc_records"][loc["id"]]
      draw_button(
          screen,
          pygame.Rect(50, 130 + idx * 62, 370, 52),
          f"{loc['name']} (Эт.{rec['floor']})",
          mouse_pos,
          active=(idx == selected_loc_idx),
      )

    screen.blit(font.render("2. НАСЛЕДНИК:", True, (130, 210, 255)), (455, 95))
    for idx, cls in enumerate(CLASSES):
      unlocked = cls["id"] in save_data["unlocked_classes"]
      lbl = (
          f"{cls['name']} (Выбрано)"
          if (unlocked and idx == selected_class_idx)
          else (
              cls["name"]
              if unlocked
              else f"Открыть: {cls['name']} ({cls['cost']})"
          )
      )
      draw_button(
          screen,
          pygame.Rect(455, 130 + idx * 72, 370, 62),
          lbl,
          mouse_pos,
          active=(unlocked and idx == selected_class_idx),
      )

    screen.blit(
        font.render("3. МОДИФИКАТОР:", True, (130, 210, 255)), (860, 95)
    )
    for idx, mod in enumerate(MODIFIERS):
      draw_button(
          screen,
          pygame.Rect(860, 130 + idx * 82, 370, 72),
          f"{mod['name']} (x{mod['rep_mult']})",
          mouse_pos,
          active=(idx == selected_mod_idx),
      )

    desc1 = small_font.render(
        f"Объект: {get_cur_loc()['desc']}", True, (220, 230, 240)
    )
    desc2 = small_font.render(
        f"Класс: {get_cur_class()['desc']}", True, (255, 225, 130)
    )
    screen.blit(desc1, (cx_scr - desc1.get_width() // 2, HEIGHT - 195))
    screen.blit(desc2, (cx_scr - desc2.get_width() // 2, HEIGHT - 170))

    draw_button(
        screen,
        pygame.Rect(cx_scr - 190, HEIGHT - 140, 380, 54),
        "НАЧАТЬ ВЫЛАЗКУ",
        mouse_pos,
        active=True,
    )
    draw_button(screen, btn_back, "НАЗАД В МЕНЮ", mouse_pos)

  elif state == "META_SHOP":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 225))
    screen.blit(overlay, (0, 0))

    mt = big_font.render(
        f"ЛОГОВО ВОРА (Репутация: {save_data['reputation']})",
        True,
        (255, 215, 70),
    )
    screen.blit(mt, (cx_scr - mt.get_width() // 2, 95))

    c_spd = 200 + save_data["meta_speed"] * 250
    c_bag = 300 + save_data["meta_bag"] * 350
    c_stl = 200 + save_data["meta_stealth"] * 250

    draw_button(
        screen,
        pygame.Rect(cx_scr - 260, 190, 520, 60),
        f"Базовая скорость (Ур. {save_data['meta_speed']}) — {c_spd} Реп.",
        mouse_pos,
    )
    bag_lbl = (
        f"Стартовый рюкзак (+{save_data['meta_bag']} сл.) — {c_bag} Реп."
        if save_data["meta_bag"] < 2
        else "Стартовый рюкзак (МАКС. +2 СЛОТА)"
    )
    draw_button(
        screen, pygame.Rect(cx_scr - 260, 270, 520, 60), bag_lbl, mouse_pos
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 260, 350, 520, 60),
        f"Базовая скрытность (Ур. {save_data['meta_stealth']}) — {c_stl} Реп.",
        mouse_pos,
    )
    draw_button(screen, btn_back, "НАЗАД В МЕНЮ", mouse_pos)

  elif state == "KNOWLEDGE":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 225))
    screen.blit(overlay, (0, 0))

    kt = big_font.render("ЭНЦИКЛОПЕДИЯ МЕХАНИК ВОРА", True, (120, 210, 255))
    screen.blit(kt, (cx_scr - kt.get_width() // 2, 65))

    for idx, line in enumerate(KNOWLEDGE_BOOK):
      kl = small_font.render(line, True, (230, 238, 248))
      screen.blit(kl, (cx_scr - kl.get_width() // 2, 145 + idx * 58))

    draw_button(screen, btn_back, "НАЗАД В МЕНЮ", mouse_pos)

  elif state == "HISTORY":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 225))
    screen.blit(overlay, (0, 0))

    ht = big_font.render("РЕЙТИНГ ЛОКАЦИЙ И РЕКОРДЫ", True, (255, 215, 70))
    screen.blit(ht, (cx_scr - ht.get_width() // 2, 45))

    for idx, loc in enumerate(LOCATIONS):
      rec = save_data["loc_records"][loc["id"]]
      r_txt = (
          f"{loc['name']}:   Макс. этаж — {rec['floor']}   |   Лучший куш —"
          f" ${rec['cash']}"
      )
      rl = font.render(r_txt, True, (130, 225, 255))
      screen.blit(rl, (cx_scr - rl.get_width() // 2, 110 + idx * 36))

    for idx, entry in enumerate(save_data["history"][:6]):
      row = (
          f"#{idx + 1} | {entry['loc_name']} | Этаж {entry['floor']} | Куш:"
          f" ${entry['cash']} (+{entry['rep']} Реп.)"
      )
      rl2 = small_font.render(row, True, (220, 228, 240))
      screen.blit(rl2, (cx_scr - rl2.get_width() // 2, 330 + idx * 34))
    draw_button(screen, btn_back, "НАЗАД В МЕНЮ", mouse_pos)

  elif state == "PERK_CHOICE":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((15, 12, 28, 230))
    screen.blit(overlay, (0, 0))

    pt = big_font.render("ВЫБОР РИСКОВАННОГО КОНТРАКТА", True, (255, 160, 90))
    screen.blit(pt, (cx_scr - pt.get_width() // 2, 95))

    for idx, pk in enumerate(RISKY_PERKS):
      r_pk = pygame.Rect(cx_scr - 310, 185 + idx * 95, 620, 80)
      draw_button(screen, r_pk, pk["name"], mouse_pos)
      t2 = small_font.render(pk["desc"], True, (210, 220, 235))
      screen.blit(t2, (cx_scr - t2.get_width() // 2, r_pk.bottom - 22))

    draw_button(
        screen,
        pygame.Rect(cx_scr - 200, HEIGHT - 120, 400, 54),
        "ОТКАЗАТЬСЯ ОТ РИСКА",
        mouse_pos,
    )

  elif state == "PAUSE":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 205))
    screen.blit(overlay, (0, 0))

    p_title = big_font.render("ПАУЗА", True, (255, 215, 70))
    screen.blit(p_title, (cx_scr - p_title.get_width() // 2, 130))

    draw_button(
        screen, pygame.Rect(cx_scr - 180, 220, 360, 56), "ПРОДОЛЖИТЬ", mouse_pos
    )
    draw_button(
        screen, pygame.Rect(cx_scr - 180, 295, 360, 56), "НАСТРОЙКИ", mouse_pos
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 180, 370, 360, 56),
        "ВЫХОД В МЕНЮ",
        mouse_pos,
    )

  elif state == "SETTINGS":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 215))
    screen.blit(overlay, (0, 0))

    st_title = big_font.render("НАСТРОЙКИ ЗВУКА", True, (120, 210, 255))
    screen.blit(st_title, (cx_scr - st_title.get_width() // 2, 130))

    vol_pct = int(round(sfx_volume * 100))
    mus_pct = int(round((music_volume / 0.9) * 100))
    draw_button(
        screen,
        pygame.Rect(cx_scr - 200, 230, 400, 58),
        f"Громкость звуков: {vol_pct}%",
        mouse_pos,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 200, 310, 400, 58),
        f"Громкость музыки: {mus_pct}%",
        mouse_pos,
    )
    draw_button(screen, btn_back, "НАЗАД", mouse_pos)

  elif state == "SHOP":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((15, 15, 25, 230))
    screen.blit(overlay, (0, 0))

    speed_cost = 250 + speed_lvl * 200
    bag_cost = 300 + bag_lvl * 250
    stealth_cost = 250 + stealth_lvl * 200

    title = big_font.render(
        f"ЭТАЖ {floor} ПРОЙДЕН! ВЫБОР: УЙТИ ИЛИ РИСКНУТЬ", True, (100, 255, 150)
    )
    cash_txt = font.render(
        f"Добыча продана! В кошельке: ${wallet} (Забег: ${total_run_cash})",
        True,
        (255, 215, 0),
    )
    screen.blit(title, (cx_scr - title.get_width() // 2, 65))
    screen.blit(cash_txt, (cx_scr - cash_txt.get_width() // 2, 125))

    draw_button(
        screen,
        pygame.Rect(cx_scr - 270, 210, 540, 52),
        f"Скорость на забег (Ур. {speed_lvl}) — ${speed_cost}",
        mouse_pos,
    )
    bag_str = (
        f"Рюкзак на забег ({get_bag_capacity()}/6 сл.) — ${bag_cost}"
        if get_bag_capacity() < 6
        else "Рюкзак (МАКС. 6 СЛОТОВ)"
    )
    draw_button(
        screen, pygame.Rect(cx_scr - 270, 275, 540, 52), bag_str, mouse_pos
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 270, 340, 540, 52),
        f"Скрытность на забег (Ур. {stealth_lvl}) — ${stealth_cost}",
        mouse_pos,
    )

    rep_preview = int(
        (total_run_cash * 0.25 + floor * 60) * get_cur_mod()["rep_mult"]
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 270, 430, 540, 56),
        f"ЗАВЕРШИТЬ И ЗАБРАТЬ +{rep_preview} РЕПУТАЦИИ",
        mouse_pos,
        active=True,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr - 270, 505, 540, 60),
        "РИСКНУТЬ И ПОДНЯТЬСЯ НА ЭТАЖ ВЫШЕ",
        mouse_pos,
    )

  elif state == "GAMEOVER":
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 200))
    screen.blit(overlay, (0, 0))
    over_title = big_font.render(
        "ВАС СКРУТИЛИ! ЗАБЕГ ПРОВАЛЕН", True, (255, 80, 80)
    )
    rep_lost = int(
        (total_run_cash * 0.1 + (floor - 1) * 35) * get_cur_mod()["rep_mult"]
    )
    over_stats = font.render(
        f"Локация: {get_cur_loc()['name']} | Этаж: {floor} | Репутация:"
        f" +{rep_lost}",
        True,
        (255, 255, 255),
    )
    screen.blit(over_title, (cx_scr - over_title.get_width() // 2, 180))
    screen.blit(over_stats, (cx_scr - over_stats.get_width() // 2, 245))

    draw_button(
        screen,
        pygame.Rect(cx_scr - 220, HEIGHT // 2 + 40, 200, 56),
        "НОВЫЙ ЗАБЕГ",
        mouse_pos,
        active=True,
    )
    draw_button(
        screen,
        pygame.Rect(cx_scr + 20, HEIGHT // 2 + 40, 200, 56),
        "В МЕНЮ",
        mouse_pos,
    )

  pygame.display.flip()

pygame.quit()

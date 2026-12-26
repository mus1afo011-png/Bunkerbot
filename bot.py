import os
import re
import html
import time
import random
import threading
import pickle
import sqlite3
import shutil
from datetime import datetime, date, timedelta
from flask import Flask
import telebot
from telebot import types

# ==================== ASOSIY SOZLAMALAR ====================
TOKEN = os.environ.get("BOT_TOKEN")
# Render Environment'da SUPER_ADMIN_ID berilsa, shu ID yagona GENERAL bo'ladi.
ADMIN_ID = int(os.environ.get("SUPER_ADMIN_ID", "6643384657"))
MAX_ROOM_PLAYERS = 50
DB_PATH = os.environ.get("DATABASE_PATH", "bunker.sqlite3")
BACKUP_DIR = os.environ.get("BACKUP_DIR", "backups")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)

@app.route("/")
def home():
    return "☢️ Bunker O'yin Boti 24/7 faol ishlamoqda!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# ==================== GLOBAL MA'LUMOTLAR BAZASI ====================
ROOMS = {}          # room_code -> dict
USER_ROOM = {}      # user_id -> room_code
GROUP_ROOM = {}     # chat_id -> room_code
RANDOM_QUEUE = []   # tasodifiy xona kutuvchilari [uid1, uid2, ...]
USERS = {}          # uid -> profil ma'lumotlari
BANNED_USERS = set()
ADMIN_INPUT_STATE = {}
SPECTATOR_ROOM = {}   # spectator user_id -> room_code
ANTIMAT_HISTORY = []  # oxirgi antimat hodisalari
DATA_FILE = os.environ.get("BOT_DATA_FILE", "bunker_data.pkl")  # eski pickle faylini bir martalik import qilish uchun
DATA_LOCK = threading.RLock()
TURN_LOCK = threading.RLock()
ADMIN_WATCH_ROOM = {}   # GENERAL nazorat qilayotgan xona: {admin_id: room_code}
ADMIN_PERMISSIONS = {}  # staff_id -> {permission: bool}
ADMIN_AUDIT_LOG = []
ROOM_HISTORY = []
FEATURE_POLICIES = {}   # feature -> forced_on / forced_off / room_choice

# Admin boshqaruv tugmalari (barchasi Admin paneldan yoqib-o'chiriladi)
SETTINGS = {
    "voting": True,         # Yashirin ovoz berish
    "chat": True,           # Xona ichida umumiy chat
    "whisper": True,        # Yashirin maktub (pichirlash)
    "timer": True,          # Muhokama taymeri
    "auto_timer": True,     # 60+10 soniyalik avto-taymer
    "round_event": True,    # Raund hodisasi
    "last_word": True,      # 40 soniyalik oxirgi so'z
    "last_chance": True,    # yakuniy ovozdan oldin himoya va qayta ovoz
    "ai_bots": True,        # Aqlli AI botlar
    "random_room": True,    # Tasodifiy xona
    "group_mode": True,     # Guruh ichida o'ynash
    "referral": True,       # Referal (2 va 5 talik)
    "wheel": True,          # Omad barabani
    "reroll": True,         # Kartani almashtirish
    "protection": True,     # Himoya kartasi
    "mystery_box": True,    # Sirli quti
    "antimat": True,        # Kuchaytirilgan avto-antimat va blok
    "force_sub": False,     # Majburiy obuna
    "maintenance": False    # Texnik ishlar rejimi
}
SETTINGS.setdefault("daily_tasks_enabled", True)
SETTINGS.setdefault("daily_task_reward_coins", 10)
SETTINGS.setdefault("daily_task_goals", {"play": 3, "reveal": 8, "vote": 5})
SETTINGS.setdefault("market_enabled", True)
SETTINGS.setdefault("rank_table", RANKS if "RANKS" in globals() else [])
SETTINGS.setdefault("reward_first", 100)
SETTINGS.setdefault("reward_other_winner", 60)
SETTINGS.setdefault("reward_eliminated", 20)
SETTINGS.setdefault("reward_voluntary_leave", 0)
SETTINGS.setdefault("market_prices", {"wheel_spins": 100, "rerolls": 150, "protection": 200, "mystery_boxes": 250})
REQUIRED_CHANNEL = ""       # Masalan: @bunker_uz

# ==================== MA'LUMOTLARNI SAQLASH VA KUNLIK TOPSHIRIQLAR ====================
def _state_payload():
    return {
        "ROOMS": ROOMS, "USER_ROOM": USER_ROOM, "GROUP_ROOM": GROUP_ROOM,
        "RANDOM_QUEUE": RANDOM_QUEUE, "USERS": USERS,
        "BANNED_USERS": BANNED_USERS, "SETTINGS": SETTINGS,
        "REQUIRED_CHANNEL": REQUIRED_CHANNEL,
        "SPECTATOR_ROOM": SPECTATOR_ROOM,
        "ANTIMAT_HISTORY": ANTIMAT_HISTORY[-500:],
        "ADMIN_WATCH_ROOM": ADMIN_WATCH_ROOM,
        "ADMIN_PERMISSIONS": ADMIN_PERMISSIONS,
        "ADMIN_AUDIT_LOG": ADMIN_AUDIT_LOG[-2000:],
        "ROOM_HISTORY": ROOM_HISTORY[-2000:],
        "FEATURE_POLICIES": FEATURE_POLICIES,
    }

def _db_connect():
    folder = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("CREATE TABLE IF NOT EXISTS bot_state (id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL, updated_at TEXT NOT NULL)")
    return conn

def save_state():
    """Holatni SQLite bazasiga atomik saqlaydi (Render Persistent Disk tavsiya etiladi)."""
    try:
        payload = pickle.dumps(_state_payload(), protocol=pickle.HIGHEST_PROTOCOL)
        with DATA_LOCK:
            conn = _db_connect()
            try:
                conn.execute(
                    "INSERT INTO bot_state(id,payload,updated_at) VALUES(1,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                    (sqlite3.Binary(payload), datetime.utcnow().isoformat())
                )
                conn.commit()
            finally:
                conn.close()
    except Exception as exc:
        print(f"[SAVE ERROR] {exc}")

def _apply_state(data):
    global REQUIRED_CHANNEL
    ROOMS.update(data.get("ROOMS", {}))
    USER_ROOM.update(data.get("USER_ROOM", {}))
    GROUP_ROOM.update(data.get("GROUP_ROOM", {}))
    RANDOM_QUEUE.extend(x for x in data.get("RANDOM_QUEUE", []) if x not in RANDOM_QUEUE)
    USERS.update(data.get("USERS", {}))
    BANNED_USERS.update(data.get("BANNED_USERS", set()))
    SETTINGS.update(data.get("SETTINGS", {}))
    # Old release defaults: upgrade them to the newly requested harder daily trials.
    if SETTINGS.get("daily_task_reward_coins") == 150:
        SETTINGS["daily_task_reward_coins"] = 10
    if SETTINGS.get("daily_task_goals") == {"play": 2, "reveal": 4, "vote": 2}:
        SETTINGS["daily_task_goals"] = {"play": 3, "reveal": 8, "vote": 5}
    SETTINGS.setdefault("market_enabled", True)
    SETTINGS.setdefault("market_prices", {"wheel_spins": 100, "rerolls": 150, "protection": 200, "mystery_boxes": 250})
    SETTINGS.setdefault("rank_table", [])
    SETTINGS.setdefault("reward_first", 100)
    SETTINGS.setdefault("reward_other_winner", 60)
    SETTINGS.setdefault("reward_eliminated", 20)
    SETTINGS.setdefault("reward_voluntary_leave", 0)
    SETTINGS.setdefault("protection", True)
    SETTINGS.setdefault("mystery_box", True)
    REQUIRED_CHANNEL = data.get("REQUIRED_CHANNEL", "")
    SPECTATOR_ROOM.update(data.get("SPECTATOR_ROOM", {}))
    ANTIMAT_HISTORY.extend(data.get("ANTIMAT_HISTORY", []))
    ADMIN_WATCH_ROOM.update(data.get("ADMIN_WATCH_ROOM", {}))
    ADMIN_PERMISSIONS.update(data.get("ADMIN_PERMISSIONS", {}))
    ADMIN_AUDIT_LOG.extend(data.get("ADMIN_AUDIT_LOG", []))
    ROOM_HISTORY.extend(data.get("ROOM_HISTORY", []))
    FEATURE_POLICIES.update(data.get("FEATURE_POLICIES", {}))
    for room in ROOMS.values():
        if ADMIN_ID in room.get("players", {}):
            old_name = str(room["players"][ADMIN_ID].get("name", "GENERAL"))
            old_name = old_name.replace("👑 GENERAL · ", "", 1)
            room["players"][ADMIN_ID]["name"] = display_player_name(ADMIN_ID, old_name)
        room.setdefault("spectators", {})
        room.setdefault("event_bonus", 0)
        room.setdefault("last_chance_candidate", None)
        room.setdefault("last_chance_round", False)
        room.setdefault("last_chance_deadline", 0)
        room.setdefault("votes", {})
        room.setdefault("history", [])
        room.setdefault("room_settings", {})
    for uid, user in USERS.items():
        user["name"] = display_player_name(uid, user.get("name", "O'yinchi"))
        user.setdefault("coins", 0)
        user.setdefault("protection", 0)
        user.setdefault("mystery_boxes", 0)
        user.setdefault("premium_until", None)
        user.setdefault("unlimited_features", set())

def load_state():
    """Avval SQLite bazani, bo'lmasa eski pickle faylini tiklaydi."""
    data = None
    try:
        if os.path.exists(DB_PATH):
            conn = _db_connect()
            try:
                row = conn.execute("SELECT payload FROM bot_state WHERE id=1").fetchone()
                if row:
                    data = pickle.loads(row[0])
            finally:
                conn.close()
    except Exception as exc:
        print(f"[DB RESTORE ERROR] {exc}")
    if data is None and os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "rb") as f:
                data = pickle.load(f)
            print("[MIGRATION] Eski pickle ma'lumotlari SQLite'ga ko'chirilmoqda.")
        except Exception as exc:
            print(f"[LEGACY RESTORE ERROR] {exc}")
    if data is not None:
        _apply_state(data)
        print(f"[RESTORE] {len(ROOMS)} xona, {len(USERS)} foydalanuvchi tiklandi.")
        save_state()

def create_backup():
    """SQLite bazasining alohida nusxasini yaratadi; tashqi backup uchun BACKUP_DIR diskini ulang."""
    try:
        if not os.path.exists(DB_PATH):
            save_state()
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        target = os.path.join(BACKUP_DIR, f"bunker_{stamp}.sqlite3")
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        # Oxirgi 14 ta lokal nusxani saqlaymiz.
        old = sorted([os.path.join(BACKUP_DIR, f) for f in os.listdir(BACKUP_DIR) if f.endswith(".sqlite3")])
        for filename in old[:-14]:
            try: os.remove(filename)
            except OSError: pass
        print(f"[BACKUP] {target}")
    except Exception as exc:
        print(f"[BACKUP ERROR] {exc}")

def persistence_worker():
    """Bot holatini muntazam SQLite bazasiga saqlab boradi."""
    while True:
        time.sleep(30)
        save_state()


def backup_worker():
    while True:
        time.sleep(24 * 60 * 60)
        create_backup()

def audit(action, actor_id=ADMIN_ID, target_id=None, details=""):
    ADMIN_AUDIT_LOG.append({
        "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "actor": int(actor_id), "target": int(target_id) if target_id is not None else None,
        "action": str(action)[:100], "details": str(details)[:500]
    })
    del ADMIN_AUDIT_LOG[:-2000]
    save_state()

def is_general(uid):
    return int(uid) == ADMIN_ID

def has_unlimited(uid, feature):
    if is_general(uid):
        return True
    user = USERS.get(uid, {})
    return feature in user.get("unlimited_features", set())

def display_player_name(uid, name):
    """O'yinchi ismini unvondan alohida saqlaydi; GENERAL belgisi teg sifatida ko'rsatiladi."""
    clean = str(name or "O'yinchi")
    clean = clean.replace("👑 GENERAL · ", "", 1)
    return clean

def player_name_html(uid, name):
    clean = html.escape(display_player_name(uid, name))
    if is_general(uid):
        return f"<b>{clean}</b> <code>👑 GENERAL — BOSH ADMINISTRATOR</code>"
    return f"<b>{clean}</b> <code>🎖️ {html.escape(get_rank(USERS.get(uid, {}).get('wins', 0), uid))}</code>"

def archive_room(code, room, reason="closed"):
    ROOM_HISTORY.append({
        "code": str(code), "closed_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "reason": reason, "started": bool(room.get("started")),
        "host": room.get("host"),
        "players": [{"id": pid, "name": pl.get("name", "O'yinchi"), "is_ai": bool(pl.get("is_ai")), "alive": bool(pl.get("alive"))}
                    for pid, pl in room.get("players", {}).items()],
        "rounds": len(room.get("history", []))
    })
    del ROOM_HISTORY[:-2000]

def remove_room_player(code, target_id, reason="admin_kick"):
    """O'yinchini xonadan xavfsiz chiqaradi; oxirgi inson ketganda xona arxivlanib yopiladi."""
    room = ROOMS.get(code)
    if not room or target_id == ADMIN_ID:
        return None
    player = room.get("players", {}).pop(target_id, None)
    if not player:
        return None
    USER_ROOM.pop(target_id, None)
    if room.get("host") == target_id:
        humans = [pid for pid, pl in room.get("players", {}).items() if not pl.get("is_ai")]
        if humans:
            room["host"] = humans[0]
    broadcast_room(code, f"🚪 <b>{html.escape(player.get('name', 'Oyinchi'))}</b> xonadan chiqarildi.")
    humans_left = [pid for pid, pl in room.get("players", {}).items() if not pl.get("is_ai")]
    if not humans_left:
        archive_room(code, room, reason)
        for admin_id, watched in list(ADMIN_WATCH_ROOM.items()):
            if watched == code: ADMIN_WATCH_ROOM.pop(admin_id, None)
        for sid in list(room.get("spectators", {})):
            SPECTATOR_ROOM.pop(sid, None)
            try: bot.send_message(sid, "👁️ Kuzatayotgan xona yopildi.", reply_markup=main_kb(sid))
            except Exception: pass
        if room.get("group_id"):
            GROUP_ROOM.pop(room["group_id"], None)
        ROOMS.pop(code, None)
    save_state()
    return player

def feature_policy(feature):
    return FEATURE_POLICIES.get(feature, "room_choice")

def feature_is_enabled(room, feature):
    policy = feature_policy(feature)
    if policy == "forced_on": return True
    if policy == "forced_off": return False
    return bool(room.get("room_settings", {}).get(feature, SETTINGS.get(feature, False)))

def ensure_daily_tasks(user):
    today = date.today().isoformat()
    daily = user.setdefault("daily_tasks", {})
    if daily.get("date") != today:
        daily = {"date": today, "progress": {"play": 0, "reveal": 0, "vote": 0}, "claimed": False}
        user["daily_tasks"] = daily
    daily.setdefault("progress", {"play": 0, "reveal": 0, "vote": 0})
    daily.setdefault("claimed", False)
    return daily

def daily_task_progress(uid, task, amount=1):
    user = USERS.get(uid)
    if not user or not SETTINGS.get("daily_tasks_enabled", True):
        return
    daily = ensure_daily_tasks(user)
    if daily.get("claimed"):
        return
    progress = daily["progress"]
    progress[task] = progress.get(task, 0) + amount
    goals = SETTINGS.get("daily_task_goals", {"play": 3, "reveal": 8, "vote": 5})
    if all(progress.get(k, 0) >= goals.get(k, 1) for k in ("play", "reveal", "vote")):
        daily["claimed"] = True
        reward = max(0, int(SETTINGS.get("daily_task_reward_coins", 10)))
        user["coins"] = user.get("coins", 0) + reward
        try:
            bot.send_message(uid, f"🎯 <b>KUNLIK TOPSHIRIQLAR BAJARILDI!</b>\nSizga 🪙 <b>{reward} tanga</b> berildi!")
        except Exception:
            pass
        save_state()

def daily_tasks_text(uid):
    user = get_user(uid)
    if not SETTINGS.get("daily_tasks_enabled", True):
        return "🎯 <b>KUNLIK TOPSHIRIQLAR</b>\n\nHozircha administrator tomonidan o‘chirib qo‘yilgan."
    daily = ensure_daily_tasks(user)
    pr = daily["progress"]
    goals = SETTINGS.get("daily_task_goals", {"play": 3, "reveal": 8, "vote": 5})
    status = lambda key: "✅" if pr.get(key, 0) >= goals.get(key, 1) else f"{pr.get(key, 0)}/{goals.get(key, 1)}"
    reward = "🎁 Mukofot olindi" if daily.get("claimed") else f"🎁 Mukofot: {SETTINGS.get('daily_task_reward_coins', 150)} tanga"
    return ("🎯 <b>KUNLIK SINOVLAR</b>\n\n"
        f"1. Kamida {goals.get('play', 3)} ta o‘yinda ishtirok eting: <b>{status('play')}</b>\n"
        f"2. O‘yin davomida {goals.get('reveal', 8)} ta kartani oching: <b>{status('reveal')}</b>\n"
        f"3. {goals.get('vote', 5)} marta ovoz berishda qatnashing: <b>{status('vote')}</b>\n\n{reward}\n\n<i>Uchala sinovni ham bugun yakunlang.</i>")

# ==================== HARBIY UNVONLAR (17 BOSQICH) ====================
RANKS = [
    (0, "🪖 Oddiy askar"),
    (1, "🎖️ Kichik serjant"),
    (3, "🎖️ Serjant"),
    (5, "🎖️ Katta serjant"),
    (8, "🏅 Starshina"),
    (12, "🏅 Praporshik"),
    (16, "⭐ Kichik leytenant"),
    (21, "⭐⭐ Leytenant"),
    (27, "⭐⭐⭐ Katta leytenant"),
    (34, "⭐⭐⭐⭐ Kapitan"),
    (42, "🌟 Mayor"),
    (51, "🌟🌟 Podpolkovnik"),
    (61, "🌟🌟🌟 Polkovnik"),
    (75, "🦅 General-mayor"),
    (90, "🦅🦅 General-leytenant"),
    (110, "🦅🦅🦅 General-polkovnik"),
    (140, "👑 Armiya generali")
]

def active_ranks():
    configured = SETTINGS.get("rank_table") or []
    source = configured if configured else RANKS
    cleaned = []
    for item in source:
        try:
            req, title = int(item[0]), str(item[1]).strip()
            if req >= 0 and title: cleaned.append((req, title[:60]))
        except Exception: pass
    cleaned.sort(key=lambda x: x[0])
    return cleaned or RANKS

def get_rank(wins, uid=None):
    if uid is not None and is_general(uid):
        return "👑 GENERAL — BOSH ADMINISTRATOR"
    if uid is not None:
        override = USERS.get(uid, {}).get("rank_override")
        if override: return str(override)
    current = active_ranks()[0][1]
    for req, title in active_ranks():
        if wins >= req: current = title
    return current

# ==================== KARTALAR BAZASI (KLASSIK, O'ZBEKONA, KOSMIK) ====================
MODES_INFO = {
    "classic": {
        "name": "☢️ Klassik Apokalipsis",
        "desc": "An'anaviy falokatlar, haqiqiy kasblar, kasalliklar, fobiyalar va omon qolish buyumlari."
    },
    "uzbek": {
        "name": "🇺🇿 O'zbekona Bunker",
        "desc": "O'zbekcha hazilomuz falokatlar, Choyxona oshpazi, Damas haydovchisi, 1 qop non va milliy xarakterlar!"
    },
    "cosmic": {
        "name": "🚀 Kosmik Kema",
        "desc": "Ochiq koinotda halokatga uchragan kemadan qutqaruv kapsulasiga joy olish uchun kurash!"
    }
}

DATA_CLASSIC = {
    "catastrophes": [
        "🧟‍♂️ ZOMBI APOKALIPSISI: Noma'lum virus odamlarni zombiga aylantirmoqda. Tashqarida 1 yil yashab bo'lmaydi.",
        "☢️ YADROVIY URUSH: Yer yuzida radiatsiya o'ta yuqori. Bunkerdan 2 yil chiqish imkonsiz.",
        "🥶 ABADIY QISH: Harorat -65°C gacha tushib ketdi. Muzlik davri boshlandi, 1.5 yil chidash kerak.",
        "🌊 BUYUK SUV TOSHQINI: Butun quruqlikni suv bosdi. Bunker suv ostida qolgan, 1 yil kutish shart.",
        "🤖 SUN'IY INTELLEKT ISYONI: Aqlli mashinalar insoniyatni ovlamoqda. 1 yil yashirinib yashash kerak.",
        "☄️ METEORIT QULASHI: Osmonni qalin chang qopladi, quyosh nuri yo'q. O'simliklar o'smayapti (2 yil).",
        "🦠 HAVO ZAHARLANISHI: Vulqonlar otilib, atmosfera zaharli gaz bilan to'ldi. 1.5 yil filtrsiz nafas olib bo'lmaydi.",
        "☀️ QUYOSH BO'RONI: Quyosh radiatsiyasi barcha elektr tarmoqlarini kuydirdi va kunduzi ko'chaga chiqish o'limga olib keladi."
    ],
    "bunkers": [
        "🏠 Bunker 60 kv.m. Oziq-ovqat 2 yilga yetadi, lekin suv tozalash filtri buzilgan.",
        "🏠 Bunker keng, issiqxona (teplitsa) bor, lekin tibbiy dorilar umuman yo'q.",
        "🏠 Bunkerda qurol-yarog' ombori va generator bor, biroq havo almashtirish tizimi tez-tez o'chadi.",
        "🏠 Bunker eski, devorlaridan suv sizib kiradi, lekin ichida mukammal jarrohlik xonasi bor.",
        "🏠 Bunker zamonaviy, hamma sharoit bor, lekin elektr energiyasi faqat qo'l generatori orqali olinadi.",
        "🏠 Bunker chuqur yer ostida, juda mustahkam, ammo ichkarida kalamushlar ko'payib ketgan."
    ],
    "professions": [
        "Jarroh (10 yillik tajriba)", "Harbiy snayper", "Quruvchi-muhandis", "Elektrik",
        "Kimyogar-olim", "Biolog-agronom", "Mexanik (avtousta)", "Payvandchi (svarkachi)",
        "O't o'chiruvchi", "Veterinar", "Psixolog", "Dasturchi", "Oshpaz",
        "Fermer (dehqon)", "Santexnik", "Hamshira", "Harbiy uchuvchi", "Geolog",
        "Sartarosh", "Musiqachi", "Bloger (1 mln obunachi)", "Siyosatchi",
        "Sport murabbiyi", "Kutubxonachi", "Tikuvchi", "Ovchi"
    ],
    "health": [
        "Mutlaqo sog'lom (100%)", "Immuniteti juda kuchli", "Astma (nafas qisishi bor)",
        "Ko'zi -5 (ko'zoynaksiz ko'rmaydi)", "Yuragi zaif (asabiylashish mumkin emas)",
        "Allergiya (chang va hayvonlarga)", "Bepusht (farzand ko'ra olmaydi)",
        "Oshqozon yarasi (parhez kerak)", "Oyog'i singan (gipsda)", "Qandli diabet",
        "Uyqusizlik (insomniya)", "Sog'lom, lekin tez shamollaydi", "Gipertoniya (qon bosimi baland)",
        "Kar-soqov (eshitmaydi, imo-ishora bilan tushuntiradi)", "Surunkali bel og'rig'i"
    ],
    "hobbies": [
        "Ovchilik va merganlik", "Birinchi tibbiy yordam ko'rsatish", "O'simliklar yetishtirish",
        "Buzilgan texnikalarni tuzatish", "Pazandachilik", "Qo'l jangi (karate)",
        "Shaxmat o'ynash", "Gitara chalish va qo'shiq aytish", "Tikuvchilik",
        "Baliq ovlash", "Kitob o'qish (ensiklopediyalar)", "Hech qanday xobbisi yo'q",
        "Kimyoviy tajribalar o'tkazish", "Yugurish va gimnastika"
    ],
    "phobias": [
        "Fobiyasi yo'q (hech narsadan qo'rqmaydi)", "Klaustrofobiya (tor va yopiq joydan qo'rqadi)",
        "Niktofobiya (qorong'ulikdan qo'rqadi)", "Gemofobiya (qondan qo'rqadi)",
        "Araxnofobiya (o'rgimchaklardan qo'rqadi)", "Akvafobiya (suvdan qo'rqadi)",
        "Mikroblardan qo'rqadi (mizofobiya)", "Yolg'izlikdan qo'rqadi",
        "Odamlar ko'p joydan qo'rqadi", "Balandlikdan qo'rqadi", "Kalamushlardan qo'rqadi",
        "Olovdan qo'rqadi (pirofobiya)"
    ],
    "luggage": [
        "Katta dori qutisi (aptechka)", "20 litr toza ichimlik suvi", "Sabzavot urug'lari to'plami",
        "Usta asboblari jamlanmasi", "Filtr-ko'za (suv tozalagich)", "To'pponcha (6 ta o'qi bilan)",
        "O'tkir bolta", "Payvandlash apparati (svarka)", "Fonarik va 10 ta batareyka",
        "Ratsiya (2 dona)", "1 blok Rolton va konservalar", "Issiq adyollar to'plami",
        "Gitara", "3 litrli tuzlangan bodring", "Kimyoviy himoya kostyumi"
    ],
    "traits": [
        "Tug'ma lider (hamma unga quloq soladi)", "Sovuqqqon va mantiqli", "Juda mehribon va saxiy",
        "Yolg'onchi (gapiga ishonish qiyin)", "Juda jahldor (tez asabiylashadi)", "Qo'rqoq (xavfda vahima ko'taradi)",
        "Ayyor diplomat (hammani kelishtiradi)", "Hasadgo'y", "Hazilkash (kayfiyatni ko'taradi)",
        "Qaysar (fikridan qaytmaydi)", "Sinovchan va shubhachi", "Fidoyi (boshqalar uchun jonini beradi)"
    ]
}

DATA_UZBEK = {
    "catastrophes": [
        "🥟 SOMSA VIRUSI: Tandir somsasini yegan odamlar zombiga aylanmoqda. 1 yil ko'chaga chiqish taqiqlanadi!",
        "🚦 SVETOFORLAR ISYONI: Toshkentdagi barcha radar va kameralar aqlli robotga aylanib odamlarni ovlamoqda.",
        "❄️ -50°C ANOMAL SOVUQ: Gaz va svet butunlay o'chdi. Faqat yer osti Chorsu bunkerida jon saqlash mumkin.",
        "🌪️ QUM BO'RONI: Butun mamlakatni qalin chang qopladi, 1.5 yil quyosh ko'rinmaydi."
    ],
    "bunkers": [
        "🏠 Chorsu yer osti bunkeri: 3 qop un va katta qozon bor, lekin o'tin va gaz yo'q.",
        "🏠 Metro bekati bunkeri: Juda keng, generator ishlayapti, lekin ichimlik suvi tugagan.",
        "🏠 Tog'dagi maxfiy yerto'la: Suv bulog'i bor, lekin eshigi buzilgan — usta kerak."
    ],
    "professions": [
        "Choyxona oshpazi (30 yil palov damlagan)", "Damas haydovchisi (har qanday yo'ldan o'tadi)",
        "Somsapaz", "Toshkentlik jarroh", "Elektrik (svet o'chsa ham yoqadi)", "Payvandchi (svarkachi)",
        "Dehqon-fermer", "Qo'shni mahalla raisi", "TikToker (2 mln obunachi)", "To'y boshlovchisi (Tamada)",
        "Avtousta (Cobalt mutaxassisi)", "Tabib-dorishunos", "Sartarosh", "Novvoy"
    ],
    "health": [
        "Otdek sog'lom (100%)", "Choy ichmasa boshi og'riydi", "Allergiya (changga)",
        "Ko'zi -4 (ko'zoynaksiz ko'rmaydi)", "Oshqozoni zaif (faqat parhez ovqat yeydi)",
        "Oyog'i gipsda", "Immuniteti temirdek", "Yuragi nozik", "Uyquchi (kunda 14 soat uxlaydi)"
    ],
    "hobbies": [
        "Palov damlash", "Usta-tuzatuvchilik", "Birinchi yordam ko'rsatish", "Bog'dorchilik",
        "Narda va shaxmat o'ynash", "Dutor chalish", "Ovchilik", "G'iybat qilish (hamma yangilikni biladi)"
    ],
    "phobias": [
        "Hech narsadan qo'rqmaydi", "Qorong'ulikdan qo'rqadi", "Tor joydan qo'rqadi",
        "Sichqonlardan qo'rqadi", "Suvdan qo'rqadi", "Qondan qo'rqadi", "Yolg'izlikdan qo'rqadi"
    ],
    "luggage": [
        "1 qop Samarqand noni va mayiz", "Katta katak sumkada dorilar", "20 litrli baklashkada toza suv",
        "Svarka apparati va asboblar", "1 quti ko'k choy va choynak", "Katta qozon va kapkir",
        "Sabzavot urug'lari", "Fonarik va zaryadnik", "O'tkir bolta"
    ],
    "traits": [
        "Mahalla lideri (hammani boshqaradi)", "O'ta mehmondo'st va saxiy", "Ayyor savdogar",
        "Tez jahli chiqadigan", "Hazilkash (hamma kuladi)", "Sovuqqqon strateg", "Vahimachi"
    ]
}

DATA_COSMIC = {
    "catastrophes": [
        "☄️ ASTEROID ZARBASI: Kosmik kemaning dvigateli portladi! Qutqaruv kapsulasida faqat yarim odamga joy bor.",
        "👽 O'ZGA SAYYORALIK PARAZIT: Kema ichiga noma'lum mavjudot kirib oldi, zudlik bilan kapsulada uchib ketish kerak.",
        "☀️ QORA TUYNUK TORTISHISHI: Kema 2 soatdan keyin qora tuynukka tortiladi, kapsulani ishga tushirish shart."
    ],
    "bunkers": [
        "🚀 Qutqaruv kapsulasi 'Orion-7': Kislorod 1 yilga yetadi, lekin avtopilot buzilgan — uchuvchi yoki dasturchi kerak.",
        "🚀 Kapsula 'Vostok-X': Dvigateli soz, ammo tibbiy bo'limi ishlamayapti."
    ],
    "professions": [
        "Kosmik kema kapitani", "Bort-jarroh", "Yadroviy muhandis", "Kiber-dasturchi",
        "Astro-biolog", "Kimyogar", "Kosmik mexanik", "Psixolog", "Kosmik sayyoh (milliarder)", "Oshpaz"
    ],
    "health": [
        "Kosmonavtdek sog'lom", "Vaznsizlikda boshi aylanadi", "Ko'zi -3", "Allergiya",
        "Yuragi zaif", "Immuniteti kuchli", "Qo'li singan"
    ],
    "hobbies": [
        "Texnika ta'mirlash", "Tibbiy yordam", "Gidroponika (kosmosda o'simlik o'stirish)",
        "Shaxmat", "Jang san'ati", "Kitob o'qish"
    ],
    "phobias": [
        "Fobiyasi yo'q", "Tor kapsuladan qo'rqadi", "Qorong'ulikdan qo'rqadi",
        "Qondan qo'rqadi", "Yolg'izlikdan qo'rqadi", "Robotlardan qo'rqadi"
    ],
    "luggage": [
        "Kosmik aptechka", "Lazerli payvandlagich", "Suv regeneratori (tozalagich)",
        "O'simlik kapsulalari", "Zaxira kislorod balloni", "Plazma to'pponcha", "Universal asboblar qutisi"
    ],
    "traits": [
        "Sovuqqqon kapitan", "Ayyor strateg", "Fidoyi qahramon", "Vahimachi", "Yolg'onchi", "Hazilkash"
    ]
}

SPECIAL_CARDS = [
    ("peek", "👁️ SIRLI KO'RISH: Tanlagan o'yinchingizning yopiq kartasini faqat o'zingiz ko'rasiz."),
    ("swap_prof", "🔄 KASBNI ALMASHTIRISH: Istalgan o'yinchi bilan Kasbingizni almashtirasiz."),
    ("swap_health", "💉 SOG'LIQNI ALMASHTIRISH: Istalgan o'yinchi bilan Sog'liq kartangizni almashtirasiz."),
    ("steal_luggage", "🎁 YUKXALTANI TORTIB OLISH: Boshqa o'yinchining buyumini o'zingizga olasiz."),
    ("heal_self", "💊 O'ZINI DAVOLASH: Kasalligingizni 'Mutlaqo sog'lom (100%)' ga o'zgartirasiz."),
    ("clear_phobia", "🧘 FOBIYADAN QUTULISH: Fobiyangizni 'Fobiyasi yo'q' ga o'zgartirasiz."),
    ("force_reveal", "📢 MAJBURIY OCHISH: Tanlangan odamning 1 ta kartasini hamma uchun ochib yuborasiz."),
    ("immunity", "🛡 IMMUNITET: Keyingi ovoz berishda sizga qarshi ovozlar o'tmaydi."),
    ("double_vote", "⚖️ 2X OVOZ: Keyingi ovoz berishda sizning ovozingiz 2 ta hisoblanadi."),
    ("mute_vote", "🚫 OVOZDAN MAHRUM QILISH: Tanlangan 1 ta o'yinchi keyingi ovoz berishda qatnasha olmaydi.")
]

CARD_TITLES = {
    "prof": "💼 Kasb",
    "health": "❤️ Sog'liq",
    "age": "🎂 Yosh va Jins",
    "hobby": "🎯 Xobbi",
    "phobia": "😱 Fobiya",
    "luggage": "🎒 Yukxalta",
    "trait": "🧠 Xarakter",
    "special": "⚡ Maxsus karta"
}

# ==================== AVTO-ANTIMAT VA YORDAMCHI FUNKSIYALAR ====================
# Kengaytirilgan haqorat/so'kinish filtri. Matn avval normallashtiriladi,
# shuning uchun harflar orasiga belgi qo'yish yoki ayrim kirill/lotin
# variantlarini ishlatish filtrlashni oson chetlab o'tmaydi.
CYR_TO_LAT = str.maketrans({
    "а":"a", "ә":"a", "б":"b", "в":"v", "г":"g", "ғ":"g", "д":"d",
    "е":"e", "ё":"yo", "ж":"j", "з":"z", "и":"i", "й":"y", "к":"k",
    "қ":"q", "л":"l", "м":"m", "н":"n", "о":"o", "п":"p", "р":"r",
    "с":"s", "т":"t", "у":"u", "ў":"u", "ф":"f", "х":"x", "ҳ":"h",
    "ц":"s", "ч":"ch", "ш":"sh", "щ":"sh", "ъ":"", "ь":"", "ы":"i",
    "э":"e", "ю":"yu", "я":"ya"
})
BAD_WORDS_PATTERNS = [
    r"\b(?:sik|siyk|sikv|sikkan)\w*\b",
    r"\b(?:qotoq|qotog|qotak|qo'toq|qotoq)\w*\b",
    r"\b(?:jalab|jallab|jilab)\w*\b",
    r"\b(?:pidar|pederast|pidor)\w*\b",
    r"\b(?:gandon|gand[o0]n)\w*\b",
    r"\b(?:blyat|blyad|bl[a@]t)\w*\b",
    r"\b(?:suka|suka)\w*\b",
    r"\b(?:xuy|xuylo|xyi)\w*\b",
    r"\b(?:pizd|pizda|pizdets)\w*\b",
    r"\b(?:yeb|yep|ebat|yebat)\w*\b",
    r"\b(?:mudak|mudila|mud)\w*\b",
    r"\b(?:shlyuxa|shlyuxa)\w*\b",
    r"\b(?:nahuy|naxuy|naher)\w*\b",
    r"\b(?:haromi|haromzada|xer|her)\w*\b",
    r"\b(?:am|kot)\b",
    r"\b(?:itdan\s+tarqagan|onangni|otangni|singlingni|opangni|ogzingga)\b",
    r"\b(?:fuck|fucking|shit|bitch|asshole|motherfucker)\b",
    r"\b(?:сука|бляд|блять|хуй|пизд|ебат|муд|гандон)\w*\b"
]

def normalize_profanity_text(text):
    value = (text or "").lower().translate(CYR_TO_LAT)
    value = value.replace("@", "a").replace("$", "s").replace("0", "o").replace("1", "i")
    # Oraga tire, nuqta va belgilar bilan ajratilgan so'zlarni ham tutadi.
    value = re.sub(r"[^a-z0-9']+", " ", value)
    value = re.sub(r"(.)\1{2,}", r"\1\1", value)
    return re.sub(r"\s+", " ", value).strip()

def check_profanity(text):
    clean = normalize_profanity_text(text)
    if not clean:
        return False
    compact = clean.replace(" ", "")
    for pat in BAD_WORDS_PATTERNS:
        if re.search(pat, clean, flags=re.IGNORECASE):
            return True
    # So'z orasiga bo'shliq/belgi qo'yib yozilgan ayrim keng tarqalgan shakllar.
    spaced = ["s i k", "s u k a", "g a n d o n", "b l y a t", "p i z d a", "x u y"]
    return any(term in clean for term in spaced) or compact in {"sik", "suka", "gandon", "blyat", "pizda", "xuy"}

def get_user(uid, name="O'yinchi"):
    if uid not in USERS:
        USERS[uid] = {
            "name": name,
            "games": 0,
            "wins": 0,
            "losses": 0,
            "certs": [],
            "refs": 0,
            "ref_by": None,
            "wheel_spins": 0,
            "rerolls": 0,
            "warnings": 0,
            "joined_at": datetime.now().strftime("%d.%m.%Y"),
            "daily_tasks": {},
            "coins": 0, "protection": 0, "mystery_boxes": 0, "premium_until": None
        }
    else:
        if name and name != "O'yinchi":
            USERS[uid]["name"] = name
        USERS[uid].setdefault("daily_tasks", {})
    USERS[uid].setdefault("coins", 0)
    USERS[uid].setdefault("wheel_spins", 0)
    USERS[uid].setdefault("rerolls", 0)
    USERS[uid].setdefault("protection", 0)
    USERS[uid].setdefault("mystery_boxes", 0)
    USERS[uid].setdefault("premium_until", None)
    USERS[uid].setdefault("unlimited_features", set())
    ensure_daily_tasks(USERS[uid])
    return USERS[uid]

def is_banned(uid):
    return uid in BANNED_USERS

def check_force_sub(uid):
    if uid == ADMIN_ID or not SETTINGS["force_sub"] or not REQUIRED_CHANNEL:
        return True
    try:
        member = bot.get_chat_member(REQUIRED_CHANNEL, uid)
        return member.status in ["member", "administrator", "creator"]
    except Exception:
        # Kanal tekshiruvi ishlamasa, majburiy obunani chetlab o'tkazmaymiz.
        return False

def handle_antimat(message):
    uid = message.from_user.id
    if uid == ADMIN_ID or not feature_is_enabled(ROOMS.get(USER_ROOM.get(uid), {}), "antimat"):
        return False
    text = message.text or message.caption or ""
    if not check_profanity(text):
        return False

    u = get_user(uid, message.from_user.first_name)
    u["warnings"] += 1
    ANTIMAT_HISTORY.append({
        "time": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        "uid": uid, "name": u.get("name", "O'yinchi"),
        "text": text[:500], "action": "ogohlantirish" if u["warnings"] == 1 else "blok"
    })
    del ANTIMAT_HISTORY[:-500]
    save_state()
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except Exception:
        pass

    if u["warnings"] == 1:
        notice = (
            "⚠️ <b>OGOHLANTIRISH (1/2):</b>\n\n"
            "Botda so'kinish va haqorat qilish taqiqlangan. Yana bir marta takrorlansa, botdan bloklanasiz."
        )
        try:
            bot.send_message(uid, notice)
        except Exception:
            try:
                bot.send_message(message.chat.id, f'⚠️ <a href="tg://user?id={uid}">Foydalanuvchi</a>, haqoratli so\'z ishlatmang. Bu birinchi ogohlantirish.')
            except Exception:
                pass
        try:
            bot.send_message(ADMIN_ID, f"🚨 <b>Antimat ogohlantirish (1/2):</b>\n👤 {html.escape(u['name'])} (<code>{uid}</code>)\n💬 Matn: <i>{html.escape(text)}</i>")
        except Exception:
            pass
    else:
        BANNED_USERS.add(uid)
        active_code = USER_ROOM.get(uid)
        if active_code and active_code in ROOMS:
            remove_room_player(active_code, uid, "antimat_auto_ban")
        notice = "🚫 <b>SIZ BLOKLANDINGIZ!</b> Ikkinchi marta haqoratli so'z ishlatganingiz sababli botdan chetlatildingiz."
        try:
            bot.send_message(uid, notice)
        except Exception:
            try:
                bot.send_message(message.chat.id, f'🚫 <a href="tg://user?id={uid}">Foydalanuvchi</a> takroriy haqorat sabab bloklandi.')
            except Exception:
                pass
        try:
            bot.send_message(ADMIN_ID, f"🔨 <b>AVTO-BLOK (2/2):</b>\n👤 {html.escape(u['name'])} (<code>{uid}</code>) bloklandi!\n💬 Matn: <i>{html.escape(text)}</i>")
        except Exception:
            pass
    return True

def generate_room_code():
    while True:
        code = str(random.randint(1000, 9999))
        if code not in ROOMS:
            return code

def broadcast_room(code, text, reply_markup=None, exclude_uid=None):
    if code not in ROOMS:
        return
    room = ROOMS[code]
    for pid, pdata in list(room["players"].items()):
        if pdata.get("is_ai") or pid == exclude_uid:
            continue
        try:
            bot.send_message(pid, text, reply_markup=reply_markup)
        except Exception:
            pass
    for sid in list(room.get("spectators", {}).keys()):
        if sid == exclude_uid or sid in room.get("players", {}):
            continue
        try:
            bot.send_message(sid, text, reply_markup=reply_markup)
        except Exception:
            pass
    for admin_id, watched_code in list(ADMIN_WATCH_ROOM.items()):
        if watched_code == code and admin_id != exclude_uid and admin_id not in room.get("players", {}):
            try:
                bot.send_message(admin_id, "🔎 <b>[GENERAL NAZORATI]</b>\n" + text, reply_markup=reply_markup)
            except Exception:
                pass
    if room.get("group_id"):
        try:
            bot.send_message(room["group_id"], text)
        except Exception:
            pass

def turn_status_text(room):
    """Boshlanishida ko'rsatiladigan yagona, ixcham o'yinchi jadvali."""
    order = room.get("turn_order", [])
    if not order:
        return "🎲 Navbat hali belgilanmagan."
    lines = ["🎲 <b>O'YINCHILAR NAVBATI</b>"]
    for pos, pid in enumerate(order, 1):
        player = room.get("players", {}).get(pid)
        if not player:
            continue
        name = player_name_html(pid, player.get("name", "O'yinchi"))
        opened = len([k for k in player.get("revealed", set()) if k != "special"])
        total = len([k for k in player.get("cards", {}) if k != "special"])
        if not player.get("alive"):
            mark = "👻"
        elif opened >= total:
            mark = "✅"
        else:
            mark = "⏳"
        lines.append(f"{pos}. {mark} {name} — {opened}/{total} karta")
    return "\n".join(lines)

def turn_reminder_text(room):
    """Har navbatda jadvalni qayta yubormasdan bir qatorli eslatma."""
    order = room.get("turn_order", [])
    if not order:
        return "🎲 Navbat hali belgilanmagan."
    current = room.get("turn_index", 0) % len(order)
    pid = order[current]
    player = room.get("players", {}).get(pid)
    if not player:
        return "🎲 Keyingi navbat aniqlanmoqda."
    current_name = player.get("name") or "O'yinchi"
    return f"▶️ <b>Navbat:</b> {player_name_html(pid, current_name)}"

def process_turns(code):
    """AI navbatlarini avtomatik bajaradi; inson navbatida to'xtab kutadi."""
    if code not in ROOMS:
        return
    room = ROOMS[code]
    order = room.get("turn_order", [])
    if not room.get("started") or not order:
        return
    max_steps = max(1, len(order) * 9)
    steps = 0
    while steps < max_steps and code in ROOMS:
        with TURN_LOCK:
            room = ROOMS.get(code)
            if not room:
                return
            order = room.get("turn_order", [])
            if not order:
                return
            idx = room.get("turn_index", 0) % len(order)
            pid = order[idx]
            player = room["players"].get(pid)
            if not player or not player.get("alive"):
                room["turn_index"] = (idx + 1) % len(order)
                if room["turn_index"] == 0:
                    room["turn_cycle"] = room.get("turn_cycle", 1) + 1
                steps += 1
                continue
            unopened = [k for k in CARD_TITLES if k != "special" and k not in player.get("revealed", set())]
            if not unopened:
                room["turn_index"] = (idx + 1) % len(order)
                if room["turn_index"] == 0:
                    room["turn_cycle"] = room.get("turn_cycle", 1) + 1
                steps += 1
                continue
            if not player.get("is_ai"):
                status = turn_reminder_text(room)
                human_id = pid
                break
            pick = random.choice(unopened)
            player["revealed"].add(pick)
            room["history"].append(f"• {player['name']}: {CARD_TITLES[pick]} ({player['cards'][pick]}) ochdi")
            ai_name = player["name"]
            ai_value = player["cards"][pick]
            room["turn_index"] = (idx + 1) % len(order)
            if room["turn_index"] == 0:
                room["turn_cycle"] = room.get("turn_cycle", 1) + 1
            status = turn_reminder_text(room)
        broadcast_room(code, f"🤖 <b>{html.escape(str(ai_name))}</b> navbatida kartasini ochdi: <b>{CARD_TITLES[pick]}:</b> {html.escape(str(ai_value))}\n{status}")
        steps += 1
    else:
        # Navbatda ochilmagan kartasi bor tirik o'yinchi qolmagan.
        broadcast_room(code, "🏁 <b>Barcha tirik o'yinchilar kartalarini ochib bo'lishdi!</b> Ovoz berishni boshlash mumkin.")
        return
    # Jadval boshida bir marta yuboriladi; keyin faqat ixcham navbat eslatmasi.
    broadcast_room(code, status)
    try:
        bot.send_message(human_id, "🟢 <b>Endi sizning navbatingiz!</b> Bitta kartangizni oching.")
    except Exception:
        pass

def start_turn_sequence(code):
    if code not in ROOMS:
        return
    room = ROOMS[code]
    room["turn_order"] = [pid for pid, pl in room["players"].items() if pl.get("alive")]
    random.shuffle(room["turn_order"])
    room["turn_index"] = 0
    room["turn_cycle"] = 1
    broadcast_room(code, turn_status_text(room))
    process_turns(code)

def build_certificate(winner_name, wins_count, cat_name, stability, cert_num, winner_id=None):
    rank = get_rank(wins_count, winner_id)
    date_str = datetime.now().strftime("%d.%m.%Y")
    return (
        "╔══════════════════════════════╗\n"
        "║   🏆 <b>RASMIY G'OLIBLIK SERTIFIKATI</b> 🏆   ║\n"
        "╠══════════════════════════════╣\n"
        f"║  👤 <b>G'olib:</b> {winner_name}\n"
        f"║  🎖️ <b>Harbiy unvon:</b> {rank}\n"
        f"║  ☢️ <b>Falokat:</b> {cat_name[:28]}...\n"
        f"║  🌡️ <b>Bunker barqarorligi:</b> {stability}%\n"
        f"║  📅 <b>Sana:</b> {date_str} | <b>№ {cert_num:04d}</b>\n"
        "╠══════════════════════════════╣\n"
        "║  🛡️ <b>STATUS: BUNKERDAN OMON QOLDI</b>    ║\n"
        "╚══════════════════════════════╝"
    )

def calculate_bunker_stability(room):
    alive = [p for p in room["players"].values() if p["alive"]]
    score = 40
    for p in alive:
        prof = p["cards"].get("prof", "").lower()
        health = p["cards"].get("health", "").lower()
        lug = p["cards"].get("luggage", "").lower()
        if any(w in prof for w in ["jarroh", "muhandis", "elektrik", "shifokor", "hamshira", "fermer", "oshpaz", "santexnik", "uchuvchi", "kimyogar"]):
            score += 12
        if "sog'lom" in health:
            score += 8
        elif any(w in health for w in ["yuragi", "astma", "diabet", "singan"]):
            score -= 7
        if any(w in lug for w in ["dori", "suv", "urug'", "asbob", "filtr", "aptechka", "non", "qozon"]):
            score += 10
    score += room.get("event_bonus", 0)
    return max(15, min(99, score))

# ==================== AI BOTLAR MANTIQI ====================
AI_NAMES = ["🤖 Bot-Akmal", "🤖 Bot-Zarina", "🤖 Bot-Sardor", "🤖 Bot-Dilnoza", "🤖 Bot-Jasur", "🤖 Bot-Madina", "🤖 Bot-Temur"]

def add_ai_to_room(code):
    room = ROOMS[code]
    used = {p["name"] for p in room["players"].values()}
    avail = [n for n in AI_NAMES if n not in used]
    name = random.choice(avail) if avail else f"🤖 Bot-{random.randint(10, 99)}"
    ai_id = -random.randint(10000, 999999)
    room["players"][ai_id] = {
        "name": name,
        "is_ai": True,
        "alive": True,
        "cards": {},
        "revealed": set(),
        "special_used": False,
        "immunity": False,
        "double_vote": False,
        "muted_vote": False
    }
    return name

def ai_take_turn(code):
    if code not in ROOMS or not feature_is_enabled(ROOMS[code], "ai_bots"):
        return
    room = ROOMS[code]
    for pid, p in list(room["players"].items()):
        if not p.get("is_ai") or not p["alive"]:
            continue
        unrevealed = [k for k in CARD_TITLES.keys() if k not in p["revealed"] and k != "special"]
        if unrevealed:
            pick = random.choice(unrevealed)
            p["revealed"].add(pick)
            val = p["cards"][pick]
            comments = [
                "Meni bunkerga olishingiz shart, foydam ko'p tegadi!",
                "Bu kartam bilan hammamiz omon qolamiz.",
                "O'ylab ko'ringlar, men kerakli odamman.",
                "Menga qarshi ovoz bermanglar, afsuslanasizlar!"
            ]
            broadcast_room(
                code,
                f"🔓 <b>{p['name']}</b> kartasini ochdi:\n"
                f"<b>{CARD_TITLES[pick]}:</b> {val}\n"
                f"💬 <i>{random.choice(comments)}</i>"
            )

# ==================== KARTALAR TARQATISH ====================
def deal_cards(code):
    room = ROOMS[code]
    room["started"] = True
    room["participants"] = [int(pid) for pid, pl in room.get("players", {}).items() if not pl.get("is_ai")]
    room["voluntary_leavers"] = []
    room["reward_paid"] = []
    room["history"] = []
    room["event_bonus"] = 0
    room["last_chance_candidate"] = None
    room["last_chance_round"] = False
    room["last_chance_deadline"] = 0
    mode = room.get("mode", "classic")
    bank = DATA_UZBEK if mode == "uzbek" else (DATA_COSMIC if mode == "cosmic" else DATA_CLASSIC)

    room["catastrophe"] = random.choice(bank["catastrophes"])
    room["bunker"] = random.choice(bank["bunkers"])

    p_ids = list(room["players"].keys())
    n = len(p_ids)
    genders = ["Erkak", "Ayol"] if n == 2 else (["Erkak"] * (n // 2) + ["Ayol"] * (n - n // 2))
    random.shuffle(genders)

    profs = random.sample(bank["professions"], min(n, len(bank["professions"])))
    healths = random.sample(bank["health"], min(n, len(bank["health"])))
    hobbies = random.sample(bank["hobbies"], min(n, len(bank["hobbies"])))
    phobias = random.sample(bank["phobias"], min(n, len(bank["phobias"])))
    luggages = random.sample(bank["luggage"], min(n, len(bank["luggage"])))
    traits = random.sample(bank["traits"], min(n, len(bank["traits"])))

    for idx, pid in enumerate(p_ids):
        age = random.randint(19, 66)
        sp_code, sp_text = random.choice(SPECIAL_CARDS)
        p = room["players"][pid]
        p["alive"] = True
        p["revealed"] = set()
        p["special_code"] = sp_code
        p["special_used"] = False
        p["immunity"] = False
        p["double_vote"] = False
        p["muted_vote"] = False
        p["cards"] = {
            "prof": profs[idx % len(profs)],
            "health": healths[idx % len(healths)],
            "age": f"{genders[idx]}, {age} yosh",
            "hobby": hobbies[idx % len(hobbies)],
            "phobia": phobias[idx % len(phobias)],
            "luggage": luggages[idx % len(luggages)],
            "trait": traits[idx % len(traits)],
            "special": sp_text
        }
        if not p.get("is_ai"):
            u = get_user(pid, p["name"])
            u["games"] += 1
            daily_task_progress(pid, "play")
    room["turn_order"] = []
    room["turn_index"] = 0
    room["turn_cycle"] = 1

# ==================== KLAVIATURA VA EKRAN MATNLARI ====================
def main_kb(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if uid in SPECTATOR_ROOM and SPECTATOR_ROOM[uid] in ROOMS:
        kb.add("👁️ Tomoshabin holati", "🚪 Tomoshabinlikdan chiqish")
        kb.add("🎯 Kunlik topshiriqlar", "🛒 Bozor")
        if uid == ADMIN_ID: kb.add("👑 GENERAL panel", "🚪 Nazoratdan chiqish")
        elif uid in ADMIN_PERMISSIONS: kb.add("🛡️ Xodim paneli")
        return kb
    if uid in USER_ROOM and USER_ROOM[uid] in ROOMS:
        code = USER_ROOM[uid]
        room = ROOMS[code]
        is_host = (room["host"] == uid)
        kb.add("🎯 Kunlik topshiriqlar", "👤 Mening profilim")
        kb.add("🛒 Bozor")
        if not room["started"]:
            if is_host:
                kb.add("⚙️ Xona sozlamalari")
                kb.add("🚀 O'yinni boshlash", "🎭 Rejimni tanlash")
                if feature_is_enabled(room, "ai_bots"):
                    kb.add("🤖 + AI Bot qo'shish", "🚫 O'yinchini haydash")
                kb.add("📲 Do'stlarni taklif qilish", "👑 Boshlovchilikni berish")
            kb.add("👥 Xonadagilar", "🚪 Xonadan chiqish")
        else:
            p = room["players"].get(uid, {})
            kb.add("📊 Navbat jadvali")
            if p.get("alive"):
                kb.add("🃏 Mening kartalarim", "📋 Ochilgan kartalar")
                if feature_is_enabled(room, "protection") and (get_user(uid).get("protection", 0) > 0 or has_unlimited(uid, "protection")):
                    kb.add("🛡️ Himoya ishlatish")
                if feature_is_enabled(room, "whisper"):
                    kb.add("🤫 Yashirin maktub")
            else:
                kb.add("📋 Ochilgan kartalar")
            if is_host:
                kb.add("⚙️ Xona sozlamalari")
                if feature_is_enabled(room, "voting"):
                    kb.add("🗳️ Ovoz berishni boshlash")
                else:
                    kb.add("⏭️ Ovozsiz chiqarish")
                if feature_is_enabled(room, "timer"):
                    kb.add("⏳ Muhokama taymeri")
                if feature_is_enabled(room, "round_event"):
                    kb.add("🌪️ Raund hodisasi")
                kb.add("🔄 Yangi raund", "🚫 O'yinchini haydash")
            kb.add("🚪 Xonadan chiqish")
        if uid == ADMIN_ID: kb.add("👑 GENERAL panel", "🚪 Nazoratdan chiqish")
        elif uid in ADMIN_PERMISSIONS: kb.add("🛡️ Xodim paneli")
    else:
        kb.add("➕ Xona yaratish", "🔑 Kod bilan kirish")
        kb.add("👁️ Tomoshabin bo'lish", "🎯 Kunlik topshiriqlar")
        kb.add("🛒 Bozor")
        if feature_is_enabled({}, "random_room"):
            kb.add("🎲 Tasodifiy xona")
        kb.add("👤 Mening profilim", "🏆 Top 10 reyting")
        if feature_is_enabled({}, "referral"):
            kb.add("🎁 Do'st taklif qilish")
        kb.add("📖 O'yin qoidalari")
        if uid == ADMIN_ID:
            kb.add("👑 GENERAL panel", "🚪 Nazoratdan chiqish")
        elif uid in ADMIN_PERMISSIONS:
            kb.add("🛡️ Xodim paneli")
    return kb

def secret_cards_text(p):
    c = p["cards"]
    rev = p["revealed"]
    m = lambda k: "✅" if k in rev else "🔒"
    return (
        "🤫 <b>SIZNING MAXFIY KARTALARINGIZ:</b>\n"
        "<i>(✅ - ochilgan, 🔒 - yopiq)</i>\n\n"
        f"{m('prof')} <b>Kasb:</b> {c['prof']}\n"
        f"{m('health')} <b>Sog'liq:</b> {c['health']}\n"
        f"{m('age')} <b>Yosh/Jins:</b> {c['age']}\n"
        f"{m('hobby')} <b>Xobbi:</b> {c['hobby']}\n"
        f"{m('phobia')} <b>Fobiya:</b> {c['phobia']}\n"
        f"{m('luggage')} <b>Yukxalta:</b> {c['luggage']}\n"
        f"{m('trait')} <b>Xarakter:</b> {c['trait']}\n\n"
        f"{m('special')} <b>Maxsus karta:</b> {c['special']}"
    )

def secret_cards_kb(uid, p):
    kb = types.InlineKeyboardMarkup(row_width=2)
    rev = p["revealed"]
    btns = []
    for k, title in CARD_TITLES.items():
        if k != "special" and k not in rev:
            btns.append(types.InlineKeyboardButton(f"🔓 {title}", callback_data=f"rev_{k}"))
    kb.add(*btns)
    if not p.get("special_used"):
        kb.add(types.InlineKeyboardButton("⚡ Maxsus kartani ISHLATISH", callback_data="use_special"))
    u = get_user(uid)
    player_room = ROOMS.get(USER_ROOM.get(uid), {})
    if feature_is_enabled(player_room, "reroll") and (has_unlimited(uid, "reroll") or u.get("rerolls", 0) > 0):
        reroll_label = "♾️ Cheksiz" if has_unlimited(uid, "reroll") else f"{u['rerolls']} ta"
        kb.add(types.InlineKeyboardButton(f"🔄 Kartani almashtirish ({reroll_label})", callback_data="use_reroll"))
    return kb

# ==================== START VA ASOSIY BUYRUQLAR ====================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    uid = message.from_user.id
    if is_banned(uid):
        return
    if SETTINGS["maintenance"] and uid != ADMIN_ID:
        bot.send_message(uid, "🛠️ <b>Botda texnik ishlar olib borilmoqda.</b>\nBirozdan so'ng qayta urinib ko'ring!")
        return

    name = message.from_user.first_name or "O'yinchi"
    is_new = (uid not in USERS)
    u = get_user(uid, name)

    args = message.text.split()
    if len(args) > 1:
        param = args[1]
        if param.startswith("ref_") and is_new and feature_is_enabled({}, "referral"):
            try:
                ref_id = int(param.split("_")[1])
                if ref_id != uid and ref_id in USERS:
                    u["ref_by"] = ref_id
                    ru = USERS[ref_id]
                    ru["refs"] += 1
                    if ru["refs"] % 2 == 0:
                        ru["wheel_spins"] += 1
                        bot.send_message(ref_id, "🎰 <b>Tabriklaymiz!</b> 2 ta do'st taklif qilganingiz uchun sizga <b>1 ta Omad Barabani</b> berildi!")
                    if ru["refs"] % 5 == 0:
                        ru["rerolls"] += 1
                        bot.send_message(ref_id, "🔄 <b>Qo‘shimcha mukofot!</b> 5 ta do'st taklif qilganingiz uchun <b>1 ta Karta almashtirish</b> huquqi berildi!")
            except Exception:
                pass
        elif param.startswith("room_"):
            code = param.split("_")[1]
            if code in ROOMS and not ROOMS[code]["started"]:
                join_room_logic(uid, name, code)
                return

    if not check_force_sub(uid):
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📢 Kanalga obuna bo'lish", url=f"https://t.me/{REQUIRED_CHANNEL.lstrip('@')}"))
        kb.add(types.InlineKeyboardButton("✅ Tekshirish", callback_data="check_sub"))
        bot.send_message(uid, f"🔒 Botdan foydalanish uchun avval <b>{REQUIRED_CHANNEL}</b> kanaliga obuna bo'ling:", reply_markup=kb)
        return

    welcome = (
        "☢️ <b>BUNKER: OMON QOLISH O'YINI</b> ☢️\n\n"
        "🌍 <i>Dunyo halokat yoqasida! Tashqarida dahshatli falokat, bunker eshigi oldida esa joylar soni cheklangan...</i>\n\n"
        "🎭 <b>O'zingizni himoya qiling:</b> Kasbingiz, sog'lig'ingiz va maxsus kartalaringiz bilan boshqalarni ishontiring!\n"
        "🕵️‍♂️ <b>Ayyorlik ishlating:</b> Yashirin maktublar yozing, ovoz bering va bunkerdan joy oling!\n"
        "👥 <b>Guruhlarda ham o'ynang:</b> Botni guruhga qo'shib <code>/bunker</code> yozing!\n\n"
        "👇 <b>O'yinni boshlash uchun quyidagi tugmalardan birini tanlang:</b>"
    )
    bot.send_message(uid, welcome, reply_markup=main_kb(uid))

@bot.callback_query_handler(func=lambda c: c.data == "check_sub")
def cb_check_sub(call):
    if check_force_sub(call.from_user.id):
        bot.delete_message(call.message.chat.id, call.message.message_id)
        bot.send_message(call.from_user.id, "✅ Obuna tasdiqlandi! Endi o'ynashingiz mumkin.", reply_markup=main_kb(call.from_user.id))
    else:
        bot.answer_callback_query(call.id, "❌ Hali kanalga obuna bo'lmagansiz!", show_alert=True)

# ==================== XONA YARATISH, KIRISH VA TASODIFIY XONA ====================
def join_room_logic(uid, name, code):
    if code not in ROOMS:
        bot.send_message(uid, "❌ Bu xona endi mavjud emas.")
        return False
    if uid in USER_ROOM:
        bot.send_message(uid, "⚠️ Avval joriy xonadan chiqing!", reply_markup=main_kb(uid))
        return False
    room = ROOMS[code]
    if len(room.get("players", {})) >= MAX_ROOM_PLAYERS:
        bot.send_message(uid, "⛔ Xona to'ldi: maksimal 50 nafar o'yinchi.")
        return False
    name = display_player_name(uid, name)
    room["players"][uid] = {
        "name": name,
        "is_ai": False,
        "alive": True,
        "cards": {},
        "revealed": set(),
        "special_used": False,
        "immunity": False,
        "double_vote": False,
        "muted_vote": False
    }
    USER_ROOM[uid] = code
    save_state()
    bot.send_message(uid, f"✅ <b>{code}</b>-xonaga qo'shildingiz! Boshlovchi o'yinni boshlashini kuting.", reply_markup=main_kb(uid))
    count = len(room["players"])
    remaining = MAX_ROOM_PLAYERS - count
    suffix = " · XONA TO'LDI" if remaining == 0 else (f" · {remaining} ta joy qoldi" if count >= 46 else "")
    broadcast_room(code, f"👤 <b>{html.escape(name)}</b> xonaga qo'shildi! (Jami: {count} kishi){suffix}", exclude_uid=uid)
    return True

@bot.message_handler(func=lambda m: m.text == "➕ Xona yaratish")
def btn_create_room(message):
    uid = message.from_user.id
    if is_banned(uid) or not check_force_sub(uid):
        return
    if uid in USER_ROOM:
        bot.send_message(uid, "⚠️ Siz allaqachon xonadasiz!", reply_markup=main_kb(uid))
        return
    code = generate_room_code()
    ROOMS[code] = {
        "host": uid,
        "mode": "classic",
        "started": False,
        "group_id": None,
        "catastrophe": "",
        "bunker": "",
        "votes": {},
        "voting_active": False,
        "history": [],
        "spectators": {}, "event_bonus": 0, "last_chance_candidate": None, "last_chance_round": False,
        "room_settings": {},
        "players": {
            uid: {
                "name": display_player_name(uid, message.from_user.first_name),
                "is_ai": False,
                "alive": True,
                "cards": {},
                "revealed": set(),
                "special_used": False,
                "immunity": False,
                "double_vote": False,
                "muted_vote": False
            }
        }
    }
    USER_ROOM[uid] = code
    save_state()
    bot.send_message(
        uid,
        f"✅ <b>Xona yaratildi!</b>\n\n"
        f"🔑 Xona kodi: <code>{code}</code>\n"
        f"🎭 Rejim: <b>{MODES_INFO['classic']['name']}</b>\n\n"
        f"Do'stlaringizni taklif qiling yoki AI bot qo'shib o'yinni boshlang!",
        reply_markup=main_kb(uid)
    )

@bot.message_handler(func=lambda m: m.text == "🔑 Kod bilan kirish")
def btn_join_code(message):
    uid = message.from_user.id
    if is_banned(uid):
        return
    msg = bot.send_message(uid, "🔢 4 xonali xona kodini kiriting:")
    bot.register_next_step_handler(msg, step_join_code)

def step_join_code(message):
    uid = message.from_user.id
    code = (message.text or "").strip()
    if not code.isdigit() or len(code) != 4 or code not in ROOMS:
        prompt = bot.send_message(uid, "❌ Kod xato yoki bunday xona mavjud emas.\n\n🔢 Qayta 4 xonali xona kodini kiriting:")
        bot.register_next_step_handler(prompt, step_join_code)
        return
    if ROOMS[code]["started"]:
        prompt = bot.send_message(uid, "⚠️ Bu xonada o'yin allaqachon boshlangan. Boshqa xona kodini kiriting:")
        bot.register_next_step_handler(prompt, step_join_code)
        return
    join_room_logic(uid, message.from_user.first_name, code)

@bot.message_handler(func=lambda m: m.text == "🎲 Tasodifiy xona")
def btn_random_room(message):
    uid = message.from_user.id
    if not feature_is_enabled({}, "random_room") or is_banned(uid):
        return
    if uid in USER_ROOM:
        bot.send_message(uid, "⚠️ Avval joriy xonadan chiqing!")
        return
    if uid not in RANDOM_QUEUE:
        RANDOM_QUEUE.append(uid)
    if len(RANDOM_QUEUE) >= 3:
        players_batch = [RANDOM_QUEUE.pop(0) for _ in range(min(5, len(RANDOM_QUEUE)))]
        code = generate_room_code()
        host_id = players_batch[0]
        ROOMS[code] = {
            "host": host_id,
            "mode": "classic",
            "started": False,
            "group_id": None,
            "catastrophe": "",
            "bunker": "",
            "votes": {},
            "voting_active": False,
            "history": [],
            "spectators": {}, "event_bonus": 0, "last_chance_candidate": None, "last_chance_round": False,
            "room_settings": {},
            "players": {}
        }
        for pid in players_batch:
            pname = get_user(pid)["name"]
            ROOMS[code]["players"][pid] = {
                "name": display_player_name(pid, pname), "is_ai": False, "alive": True,
                "cards": {}, "revealed": set(), "special_used": False,
                "immunity": False, "double_vote": False, "muted_vote": False
            }
            USER_ROOM[pid] = code
            bot.send_message(pid, f"🎲 <b>Tasodifiy xona topildi! (Xona: {code})</b>\nO'yinchilar yig'ildi!", reply_markup=main_kb(pid))
        save_state()
    else:
        bot.send_message(uid, f"⏳ Tasodifiy o'yinchilar qidirilmoqda... Navbatda: <b>{len(RANDOM_QUEUE)}/3</b> kishi.")

@bot.message_handler(func=lambda m: m.text == "📲 Do'stlarni taklif qilish")
def btn_invite_room(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or code not in ROOMS:
        return
    bot_user = bot.get_me().username
    link = f"https://t.me/{bot_user}?start=room_{code}"
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📤 Do'stga yuborish", url=f"https://t.me/share/url?url={link}&text=☢️ Bunker o'yiniga qo'shil! Xona kodi: {code}"))
    bot.send_message(uid, f"📲 <b>Xonaga taklif havolasi:</b>\n<code>{link}</code>\n\nUstiga bosgan do'stingiz avtomatik xonaga kiradi!", reply_markup=kb)

# ==================== REJIM TANLASH, AI BOTLAR VA BOSHLASH ====================
@bot.message_handler(func=lambda m: m.text == "🎭 Rejimni tanlash")
def btn_choose_mode(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for k, info in MODES_INFO.items():
        kb.add(types.InlineKeyboardButton(info["name"], callback_data=f"mode_{k}"))
    text = "🎭 <b>O'YIN REJIMINI TANLANG:</b>\n\n" + "\n\n".join([f"<b>{v['name']}</b>: {v['desc']}" for v in MODES_INFO.values()])
    bot.send_message(uid, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("mode_"))
def cb_set_mode(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    m = call.data.split("_")[1]
    ROOMS[code]["mode"] = m
    bot.answer_callback_query(call.id, f"Rejim tanlandi: {MODES_INFO[m]['name']}")
    broadcast_room(code, f"🎭 Xona rejimi o'zgardi: <b>{MODES_INFO[m]['name']}</b>\n<i>{MODES_INFO[m]['desc']}</i>")

@bot.message_handler(func=lambda m: m.text == "🤖 + AI Bot qo'shish")
def btn_add_ai(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid or not feature_is_enabled(ROOMS[code], "ai_bots"):
        return
    if len(ROOMS[code]["players"]) >= MAX_ROOM_PLAYERS:
        bot.send_message(uid, "⛔ Xonada maksimal 50 nafar o'yinchi bo'lishi mumkin!")
        return
    ai_name = add_ai_to_room(code)
    count = len(ROOMS[code]["players"])
    remaining = MAX_ROOM_PLAYERS - count
    suffix = " · XONA TO'LDI" if remaining == 0 else (f" · {remaining} ta joy qoldi" if count >= 46 else "")
    broadcast_room(code, f"🤖 Xonaga sun'iy o'yinchi qo'shildi: <b>{ai_name}</b> (Jami: {count} kishi){suffix}")
    save_state()

@bot.message_handler(func=lambda m: m.text in ["🚀 O'yinni boshlash", "🔄 Yangi raund"])
def btn_start_game(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    room = ROOMS[code]
    if len(room["players"]) < 2:
        bot.send_message(uid, "⚠️ Kamida 2 ta o'yinchi bo'lishi kerak! (Yolg'iz bo'lsangiz AI Bot qo'shing)")
        return
    deal_cards(code)
    n = len(room["players"])
    slots = max(1, n // 2)
    intro = (
        f"🚨 <b>O'YIN BOSHLANDI! (Xona: {code})</b>\n\n"
        f"{room['catastrophe']}\n\n"
        f"{room['bunker']}\n\n"
        f"🏆 <b>Bunkerga joylar soni:</b> {n} kishidan faqat <b>{slots} kishi</b> omon qoladi!"
    )
    for pid, p in room["players"].items():
        if p.get("is_ai"):
            continue
        bot.send_message(pid, intro, reply_markup=main_kb(pid))
        bot.send_message(pid, secret_cards_text(p), reply_markup=secret_cards_kb(pid, p))
    for sid in room.get("spectators", {}):
        try:
            bot.send_message(sid, "👁️ <b>TOMOSHABIN REJIMI</b>\n\n" + intro, reply_markup=main_kb(sid))
        except Exception:
            pass
    start_turn_sequence(code)
    if random.random() < 0.45:
        trigger_random_event(code)
    save_state()

# ==================== KARTA OCHISH, MAXSUS KARTALAR VA REROLL ====================
@bot.message_handler(func=lambda m: m.text == "🃏 Mening kartalarim")
def btn_my_cards(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if code and ROOMS[code]["started"]:
        p = ROOMS[code]["players"][uid]
        bot.send_message(uid, secret_cards_text(p), reply_markup=secret_cards_kb(uid, p))

@bot.callback_query_handler(func=lambda c: c.data.startswith("rev_"))
def cb_reveal_card(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or code not in ROOMS:
        return
    room = ROOMS[code]
    p = room["players"].get(uid)
    if not p or not p["alive"]:
        return
    k = call.data.split("_")[1]
    if k not in CARD_TITLES or k == "special":
        bot.answer_callback_query(call.id, "Noto'g'ri karta.", show_alert=True)
        return
    with TURN_LOCK:
        order = room.get("turn_order", [])
        current = order[room.get("turn_index", 0) % len(order)] if order else None
        if current != uid:
            bot.answer_callback_query(call.id, "⏳ Hozir sizning navbatingiz emas!", show_alert=True)
            return
        if k in p["revealed"]:
            bot.answer_callback_query(call.id, "Bu karta ochilgan!")
            return
        p["revealed"].add(k)
        daily_task_progress(uid, "reveal")
        room["history"].append(f"• {p['name']}: {CARD_TITLES[k]} ({p['cards'][k]}) ochdi")
        room["turn_index"] = (room.get("turn_index", 0) + 1) % len(order)
        if room["turn_index"] == 0:
            room["turn_cycle"] = room.get("turn_cycle", 1) + 1
    bot.answer_callback_query(call.id, f"{CARD_TITLES[k]} ochildi!")
    try:
        bot.edit_message_text(secret_cards_text(p), uid, call.message.message_id, reply_markup=secret_cards_kb(uid, p))
    except Exception:
        pass
    broadcast_room(code, f"🔓 <b>{p['name']}</b> o'z navbatida kartasini ochdi:\n<b>{CARD_TITLES[k]}:</b> {p['cards'][k]}")
    process_turns(code)

@bot.callback_query_handler(func=lambda c: c.data == "use_special")
def cb_use_special(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or code not in ROOMS:
        return
    room = ROOMS[code]
    p = room["players"].get(uid)
    if not p or not p["alive"] or (p.get("special_used") and not has_unlimited(uid, "special")):
        return
    sp = p["special_code"]
    if sp in ["heal_self", "clear_phobia", "immunity", "double_vote"]:
        p["special_used"] = True
        p["revealed"].add("special")
        if sp == "heal_self":
            p["cards"]["health"] = "Mutlaqo sog'lom (100%)"
            msg = f"💊 <b>{p['name']}</b> maxsus karta orqali o'zini to'liq davoladi!"
        elif sp == "clear_phobia":
            p["cards"]["phobia"] = "Fobiyasi yo'q (hech narsadan qo'rqmaydi)"
            msg = f"🧘 <b>{p['name']}</b> maxsus karta orqali fobiyasidan qutuldi!"
        elif sp == "immunity":
            p["immunity"] = True
            msg = f"🛡 <b>{p['name']}</b> keyingi ovoz berish uchun IMMUNITET faollashtirdi!"
        else:
            p["double_vote"] = True
            msg = f"⚖️ <b>{p['name']}</b> keyingi ovoz berish uchun 2X OVOZ faollashtirdi!"
        if has_unlimited(uid, "special"): p["special_used"] = False
        bot.edit_message_text(secret_cards_text(p), uid, call.message.message_id, reply_markup=secret_cards_kb(uid, p))
        broadcast_room(code, msg)
    else:
        kb = types.InlineKeyboardMarkup(row_width=1)
        for tid, tp in room["players"].items():
            if tid != uid and tp["alive"]:
                kb.add(types.InlineKeyboardButton(tp["name"], callback_data=f"sptarget_{tid}"))
        bot.send_message(uid, "🎯 Maxsus kartani kimga qarshi ishlatasiz?", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("sptarget_"))
def cb_sp_target(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or code not in ROOMS:
        return
    room = ROOMS[code]
    p = room["players"][uid]
    if p.get("special_used") and not has_unlimited(uid, "special"):
        return
    tid = int(call.data.split("_")[1])
    tp = room["players"].get(tid)
    if not tp:
        return
    sp = p["special_code"]
    p["special_used"] = True
    p["revealed"].add("special")
    bot.delete_message(uid, call.message.message_id)

    if sp == "peek":
        unrev = [k for k in ["prof", "health", "hobby", "phobia", "luggage", "trait"] if k not in tp["revealed"]]
        k = random.choice(unrev) if unrev else "prof"
        bot.send_message(uid, f"👁️ <b>SIRLI KO'RISH NATIJASI:</b>\n<b>{tp['name']}</b> ning kartasi — <b>{CARD_TITLES[k]}:</b> {tp['cards'][k]}")
        broadcast_room(code, f"👁️ <b>{p['name']}</b> sirli ko'rish kartasini ishlatib, <b>{tp['name']}</b> ning yopiq kartasini tekshirdi!")
    elif sp == "swap_prof":
        p["cards"]["prof"], tp["cards"]["prof"] = tp["cards"]["prof"], p["cards"]["prof"]
        broadcast_room(code, f"🔄 <b>{p['name']}</b> va <b>{tp['name']}</b> ning KASBLARI o'zaro almashtirildi!")
    elif sp == "swap_health":
        p["cards"]["health"], tp["cards"]["health"] = tp["cards"]["health"], p["cards"]["health"]
        broadcast_room(code, f"💉 <b>{p['name']}</b> va <b>{tp['name']}</b> ning SOG'LIQ kartalari almashtirildi!")
    elif sp == "steal_luggage":
        p["cards"]["luggage"], tp["cards"]["luggage"] = tp["cards"]["luggage"], "Bo'sh (tortib olingan)"
        broadcast_room(code, f"🎁 <b>{p['name']}</b> maxsus karta bilan <b>{tp['name']}</b> ning yukxaltasini tortib oldi!")
    elif sp == "force_reveal":
        unrev = [k for k in ["prof", "health", "phobia", "luggage", "trait"] if k not in tp["revealed"]]
        k = random.choice(unrev) if unrev else "prof"
        tp["revealed"].add(k)
        broadcast_room(code, f"📢 <b>{p['name']}</b> majburiy ochish kartasini ishlatdi!\n<b>{tp['name']}</b> ning kartasi ochildi — <b>{CARD_TITLES[k]}:</b> {tp['cards'][k]}")
    elif sp == "mute_vote":
        tp["muted_vote"] = True
        broadcast_room(code, f"🚫 <b>{p['name']}</b> maxsus karta orqali <b>{tp['name']}</b> ni keyingi ovoz berishdan mahrum qildi!")
    if has_unlimited(uid, "special"): p["special_used"] = False

@bot.callback_query_handler(func=lambda c: c.data == "use_reroll")
def cb_use_reroll(call):
    uid = call.from_user.id
    u = get_user(uid)
    if u.get("rerolls", 0) <= 0 and not has_unlimited(uid, "reroll"):
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    for k in ["prof", "health", "hobby", "phobia", "luggage", "trait"]:
        kb.add(types.InlineKeyboardButton(CARD_TITLES[k], callback_data=f"reroll_{k}"))
    bot.send_message(uid, "🔄 Qaysi kartangizni yangisiga almashtirmoqchisiz?", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("reroll_"))
def cb_do_reroll(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    u = get_user(uid)
    if not code or (u.get("rerolls", 0) <= 0 and not has_unlimited(uid, "reroll")):
        return
    k = call.data.split("_")[1]
    if not has_unlimited(uid, "reroll"): u["rerolls"] -= 1
    room = ROOMS[code]
    bank = DATA_UZBEK if room["mode"] == "uzbek" else (DATA_COSMIC if room["mode"] == "cosmic" else DATA_CLASSIC)
    mapping = {"prof": "professions", "health": "health", "hobby": "hobbies", "phobia": "phobias", "luggage": "luggage", "trait": "traits"}
    room["players"][uid]["cards"][k] = random.choice(bank[mapping[k]])
    bot.delete_message(uid, call.message.message_id)
    bot.send_message(uid, f"✅ <b>{CARD_TITLES[k]}</b> kartangiz muvaffaqiyatli almashtirildi!\n\n" + secret_cards_text(room["players"][uid]))

@bot.message_handler(func=lambda m: m.text == "⏭️ Ovozsiz chiqarish")
def btn_manual_elimination(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or room.get("host") != uid or not room.get("started") or feature_is_enabled(room, "voting"):
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, player in room.get("players", {}).items():
        if player.get("alive") and not player.get("is_ai"):
            kb.add(types.InlineKeyboardButton(player.get("name", "O'yinchi"), callback_data=f"manual_elim_{pid}"))
    bot.send_message(uid, "⏭️ <b>Guruh o'zaro kelishdimi?</b> Chiqariladigan o'yinchini tanlang. Bu amal ovoz berishsiz bajariladi:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("manual_elim_"))
def cb_manual_elimination(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or room.get("host") != uid or feature_is_enabled(room, "voting"):
        bot.answer_callback_query(call.id, "Bu amal uchun ruxsat yo'q.", show_alert=True)
        return
    try: target = int(call.data.rsplit("_", 1)[1])
    except Exception:
        bot.answer_callback_query(call.id, "O'yinchi tanlovi noto'g'ri.", show_alert=True); return
    player = room.get("players", {}).get(target)
    if not player or not player.get("alive") or player.get("is_ai"):
        bot.answer_callback_query(call.id, "Bu o'yinchini chiqarib bo'lmaydi.", show_alert=True); return
    if player.get("immunity"):
        player["immunity"] = False
        bot.answer_callback_query(call.id, "🛡️ Bu o'yinchining himoyasi faol. Uni bu raundda chiqarib bo'lmaydi.", show_alert=True)
        save_state()
        return
    player["alive"] = False
    room["voting_active"] = False
    room["votes"] = {}
    room["last_chance_round"] = False
    room["last_chance_candidate"] = None
    room["history"].append(f"• {player['name']} xona egasi tasdig'i bilan ovozsiz chiqarildi")
    all_cards = "\n".join([f"• <b>{CARD_TITLES[k]}:</b> {player.get('cards', {}).get(k, '—')}" for k in CARD_TITLES])
    broadcast_room(code, f"⏭️ <b>OVOZSIZ QAROR:</b>\n\n❌ <b>{html.escape(player['name'])}</b> xona egasi tasdig'i bilan o'yindan chiqarildi.\n\n🔓 <b>Uning kartalari:</b>\n{all_cards}\n\n👻 U endi kuzatuvchi sifatida qoladi.")
    user = get_user(target)
    user["losses"] = user.get("losses", 0) + 1
    try: bot.send_message(target, "👻 Siz o'yindan chiqdingiz, lekin kuzatuvchi sifatida qolishingiz mumkin.", reply_markup=main_kb(target))
    except Exception: pass
    if feature_is_enabled(room, "last_word"):
        try: bot.send_message(target, "🎤 <b>OXIRGI SO'Z:</b> Chatda fikringizni yozishingiz mumkin.")
        except Exception: pass
        threading.Thread(target=last_word_timer, args=(code, player["name"]), daemon=True).start()
    bot.answer_callback_query(call.id, "O'yinchi chiqarildi.")
    alive_now = [(pid, pl) for pid, pl in room.get("players", {}).items() if pl.get("alive")]
    slots = max(1, len(room.get("players", {})) // 2)
    if len(alive_now) <= slots:
        end_game_winners(code, alive_now)
    save_state()

# ==================== OVOZ BERISH, 40 SONIYALIK OXIRGI SO'Z VA YAKUN ====================
@bot.message_handler(func=lambda m: m.text == "🗳️ Ovoz berishni boshlash")
def btn_start_vote(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or room.get("host") != uid or not feature_is_enabled(room, "voting"):
        return
    alive = [pid for pid, pl in room.get("players", {}).items() if pl.get("alive")]
    if len(alive) < 3:
        bot.send_message(uid, "Ovoz berishni boshlash uchun kamida 3 nafar tirik o'yinchi kerak.")
        return
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("1 nafar chiqarish", callback_data=f"elimcount_1_{code}"),
        types.InlineKeyboardButton("2 nafar chiqarish", callback_data=f"elimcount_2_{code}")
    )
    bot.send_message(uid, "Ushbu raundda nechta o'yinchi chiqariladi?", reply_markup=kb)


def start_suspicion_round(code, eliminate_count=1):
    """Avval har bir o'yinchi kimdan gumon qilayotganini bildiradi."""
    room = ROOMS.get(code)
    if not room or not room.get("started"):
        return
    alive = [(pid, pl) for pid, pl in room["players"].items() if pl.get("alive")]
    if len(alive) < 2:
        return
    room["eliminate_count"] = max(1, min(int(eliminate_count), len(alive) - 1))
    room["suspicion_active"] = True
    room["suspicion_votes"] = {}
    room["voting_active"] = False
    room["votes"] = {}
    room["vote_selections"] = {}
    room["last_chance_round"] = False
    broadcast_room(
        code,
        "🔎 <b>GUMON BOSQICHI BOSHLANDI</b>\n\n"
        "Har biringiz shaxsiy xabaringizda kimdan gumon qilayotganingizni tanlang. "
        "Hamma javob bergach, kim kimdan gumon qilgani xona suhbatida ko'rsatiladi."
    )
    for pid, pl in alive:
        if pl.get("is_ai"):
            targets = [tid for tid, _ in alive if tid != pid]
            if targets:
                room["suspicion_votes"][pid] = random.choice(targets)
            continue
        kb = types.InlineKeyboardMarkup(row_width=1)
        for tid, target in alive:
            if tid != pid:
                kb.add(types.InlineKeyboardButton(
                    f"👤 {target.get('name', 'O‘yinchi')}", callback_data=f"suspect_{tid}"
                ))
        try:
            bot.send_message(
                pid,
                "🔎 <b>Siz kimdan gumon qilyapsiz?</b>\nBitta o'yinchini tanlang. Javobingiz hozircha boshqalarga ko'rinmaydi.",
                reply_markup=kb
            )
        except Exception:
            pass
    check_suspicion_complete(code)
    save_state()


@bot.callback_query_handler(func=lambda c: c.data.startswith("elimcount_"))
def cb_choose_elimination_count(call):
    try:
        _, count, code = call.data.split("_", 2)
        count = int(count)
    except Exception:
        bot.answer_callback_query(call.id, "Tanlovni o'qib bo'lmadi.", show_alert=True)
        return
    room = ROOMS.get(code)
    if not room or room.get("host") != call.from_user.id or not room.get("started"):
        bot.answer_callback_query(call.id, "Bu tanlovni faqat xona egasi qila oladi.", show_alert=True)
        return
    bot.answer_callback_query(call.id, "Tanlov qabul qilindi.")
    try:
        bot.edit_message_text(f"Ushbu raundda {count} nafar o'yinchi chiqariladi.", call.message.chat.id, call.message.message_id)
    except Exception:
        pass
    start_suspicion_round(code, count)


@bot.callback_query_handler(func=lambda c: c.data.startswith("suspect_"))
def cb_suspect_player(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or not room.get("suspicion_active"):
        bot.answer_callback_query(call.id, "Gumon bosqichi tugagan.", show_alert=True)
        return
    player = room.get("players", {}).get(uid)
    try:
        target = int(call.data.split("_", 1)[1])
    except Exception:
        target = None
    if not player or not player.get("alive") or target not in room["players"] or target == uid or not room["players"][target].get("alive"):
        bot.answer_callback_query(call.id, "Bu o'yinchini tanlab bo'lmaydi.", show_alert=True)
        return
    if uid in room["suspicion_votes"]:
        bot.answer_callback_query(call.id, "Siz gumoningizni allaqachon bildirgansiz.")
        return
    room["suspicion_votes"][uid] = target
    bot.answer_callback_query(call.id, "Gumoningiz qabul qilindi.")
    try:
        bot.edit_message_text("✅ Gumoningiz qabul qilindi. Boshqa o'yinchilar javobi kutilmoqda.", uid, call.message.message_id)
    except Exception:
        pass
    check_suspicion_complete(code)
    save_state()


def check_suspicion_complete(code):
    room = ROOMS.get(code)
    if not room or not room.get("suspicion_active"):
        return
    humans = [pid for pid, pl in room["players"].items() if pl.get("alive") and not pl.get("is_ai")]
    if not all(pid in room.get("suspicion_votes", {}) for pid in humans):
        return
    room["suspicion_active"] = False
    lines = ["🔎 <b>GUMONLAR NATIJASI</b>"]
    for voter, target in room.get("suspicion_votes", {}).items():
        vp = room["players"].get(voter)
        tp = room["players"].get(target)
        if vp and tp:
            lines.append(f"• {html.escape(str(vp.get('name', 'O‘yinchi')))} ➜ {html.escape(str(tp.get('name', 'O‘yinchi')))}")
    broadcast_room(code, "\n".join(lines))
    start_voting_phase(code, is_revote=False)


def build_vote_keyboard(room, uid):
    alive = [(pid, pl) for pid, pl in room["players"].items() if pl.get("alive")]
    selected = room.setdefault("vote_selections", {}).setdefault(uid, [])
    limit = int(room.get("eliminate_count", 1))
    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, pl in alive:
        if pid == uid:
            continue
        mark = "☑️" if pid in selected else "⬜"
        kb.add(types.InlineKeyboardButton(f"{mark} {pl.get('name', 'O‘yinchi')}", callback_data=f"pickvote_{pid}"))
    kb.add(types.InlineKeyboardButton(f"✅ Ovozlarni tasdiqlash ({len(selected)}/{limit})", callback_data="submitvote"))
    return kb


def start_voting_phase(code, is_revote=False):
    room = ROOMS.get(code)
    if not room:
        return
    alive = [(pid, pl) for pid, pl in room["players"].items() if pl.get("alive")]
    if len(alive) < 2:
        return
    room["votes"] = {}
    room["vote_selections"] = {}
    room["voting_active"] = True
    room["suspicion_active"] = False
    limit = min(int(room.get("eliminate_count", 1)), max(1, len(alive) - 1))
    for pid, pl in alive:
        if pl.get("is_ai") and not pl.get("muted_vote"):
            targets = [tid for tid, _ in alive if tid != pid]
            random.shuffle(targets)
            chosen = targets[:limit]
            room["votes"][pid] = (chosen, 2 if pl.get("double_vote") else 1)
            pl["double_vote"] = False
    title = "🔁 <b>QAYTA OVOZ BERISH BOSHLANDI</b>" if is_revote else "🗳️ <b>OVOZ BERISH BOSHLANDI</b>"
    broadcast_room(code, f"{title}\n\nHar biringiz {limit} nafar boshqa o'yinchini tanlashingiz mumkin. "
                   f"{('Ikki' if limit == 2 else 'Bir')}ta tanlovingiz {('ikki xil odam' if limit == 2 else 'bitta odam')} bo'lishi kerak.")
    for pid, pl in alive:
        if pl.get("is_ai"):
            continue
        if pl.get("muted_vote"):
            pl["muted_vote"] = False
            try:
                bot.send_message(pid, "🚫 Maxsus karta sababli bu raundda ovoz bera olmaysiz.")
            except Exception:
                pass
            room["votes"][pid] = ([], 1)
            continue
        room["vote_selections"][pid] = []
        try:
            bot.send_message(
                pid,
                f"🗳️ <b>OVOZ BERING</b>\n\n{limit} nafar o'yinchini tanlang. "
                f"{('Ikki xil odamni belgilang, bir odamni ikki marta tanlab bo‘lmaydi.' if limit == 2 else 'Faqat bitta odamni tanlang.')}\n\n"
                "Tanlovingizni belgilab, pastdagi tasdiqlash tugmasini bosing.",
                reply_markup=build_vote_keyboard(room, pid)
            )
        except Exception:
            pass
    if feature_is_enabled(room, "auto_timer"):
        threading.Thread(target=vote_timeout_worker, args=(code,), daemon=True).start()
    check_all_votes_submitted(code)
    save_state()


@bot.callback_query_handler(func=lambda c: c.data.startswith("pickvote_"))
def cb_toggle_vote_target(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or not room.get("voting_active"):
        bot.answer_callback_query(call.id, "Ovoz berish yakunlangan.")
        return
    player = room["players"].get(uid)
    try:
        target = int(call.data.split("_", 1)[1])
    except Exception:
        target = None
    if not player or not player.get("alive") or target not in room["players"] or target == uid or not room["players"][target].get("alive"):
        bot.answer_callback_query(call.id, "Bu o'yinchini tanlab bo'lmaydi.", show_alert=True)
        return
    selected = room.setdefault("vote_selections", {}).setdefault(uid, [])
    if target in selected:
        selected.remove(target)
    elif len(selected) < int(room.get("eliminate_count", 1)):
        selected.append(target)
    else:
        bot.answer_callback_query(call.id, "Belgilash mumkin bo'lgan ovozlar soni tugadi.", show_alert=True)
        return
    bot.answer_callback_query(call.id, "Tanlov yangilandi.")
    try:
        bot.edit_message_reply_markup(uid, call.message.message_id, reply_markup=build_vote_keyboard(room, uid))
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data == "submitvote")
def cb_submit_vote(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or not room.get("voting_active"):
        bot.answer_callback_query(call.id, "Ovoz berish yakunlangan.")
        return
    player = room["players"].get(uid)
    selected = room.setdefault("vote_selections", {}).get(uid, [])
    limit = min(int(room.get("eliminate_count", 1)), max(1, len([p for p in room["players"].values() if p.get('alive')]) - 1))
    if not player or not player.get("alive") or uid in room.get("votes", {}):
        bot.answer_callback_query(call.id, "Ovozingiz allaqachon qabul qilingan.")
        return
    if len(selected) != limit or len(set(selected)) != len(selected):
        bot.answer_callback_query(call.id, f"Aynan {limit} nafar boshqa o'yinchini tanlang.", show_alert=True)
        return
    weight = 2 if player.get("double_vote") else 1
    player["double_vote"] = False
    room["votes"][uid] = (list(selected), weight)
    daily_task_progress(uid, "vote")
    bot.answer_callback_query(call.id, "Ovozingiz qabul qilindi.")
    try:
        bot.edit_message_text("✅ Ovozlaringiz qabul qilindi. Boshqa o'yinchilar kutilmoqda.", uid, call.message.message_id)
    except Exception:
        pass
    check_all_votes_submitted(code)
    save_state()


def check_all_votes_submitted(code):
    room = ROOMS.get(code)
    if not room or not room.get("voting_active"):
        return
    humans = [pid for pid, pl in room["players"].items() if pl.get("alive") and not pl.get("is_ai")]
    if all(pid in room.get("votes", {}) for pid in humans):
        finish_voting(code)


def vote_timeout_worker(code):
    time.sleep(60)
    if code not in ROOMS or not ROOMS[code].get("voting_active"):
        return
    broadcast_room(code, "⏳ <b>OGOHLANTIRISH:</b> Ovoz berish tugashiga 10 soniya qoldi.")
    time.sleep(10)
    if code in ROOMS and ROOMS[code].get("voting_active"):
        finish_voting(code)


def calculate_vote_tally(room):
    tally = {}
    for voter, vote_data in room.get("votes", {}).items():
        try:
            targets, weight = vote_data
            if isinstance(targets, int):
                targets = [targets]
        except Exception:
            continue
        voter_data = room.get("players", {}).get(voter, {})
        if not voter_data.get("alive"):
            continue
        for tid in targets:
            target = room.get("players", {}).get(tid)
            if target and target.get("alive") and not target.get("immunity"):
                tally[tid] = tally.get(tid, 0) + weight
    return tally


def finish_voting(code):
    room = ROOMS.get(code)
    if not room or not room.get("voting_active"):
        return
    room["voting_active"] = False
    tally = calculate_vote_tally(room)
    if not tally:
        room["last_chance_round"] = False
        broadcast_room(code, "⚖️ Hech kim ovoz olmadi. Bu raundda hech kim chiqarilmadi.")
        save_state()
        return
    ordered = sorted(tally.items(), key=lambda item: (-item[1], str(room["players"].get(item[0], {}).get("name", ""))))
    max_votes = ordered[0][1]
    tied_first = [pid for pid, count in ordered if count == max_votes]
    if len(tied_first) > 1:
        names = ", ".join(html.escape(str(room["players"][pid].get("name", "O'yinchi"))) for pid in tied_first)
        broadcast_room(code, f"⚖️ <b>DURANG!</b> {names} teng ovoz oldi. Hech kim chiqarilmadi.")
        save_state()
        return
    candidate = tied_first[0]
    if not room.get("last_chance_round") and feature_is_enabled(room, "last_chance"):
        room["last_chance_round"] = True
        room["last_chance_candidate"] = candidate
        room["retract_answers"] = {}
        room["last_chance_deadline"] = time.time() + 35
        voters = [voter for voter, data in room.get("votes", {}).items()
                  if candidate in (data[0] if isinstance(data[0], list) else [data[0]])
                  and not room.get("players", {}).get(voter, {}).get("is_ai")]
        broadcast_room(
            code,
            f"🎤 <b>O'ZINI OQLASH IMKONIYATI</b>\n\n"
            f"{html.escape(str(room['players'][candidate].get("name", "O'yinchi")))} eng ko'p ovoz oldi. "
            "Unga o'z fikrini aytishi uchun 35 soniya beriladi.\n"
            "Unga ovoz bergan o'yinchilarga ovozini qaytarib olish yoki o'zgarishsiz qoldirish tugmalari yuborildi."
        )
        try:
            if not room["players"][candidate].get("is_ai"):
                bot.send_message(candidate, "🎤 <b>O'ZINGIZNI OQLANG</b>\nSizga 35 soniya berildi. Xona suhbatida nima uchun qolishingiz kerakligini tushuntiring.")
        except Exception:
            pass
        for voter in voters:
            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(
                types.InlineKeyboardButton("✅ Ovozini qaytarib olish", callback_data=f"retract_yes_{candidate}"),
                types.InlineKeyboardButton("❌ O'zgarishsiz qoldirish", callback_data=f"retract_no_{candidate}")
            )
            try:
                bot.send_message(voter, "Siz ushbu o'yinchiga ovoz bergansiz. Fikringizni o'zgartirasizmi?", reply_markup=kb)
            except Exception:
                pass
        def defense_timer(room_code=code, target_id=candidate):
            time.sleep(35)
            current = ROOMS.get(room_code)
            if current and current.get("last_chance_round") and current.get("last_chance_candidate") == target_id:
                finish_defense_period(room_code, target_id)
        threading.Thread(target=defense_timer, daemon=True).start()
        save_state()
        return
    finalize_eliminations(code, tally)


@bot.callback_query_handler(func=lambda c: c.data.startswith("retract_yes_") or c.data.startswith("retract_no_"))
def cb_vote_retraction(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or not room.get("last_chance_round"):
        bot.answer_callback_query(call.id, "Bu bosqich tugagan.")
        return
    yes = call.data.startswith("retract_yes_")
    try:
        candidate = int(call.data.rsplit("_", 1)[1])
    except Exception:
        candidate = None
    if candidate != room.get("last_chance_candidate") or uid not in room.get("votes", {}):
        bot.answer_callback_query(call.id, "Bu ovoz bo'yicha amal bajarib bo'lmaydi.", show_alert=True)
        return
    if uid in room.setdefault("retract_answers", {}):
        bot.answer_callback_query(call.id, "Javobingiz avval qabul qilingan.")
        return
    room["retract_answers"][uid] = yes
    if yes:
        targets, weight = room["votes"][uid]
        if isinstance(targets, int):
            targets = [targets]
        room["votes"][uid] = ([tid for tid in targets if tid != candidate], weight)
    bot.answer_callback_query(call.id, "Ovozingiz qaytarib olindi." if yes else "Ovozingiz o'zgarishsiz qoldi.")
    try:
        bot.edit_message_text("Javobingiz qabul qilindi.", uid, call.message.message_id)
    except Exception:
        pass
    save_state()


def finish_defense_period(code, candidate):
    room = ROOMS.get(code)
    if not room or not room.get("last_chance_round") or room.get("last_chance_candidate") != candidate:
        return
    tally = calculate_vote_tally(room)
    limit = int(room.get("eliminate_count", 1))
    any_retracted = any(room.get("retract_answers", {}).values())
    if any_retracted:
        room["last_chance_round"] = False
        room["last_chance_candidate"] = None
        room["retract_answers"] = {}
        broadcast_room(code, "🔁 Kamida bir o'yinchi ovozini qaytarib oldi. Avvalgi natija bekor qilindi va gumon hamda ovoz berish jarayoni boshidan boshlanadi.")
        start_suspicion_round(code, limit)
        return
    finalize_eliminations(code, tally)


def finalize_eliminations(code, tally):
    room = ROOMS.get(code)
    if not room:
        return
    room["voting_active"] = False
    room["last_chance_round"] = False
    room["last_chance_candidate"] = None
    room["last_chance_deadline"] = 0
    ordered = sorted(tally.items(), key=lambda item: (-item[1], str(room["players"].get(item[0], {}).get("name", ""))))
    limit = min(int(room.get("eliminate_count", 1)), len(ordered))
    if not ordered:
        broadcast_room(code, "Hech kim chiqarilmadi.")
        return
    if len(ordered) > limit and ordered[limit - 1][1] == ordered[limit][1]:
        broadcast_room(code, "⚖️ <b>CHEGARADA DURANG!</b> Chiqariladigan o'yinchilar soni bo'yicha ovozlar teng bo'ldi. Hech kim chiqarilmadi.")
        save_state()
        return
    removed = []
    for target_id, count in ordered[:limit]:
        player = room["players"].get(target_id)
        if not player or not player.get("alive"):
            continue
        player["alive"] = False
        removed.append((target_id, count, player))
        if not player.get("is_ai"):
            user = get_user(target_id)
            user["losses"] = user.get("losses", 0) + 1
            try:
                bot.send_message(target_id, "👻 Siz o'yindan chiqdingiz. Xona suhbatini kuzatuvchi sifatida kuzatishingiz mumkin.", reply_markup=main_kb(target_id))
            except Exception:
                pass
            if feature_is_enabled(room, "last_word"):
                try:
                    bot.send_message(target_id, "🎤 <b>OXIRGI SO'Z (40 soniya)</b>\nXona suhbatida so'nggi fikringizni yozishingiz mumkin.")
                except Exception:
                    pass
                threading.Thread(target=last_word_timer, args=(code, player.get("name", "O'yinchi")), daemon=True).start()
    if removed:
        lines = ["🚪 <b>OVOZ BERISH YAKUNI</b>"]
        for target_id, count, player in removed:
            lines.append(f"❌ <b>{html.escape(str(player.get("name", "O'yinchi")))}</b> — {count} ovoz bilan chiqarildi.")
            all_cards = "\n".join(f"• <b>{CARD_TITLES[k]}:</b> {player.get('cards', {}).get(k, '—')}" for k in CARD_TITLES)
            lines.append(f"🔓 Kartalari:\n{all_cards}")
        broadcast_room(code, "\n\n".join(lines) + "\n\n👻 Chiqarilganlar kuzatuvchi bo'lib qoladi.")
    alive_now = [(pid, player) for pid, player in room["players"].items() if player.get("alive")]
    slots = max(1, len(room["players"]) // 2)
    if len(alive_now) <= slots:
        end_game_winners(code, alive_now)
    save_state()


def start_last_chance_vote(code):
    """Eski saqlangan holatlar bilan moslik uchun: qayta ovoz berishni boshlaydi."""
    room = ROOMS.get(code)
    if room and room.get("started"):
        start_suspicion_round(code, room.get("eliminate_count", 1))

def last_word_timer(code, name):
    time.sleep(30)
    if code in ROOMS:
        broadcast_room(code, f"⏳ <b>{name}</b> ning oxirgi so'ziga <b>10 soniya</b> qoldi!")
    time.sleep(10)
    if code in ROOMS:
        broadcast_room(code, f"🔇 <b>{name}</b> ning oxirgi so'z vaqti tugadi.")

def pay_game_rewards(code, winners):
    room = ROOMS.get(code)
    if not room or room.get("rewards_distributed"):
        return
    winner_ids = [int(pid) for pid, pl in winners if not pl.get("is_ai")]
    participants = [int(pid) for pid in room.get("participants", [])]
    leavers = set(int(x) for x in room.get("voluntary_leavers", []))
    paid = set(int(x) for x in room.get("reward_paid", []))
    first_reward = max(0, int(SETTINGS.get("reward_first", 100)))
    other_reward = max(0, int(SETTINGS.get("reward_other_winner", 60)))
    eliminated_reward = max(0, int(SETTINGS.get("reward_eliminated", 20)))
    for index, pid in enumerate(winner_ids):
        if pid in paid: continue
        amount = first_reward if index == 0 else other_reward
        user = get_user(pid)
        user["coins"] = int(user.get("coins", 0)) + amount
        paid.add(pid)
        try: bot.send_message(pid, f"🏆 O'yin mukofoti: <b>{amount} tanga</b>.")
        except Exception: pass
    winner_set = set(winner_ids)
    for pid in participants:
        if pid in winner_set or pid in leavers or pid in paid: continue
        amount = eliminated_reward
        user = get_user(pid)
        user["coins"] = int(user.get("coins", 0)) + amount
        paid.add(pid)
        try: bot.send_message(pid, f"🎖️ O'yinda qatnashganingiz uchun mukofot: <b>{amount} tanga</b>.")
        except Exception: pass
    room["reward_paid"] = list(paid)
    room["rewards_distributed"] = True
    save_state()

def end_game_winners(code, winners):
    room = ROOMS[code]
    pay_game_rewards(code, winners)
    room["started"] = False
    stability = calculate_bunker_stability(room)
    names = ", ".join([p["name"] for _, p in winners])
    hist = "\n".join(room["history"][-10:]) if room["history"] else "Ma'lumot yo'q"

    broadcast_room(
        code,
        f"🎉 <b>O'YIN YAKUNLANDI! G'OLIBLAR ANIQLANDI!</b>\n\n"
        f"🏆 <b>Bunkerga kirganlar:</b> {names}\n"
        f"🌡️ <b>Bunker barqarorligi:</b> {stability}%\n\n"
        f"📜 <b>O'yin xronikasi:</b>\n{hist}"
    )

    bot_user = bot.get_me().username
    for pid, p in winners:
        if p.get("is_ai"):
            continue
        u = get_user(pid, p["name"])
        u["wins"] += 1
        cert_num = len(u["certs"]) + 1
        cert_text = build_certificate(p["name"], u["wins"], room["catastrophe"], stability, cert_num, pid)
        u["certs"].append(cert_text)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📣 Sertifikatni ulashish", url=f"https://t.me/share/url?url=https://t.me/{bot_user}&text=🏆 Men Bunker o'yinida g'olib bo'ldim! Harbiy unvonim: {get_rank(u['wins'], pid)}"))
        bot.send_message(pid, cert_text, reply_markup=kb)
        bot.send_message(pid, "🎖️ Yangi o'yin boshlash uchun tugmalardan foydalaning:", reply_markup=main_kb(pid))

# ==================== TAYMER, RAUND HODISASI, HAYDASH, BOSHLOVCHILIK ====================
@bot.message_handler(func=lambda m: m.text == "⏳ Muhokama taymeri")
def btn_timer_menu(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if code and ROOMS[code]["host"] == uid and feature_is_enabled(ROOMS[code], "timer"):
        kb = types.InlineKeyboardMarkup(row_width=3)
        kb.add(
            types.InlineKeyboardButton("1 daqiqa", callback_data="tm_60"),
            types.InlineKeyboardButton("2 daqiqa", callback_data="tm_120"),
            types.InlineKeyboardButton("3 daqiqa", callback_data="tm_180")
        )
        bot.send_message(uid, "⏳ Muhokama vaqtini tanlang:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("tm_"))
def cb_run_timer(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code:
        return
    sec = int(call.data.split("_")[1])
    bot.answer_callback_query(call.id, "Taymer ishga tushdi!")
    broadcast_room(code, f"⏳ <b>Muhokama taymeri boshlandi: {sec // 60} daqiqa!</b>")
    def worker():
        time.sleep(max(5, sec - 15))
        if code in ROOMS:
            broadcast_room(code, "⚠️ <b>Muhokama tugashiga 15 soniya qoldi!</b>")
        time.sleep(15)
        if code in ROOMS:
            broadcast_room(code, "⏰ <b>VAQT TUGADI! Ovoz berishga o'ting!</b>")
    threading.Thread(target=worker, daemon=True).start()

@bot.message_handler(func=lambda m: m.text == "🌪️ Raund hodisasi")
def btn_round_event(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid or not feature_is_enabled(ROOMS[code], "round_event"):
        return
    events = [
        "💧 <b>FAVQULODDA HOLAT:</b> Bunkerda suv quvuri yorildi! Santexnik, Muhandis yoki Usta asboblari bo'lmasa suv tugaydi!",
        "🦠 <b>EPIDEMIYA XAVFI:</b> Tashqaridan virus sizib kirdi! Jarroh, Hamshira yoki Dori qutisi kerak!",
        "⚡ <b>ELEKTR UZILISHI:</b> Generator ishdan chiqdi! Elektrik, Mexanik yoki Payvandchi zudlik bilan tuzatishi shart!",
        "🐀 <b>KALAMUSHLAR HUJUMI:</b> Oziq-ovqat omboriga kalamushlar kirdi! Ovchi, Veterinar yoki Qurol kerak!",
        "🔥 <b>YONG'IN XAVFI:</b> Havo filtri tutab ketdi! O't o'chiruvchi yoki 20 litr suv bo'lmasa hamma bo'g'iladi!"
    ]
    ev = random.choice(events)
    ROOMS[code]["history"].append("• Raund hodisasi yuz berdi")
    broadcast_room(code, f"🌪️ <b>KUTILMAGAN RAUND HODISASI!</b>\n\n{ev}")

def trigger_random_event(code):
    room = ROOMS.get(code)
    if not room or not room.get("started"):
        return
    events = [
        ("💧 <b>SUV ZAXIRASI TOPILDI!</b> Bunkerning eski omboridan toza suv chiqdi. Barqarorlik +8.", 8),
        ("⚡ <b>GENERATOR ISHDAN CHIQDI!</b> Elektr tizimiga zarar yetdi. Barqarorlik -8.", -8),
        ("🧰 <b>TA'MIRLASH ASBOBLARI TOPILDI!</b> Bunker tizimlari mustahkamlandi. Barqarorlik +6.", 6),
        ("🥫 <b>OZIQ-OVQAT ZAXIRASI BUZILDI!</b> Bir qism oziq-ovqat yaroqsiz bo'lib qoldi. Barqarorlik -6.", -6),
        ("🌬️ <b>HAVO FILTRI TUZATILDI!</b> Havo aylanishi yaxshilandi. Barqarorlik +7.", 7),
        ("📡 <b>TASHQI SIGNAL QABUL QILINDI!</b> Qutqaruv guruhi yaqin hududda ekanligi ma'lum bo'ldi. Barqarorlik o'zgarmadi.", 0)
    ]
    event_text, bonus = random.choice(events)
    room["event_bonus"] = max(-20, min(20, room.get("event_bonus", 0) + bonus))
    room.setdefault("history", []).append("• Kutilmagan hodisa: " + event_text.split("!")[0])
    broadcast_room(code, "🎲 <b>KUTILMAGAN HODISA!</b>\n\n" + event_text)
    save_state()

@bot.message_handler(func=lambda m: m.text == "🚫 O'yinchini haydash")
def btn_kick_menu(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, p in ROOMS[code]["players"].items():
        if pid != uid:
            kb.add(types.InlineKeyboardButton(f"🚫 {p['name']}", callback_data=f"kick_{pid}"))
    bot.send_message(uid, "Kimni xonadan chiqarib yuborasiz?", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("kick_"))
def cb_kick_player(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    tid = int(call.data.split("_")[1])
    p = ROOMS[code]["players"].pop(tid, None)
    USER_ROOM.pop(tid, None)
    if p:
        broadcast_room(code, f"🚫 Boshlovchi <b>{p['name']}</b> ni xonadan chiqarib yubordi.")
        if not p.get("is_ai"):
            bot.send_message(tid, "🚫 Siz boshlovchi tomonidan xonadan chiqarildingiz.", reply_markup=main_kb(tid))

@bot.message_handler(func=lambda m: m.text == "👑 Boshlovchilikni berish")
def btn_transfer_host(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, p in ROOMS[code]["players"].items():
        if pid != uid and not p.get("is_ai"):
            kb.add(types.InlineKeyboardButton(p["name"], callback_data=f"host_{pid}"))
    bot.send_message(uid, "👑 Boshlovchilikni kimga o'tkazasiz?", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("host_"))
def cb_transfer_host(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid:
        return
    tid = int(call.data.split("_")[1])
    if tid in ROOMS[code]["players"]:
        ROOMS[code]["host"] = tid
        broadcast_room(code, f"👑 Yangi xona boshlovchisi: <b>{ROOMS[code]['players'][tid]['name']}</b>!")
        bot.send_message(uid, "✅ Boshlovchilik o'tkazildi.", reply_markup=main_kb(uid))
        bot.send_message(tid, "👑 Siz endi xona boshlovchisisiz!", reply_markup=main_kb(tid))

# ==================== YASHIRIN MAKTUB, PROFIL, REYTING, BARABAN, QOIDALAR ====================
@bot.message_handler(func=lambda m: m.text == "🤫 Yashirin maktub")
def btn_whisper(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or not feature_is_enabled(ROOMS.get(code, {}), "whisper"):
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, p in ROOMS[code]["players"].items():
        if pid != uid and not p.get("is_ai"):
            kb.add(types.InlineKeyboardButton(p["name"], callback_data=f"wh_{pid}"))
    bot.send_message(uid, "🤫 Kimga yashirin xabar yuborasiz?", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("wh_"))
def cb_whisper_target(call):
    uid = call.from_user.id
    tid = int(call.data.split("_")[1])
    msg = bot.send_message(uid, "✍️ Yashirin xabaringizni yozing:")
    bot.register_next_step_handler(msg, lambda m: send_whisper_msg(m, tid))

def send_whisper_msg(message, tid):
    if handle_antimat(message):
        return
    uid = message.from_user.id
    sender = get_user(uid)["name"]
    bot.send_message(tid, f"🤫 <b>{sender}</b> dan yashirin maktub:\n<i>\u00ab{message.text}\u00bb</i>")
    bot.send_message(uid, "✅ Yashirin maktub yetkazildi!")

@bot.message_handler(func=lambda m: m.text == "👤 Mening profilim")
def btn_profile(message):
    uid = message.from_user.id
    u = get_user(uid, message.from_user.first_name)
    total = u["games"]
    win_rate = round((u["wins"] / total) * 100, 1) if total > 0 else 0
    text = (
        f"👤 <b>SHAXSIY PROFIL: {html.escape(display_player_name(uid, u['name']))}</b>{' <code>👑 GENERAL</code>' if is_general(uid) else ''}\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"🎖️ <b>Harbiy unvon:</b> {get_rank(u['wins'], uid)}\n\n"
        f"🎮 Jami o'yinlar: <b>{total}</b>\n"
        f"🏆 G'alabalar: <b>{u['wins']}</b>\n"
        f"💀 Mag'lubiyatlar: <b>{u['losses']}</b>\n"
        f"📈 G'alaba foizi: <b>{win_rate}%</b>\n"
        f"📜 Sertifikatlar: <b>{len(u['certs'])} ta</b>\n"
        f"👥 Taklif qilgan do'stlar: <b>{u['refs']} ta</b>\n\n"
        f"🪙 Tangalar: <b>{'Cheksiz' if is_general(uid) else u['coins']}</b>\n"
        f"🎰 Omad barabani zaxirasi: <b>{'Cheksiz' if has_unlimited(uid, 'wheel') else str(u['wheel_spins']) + ' ta'}</b>\n"
        f"🔄 Karta almashtirish zaxirasi: <b>{'Cheksiz' if has_unlimited(uid, 'reroll') else str(u['rerolls']) + ' ta'}</b>\n"
        f"🛡️ Himoya: <b>{'Cheksiz' if has_unlimited(uid, 'protection') else str(u['protection']) + ' ta'}</b>\n"
        f"🎁 Sirli qutilar: <b>{'Cheksiz' if has_unlimited(uid, 'mystery_box') else str(u['mystery_boxes']) + ' ta'}</b>"
    )
    kb = types.InlineKeyboardMarkup()
    player_room = ROOMS.get(USER_ROOM.get(uid), {})
    if feature_is_enabled(player_room, "wheel") and (u["wheel_spins"] > 0 or has_unlimited(uid, "wheel")):
        kb.add(types.InlineKeyboardButton("🎰 OMAD BARABANINI AYLANTIRISH!", callback_data="spin_wheel"))
    if feature_is_enabled(player_room, "mystery_box") and (u.get("mystery_boxes", 0) > 0 or has_unlimited(uid, "mystery_box")):
        kb.add(types.InlineKeyboardButton(f"🎁 Sirli qutini ochish ({'Cheksiz' if has_unlimited(uid, 'mystery_box') else str(u['mystery_boxes']) + ' ta'})", callback_data="open_mystery_box"))
    if u["certs"]:
        kb.add(types.InlineKeyboardButton("📜 Oxirgi sertifikatni ko'rish", callback_data="view_cert"))
    bot.send_message(uid, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "spin_wheel")
def cb_spin_wheel(call):
    uid = call.from_user.id
    u = get_user(uid)
    room = ROOMS.get(USER_ROOM.get(uid), {})
    if not feature_is_enabled(room, "wheel") or (u["wheel_spins"] <= 0 and not has_unlimited(uid, "wheel")):
        bot.answer_callback_query(call.id, "Omad barabani hozircha ishlamaydi.", show_alert=True)
        return
    if not has_unlimited(uid, "wheel"): u["wheel_spins"] -= 1
    prizes = [
        ("coins", 50, "🪙 50 tanga"), ("coins", 100, "🪙 100 tanga"),
        ("coins", 200, "🪙 200 tanga"), ("rerolls", 1, "🔄 1 ta karta almashtirish"),
        ("protection", 1, "🛡️ 1 ta himoya"), ("mystery_boxes", 1, "🎁 1 ta sirli quti"),
        ("wheel_spins", 1, "🎰 Yana 1 ta aylantirish"), ("empty", 0, "💨 Bu safar sovrin chiqmadi")
    ]
    code_p, amount, desc = random.choice(prizes)
    if code_p != "empty":
        u[code_p] = u.get(code_p, 0) + amount
    save_state()
    bot.answer_callback_query(call.id, "Baraban aylandi!")
    bot.send_message(uid, f"🎰 <b>OMAD BARABANI NATIJASI:</b>\n\n{desc}")

@bot.message_handler(func=lambda m: m.text == "🛡️ Himoya ishlatish")
def btn_use_protection(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    player = room.get("players", {}).get(uid) if room else None
    if not room or not player or not player.get("alive") or not feature_is_enabled(room, "protection"):
        return
    user = get_user(uid)
    if not has_unlimited(uid, "protection") and user.get("protection", 0) <= 0:
        bot.send_message(uid, "Himoya buyumingiz yo'q."); return
    if player.get("immunity"):
        bot.send_message(uid, "🛡️ Himoyangiz allaqachon faol."); return
    if not has_unlimited(uid, "protection"):
        user["protection"] -= 1
    player["immunity"] = True
    save_state()
    bot.send_message(uid, "🛡️ Himoya faollashtirildi. Keyingi ovoz berishda sizga berilgan ovozlar hisoblanmaydi.")

@bot.callback_query_handler(func=lambda c: c.data == "open_mystery_box")
def cb_open_mystery_box(call):
    uid = call.from_user.id
    user = get_user(uid)
    room = ROOMS.get(USER_ROOM.get(uid), {})
    if not feature_is_enabled(room, "mystery_box"):
        bot.answer_callback_query(call.id, "Sirli quti hozir o'chirilgan.", show_alert=True); return
    if not has_unlimited(uid, "mystery_box") and user.get("mystery_boxes", 0) <= 0:
        bot.answer_callback_query(call.id, "Sizda sirli quti yo'q.", show_alert=True); return
    if not has_unlimited(uid, "mystery_box"):
        user["mystery_boxes"] -= 1
    prizes = [
        ("coins", random.randint(50, 150), "🪙 tangalar"),
        ("coins", random.randint(200, 400), "🪙 katta tanga mukofoti"),
        ("wheel_spins", 1, "🎰 omad barabani"),
        ("wheel_spins", 2, "🎰 2 ta omad barabani"),
        ("rerolls", 1, "🔄 karta almashtirish"),
        ("rerolls", 2, "🔄 2 ta karta almashtirish"),
        ("protection", 1, "🛡️ himoya"),
        ("mystery_boxes", 1, "🎁 yana bir sirli quti"),
        ("empty", 0, "💨 bo'sh quti")
    ]
    kind, amount, label = random.choice(prizes)
    if kind != "empty": user[kind] = user.get(kind, 0) + amount
    save_state()
    audit("mystery_box_open", uid, details=f"{kind}:{amount}")
    bot.answer_callback_query(call.id, "Sirli quti ochildi!")
    bot.send_message(uid, f"🎁 <b>SIRLI QUTI NATIJASI</b>\n\nSizga: <b>{label}</b> tushdi!" + (f"\nMiqdor: {amount}" if amount else ""))

@bot.callback_query_handler(func=lambda c: c.data == "view_cert")
def cb_view_cert(call):
    u = get_user(call.from_user.id)
    if u["certs"]:
        bot.send_message(call.from_user.id, u["certs"][-1])

@bot.message_handler(func=lambda m: m.text == "🏆 Top 10 reyting")
def btn_top10(message):
    lines = ["🏆 <b>ENG KUCHLI 10 TA O'YINCHI:</b>\n"]
    medals = ["🥇", "🥈", "🥉"]
    for idx, (pid, u) in enumerate(sorted(USERS.items(), key=lambda item: item[1]["wins"], reverse=True)[:10]):
        m = medals[idx] if idx < 3 else f"{idx+1}."
        lines.append(f"{m} {player_name_html(pid, u['name'])} — {u['wins']} g'alaba ({get_rank(u['wins'], pid)})")
    bot.send_message(message.from_user.id, "\n".join(lines))

@bot.message_handler(func=lambda m: m.text == "🎁 Do'st taklif qilish")
def btn_referral(message):
    uid = message.from_user.id
    u = get_user(uid)
    bot_user = bot.get_me().username
    link = f"https://t.me/{bot_user}?start=ref_{uid}"
    text = (
        f"🎁 <b>DO'STLARNI TAKLIF QILING VA BONUS OLING!</b>\n\n"
        f"• Har <b>2 ta do'st</b> uchun ➡️ <b>🎰 Omad Barabani</b>\n"
        f"• Har <b>5 ta do'st</b> uchun ➡️ <b>🔄 Kartani almashtirish</b>\n\n"
        f"👥 Sizning takliflaringiz: <b>{u['refs']} ta</b>\n"
        f"🔗 Shaxsiy havolangiz:\n<code>{link}</code>"
    )
    bot.send_message(uid, text)

@bot.message_handler(func=lambda m: m.text == "📖 O'yin qoidalari")
def btn_rules(message):
    text = (
        "📖 <b>BUNKER O'YINI QOIDALARI:</b>\n\n"
        "1️⃣ Yer yuzida dahshatli falokat yuz berdi. Bunkerga faqat o'yinchilarning <b>yarmi</b> kira oladi.\n"
        "2️⃣ Har bir o'yinchiga 8 ta maxfiy karta beriladi (Kasb, Sog'liq, Yosh/Jins, Xobbi, Fobiya, Yukxalta, Xarakter, Maxsus karta).\n"
        "3️⃣ Har raundda o'yinchilar kartalarini ochib, nega aynan ular bunkerga kirishi kerakligini isbotlaydi.\n"
        "4️⃣ Raund oxirida ovoz berish o'tkaziladi — eng ko'p ovoz olgan odam bunkerdan haydaladi, uning barcha kartalari ochiladi va u Kuzatuvchi sifatida chatda qoladi.\n"
        "5️⃣ Oxirida bunkerga kirgan g'oliblarga Harbiy unvon va Rasmiy Sertifikat beriladi!"
    )
    bot.send_message(message.from_user.id, text)

SHOP_ITEMS = {
    "wheel_spins": {"title": "🎰 Omad barabani aylantirish", "price_key": "wheel_spins", "field": "wheel_spins"},
    "rerolls": {"title": "🔄 Kartani almashtirish", "price_key": "rerolls", "field": "rerolls"},
    "protection": {"title": "🛡️ Himoya kartasi", "price_key": "protection", "field": "protection"},
    "mystery_boxes": {"title": "🎁 Sirli quti", "price_key": "mystery_boxes", "field": "mystery_boxes"},
}

def shop_price(key):
    defaults = {"wheel_spins": 100, "rerolls": 150, "protection": 200, "mystery_boxes": 250}
    return max(0, int(SETTINGS.get("market_prices", {}).get(key, defaults[key])))

@bot.message_handler(func=lambda m: m.text == "🛒 Bozor")
def btn_market(message):
    uid = message.from_user.id
    user = get_user(uid, message.from_user.first_name or "O'yinchi")
    if not SETTINGS.get("market_enabled", True):
        bot.send_message(uid, "🛒 Bozor hozircha GENERAL tomonidan yopilgan.")
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    for key, item in SHOP_ITEMS.items():
        price = shop_price(key)
        kb.add(types.InlineKeyboardButton(f"{item['title']} — {price} 🪙", callback_data=f"shop_{key}"))
    bot.send_message(uid, f"🛒 <b>BOZOR</b>\n\nHamyoningiz: <b>{user.get('coins', 0)} 🪙</b>\nKerakli buyumni tanlang:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("shop_"))
def cb_market_buy(call):
    uid = call.from_user.id
    key = call.data[5:]
    item = SHOP_ITEMS.get(key)
    user = get_user(uid)
    if not SETTINGS.get("market_enabled", True):
        bot.answer_callback_query(call.id, "Bozor vaqtincha yopilgan.", show_alert=True); return
    if not item:
        bot.answer_callback_query(call.id, "Buyum topilmadi.", show_alert=True); return
    price = shop_price(key)
    if user.get("coins", 0) < price:
        bot.answer_callback_query(call.id, f"Tanga yetarli emas. Kerak: {price} 🪙", show_alert=True); return
    user["coins"] -= price
    user[item["field"]] = user.get(item["field"], 0) + 1
    save_state()
    bot.answer_callback_query(call.id, "Xarid muvaffaqiyatli!")
    bot.send_message(uid, f"✅ {item['title']} sotib olindi.\nQolgan mablag‘: <b>{user['coins']} 🪙</b>")

@bot.message_handler(func=lambda m: m.text == "🎯 Kunlik topshiriqlar")
def btn_daily_tasks(message):
    uid = message.from_user.id
    bot.send_message(uid, daily_tasks_text(uid))

@bot.message_handler(func=lambda m: m.text == "👁️ Tomoshabin bo'lish")
def btn_spectator_join(message):
    uid = message.from_user.id
    if uid in USER_ROOM or uid in SPECTATOR_ROOM:
        bot.send_message(uid, "⚠️ Avval joriy xona yoki tomoshabinlikdan chiqing.")
        return
    prompt = bot.send_message(uid, "🔢 Kuzatmoqchi bo'lgan 4 xonali xona kodini kiriting:")
    bot.register_next_step_handler(prompt, step_spectator_join)

def step_spectator_join(message):
    uid = message.from_user.id
    code = (message.text or "").strip()
    room = ROOMS.get(code)
    if not code.isdigit() or len(code) != 4 or not room:
        prompt = bot.send_message(uid, "❌ Xona kodi xato. Qayta kiriting:")
        bot.register_next_step_handler(prompt, step_spectator_join)
        return
    room.setdefault("spectators", {})[uid] = message.from_user.first_name or "Tomoshabin"
    SPECTATOR_ROOM[uid] = code
    bot.send_message(uid, f"👁️ <b>{code}-xonaga tomoshabin sifatida qo'shildingiz.</b>\nSiz karta ocholmaysiz va ovoz bera olmaysiz, faqat o'yinni kuzatishingiz mumkin.", reply_markup=main_kb(uid))
    if room.get("started"):
        public_info = f"☢️ <b>JORIY O'YIN HOLATI</b>\n\n{room.get('catastrophe', '')}\n\n{room.get('bunker', '')}\n\n{turn_status_text(room)}"
        bot.send_message(uid, public_info)
    broadcast_room(code, f"👁️ <b>{html.escape(message.from_user.first_name or 'Tomoshabin')}</b> tomoshabin sifatida qo'shildi.")
    save_state()

@bot.message_handler(func=lambda m: m.text == "👁️ Tomoshabin holati")
def btn_spectator_status(message):
    uid = message.from_user.id
    code = SPECTATOR_ROOM.get(uid)
    if code in ROOMS:
        room = ROOMS[code]
        state = "o'yin davom etmoqda" if room.get("started") else "xona o'yin boshlanishini kutmoqda"
        bot.send_message(uid, f"👁️ Siz {code}-xonani kuzatyapsiz.\nHolat: {state}\nO'yinchilar: {len(room.get('players', {}))}")

@bot.message_handler(func=lambda m: m.text == "🚪 Tomoshabinlikdan chiqish")
def btn_leave_spectator(message):
    uid = message.from_user.id
    code = SPECTATOR_ROOM.pop(uid, None)
    if code in ROOMS:
        ROOMS[code].setdefault("spectators", {}).pop(uid, None)
        broadcast_room(code, "👁️ Bir tomoshabin kuzatishni to'xtatdi.")
    bot.send_message(uid, "Tomoshabinlikdan chiqdingiz.", reply_markup=main_kb(uid))
    save_state()

@bot.message_handler(func=lambda m: m.text == "👥 Xonadagilar")
def btn_room_players(message):
    code = USER_ROOM.get(message.from_user.id)
    if code and code in ROOMS:
        plist = [f"{'🟢' if p['alive'] else '👻'} {p['name']}" for p in ROOMS[code]["players"].values()]
        bot.send_message(message.from_user.id, f"👥 <b>Xonadagilar ({code}):</b>\n\n" + "\n".join(plist))

@bot.message_handler(func=lambda m: m.text == "📊 Navbat jadvali")
def btn_turn_status(message):
    code = USER_ROOM.get(message.from_user.id)
    if code and code in ROOMS:
        room = ROOMS[code]
        if room.get("started"):
            bot.send_message(message.from_user.id, turn_status_text(room) + "\n\n" + turn_reminder_text(room))
        else:
            bot.send_message(message.from_user.id, "⏳ O'yin hali boshlanmagan.")

@bot.message_handler(func=lambda m: m.text == "📋 Ochilgan kartalar")
def btn_revealed_all(message):
    code = USER_ROOM.get(message.from_user.id)
    if not code or code not in ROOMS:
        return
    lines = ["📋 <b>BARCHA OCHILGAN KARTALAR:</b>\n"]
    for p in ROOMS[code]["players"].values():
        st = "" if p["alive"] else " (👻 Haydalgan)"
        revs = [f"• {CARD_TITLES[k]}: {p['cards'][k]}" for k in CARD_TITLES if k in p["revealed"]]
        lines.append(f"👤 <b>{p['name']}{st}:</b>\n" + ("\n".join(revs) if revs else "<i>hali karta ochmagan</i>"))
    bot.send_message(message.from_user.id, "\n\n".join(lines))

@bot.message_handler(func=lambda m: m.text == "🚪 Xonadan chiqish")
def btn_leave_room(message):
    uid = message.from_user.id
    if uid in RANDOM_QUEUE:
        RANDOM_QUEUE.remove(uid)
    code = USER_ROOM.pop(uid, None)
    if code and code in ROOMS:
        room_data = ROOMS[code]
        if room_data.get("started"):
            leavers = room_data.setdefault("voluntary_leavers", [])
            if uid not in leavers: leavers.append(uid)
        p = ROOMS[code]["players"].pop(uid, None)
        humans_left = [pid for pid, pl in ROOMS[code]["players"].items() if not pl.get("is_ai")]
        if not humans_left:
            archive_room(code, ROOMS[code], "last_human_left")
            for admin_id, watched in list(ADMIN_WATCH_ROOM.items()):
                if watched == code: ADMIN_WATCH_ROOM.pop(admin_id, None)
            for sid in list(ROOMS[code].get("spectators", {})):
                SPECTATOR_ROOM.pop(sid, None)
                try:
                    bot.send_message(sid, "👁️ Kuzatayotgan xona yopildi.", reply_markup=main_kb(sid))
                except Exception:
                    pass
            if ROOMS[code].get("group_id"):
                GROUP_ROOM.pop(ROOMS[code]["group_id"], None)
            del ROOMS[code]
        else:
            if ROOMS[code]["host"] == uid:
                ROOMS[code]["host"] = humans_left[0]
            if p:
                broadcast_room(code, f"🚪 <b>{p['name']}</b> xonadan chiqdi.")
    bot.send_message(uid, "Siz xonadan chiqdingiz.", reply_markup=main_kb(uid))

# ==================== GURUH REJIMI (/bunker) ====================
@bot.message_handler(commands=["bunker"])
def cmd_group_bunker(message):
    if message.chat.type == "private" or not feature_is_enabled({}, "group_mode"):
        return
    gid = message.chat.id
    uid = message.from_user.id
    if uid in USER_ROOM or gid in GROUP_ROOM:
        bot.reply_to(message, "⚠️ Siz yoki bu guruh allaqachon faol xonaga biriktirilgan.")
        return
    code = generate_room_code()
    ROOMS[code] = {
        "host": uid, "mode": "classic", "started": False, "group_id": gid,
        "catastrophe": "", "bunker": "", "votes": {}, "voting_active": False, "history": [],
        "spectators": {}, "event_bonus": 0, "last_chance_candidate": None, "last_chance_round": False,
        "room_settings": {},
        "players": {
            uid: {"name": display_player_name(uid, message.from_user.first_name), "is_ai": False, "alive": True,
                  "cards": {}, "revealed": set(), "special_used": False, "immunity": False, "double_vote": False, "muted_vote": False}
        }
    }
    USER_ROOM[uid] = code
    GROUP_ROOM[gid] = code
    save_state()
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ O'yinga qo'shilish", callback_data=f"grpjoin_{code}"))
    bot.send_message(gid, f"☢️ <b>GURUHDA BUNKER O'YINI OCHILDI! (Xona: {code})</b>\n\nQo'shilish uchun tugmani bosing (maxfiy kartalar botning shaxsiy chatiga boradi):", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("grpjoin_"))
def cb_group_join(call):
    uid = call.from_user.id
    code = call.data.split("_")[1]
    if code not in ROOMS or ROOMS[code]["started"]:
        bot.answer_callback_query(call.id, "Xona yopilgan!")
        return
    if uid in ROOMS[code]["players"] or uid in USER_ROOM:
        bot.answer_callback_query(call.id, "Siz allaqachon boshqa xonadasiz yoki shu o'yindasiz!")
        return
    if len(ROOMS[code].get("players", {})) >= MAX_ROOM_PLAYERS:
        bot.answer_callback_query(call.id, "⛔ Xona to'lgan: 50/50.", show_alert=True)
        return
    try:
        bot.send_message(uid, f"✅ Siz guruhdagi <b>{code}</b>-xonaga qo'shildingiz!", reply_markup=main_kb(uid))
    except Exception:
        bot.answer_callback_query(call.id, "⚠️ Avval botga kirib «Boshlash» tugmasini bosing!", show_alert=True)
        return
    ROOMS[code]["players"][uid] = {
        "name": display_player_name(uid, call.from_user.first_name), "is_ai": False, "alive": True,
        "cards": {}, "revealed": set(), "special_used": False, "immunity": False, "double_vote": False, "muted_vote": False
    }
    USER_ROOM[uid] = code
    save_state()
    bot.answer_callback_query(call.id, "✅ Qo'shildingiz!")
    count = len(ROOMS[code]["players"])
    remaining = MAX_ROOM_PLAYERS - count
    suffix = " · XONA TO'LDI" if remaining == 0 else (f" · {remaining} ta joy qoldi" if count >= 46 else "")
    bot.send_message(call.message.chat.id, f"👤 {player_name_html(uid, call.from_user.first_name)} qo'shildi! (Jami: {count} kishi){suffix}")


@bot.message_handler(func=lambda m: m.text == "⚙️ Xona sozlamalari")
def btn_room_settings(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    room = ROOMS.get(code) if code else None
    if not room or room.get("host") != uid:
        return
    kb = types.InlineKeyboardMarkup(row_width=1)
    feature_labels = {"voting": "🗳️ Ovoz berish", "chat": "💬 Xona suhbati"}
    for feature, title in feature_labels.items():
        policy = feature_policy(feature)
        if policy != "room_choice":
            status = "majburiy yoqilgan" if policy == "forced_on" else "majburiy o'chirilgan"
            label = f"{title}: {status}"
            kb.add(types.InlineKeyboardButton(label, callback_data="rset_locked"))
        else:
            enabled = feature_is_enabled(room, feature)
            enabled_label = "Yoqilgan" if enabled else "O'chirilgan"
            kb.add(types.InlineKeyboardButton(f"{title}: {enabled_label}", callback_data=f"rset_{feature}_{code}"))
    bot.send_message(uid, f"⚙️ <b>{code}-XONA SOZLAMALARI</b>\n\nBu yerda faqat 2 ta oddiy sozlama bor. Qolgan imkoniyatlarni GENERAL boshqaradi.", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("rset_"))
def cb_room_settings(call):
    if call.data == "rset_locked":
        bot.answer_callback_query(call.id, "Bu funksiya GENERAL tomonidan belgilangan.", show_alert=True)
        return
    parts = call.data.split("_")
    if len(parts) < 3:
        bot.answer_callback_query(call.id, "So'rov xato.", show_alert=True)
        return
    feature, code = parts[1], parts[2]
    room = ROOMS.get(code)
    uid = call.from_user.id
    if not room or room.get("host") != uid:
        bot.answer_callback_query(call.id, "Faqat xona egasi sozlay oladi.", show_alert=True)
        return
    if feature_policy(feature) != "room_choice":
        bot.answer_callback_query(call.id, "GENERAL bu imkoniyatni majburiy belgilagan.", show_alert=True)
        return
    room.setdefault("room_settings", {})[feature] = not feature_is_enabled(room, feature)
    save_state()
    new_label = "Yoqildi" if room["room_settings"][feature] else "O'chirildi"
    feature_title = {"voting": "Ovoz berish", "chat": "Xona suhbati"}.get(feature, feature)
    bot.answer_callback_query(call.id, f"{feature_title}: {new_label}")
    btn_room_settings(type("M", (), {"from_user": type("U", (), {"id": uid})()})())


# ==================== ADMIN PANEL VA TO'LIQ BOSHQARUV ====================
def admin_panel_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    labels = {
        "voting": "🗳️ Ovoz berish",
        "chat": "💬 Xona chati",
        "whisper": "🤫 Yashirin maktub",
        "timer": "⏳ Taymer",
        "auto_timer": "⏰ Avto-taymer",
        "round_event": "🌪️ Raund hodisasi",
        "last_word": "🎤 Oxirgi so'z",
        "last_chance": "🛟 So'nggi imkoniyat",
        "ai_bots": "🤖 Sun’iy intellekt o‘yinchilari",
        "random_room": "🎲 Tasodifiy xona",
        "group_mode": "👥 Guruh rejimi",
        "referral": "🎁 Do‘st taklif qilish",
        "wheel": "🎰 Omad barabani",
        "reroll": "🔄 Almashtirish",
        "protection": "🛡️ Himoya",
        "mystery_box": "🎁 Sirli quti",
        "antimat": "🤬 Avto-Antimat",
        "force_sub": "🔒 Majburiy obuna",
        "maintenance": "🛠️ Texnik ishlar"
    }
    btns = [types.InlineKeyboardButton(f"{v}: {'✅' if SETTINGS[k] else '❌'}", callback_data=f"adm_tog_{k}") for k, v in labels.items()]
    kb.add(*btns)
    kb.add(
        types.InlineKeyboardButton("📊 Statistika", callback_data="adm_stats"),
        types.InlineKeyboardButton("📢 Xabar yuborish", callback_data="adm_broadcast")
    )
    kb.add(types.InlineKeyboardButton("🏠 Xonalarni boshqarish", callback_data="adm_rooms"), types.InlineKeyboardButton("🤬 Antimat tarixi", callback_data="adm_antimatlog"))
    kb.add(types.InlineKeyboardButton("🌐 Umumiy ruxsatlar", callback_data="adm_policy"))
    kb.add(types.InlineKeyboardButton("🛡️ Xodimlarni boshqarish", callback_data="adm_staff"), types.InlineKeyboardButton("🎁 Bonuslarni boshqarish", callback_data="adm_bonus"))
    kb.add(types.InlineKeyboardButton("📚 Xona tarixi", callback_data="adm_history"), types.InlineKeyboardButton("📜 Admin harakatlari", callback_data="adm_audit"))
    channel_label = "🔄 Kanalni almashtirish" if REQUIRED_CHANNEL else "📢 Kanalni o'rnatish"
    kb.add(types.InlineKeyboardButton(channel_label, callback_data="adm_setchan"))
    kb.add(types.InlineKeyboardButton("👥 Foydalanuvchilar ro‘yxati", callback_data="adm_users"))
    kb.add(types.InlineKeyboardButton(f"🚫 Bloklangan foydalanuvchilar ({len(BANNED_USERS)})", callback_data="adm_banned"))
    kb.add(types.InlineKeyboardButton("🎯 Kunlik sinovlarni boshqarish", callback_data="adm_daily"))
    kb.add(types.InlineKeyboardButton("🎖️ Unvonlar va darajalar", callback_data="adm_ranks"), types.InlineKeyboardButton("🪙 G‘alaba mukofotlari", callback_data="adm_rewards"))
    kb.add(types.InlineKeyboardButton("🛒 Bozorni boshqarish", callback_data="adm_market"))
    if REQUIRED_CHANNEL:
        kb.add(types.InlineKeyboardButton("🗑 O'rnatilgan kanalni bekor qilish", callback_data="adm_removechan"))
    kb.add(types.InlineKeyboardButton("✖️ O'rnatishni bekor qilish", callback_data="adm_cancelchan"))
    return kb

@bot.message_handler(func=lambda m: m.text in ["👑 Admin panel", "👑 GENERAL panel"])
def btn_admin_panel(message):
    if not is_general(message.from_user.id):
        return
    try:
        channel_info = REQUIRED_CHANNEL if REQUIRED_CHANNEL else "O'rnatilmagan"
        bot.send_message(message.chat.id, f"👑 <b>GENERAL — BOSH ADMINISTRATOR</b>\nKanal: <b>{html.escape(channel_info)}</b>\nFaol xonalar: <b>{len(ROOMS)}</b> · Foydalanuvchilar: <b>{len(USERS)}</b>\n\nBoshqaruv markazi:", reply_markup=admin_panel_kb())
    except Exception as exc:
        print(f"[GENERAL PANEL ERROR] {type(exc).__name__}: {exc}")
        bot.send_message(message.chat.id, "⚠️ General panelni ochishda xatolik yuz berdi. Xatolik Render Logs'ga yozildi.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_") and c.from_user.id == ADMIN_ID)
def cb_admin_actions(call):
    global REQUIRED_CHANNEL
    data_str = call.data
    if data_str == "adm_banned" or data_str.startswith("adm_banned_page_"):
        page = int(data_str.rsplit("_", 1)[-1]) if data_str.startswith("adm_banned_page_") else 0
        ids = sorted(BANNED_USERS, reverse=True)
        per_page = 8
        chunk = ids[page*per_page:(page+1)*per_page]
        kb = types.InlineKeyboardMarkup(row_width=1)
        for target in chunk:
            info = USERS.get(target, {})
            name = html.unescape(str(info.get("name", "Noma’lum foydalanuvchi")))[:24]
            kb.add(types.InlineKeyboardButton(f"🚫 {name} · {target}", callback_data=f"adm_user_{target}"))
        nav = []
        if page > 0: nav.append(types.InlineKeyboardButton("⬅️ Oldingi", callback_data=f"adm_banned_page_{page-1}"))
        if (page+1)*per_page < len(ids): nav.append(types.InlineKeyboardButton("Keyingi ➡️", callback_data=f"adm_banned_page_{page+1}"))
        if nav: kb.row(*nav)
        kb.add(types.InlineKeyboardButton("🙈 Ro‘yxatni yashirish", callback_data="adm_hide_banned"))
        kb.add(types.InlineKeyboardButton("⬅️ General panelga qaytish", callback_data="adm_back_panel"))
        bot.send_message(ADMIN_ID, f"🚫 <b>BLOKLANGAN FOYDALANUVCHILAR</b>\nJami: {len(ids)}\nSahifa: {page+1}", reply_markup=kb)
    elif data_str == "adm_hide_banned":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("👁 Ro‘yxatni ko‘rsatish", callback_data="adm_banned"))
        bot.edit_message_text("🙈 Bloklangan foydalanuvchilar ro‘yxati yashirildi.", ADMIN_ID, call.message.message_id, reply_markup=kb)
        bot.answer_callback_query(call.id, "Ro‘yxat yashirildi.")
    elif data_str == "adm_back_panel":
        bot.send_message(ADMIN_ID, "👑 <b>GENERAL BOSHQARUV PANELI</b>", reply_markup=admin_panel_kb())
    elif data_str == "adm_users" or data_str.startswith("adm_users_page_"):
        page = int(data_str.rsplit("_", 1)[-1]) if data_str.startswith("adm_users_page_") else 0
        ids = sorted(USERS.keys(), reverse=True)
        per_page = 8
        chunk = ids[page*per_page:(page+1)*per_page]
        kb = types.InlineKeyboardMarkup(row_width=1)
        for target in chunk:
            info = USERS.get(target, {})
            name = html.unescape(str(info.get("name", "Foydalanuvchi")))[:24]
            status = "🚫" if target in BANNED_USERS else "🟢"
            kb.add(types.InlineKeyboardButton(f"{status} {name} · {target}", callback_data=f"adm_user_{target}"))
        nav=[]
        if page > 0: nav.append(types.InlineKeyboardButton("⬅️ Oldingi", callback_data=f"adm_users_page_{page-1}"))
        if (page+1)*per_page < len(ids): nav.append(types.InlineKeyboardButton("Keyingi ➡️", callback_data=f"adm_users_page_{page+1}"))
        if nav: kb.row(*nav)
        bot.send_message(ADMIN_ID, f"👥 <b>FOYDALANUVCHILAR</b>\nJami: {len(ids)}\nSahifa: {page+1}", reply_markup=kb)
    elif data_str.startswith("adm_user_"):
        target = int(data_str.replace("adm_user_", "", 1))
        info = USERS.get(target)
        if not info and target in BANNED_USERS:
            info = {"name": "Noma’lum foydalanuvchi", "warnings": 0, "coins": 0}
            USERS[target] = info
            save_state()
        if not info:
            bot.answer_callback_query(call.id, "Foydalanuvchi topilmadi.", show_alert=True); return
        kb = types.InlineKeyboardMarkup(row_width=2)
        if target in BANNED_USERS:
            kb.add(types.InlineKeyboardButton("🔓 Blokdan chiqarish", callback_data=f"adm_useract_unban_{target}"))
        else:
            kb.add(types.InlineKeyboardButton("⛔ Bloklash", callback_data=f"adm_useract_ban_{target}"))
        kb.add(types.InlineKeyboardButton("⚠️ Ogohlantirish berish", callback_data=f"adm_useract_warn_{target}"))
        kb.add(types.InlineKeyboardButton("🎁 Bonus berish/qaytarish", callback_data=f"adm_useract_bonus_{target}"))
        kb.add(types.InlineKeyboardButton("🛡️ Administrator qilish", callback_data=f"adm_useract_staff_{target}"))
        kb.add(types.InlineKeyboardButton("⬅️ Foydalanuvchilar ro‘yxati", callback_data="adm_users"))
        bot.send_message(ADMIN_ID, f"👤 <b>{html.escape(str(info.get('name','Foydalanuvchi')))}</b>\nTelegram ID: <code>{target}</code>\nOgohlantirishlar: {info.get('warnings', 0)}\nTangalar: {info.get('coins',0)}\nHolat: {'Bloklangan' if target in BANNED_USERS else 'Faol'}", reply_markup=kb)
    elif data_str.startswith("adm_useract_"):
        _, _, action, raw_id = data_str.split("_", 3)
        target = int(raw_id)
        if target not in USERS:
            bot.answer_callback_query(call.id, "Foydalanuvchi topilmadi.", show_alert=True); return
        if action == "warn":
            info = USERS[target]
            info["warnings"] = int(info.get("warnings", 0)) + 1
            warning_count = info["warnings"]
            audit("user_warn", ADMIN_ID, target, f"ogohlantirish={warning_count}")
            save_state()
            try:
                bot.send_message(target, f"⚠️ <b>GENERAL OGOHLANTIRISHI</b>\n\nBot qoidalariga rioya qiling. Sizga {warning_count}-ogohlantirish berildi. Takroriy qoidabuzarlik bloklanishga olib kelishi mumkin.")
            except Exception:
                pass
            bot.answer_callback_query(call.id, "Ogohlantirish yuborildi.")
            bot.send_message(ADMIN_ID, f"⚠️ {html.escape(str(info.get('name', 'Foydalanuvchi')))} foydalanuvchisiga ogohlantirish yuborildi. Jami: {warning_count}")
        elif action == "ban":
            if target == ADMIN_ID: bot.answer_callback_query(call.id, "GENERAL bloklanmaydi.", show_alert=True); return
            BANNED_USERS.add(target); audit("user_ban", ADMIN_ID, target, "foydalanuvchilar ro‘yxatidan")
            code = USER_ROOM.get(target)
            if code and code in ROOMS: remove_room_player(code, target, "general_ban")
            save_state()
            try: bot.send_message(target, "⛔ Siz GENERAL tomonidan Bunker botidan bloklandingiz.")
            except Exception: pass
            bot.answer_callback_query(call.id, "Foydalanuvchi bloklandi.")
            bot.send_message(ADMIN_ID, f"⛔ {html.escape(str(USERS[target].get('name', target)))} bloklandi.")
        elif action == "unban":
            BANNED_USERS.discard(target); audit("user_unban", ADMIN_ID, target, "foydalanuvchilar ro‘yxatidan")
            save_state()
            try: bot.send_message(target, "✅ Sizning botdan foydalanish blokirovkangiz olib tashlandi.")
            except Exception: pass
            bot.answer_callback_query(call.id, "Blokdan chiqarildi.")
            bot.send_message(ADMIN_ID, f"🔓 {html.escape(str(USERS[target].get('name', target)))} blokdan chiqarildi.")
        elif action == "bonus":
            msg = bot.send_message(ADMIN_ID, f"🎁 <code>{html.escape(str(USERS[target].get('name', target)))}</code> uchun bonusni kiriting:\n<code>bonus_turi | miqdor | berish/qaytarish</code>\nMasalan: <code>tanga | 300 | berish</code>")
            bot.register_next_step_handler(msg, lambda m, tid=target: step_admin_bonus_selected(m, tid))
        elif action == "staff":
            msg = bot.send_message(ADMIN_ID, f"🛡️ <code>{target}</code> uchun vakolatlarni vergul bilan yuboring:\n<code>xonalarni_ko‘rish, o‘yinchini_chiqarish, statistikani_ko‘rish, shikoyatlarni_ko‘rish, bloklash, blokdan_chiqarish, xabar_yuborish</code>")
            bot.register_next_step_handler(msg, lambda m, tid=target: step_admin_staff_selected(m, tid))
    elif data_str == "adm_ranks":
        rows = active_ranks()
        lines = ["🎖️ <b>HARBIY UNVONLAR</b>"]
        for req, title in rows: lines.append(f"{req} g‘alaba — {html.escape(title)}")
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("✏️ Unvonlar va g‘alaba chegaralarini tahrirlash", callback_data="adm_rank_edit"))
        kb.add(types.InlineKeyboardButton("👤 O‘yinchiga unvon tayinlash", callback_data="adm_rank_user"))
        bot.send_message(ADMIN_ID, "\n".join(lines) + "\n\nTahrirlashda har bir qatorni: <code>g‘alaba_soni | unvon_nomi</code> ko‘rinishida yuboring.", reply_markup=kb)
    elif data_str == "adm_rank_edit":
        ADMIN_INPUT_STATE[ADMIN_ID] = "rank_edit"
        msg = bot.send_message(ADMIN_ID, "Barcha unvonlarni yangi tartibda yuboring, har qatorga bittadan:\n<code>0 | Oddiy askar\n1 | Kichik serjant\n3 | Serjant</code>\nEng kamida bitta qator, g‘alaba sonlari takrorlanmasin.")
        bot.register_next_step_handler(msg, step_admin_rank_edit)
    elif data_str == "adm_rank_user":
        ADMIN_INPUT_STATE[ADMIN_ID] = "rank_user"
        msg = bot.send_message(ADMIN_ID, "O‘yinchiga unvon tayinlash uchun yuboring:\n<code>TELEGRAM_ID | unvon nomi</code>\nMasalan: <code>123456789 | Armiya generali</code>")
        bot.register_next_step_handler(msg, step_admin_rank_user)
    elif data_str == "adm_rewards":
        kb = types.InlineKeyboardMarkup(row_width=1)
        for key, label in [("reward_first", "🥇 1-o‘rin"), ("reward_other_winner", "🏆 Boshqa g‘oliblar"), ("reward_eliminated", "🎮 O‘yinda qatnashib yutqazganlar"), ("reward_voluntary_leave", "🚪 O‘z ixtiyori bilan chiqqanlar")]:
            kb.add(types.InlineKeyboardButton(f"{label}: {SETTINGS.get(key, 0)} tanga", callback_data=f"adm_reward_set_{key}"))
        bot.send_message(ADMIN_ID, "🪙 <b>O‘YIN MUKOFOTLARI</b>\nMukofotlar ustma-ust qo‘shilmaydi. O‘z ixtiyori bilan chiqish odatda 0 tanga.", reply_markup=kb)
    elif data_str.startswith("adm_reward_set_"):
        key = data_str.replace("adm_reward_set_", "", 1)
        if key not in {"reward_first", "reward_other_winner", "reward_eliminated", "reward_voluntary_leave"}: return
        ADMIN_INPUT_STATE[ADMIN_ID] = "reward:" + key
        msg = bot.send_message(ADMIN_ID, "Yangi tanga miqdorini yuboring (0 dan 1 000 000 gacha):")
        bot.register_next_step_handler(msg, step_admin_reward_config)
    elif data_str == "adm_market":
        enabled = SETTINGS.get("market_enabled", True)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("⏸ Bozorni o‘chirish" if enabled else "▶️ Bozorni yoqish", callback_data="adm_market_toggle"))
        for key, item in SHOP_ITEMS.items():
            kb.add(types.InlineKeyboardButton(f"{item['title']} — {shop_price(key)} tanga", callback_data=f"adm_market_price_{key}"))
        bot.send_message(ADMIN_ID, f"🛒 <b>BOZOR BOSHQARUVI</b>\nHolati: {'Yoqilgan' if enabled else 'O‘chirilgan'}\nNarxlarni tanlab o‘zgartiring:", reply_markup=kb)
    elif data_str == "adm_market_toggle":
        SETTINGS["market_enabled"] = not SETTINGS.get("market_enabled", True)
        save_state()
        bot.answer_callback_query(call.id, "Bozor holati o‘zgartirildi.")
        bot.send_message(ADMIN_ID, "🛒 Bozor " + ("yoqildi." if SETTINGS["market_enabled"] else "o‘chirildi."))
    elif data_str.startswith("adm_market_price_"):
        key = data_str.replace("adm_market_price_", "", 1)
        if key not in SHOP_ITEMS:
            bot.answer_callback_query(call.id, "Buyum topilmadi.", show_alert=True); return
        ADMIN_INPUT_STATE[ADMIN_ID] = "market_price:" + key
        msg = bot.send_message(ADMIN_ID, f"{SHOP_ITEMS[key]['title']} uchun yangi narxni tanga hisobida yuboring (0 dan 1 000 000 gacha):")
        bot.register_next_step_handler(msg, step_admin_market_price)
    elif data_str == "adm_daily":
        enabled = SETTINGS.get("daily_tasks_enabled", True)
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("⏸ O‘chirish" if enabled else "▶️ Yoqish", callback_data="adm_daily_toggle"))
        kb.add(types.InlineKeyboardButton("🎁 Mukofotni o‘zgartirish", callback_data="adm_daily_reward"))
        kb.add(types.InlineKeyboardButton("🎯 Sinov talablarini o‘zgartirish", callback_data="adm_daily_goals"))
        bot.send_message(ADMIN_ID, f"🎯 <b>KUNLIK SINOVLAR BOSHQARUVI</b>\nHolati: {'Yoqilgan' if enabled else 'O‘chirilgan'}\nMukofot: {SETTINGS.get('daily_task_reward_coins',10)} tanga\nTalablar: {SETTINGS.get('daily_task_goals', {'play':3,'reveal':8,'vote':5})}", reply_markup=kb)
    elif data_str == "adm_daily_toggle":
        SETTINGS["daily_tasks_enabled"] = not SETTINGS.get("daily_tasks_enabled", True)
        save_state(); bot.answer_callback_query(call.id, "Kunlik topshiriq holati o‘zgardi.")
        bot.send_message(ADMIN_ID, "Kunlik topshiriqlar " + ("yoqildi." if SETTINGS["daily_tasks_enabled"] else "o‘chirildi."))
    elif data_str in {"adm_daily_reward", "adm_daily_goals"}:
        state = "daily_reward" if data_str == "adm_daily_reward" else "daily_goals"
        ADMIN_INPUT_STATE[ADMIN_ID] = state
        prompt_text = "Yangi mukofot miqdorini tanga hisobida yuboring:" if state == "daily_reward" else "Uchta talabni vergul bilan yuboring: o‘yinlar soni, ochiladigan kartalar soni, ovozlar soni. Masalan: 3,8,5"
        msg = bot.send_message(ADMIN_ID, prompt_text)
        bot.register_next_step_handler(msg, step_admin_daily_config)
    elif data_str == "adm_policy":
        kb = types.InlineKeyboardMarkup(row_width=1)
        for key in ["voting", "timer", "auto_timer", "last_word", "last_chance", "whisper", "round_event", "ai_bots", "chat", "wheel", "reroll", "protection", "mystery_box", "antimat"]:
            policy = feature_policy(key)
            names = {"voting":"Ovoz berish", "timer":"Muhokama taymeri", "auto_timer":"Avto-taymer", "last_word":"So‘nggi so‘z", "last_chance":"So‘nggi imkoniyat", "whisper":"Yashirin maktub", "round_event":"Raund hodisasi", "ai_bots":"Aqlli botlar", "chat":"Xona suhbati", "wheel":"Omad barabani", "reroll":"Kartani almashtirish", "protection":"Himoya kartasi", "mystery_box":"Sirli quti", "antimat":"Haqoratdan himoya"}
            label = {"room_choice": "Xona egasi tanlaydi", "forced_on": "Doim yoqilgan", "forced_off": "Doim o‘chirilgan"}.get(policy, "Xona egasi tanlaydi")
            kb.add(types.InlineKeyboardButton(f"{names.get(key, key)}: {label}", callback_data=f"adm_pol_{key}"))
        bot.send_message(ADMIN_ID, "🌐 <b>UMUMIY FUNKSIYA RUXSATLARI</b>\nTugmani bosib holatni almashtiring: Xona tanlaydi → Majburiy yoqilgan → Majburiy o'chirilgan.", reply_markup=kb)
    elif data_str.startswith("adm_pol_"):
        key = data_str.replace("adm_pol_", "", 1)
        allowed = {"voting", "timer", "auto_timer", "last_word", "last_chance", "whisper", "round_event", "ai_bots", "chat", "wheel", "reroll", "protection", "mystery_box", "antimat"}
        if key not in allowed:
            bot.answer_callback_query(call.id, "Noma'lum funksiya.", show_alert=True)
            return
        cycle = {"room_choice": "forced_on", "forced_on": "forced_off", "forced_off": "room_choice"}
        FEATURE_POLICIES[key] = cycle.get(feature_policy(key), "room_choice")
        audit("feature_policy", ADMIN_ID, details=f"{key}={FEATURE_POLICIES[key]}")
        bot.answer_callback_query(call.id, f"{key}: {FEATURE_POLICIES[key]}")
        kb = types.InlineKeyboardMarkup(row_width=1)
        for feature in sorted(allowed):
            policy = feature_policy(feature)
            label = {"room_choice": "Xona tanlaydi", "forced_on": "Majburiy yoqilgan", "forced_off": "Majburiy o'chirilgan"}[policy]
            kb.add(types.InlineKeyboardButton(f"{feature}: {label}", callback_data=f"adm_pol_{feature}"))
        bot.edit_message_reply_markup(ADMIN_ID, call.message.message_id, reply_markup=kb)
    elif data_str == "adm_staff":
        permission_names = {"rooms_view": "xonalarni ko‘rish", "rooms_kick": "o‘yinchini chiqarish", "stats_view": "statistikani ko‘rish", "reports_view": "shikoyatlarni ko‘rish", "user_ban": "foydalanuvchini bloklash", "user_unban": "blokdan chiqarish", "broadcast": "umumiy xabar yuborish"}
        lines = ["🛡️ <b>ADMINISTRATORLAR</b>"]
        for staff_id, perms in ADMIN_PERMISSIONS.items():
            enabled = [permission_names.get(k, k) for k, v in perms.items() if v]
            lines.append(f"\n• <code>{staff_id}</code> — {', '.join(enabled) if enabled else 'vazifa belgilanmagan'}")
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("➕ Administrator tayinlash", callback_data="adm_staff_add"))
        kb.add(types.InlineKeyboardButton("➖ Administrator vakolatini bekor qilish", callback_data="adm_staff_remove"))
        bot.send_message(ADMIN_ID, "\n".join(lines) + "\n\nMavjud vakolatlar: xonalarni ko‘rish, o‘yinchini chiqarish, statistikani ko‘rish, shikoyatlarni ko‘rish, foydalanuvchini bloklash, blokdan chiqarish, umumiy xabar yuborish.", reply_markup=kb)
    elif data_str == "adm_staff_add":
        msg = bot.send_message(ADMIN_ID, "Yangi administratorni tayinlash uchun quyidagi formatda yuboring:\n<code>TELEGRAM_ID | xonalarni_ko‘rish, o‘yinchini_chiqarish, statistikani_ko‘rish</code>\nFaqat kerakli vakolatlarni yozing.")
        bot.register_next_step_handler(msg, step_admin_staff_add)
    elif data_str == "adm_staff_remove":
        msg = bot.send_message(ADMIN_ID, "Vakolati bekor qilinadigan administratorning Telegram ID raqamini yuboring:")
        bot.register_next_step_handler(msg, step_admin_staff_remove)
    elif data_str == "adm_bonus":
        msg = bot.send_message(ADMIN_ID, "🎁 Bonus berish yoki qaytarish uchun yuboring:\n<code>ID | bonus_turi | miqdor | berish/qaytarish</code>\nTurlar: tanga, omad_aylantirish, karta_almashtirish, himoya, sirli_quti, azolik_kunlari, cheksiz_omad, cheksiz_almashtirish, cheksiz_maxsus, cheksiz_himoya, cheksiz_sirli_quti\nMisol: <code>123456789 | tanga | 500 | berish</code>")
        bot.register_next_step_handler(msg, step_admin_bonus)
    elif data_str == "adm_history":
        if not ROOM_HISTORY:
            bot.send_message(ADMIN_ID, "📚 Hozircha yopilgan xonalar tarixi yo'q.")
        else:
            lines = ["📚 <b>SO'NGGI XONA TARIXI</b>"]
            for item in ROOM_HISTORY[-15:][::-1]:
                lines.append(f"\n🏠 <code>{item['code']}</code> · {item.get('closed_at')} · {len(item.get('players', []))} ishtirokchi · {item.get('reason')}")
            bot.send_message(ADMIN_ID, "\n".join(lines))
    elif data_str == "adm_audit":
        if not ADMIN_AUDIT_LOG:
            bot.send_message(ADMIN_ID, "📜 Hozircha admin harakatlari qayd etilmagan.")
        else:
            lines = ["📜 <b>ADMIN HARAKATLARI</b>"]
            for item in ADMIN_AUDIT_LOG[-20:][::-1]:
                lines.append(f"\n{item['time']}\n👤 {item['actor']} → {item.get('target') or '-'}\n⚙️ {html.escape(item['action'])}: {html.escape(item.get('details', ''))}")
            bot.send_message(ADMIN_ID, "\n".join(lines))
    elif data_str.startswith("adm_watch_"):
        room_code = data_str.replace("adm_watch_", "", 1)
        room_data = ROOMS.get(room_code)
        if not room_data:
            bot.answer_callback_query(call.id, "Xona topilmadi.", show_alert=True)
            return
        ADMIN_WATCH_ROOM[ADMIN_ID] = room_code
        players = room_data.get("players", {})
        room_state_label = "o'yinda" if room_data.get("started") else "kutmoqda"
        lines = [f"🔎 <b>GENERAL NAZORATI: {room_code}</b>", f"Holat: {room_state_label}", f"O'yinchilar: {len(players)}/50", ""]
        for pid, pl in players.items():
            player_name = html.escape(str(pl.get("name") or "Oyinchi"))
            player_kind = "AI" if pl.get("is_ai") else str(pid)
            player_status = "faol" if pl.get("alive") else "chiqarilgan"
            lines.append(f"• {player_name} — {player_kind} — {player_status}")
        bot.answer_callback_query(call.id, "Nazorat rejimi yoqildi.")
        bot.send_message(ADMIN_ID, "\n".join(lines) + "\n\nXonadagi keyingi umumiy voqealar sizga ham yuboriladi.", reply_markup=main_kb(ADMIN_ID))
        audit("room_watch_start", ADMIN_ID, details=room_code)
    elif data_str.startswith("adm_tog_"):
        key = data_str.replace("adm_tog_", "")
        if key == "force_sub" and not REQUIRED_CHANNEL and not SETTINGS["force_sub"]:
            bot.answer_callback_query(call.id, "Avval kanalni o'rnating!", show_alert=True)
            return
        SETTINGS[key] = not SETTINGS[key]
        bot.answer_callback_query(call.id, f"{key} -> {'YOQILDI ✅' if SETTINGS[key] else 'OCHIRILDI ❌'}")
        bot.edit_message_reply_markup(ADMIN_ID, call.message.message_id, reply_markup=admin_panel_kb())
    elif data_str == "adm_rooms":
        if not ROOMS:
            bot.send_message(ADMIN_ID, "🏠 Hozir faol xonalar yo'q.")
        else:
            kb = types.InlineKeyboardMarkup(row_width=1)
            for room_code, room_data in list(ROOMS.items())[:50]:
                state = "🎮 O'yinda" if room_data.get("started") else "⏳ Kutmoqda"
                kb.add(types.InlineKeyboardButton(f"{room_code} | {state} | {len(room_data.get('players', {}))} o'yinchi", callback_data=f"adm_room_{room_code}"))
            bot.send_message(ADMIN_ID, "🏠 <b>FAOL XONALAR</b> — boshqarish uchun tanlang:", reply_markup=kb)
    elif data_str.startswith("adm_room_"):
        room_code = data_str.replace("adm_room_", "", 1)
        room_data = ROOMS.get(room_code)
        if not room_data:
            bot.answer_callback_query(call.id, "Xona topilmadi.", show_alert=True)
            return
        player_lines = []
        for pid, pl in room_data.get("players", {}).items():
            player_name = html.escape(pl.get("name", "Oyinchi"))
            player_kind = "AI" if pl.get("is_ai") else str(pid)
            player_state = "tirik" if pl.get("alive") else "kuzatuvchi"
            player_lines.append(f"• {player_name} — {player_kind} — {player_state}")
        players_text = "\n".join(player_lines) or "O'yinchi yo'q"
        kb = types.InlineKeyboardMarkup(row_width=1)
        for pid, pl in room_data.get("players", {}).items():
            if not pl.get("is_ai"):
                if pid != ADMIN_ID:
                    kb.add(types.InlineKeyboardButton(f"🚫 {pl.get('name', 'Oyinchi')} ni chiqarish", callback_data=f"adm_kick_{room_code}_{pid}"))
        if room_data.get("voting_active"):
            kb.add(types.InlineKeyboardButton("⏹ Ovoz berishni bekor qilish", callback_data=f"adm_stopvote_{room_code}"))
        kb.add(types.InlineKeyboardButton("🔎 Nazorat rejimida kirish", callback_data=f"adm_watch_{room_code}"))
        kb.add(types.InlineKeyboardButton("🗑 Xonani yopish", callback_data=f"adm_close_{room_code}"))
        room_state = "o'yinda" if room_data.get("started") else "kutmoqda"
        bot.send_message(ADMIN_ID, f"🏠 <b>{room_code}-XONA</b>\nHolat: {room_state}\nBoshlovchi: <code>{room_data.get('host')}</code>\nTomoshabinlar: {len(room_data.get('spectators', {}))}\n\n{players_text}", reply_markup=kb)
    elif data_str.startswith("adm_kick_"):
        parts = data_str.split("_")
        if len(parts) < 4:
            bot.answer_callback_query(call.id, "Noto'g'ri so'rov.", show_alert=True)
            return
        room_code, target_id = parts[2], int(parts[3])
        player = remove_room_player(room_code, target_id, "general_kick")
        if player:
            try:
                bot.send_message(target_id, f"🚫 Siz {room_code}-xonadan GENERAL tomonidan chiqarildingiz.", reply_markup=main_kb(target_id))
            except Exception:
                pass
            bot.answer_callback_query(call.id, "O'yinchi chiqarildi.")
            audit("room_kick", ADMIN_ID, target_id, f"xona={room_code}")
        else:
            bot.answer_callback_query(call.id, "O'yinchi topilmadi.", show_alert=True)
    elif data_str.startswith("adm_stopvote_"):
        room_code = data_str.replace("adm_stopvote_", "", 1)
        room_data = ROOMS.get(room_code)
        if room_data:
            room_data["voting_active"] = False
            room_data["votes"] = {}
            room_data["last_chance_candidate"] = None
            room_data["last_chance_round"] = False
            broadcast_room(room_code, "⏹ <b>Ovoz berish administrator tomonidan bekor qilindi.</b>")
            bot.answer_callback_query(call.id, "Ovoz berish bekor qilindi.")
            save_state()
        else:
            bot.answer_callback_query(call.id, "Xona topilmadi.", show_alert=True)
    elif data_str.startswith("adm_close_"):
        room_code = data_str.replace("adm_close_", "", 1)
        room_data = ROOMS.pop(room_code, None)
        if room_data:
            archive_room(room_code, room_data, "general_closed")
            for admin_id, watched in list(ADMIN_WATCH_ROOM.items()):
                if watched == room_code: ADMIN_WATCH_ROOM.pop(admin_id, None)
            for pid in list(room_data.get("players", {})):
                USER_ROOM.pop(pid, None)
                if not room_data["players"][pid].get("is_ai"):
                    try: bot.send_message(pid, f"🛑 {room_code}-xona administrator tomonidan yopildi.", reply_markup=main_kb(pid))
                    except Exception: pass
            for sid in list(room_data.get("spectators", {})):
                SPECTATOR_ROOM.pop(sid, None)
                try: bot.send_message(sid, "🛑 Tomosha qilayotgan xonangiz administrator tomonidan yopildi.", reply_markup=main_kb(sid))
                except Exception: pass
            if room_data.get("group_id"):
                GROUP_ROOM.pop(room_data["group_id"], None)
            bot.answer_callback_query(call.id, "Xona yopildi.")
            audit("room_close", ADMIN_ID, details=room_code)
            bot.send_message(ADMIN_ID, f"✅ {room_code}-xona yopildi.")
        else:
            bot.answer_callback_query(call.id, "Xona topilmadi.", show_alert=True)
        save_state()
    elif data_str == "adm_antimatlog":
        if not ANTIMAT_HISTORY:
            bot.send_message(ADMIN_ID, "🤬 Antimat tarixi hozircha bo'sh.")
        else:
            lines = ["🤬 <b>ANTIMAT TARIXI — SO'NGGI 20 HODISA</b>\n"]
            for item in ANTIMAT_HISTORY[-20:]:
                lines.append(f"🕒 {item.get('time')} | {html.escape(item.get('action', ''))}\n👤 {html.escape(item.get('name', ''))} (<code>{item.get('uid')}</code>)\n💬 {html.escape(item.get('text', '')[:180])}")
            bot.send_message(ADMIN_ID, "\n\n".join(lines))
    elif data_str == "adm_stats":
        bot.send_message(
            ADMIN_ID,
            f"📊 <b>BOT STATISTIKASI:</b>\n\n"
            f"👥 Jami foydalanuvchilar: <b>{len(USERS)}</b>\n"
            f"🏠 Faol xonalar: <b>{len(ROOMS)}</b>\n"
            f"🚫 Bloklanganlar: <b>{len(BANNED_USERS)}</b>"
        )
    elif data_str == "adm_broadcast":
        msg = bot.send_message(ADMIN_ID, "📢 Hamma foydalanuvchilarga yuboriladigan xabarni yozing:")
        bot.register_next_step_handler(msg, step_admin_broadcast)
    elif data_str == "adm_setchan":
        ADMIN_INPUT_STATE[ADMIN_ID] = "set_channel"
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("✖️ Bekor qilish", callback_data="adm_cancelchan"))
        msg = bot.send_message(ADMIN_ID, "📢 Majburiy obuna kanalini kiriting (masalan: @kanal_nomi yoki -100...):\n\nBot kanalga administrator qilib qo'shilgan bo'lishi kerak.", reply_markup=kb)
        bot.register_next_step_handler(msg, step_admin_setchan)
    elif data_str == "adm_cancelchan":
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None)
        bot.answer_callback_query(call.id, "Kanal o'rnatish bekor qilindi.")
        bot.send_message(ADMIN_ID, "✖️ Kanal o'rnatish jarayoni bekor qilindi.", reply_markup=admin_panel_kb())
    elif data_str == "adm_removechan":
        REQUIRED_CHANNEL = ""
        SETTINGS["force_sub"] = False
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None)
        bot.answer_callback_query(call.id, "O'rnatilgan kanal bekor qilindi.")
        bot.send_message(ADMIN_ID, "🗑 <b>Majburiy obuna kanali olib tashlandi.</b> Majburiy obuna ham o'chirildi.", reply_markup=admin_panel_kb())

def step_admin_staff_add(message):
    try:
        left, right = (message.text or "").split("|", 1)
        target = int(left.strip())
        aliases = {"xonalarni_ko‘rish": "rooms_view", "o‘yinchini_chiqarish": "rooms_kick", "statistikani_ko‘rish": "stats_view", "shikoyatlarni_ko‘rish": "reports_view", "bloklash": "user_ban", "blokdan_chiqarish": "user_unban", "xabar_yuborish": "broadcast"}
        allowed = {"rooms_view", "rooms_kick", "stats_view", "reports_view", "user_ban", "user_unban", "broadcast"}
        selected = [k.strip().lower() for k in right.split(",")]
        perms = {aliases.get(k, k): True for k in selected if aliases.get(k, k) in allowed}
        if target == ADMIN_ID: raise ValueError("GENERAL ID'sini xodim qilib tayinlab bo'lmaydi")
        if target not in USERS: raise ValueError("Bu ID bot foydalanuvchilari ro‘yxatida yo‘q. Avval foydalanuvchini ro‘yxatdan tanlang.")
        if not perms: raise ValueError("Kamida bitta to‘g‘ri ruxsat kiriting")
        ADMIN_PERMISSIONS[target] = perms
        audit("staff_assign", ADMIN_ID, target, ",".join(perms)); save_state()
        permission_names = {"rooms_view": "xonalarni ko‘rish", "rooms_kick": "o‘yinchini chiqarish", "stats_view": "statistikani ko‘rish", "reports_view": "shikoyatlarni ko‘rish", "user_ban": "foydalanuvchini bloklash", "user_unban": "blokdan chiqarish", "broadcast": "umumiy xabar yuborish"}
        bot.send_message(ADMIN_ID, f"✅ <code>{target}</code> administrator qilib tayinlandi. Vakolatlari: {', '.join(permission_names.get(k, k) for k in perms)}")
    except Exception as exc:
        prompt = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}\nQayta yuboring: <code>ID | xonalarni_ko‘rish, statistikani_ko‘rish</code>")
        bot.register_next_step_handler(prompt, step_admin_staff_add)

def step_admin_staff_selected(message, target):
    aliases = {"xonalarni_ko‘rish": "rooms_view", "o‘yinchini_chiqarish": "rooms_kick", "statistikani_ko‘rish": "stats_view", "shikoyatlarni_ko‘rish": "reports_view", "bloklash": "user_ban", "blokdan_chiqarish": "user_unban", "xabar_yuborish": "broadcast"}
    allowed = {"rooms_view", "rooms_kick", "stats_view", "reports_view", "user_ban", "user_unban", "broadcast"}
    selected = [k.strip().lower() for k in (message.text or "").split(",")]
    perms = {aliases.get(k, k): True for k in selected if aliases.get(k, k) in allowed}
    if target == ADMIN_ID or not perms:
        prompt = bot.send_message(ADMIN_ID, "❌ Ruxsatlar noto‘g‘ri. Qayta yuboring: rooms_view,stats_view")
        bot.register_next_step_handler(prompt, lambda m, tid=target: step_admin_staff_selected(m, tid)); return
    ADMIN_PERMISSIONS[target] = perms; audit("staff_assign", ADMIN_ID, target, ",".join(perms)); save_state()
    permission_names = {"rooms_view": "xonalarni ko‘rish", "rooms_kick": "o‘yinchini chiqarish", "stats_view": "statistikani ko‘rish", "reports_view": "shikoyatlarni ko‘rish", "user_ban": "foydalanuvchini bloklash", "user_unban": "blokdan chiqarish", "broadcast": "umumiy xabar yuborish"}
    bot.send_message(ADMIN_ID, f"✅ {target} administrator qilib tayinlandi: {', '.join(permission_names.get(k, k) for k in perms)}")

def step_admin_bonus_selected(message, target):
    try:
        kind, amount, action = [x.strip() for x in (message.text or "").split("|")]
        kind = {
            "tanga": "coins", "omad_aylantirish": "wheel_spins",
            "karta_almashtirish": "rerolls", "himoya": "protection",
            "sirli_quti": "mystery_boxes", "azolik_kunlari": "premium_days",
            "cheksiz_omad": "unlimited_wheel", "cheksiz_almashtirish": "unlimited_reroll",
            "cheksiz_maxsus": "unlimited_special", "cheksiz_himoya": "unlimited_protection",
            "cheksiz_sirli_quti": "unlimited_mystery_box"
        }.get(kind.lower(), kind.lower())
        action = {"berish":"give", "qaytarish":"revoke"}.get(action.lower(), action.lower())
        if target not in USERS: raise ValueError("Foydalanuvchi topilmadi")
        parts = type("Input", (), {"text": f"{target} | {kind} | {amount} | {action}"})()
        step_admin_bonus(parts)
    except Exception as exc:
        prompt = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Qayta yuboring: tanga | 300 | berish")
        bot.register_next_step_handler(prompt, lambda m, tid=target: step_admin_bonus_selected(m, tid))

def step_admin_market_price(message):
    state = ADMIN_INPUT_STATE.get(ADMIN_ID, "")
    key = state.split(":", 1)[1] if state.startswith("market_price:") else ""
    try:
        value = int((message.text or "").strip())
        if key not in SHOP_ITEMS or not 0 <= value <= 1000000:
            raise ValueError("Narx 0 dan 1 000 000 gacha bo‘lishi kerak")
        SETTINGS.setdefault("market_prices", {})[key] = value
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None)
        save_state()
        audit("market_price_change", ADMIN_ID, details=f"{key}={value}")
        bot.send_message(ADMIN_ID, f"✅ {SHOP_ITEMS[key]['title']} yangi narxi: {value} tanga.")
    except Exception as exc:
        prompt = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Narxni qayta yuboring:")
        bot.register_next_step_handler(prompt, step_admin_market_price)

def step_admin_rank_edit(message):
    try:
        rows = []
        for line in (message.text or "").splitlines():
            if not line.strip(): continue
            req, title = [x.strip() for x in line.split("|", 1)]
            req = int(req)
            if req < 0 or not title: raise ValueError("G‘alaba soni 0 dan kam bo‘lmasin, unvon bo‘sh bo‘lmasin")
            rows.append((req, title[:60]))
        if not rows or len({r[0] for r in rows}) != len(rows): raise ValueError("Qatorlar bo‘sh yoki g‘alaba sonlari takrorlangan")
        rows.sort(key=lambda x: x[0])
        SETTINGS["rank_table"] = rows
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None); save_state(); audit("rank_table_edit", ADMIN_ID, details=str(rows))
        bot.send_message(ADMIN_ID, "✅ Unvonlar va g‘alaba chegaralari saqlandi.")
    except Exception as exc:
        msg = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Qayta yuboring: g‘alaba | unvon")
        bot.register_next_step_handler(msg, step_admin_rank_edit)

def step_admin_rank_user(message):
    try:
        target, title = [x.strip() for x in (message.text or "").split("|", 1)]
        target = int(target)
        if target == ADMIN_ID or target not in USERS or not title: raise ValueError("Foydalanuvchi topilmadi yoki unvon noto‘g‘ri")
        if title.lower() in {"avtomatik", "auto", "default"}:
            USERS[target].pop("rank_override", None)
            result_title = get_rank(USERS[target].get("wins", 0), target)
            audit("rank_manual_reset", ADMIN_ID, target, "avtomatik")
        else:
            USERS[target]["rank_override"] = title[:60]
            result_title = title[:60]
            audit("rank_manual", ADMIN_ID, target, result_title)
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None); save_state()
        bot.send_message(ADMIN_ID, f"✅ <code>{target}</code> uchun unvon: {html.escape(result_title)}")
    except Exception as exc:
        msg = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Qayta yuboring: ID | unvon nomi")
        bot.register_next_step_handler(msg, step_admin_rank_user)

def step_admin_reward_config(message):
    state = ADMIN_INPUT_STATE.get(ADMIN_ID, "")
    key = state.split(":", 1)[1] if state.startswith("reward:") else ""
    try:
        value = int((message.text or "").strip())
        if key not in {"reward_first", "reward_other_winner", "reward_eliminated", "reward_voluntary_leave"} or not 0 <= value <= 1000000:
            raise ValueError("Miqdor 0 dan 1 000 000 gacha bo‘lishi kerak")
        SETTINGS[key] = value
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None); save_state(); audit("reward_config", ADMIN_ID, details=f"{key}={value}")
        bot.send_message(ADMIN_ID, f"✅ Mukofot sozlamasi saqlandi: {value} tanga.")
    except Exception as exc:
        msg = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Qayta yuboring:")
        bot.register_next_step_handler(msg, step_admin_reward_config)

def step_admin_daily_config(message):
    state = ADMIN_INPUT_STATE.get(ADMIN_ID)
    try:
        if state == "daily_reward":
            value = int((message.text or "").strip())
            if not 1 <= value <= 1000000: raise ValueError("Mukofot 1 dan 1 000 000 gacha bo‘lsin")
            SETTINGS["daily_task_reward_coins"] = value
        elif state == "daily_goals":
            values = [int(x.strip()) for x in (message.text or "").split(",")]
            if len(values) != 3 or any(x < 1 or x > 100 for x in values): raise ValueError("Uchta son kerak: masalan 2,4,2")
            SETTINGS["daily_task_goals"] = dict(zip(("play", "reveal", "vote"), values))
        else: return
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None); save_state()
        bot.send_message(ADMIN_ID, "✅ Kunlik topshiriq sozlamalari saqlandi.")
    except Exception as exc:
        prompt = bot.send_message(ADMIN_ID, f"❌ {html.escape(str(exc))}. Qayta kiriting:")
        bot.register_next_step_handler(prompt, step_admin_daily_config)

def step_admin_staff_remove(message):
    try:
        target = int((message.text or "").strip())
        ADMIN_PERMISSIONS.pop(target, None)
        audit("staff_revoke", ADMIN_ID, target, "barcha vakolatlar bekor qilindi")
        bot.send_message(ADMIN_ID, f"✅ <code>{target}</code> administrator vakolatlari bekor qilindi.")
    except Exception:
        bot.send_message(ADMIN_ID, "❌ Telegram ID noto'g'ri.")

def step_admin_bonus(message):
    try:
        parts = [x.strip() for x in (message.text or "").split("|")]
        if len(parts) != 4: raise ValueError("4 ta maydon kerak")
        target, kind, amount, action = int(parts[0]), parts[1].lower(), int(parts[2]), parts[3].lower()
        kind = {
            "tanga": "coins", "omad_aylantirish": "wheel_spins",
            "karta_almashtirish": "rerolls", "himoya": "protection",
            "sirli_quti": "mystery_boxes", "azolik_kunlari": "premium_days",
            "cheksiz_omad": "unlimited_wheel", "cheksiz_almashtirish": "unlimited_reroll",
            "cheksiz_maxsus": "unlimited_special", "cheksiz_himoya": "unlimited_protection",
            "cheksiz_sirli_quti": "unlimited_mystery_box"
        }.get(kind, kind)
        action = {"berish": "give", "qaytarish": "revoke"}.get(action, action)
        numeric = {"coins", "wheel_spins", "rerolls", "protection", "mystery_boxes"}
        unlimited = {"unlimited_wheel": "wheel", "unlimited_reroll": "reroll", "unlimited_special": "special", "unlimited_protection": "protection", "unlimited_mystery_box": "mystery_box"}
        if kind not in numeric | set(unlimited) | {"premium_days"} or amount <= 0 or action not in {"give", "revoke"}:
            raise ValueError("bonus turi, miqdor yoki amal noto'g'ri")
        user = get_user(target)
        if kind in numeric:
            before = int(user.get(kind, 0))
            if action == "give":
                user[kind] = before + amount
                changed = amount
            else:
                changed = min(before, amount)
                user[kind] = before - changed
            result = f"{kind}: {changed}; yangi_qoldiq={user[kind]}"
            balance = str(user[kind])
        elif kind in unlimited:
            feature = unlimited[kind]
            rights = user.setdefault("unlimited_features", set())
            if action == "give": rights.add(feature)
            else: rights.discard(feature)
            result = f"cheksiz_{feature}={action}"
            balance = "Cheksiz" if feature in rights else "Oddiy limit"
        else:  # premium_days
            now = datetime.now()
            raw = user.get("premium_until")
            try: current = datetime.fromisoformat(raw) if raw else now
            except Exception: current = now
            if current < now: current = now
            updated = current + timedelta(days=amount) if action == "give" else current - timedelta(days=amount)
            if updated <= now: user["premium_until"] = None
            else: user["premium_until"] = updated.isoformat()
            result = f"premium_days_{action}={amount}"
            balance = user.get("premium_until") or "Imtiyozli a’zolik faol emas"
        audit(f"bonus_{action}", ADMIN_ID, target, result)
        save_state()
        kind_title = {"coins": "tanga", "wheel_spins": "omad aylantirish", "rerolls": "kartani almashtirish", "protection": "himoya", "mystery_boxes": "sirli quti", "premium_days": "a’zolik kunlari", "unlimited_wheel": "cheksiz omad", "unlimited_reroll": "cheksiz almashtirish", "unlimited_special": "cheksiz maxsus imkoniyat", "unlimited_protection": "cheksiz himoya", "unlimited_mystery_box": "cheksiz sirli quti"}.get(kind, kind)
        action_title = "berildi" if action == "give" else "qaytarildi"
        bot.send_message(ADMIN_ID, f"✅ {html.escape(str(USERS.get(target, {}).get('name', target)))} uchun {kind_title}: {action_title}.\nHozirgi holat: {balance}")
        try: bot.send_message(target, f"🎁 Sizga berilgan {kind_title} imtiyozi yangilandi.\nHozirgi holat: {balance}")
        except Exception: pass
    except Exception as exc:
        bot.send_message(ADMIN_ID, f"❌ Bonus ma’lumotlari noto‘g‘ri: {html.escape(str(exc))}\nMisol: <code>123456789 | tanga | 500 | berish</code>")

def btn_staff_panel(message):
    uid = message.from_user.id
    perms = ADMIN_PERMISSIONS.get(uid, {})
    kb = types.InlineKeyboardMarkup(row_width=1)
    if perms.get("rooms_view"): kb.add(types.InlineKeyboardButton("🏠 Xonalarni ko'rish", callback_data="staff_rooms"))
    if perms.get("rooms_kick"): kb.add(types.InlineKeyboardButton("🚫 Xonadan o'yinchi chiqarish", callback_data="staff_rooms_kick"))
    if perms.get("user_ban"): kb.add(types.InlineKeyboardButton("⛔ Foydalanuvchini bloklash", callback_data="staff_user_ban"))
    if perms.get("user_unban"): kb.add(types.InlineKeyboardButton("🔓 Blokdan chiqarish", callback_data="staff_user_unban"))
    if perms.get("stats_view"): kb.add(types.InlineKeyboardButton("📊 Statistika", callback_data="staff_stats"))
    if perms.get("reports_view"): kb.add(types.InlineKeyboardButton("🤬 Antimat tarixini ko'rish", callback_data="staff_reports"))
    if perms.get("broadcast"): kb.add(types.InlineKeyboardButton("📢 Xabar yuborish", callback_data="staff_broadcast"))
    bot.send_message(uid, "🛡️ <b>XODIM PANELI</b>\nSizga faqat biriktirilgan vazifalar ko'rsatiladi.", reply_markup=kb)

@bot.message_handler(func=lambda m: m.text == "🛡️ Xodim paneli")
def staff_panel_entry(message):
    if message.from_user.id in ADMIN_PERMISSIONS:
        btn_staff_panel(message)

@bot.callback_query_handler(func=lambda c: c.data.startswith("staff_"))
def staff_actions(call):
    uid = call.from_user.id
    perms = ADMIN_PERMISSIONS.get(uid, {})
    action = call.data[6:]
    if action == "rooms":
        if not perms.get("rooms_view"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        lines = [f"🏠 {code} — {len(room.get('players', {}))}/50 — {'oʼyinda' if room.get('started') else 'kutmoqda'}" for code, room in ROOMS.items()]
        bot.send_message(uid, "\n".join(lines) if lines else "Faol xonalar yo'q.")
    elif action == "rooms_kick":
        if not perms.get("rooms_kick"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        kb = types.InlineKeyboardMarkup(row_width=1)
        for code, room in ROOMS.items():
            kb.add(types.InlineKeyboardButton(f"{code} · {len(room.get('players', {}))}/50", callback_data=f"staff_room_{code}"))
        bot.send_message(uid, "Xonani tanlang:", reply_markup=kb)
    elif action.startswith("room_"):
        if not perms.get("rooms_kick"):
            bot.answer_callback_query(call.id, "Ruxsat yo'q.", show_alert=True); return
        code = action[5:]
        room = ROOMS.get(code)
        if not room:
            bot.answer_callback_query(call.id, "Xona topilmadi.", show_alert=True); return
        kb = types.InlineKeyboardMarkup(row_width=1)
        for pid, pl in room.get("players", {}).items():
            if not pl.get("is_ai") and pid != ADMIN_ID:
                kb.add(types.InlineKeyboardButton(f"🚫 {pl.get('name', 'Oyinchi')}", callback_data=f"staff_kick_{code}_{pid}"))
        bot.send_message(uid, f"{code}-xonadan chiqariladigan o'yinchini tanlang:", reply_markup=kb)
    elif action.startswith("kick_"):
        if not perms.get("rooms_kick"):
            bot.answer_callback_query(call.id, "Ruxsat yo'q.", show_alert=True); return
        parts = action.split("_")
        if len(parts) < 3:
            bot.answer_callback_query(call.id, "So'rov xato.", show_alert=True); return
        code, target = parts[1], int(parts[2])
        player = remove_room_player(code, target, "staff_kick")
        if not player:
            bot.answer_callback_query(call.id, "O'yinchi topilmadi.", show_alert=True); return
        try: bot.send_message(target, f"🚫 Siz {code}-xonadan moderator tomonidan chiqarildingiz.", reply_markup=main_kb(target))
        except Exception: pass
        audit("staff_room_kick", uid, target, f"xona={code}")
        bot.answer_callback_query(call.id, "O'yinchi chiqarildi.")
    elif action == "user_ban":
        if not perms.get("user_ban"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        msg = bot.send_message(uid, "Bloklanadigan foydalanuvchining Telegram ID raqamini yuboring:")
        bot.register_next_step_handler(msg, lambda m: step_staff_ban(m, uid))
    elif action == "user_unban":
        if not perms.get("user_unban"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        msg = bot.send_message(uid, "Blokdan chiqariladigan foydalanuvchining Telegram ID raqamini yuboring:")
        bot.register_next_step_handler(msg, lambda m: step_staff_unban(m, uid))
    elif action == "stats":
        if not perms.get("stats_view"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        bot.send_message(uid, f"📊 Foydalanuvchilar: {len(USERS)}\nXonalar: {len(ROOMS)}")
    elif action == "reports":
        if not perms.get("reports_view"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        lines = [f"{x.get('time')} — {x.get('name')} ({x.get('uid')}): {x.get('action')}" for x in ANTIMAT_HISTORY[-15:]]
        bot.send_message(uid, "\n".join(lines) if lines else "Tarix bo'sh.")
    elif action == "broadcast":
        if not perms.get("broadcast"):
            bot.answer_callback_query(call.id, "Bu vazifa sizga berilmagan.", show_alert=True); return
        msg = bot.send_message(uid, "Yuboriladigan xabar matnini kiriting:")
        bot.register_next_step_handler(msg, lambda m: staff_broadcast_step(m, uid))
    bot.answer_callback_query(call.id)

def step_staff_ban(message, actor_id):
    if not ADMIN_PERMISSIONS.get(actor_id, {}).get("user_ban"):
        return
    try:
        target = int((message.text or "").strip())
        if target == ADMIN_ID:
            bot.send_message(actor_id, "GENERAL bloklanmaydi."); return
        BANNED_USERS.add(target)
        active_code = USER_ROOM.get(target)
        if active_code and active_code in ROOMS: remove_room_player(active_code, target, "staff_ban")
        audit("staff_user_ban", actor_id, target, "xodim tomonidan bloklandi")
        try: bot.send_message(target, "⛔ Siz Bunker botidan bloklandingiz.")
        except Exception: pass
        bot.send_message(actor_id, f"⛔ {target} bloklandi.")
    except Exception:
        bot.send_message(actor_id, "ID noto'g'ri.")

def step_staff_unban(message, actor_id):
    if not ADMIN_PERMISSIONS.get(actor_id, {}).get("user_unban"):
        return
    try:
        target = int((message.text or "").strip())
        BANNED_USERS.discard(target)
        if target in USERS: USERS[target]["warnings"] = 0
        audit("staff_user_unban", actor_id, target, "xodim tomonidan blokdan chiqarildi")
        bot.send_message(actor_id, f"🔓 {target} blokdan chiqarildi.")
    except Exception:
        bot.send_message(actor_id, "ID noto'g'ri.")

def staff_broadcast_step(message, actor_id):
    if not ADMIN_PERMISSIONS.get(actor_id, {}).get("broadcast"):
        return
    sent = 0
    for target in list(USERS.keys()):
        try: bot.send_message(target, f"📢 <b>ADMINISTRATOR XABARI:</b>\n\n{html.escape(message.text or '')}"); sent += 1
        except Exception: pass
    audit("staff_broadcast", actor_id, details=f"sent={sent}")
    bot.send_message(actor_id, f"Yuborildi: {sent} ta foydalanuvchi.")

@bot.message_handler(func=lambda m: m.text == "🚪 Nazoratdan chiqish" and m.from_user.id == ADMIN_ID)
def admin_stop_watch(message):
    old = ADMIN_WATCH_ROOM.pop(ADMIN_ID, None)
    if old: audit("room_watch_stop", ADMIN_ID, details=old)
    bot.send_message(ADMIN_ID, "🔎 Nazorat rejimidan chiqdingiz." if old else "Hozir nazorat rejimi yoqilmagan.", reply_markup=main_kb(ADMIN_ID))


def step_admin_broadcast(message):
    sent = 0
    for uid in list(USERS.keys()):
        try:
            bot.send_message(uid, f"📢 <b>ADMINISTRATOR XABARI:</b>\n\n{message.text}")
            sent += 1
        except Exception:
            pass
    bot.send_message(ADMIN_ID, f"✅ Xabar <b>{sent}</b> ta foydalanuvchiga yuborildi!")

def step_admin_setchan(message):
    global REQUIRED_CHANNEL
    if ADMIN_INPUT_STATE.get(ADMIN_ID) != "set_channel":
        return
    channel = (message.text or "").strip()
    if not (channel.startswith("@") or channel.startswith("-100")):
        prompt = bot.send_message(ADMIN_ID, "❌ Kanal formati noto'g'ri. @kanal_nomi yoki -100... ko'rinishida yuboring. Qayta kiriting:")
        bot.register_next_step_handler(prompt, step_admin_setchan)
        return
    try:
        chat = bot.get_chat(channel)
        me = bot.get_me()
        bot_member = bot.get_chat_member(chat.id, me.id)
        if bot_member.status not in ["administrator", "creator"]:
            bot.send_message(ADMIN_ID, "⚠️ Bot bu kanalda administrator emas. Avval botni kanalga administrator qilib qo'shing, keyin qayta urinib ko'ring.", reply_markup=admin_panel_kb())
            ADMIN_INPUT_STATE.pop(ADMIN_ID, None)
            return
        REQUIRED_CHANNEL = channel
        SETTINGS["force_sub"] = True
        ADMIN_INPUT_STATE.pop(ADMIN_ID, None)
        bot.send_message(ADMIN_ID, f"✅ <b>Kanal muvaffaqiyatli o'rnatildi:</b> {chat.title} ({channel})\nMajburiy obuna yoqildi.", reply_markup=admin_panel_kb())
    except Exception:
        prompt = bot.send_message(ADMIN_ID, "❌ Kanal topilmadi yoki bot kanalni tekshira olmayapti. Kanal manzilini tekshirib, botni administrator qiling va qayta kiriting:")
        bot.register_next_step_handler(prompt, step_admin_setchan)

def step_admin_ban(message):
    try:
        tid = int((message.text or "").strip())
        if tid == ADMIN_ID:
            bot.send_message(ADMIN_ID, "GENERAL hisobini bloklab bo'lmaydi."); return
        BANNED_USERS.add(tid)
        code = USER_ROOM.get(tid)
        if code and code in ROOMS:
            remove_room_player(code, tid, "general_ban")
        audit("user_ban", ADMIN_ID, tid, "GENERAL tomonidan bloklandi")
        try: bot.send_message(tid, "⛔ Siz Bunker botidan bloklandingiz.")
        except Exception: pass
        bot.send_message(ADMIN_ID, f"⛔ <code>{tid}</code> bloklandi.")
    except Exception:
        bot.send_message(ADMIN_ID, "❌ Noto'g'ri ID.")

def step_admin_unban(message):
    try:
        tid = int((message.text or "").strip())
        was_banned = tid in BANNED_USERS
        BANNED_USERS.discard(tid)
        if tid in USERS:
            USERS[tid]["warnings"] = 0
        audit("user_unban", ADMIN_ID, tid, f"oldin_bloklangan={was_banned}")
        bot.send_message(ADMIN_ID, f"✅ <code>{tid}</code> blokdan chiqarildi!")
    except Exception:
        bot.send_message(ADMIN_ID, "❌ Noto'g'ri ID kiritildi.")

# ==================== XONA ICHIDAGI UMUMIY CHAT VA ANTIMAT ====================
@bot.message_handler(func=lambda m: True, content_types=["text"])
def handle_all_messages(message):
    uid = message.from_user.id
    if is_banned(uid):
        if message.chat.type != "private":
            try:
                bot.delete_message(message.chat.id, message.message_id)
            except Exception:
                pass
        return
    if handle_antimat(message):
        return

    if message.chat.type == "private":
        code = USER_ROOM.get(uid)
        if code and code in ROOMS and feature_is_enabled(ROOMS[code], "chat"):
            p = ROOMS[code]["players"].get(uid)
            if p:
                tag = "👻 [Kuzatuvchi]" if not p["alive"] else "💬"
                broadcast_room(code, f"{tag} <b>{html.escape(p['name'])}:</b> {html.escape(message.text or '')}", exclude_uid=uid)
        else:
            code = SPECTATOR_ROOM.get(uid)
            if code and code in ROOMS and feature_is_enabled(ROOMS[code], "chat"):
                name = ROOMS[code].get("spectators", {}).get(uid, "Tomoshabin")
                broadcast_room(code, f"👁️ <b>[Tomoshabin] {html.escape(name)}:</b> {html.escape(message.text or '')}", exclude_uid=uid)

# ==================== ISHGA TUSHIRISH ====================
if __name__ == "__main__":
    if not TOKEN:
        raise ValueError("BOT_TOKEN topilmadi! Render Environment bo'limiga BOT_TOKEN ni kiriting.")
    load_state()
    create_backup()
    threading.Thread(target=persistence_worker, daemon=True).start()
    threading.Thread(target=backup_worker, daemon=True).start()
    # Tiklangan o'yinlarda navbatni davom ettirish.
    for restored_code, restored_room in list(ROOMS.items()):
        if restored_room.get("started") and restored_room.get("turn_order") and not restored_room.get("voting_active"):
            threading.Thread(target=process_turns, args=(restored_code,), daemon=True).start()
        if restored_room.get("voting_active"):
            threading.Thread(target=vote_timeout_worker, args=(restored_code,), daemon=True).start()
        elif restored_room.get("last_chance_round"):
            def resume_last_chance(c=restored_code, r=restored_room):
                remaining = max(0, r.get("last_chance_deadline", 0) - time.time())
                time.sleep(remaining)
                start_last_chance_vote(c)
            threading.Thread(target=resume_last_chance, daemon=True).start()
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(skip_pending=True)

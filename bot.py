import os
import random
from threading import Thread
from flask import Flask
import telebot
from telebot import types
import data

TOKEN = os.environ.get("BOT_TOKEN")
bot = telebot.TeleBot(TOKEN)

# UptimeRobot uchun veb-server
app = Flask(__name__)

@app.route('/')
def home():
    return "Bunker O'yin Boti faol ishlamoqda!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

rooms = {}       # code: room_dict
user_room = {}   # user_id: code

CARD_NAMES = {
    "prof": "💼 Kasb",
    "health": "❤️ Sog'liq",
    "age": "🎂 Yosh va Jins",
    "hobby": "🎯 Xobbi",
    "phobia": "😱 Fobiya",
    "luggage": "🎒 Yukxalta",
    "special": "⚡ Maxsus karta"
}

def main_keyboard(in_room=False, is_host=False, started=False):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if not in_room:
        kb.add("➕ Xona yaratish (Boshlovchi)", "🔑 Xonaga qo'shilish")
    else:
        if not started:
            if is_host:
                kb.add("🚀 O'yinni boshlash")
            kb.add("👥 Xonadagilar", "🚪 Xonadan chiqish")
        else:
            kb.add("🃏 Mening kartalarim", "📋 Ochilgan kartalar")
            if is_host:
                kb.add("🔄 Yangi raund (Qayta tarqatish)")
            kb.add("🚪 O'yindan chiqish")
    return kb

def generate_room_code():
    while True:
        code = str(random.randint(1000, 9999))
        if code not in rooms:
            return code

def broadcast(code, text, reply_markup=None):
    if code not in rooms:
        return
    for uid in list(rooms[code]["players"].keys()):
        try:
            bot.send_message(uid, text, parse_mode="Markdown", reply_markup=reply_markup)
        except Exception:
            pass

def build_secret_card_text(player):
    c = player["cards"]
    rev = player["revealed"]
    def mark(k):
        return "✅" if k in rev else "🔒"
    return (
        "🤫 **SIZNING MAXFIY KARTALARINGIZ:**\n"
        "*(✅ - ochilgan, 🔒 - yopiq)*\n\n"
        f"{mark('prof')} **Kasb:** {c['prof']}\n"
        f"{mark('health')} **Sog'liq:** {c['health']}\n"
        f"{mark('age')} **Yosh/Jins:** {c['age']}\n"
        f"{mark('hobby')} **Xobbi:** {c['hobby']}\n"
        f"{mark('phobia')} **Fobiya:** {c['phobia']}\n"
        f"{mark('luggage')} **Yukxalta:** {c['luggage']}\n\n"
        f"{mark('special')} **Maxsus karta:** {c['special']}\n\n"
        "👇 *Navbatingiz kelganda kerakli kartani ochish uchun tugmani bosing:*"
    )

def build_secret_keyboard(player):
    kb = types.InlineKeyboardMarkup(row_width=2)
    rev = player["revealed"]
    btns = []
    for k, title in CARD_NAMES.items():
        if k not in rev:
            btns.append(types.InlineKeyboardButton(text=f"🔓 {title}", callback_data=f"rev_{k}"))
    kb.add(*btns)
    return kb

def deal_cards_to_room(code):
    room = rooms[code]
    room["started"] = True
    room["catastrophe"] = random.choice(data.CATASTROPHES)
    room["bunker"] = random.choice(data.BUNKER_INFO)

    p_ids = list(room["players"].keys())
    n = len(p_ids)

    # Jinslar muvozanatini ta'minlash (kamida 1-2 tasi boshqa jins)
    if n == 2:
        genders = ["Erkak", "Ayol"]
    else:
        min_each = max(1, n // 3)
        males = random.randint(min_each, n - min_each)
        females = n - males
        genders = ["Erkak"] * males + ["Ayol"] * females
    random.shuffle(genders)

    # Takrorlanmas kartalar to'plami
    profs = random.sample(data.PROFESSIONS, min(n, len(data.PROFESSIONS)))
    healths = random.sample(data.HEALTH, min(n, len(data.HEALTH)))
    hobbies = random.sample(data.HOBBIES, min(n, len(data.HOBBIES)))
    phobias = random.sample(data.PHOBIAS, min(n, len(data.PHOBIAS)))
    luggages = random.sample(data.LUGGAGE, min(n, len(data.LUGGAGE)))
    specials = random.sample(data.SPECIAL_CARDS, min(n, len(data.SPECIAL_CARDS)))

    for idx, pid in enumerate(p_ids):
        age = random.randint(19, 68)
        room["players"][pid]["revealed"] = set()
        room["players"][pid]["cards"] = {
            "prof": profs[idx % len(profs)],
            "health": healths[idx % len(healths)],
            "age": f"{genders[idx]}, {age} yosh",
            "hobby": hobbies[idx % len(hobbies)],
            "phobia": phobias[idx % len(phobias)],
            "luggage": luggages[idx % len(luggages)],
            "special": specials[idx % len(specials)]
        }

    bunker_slots = max(1, n // 2)
    intro_text = (
        f"🚨 **O'YIN BOSHLANDI! (Xona: {code})**\n\n"
        f"{room['catastrophe']}\n\n"
        f"{room['bunker']}\n\n"
        f"🏆 **Bunkerga joylar soni:** {n} kishidan faqat **{bunker_slots} kishi** kira oladi!"
    )

    for pid in p_ids:
        is_h = (pid == room["host"])
        bot.send_message(pid, intro_text, parse_mode="Markdown", reply_markup=main_keyboard(True, is_h, True))
        p_obj = room["players"][pid]
        bot.send_message(
            pid,
            build_secret_card_text(p_obj),
            parse_mode="Markdown",
            reply_markup=build_secret_keyboard(p_obj)
        )

@bot.message_handler(commands=['start'])
def start_handler(message):
    uid = message.from_user.id
    if uid in user_room:
        code = user_room[uid]
        if code in rooms:
            r = rooms[code]
            bot.send_message(
                uid,
                f"Siz **{code}**-xonadasiz.",
                parse_mode="Markdown",
                reply_markup=main_keyboard(True, r["host"] == uid, r["started"])
            )
            return
        else:
            del user_room[uid]

    bot.send_message(
        uid,
        "👋 **BUNKER o'yiniga xush kelibsiz!**\n\n"
        "• Bir kishi **'➕ Xona yaratish'** tugmasini bosib kod oladi.\n"
        "• Qolganlar **'🔑 Xonaga qo'shilish'** orqali o'sha kodni kiritadi.",
        parse_mode="Markdown",
        reply_markup=main_keyboard(False)
    )

@bot.message_handler(func=lambda m: m.text == "➕ Xona yaratish (Boshlovchi)")
def create_room(message):
    uid = message.from_user.id
    if uid in user_room:
        bot.send_message(uid, "Avval joriy xonadan chiqing!")
        return

    code = generate_room_code()
    rooms[code] = {
        "host": uid,
        "started": False,
        "catastrophe": "",
        "bunker": "",
        "players": {
            uid: {
                "name": message.from_user.first_name,
                "cards": {},
                "revealed": set()
            }
        }
    }
    user_room[uid] = code

    bot.send_message(
        uid,
        f"✅ **Xona yaratildi!**\n\n"
        f"🔑 Xona kodi: `{code}`\n"
        f"*(Ushbu kodni do'stlaringizga ayting, ular botga kirib qo'shilishsin)*\n\n"
        f"Hamma qo'shilgach **'🚀 O'yinni boshlash'** tugmasini bosing.",
        parse_mode="Markdown",
        reply_markup=main_keyboard(True, is_host=True, started=False)
    )

@bot.message_handler(func=lambda m: m.text == "🔑 Xonaga qo'shilish")
def join_prompt(message):
    uid = message.from_user.id
    if uid in user_room:
        bot.send_message(uid, "Siz allaqachon xonadasiz!")
        return
    msg = bot.send_message(uid, "🔢 4 xonali xona kodini kiriting:")
    bot.register_next_step_handler(msg, process_join_code)

def process_join_code(message):
    uid = message.from_user.id
    code = (message.text or "").strip()
    if code not in rooms:
        bot.send_message(uid, "❌ Bunday xona topilmadi. Kodni tekshirib qayta urining.", reply_markup=main_keyboard(False))
        return
    if rooms[code]["started"]:
        bot.send_message(uid, "⚠️ Bu xonada o'yin allaqachon boshlangan!", reply_markup=main_keyboard(False))
        return

    rooms[code]["players"][uid] = {
        "name": message.from_user.first_name,
        "cards": {},
        "revealed": set()
    }
    user_room[uid] = code

    count = len(rooms[code]["players"])
    bot.send_message(
        uid,
        f"✅ **{code}**-xonaga muvaffaqiyatli qo'shildingiz!\nBoshlovchi o'yinni boshlashini kuting.",
        parse_mode="Markdown",
        reply_markup=main_keyboard(True, is_host=False, started=False)
    )
    broadcast(code, f"👤 **{message.from_user.first_name}** xonaga qo'shildi! (Jami: {count} kishi)")

@bot.message_handler(func=lambda m: m.text == "👥 Xonadagilar")
def list_players(message):
    uid = message.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms:
        return
    players = rooms[code]["players"]
    names = "\n".join([f"• {p['name']}" for p in players.values()])
    bot.send_message(uid, f"👥 **Xonadagi o'yinchilar ({len(players)} kishi):**\n\n{names}", parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text in ["🚀 O'yinni boshlash", "🔄 Yangi raund (Qayta tarqatish)"])
def start_or_restart_game(message):
    uid = message.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms:
        return
    room = rooms[code]
    if room["host"] != uid:
        return
    if len(room["players"]) < 2:
        bot.send_message(uid, "⚠️ O'yinni boshlash uchun kamida 2 kishi bo'lishi kerak!")
        return

    deal_cards_to_room(code)

@bot.message_handler(func=lambda m: m.text == "🃏 Mening kartalarim")
def show_my_cards(message):
    uid = message.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms or not rooms[code]["started"]:
        return
    p_obj = rooms[code]["players"][uid]
    bot.send_message(
        uid,
        build_secret_card_text(p_obj),
        parse_mode="Markdown",
        reply_markup=build_secret_keyboard(p_obj)
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("rev_"))
def reveal_card_cb(call):
    uid = call.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms:
        bot.answer_callback_query(call.id, "Xona topilmadi!")
        return

    room = rooms[code]
    player = room["players"].get(uid)
    if not player:
        return

    key = call.data.split("_")[1]
    

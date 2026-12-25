import os
import re
import time
import random
import threading
from datetime import datetime
from flask import Flask
import telebot
from telebot import types

# ==================== ASOSIY SOZLAMALAR ====================
TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = 6643384657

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

# Admin boshqaruv tugmalari (barchasi Admin paneldan yoqib-o'chiriladi)
SETTINGS = {
    "voting": True,         # Yashirin ovoz berish
    "chat": True,           # Xona ichida umumiy chat
    "whisper": True,        # Yashirin maktub (pichirlash)
    "timer": True,          # Muhokama taymeri
    "auto_timer": True,     # 60+10 soniyalik avto-taymer
    "round_event": True,    # Raund hodisasi
    "last_word": True,      # 40 soniyalik oxirgi so'z
    "ai_bots": True,        # Aqlli AI botlar
    "random_room": True,    # Tasodifiy xona
    "group_mode": True,     # Guruh ichida o'ynash
    "referral": True,       # Referal (2 va 5 talik)
    "wheel": True,          # Omad barabani
    "reroll": True,         # Kartani almashtirish
    "antimat": True,        # Kuchaytirilgan avto-antimat va blok
    "force_sub": False,     # Majburiy obuna
    "maintenance": False    # Texnik ishlar rejimi
}
REQUIRED_CHANNEL = ""       # Masalan: @bunker_uz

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

def get_rank(wins):
    current = RANKS[0][1]
    for req, title in RANKS:
        if wins >= req:
            current = title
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
BAD_WORDS_PATTERNS = [
    r"s[i1!y*]+k", r"q[o0*]+t[o0a*]+q", r"am[i1*]*", r"jalab", r"j[a@*]l[a@*]b",
    r"p[i1!*]+d[a@*]+r", r"g[a@*]+nd[o0*]+n", r"b[l1!*]+y[a@*]+t", r"s[u*]+k[a@*]",
    r"x[u*]+y", r"p[i1!*]+z[d*]", r"y[e*]+b[a@*]", r"m[u*]+d[a@*]+k", r"sh[a@*]+l[a@*]+v",
    r"f[u*]+c[k*]", r"b[i1!*]+t[c*]+h", r"n[a@*]+x[u*]+y", r"d[a@*]+l[b*]+a[y*]+o[b*]",
    r"haromi", r"h[a@*]+r[o0*]+m[i1*]", r"itdan\s*tarqagan", r"onangni", r"otangni",
    r"singlingni", r"opangni", r"og'zingga", r"kot", r"k[o0*]+t", r"qo'toq"
]

def check_profanity(text):
    if not text:
        return False
    clean = text.lower()
    for pat in BAD_WORDS_PATTERNS:
        if re.search(pat, clean):
            return True
    return False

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
            "joined_at": datetime.now().strftime("%d.%m.%Y")
        }
    else:
        USERS[uid]["name"] = name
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
        return True

def handle_antimat(message):
    uid = message.from_user.id
    if uid == ADMIN_ID or not SETTINGS["antimat"]:
        return False
    text = message.text or message.caption or ""
    if check_profanity(text):
        u = get_user(uid, message.from_user.first_name)
        u["warnings"] += 1
        try:
            bot.delete_message(message.chat.id, message.message_id)
        except Exception:
            pass
        if u["warnings"] == 1:
            bot.send_message(
                uid,
                "⚠️ <b>OGOHLANTIRISH (1/2):</b>\n\n"
                "Botda so'kinish va haqorat qilish qat'iyan taqiqlangan!\n"
                "Yana <b>1 marta</b> takrorlansa, botdan avtomatik umrbod bloklanasiz!"
            )
            try:
                bot.send_message(
                    ADMIN_ID,
                    f"🚨 <b>Antimat ogohlantirish (1/2):</b>\n"
                    f"👤 {u['name']} (<code>{uid}</code>)\n"
                    f"💬 Matn: <i>{text}</i>"
                )
            except Exception:
                pass
        else:
            BANNED_USERS.add(uid)
            bot.send_message(
                uid,
                "🚫 <b>SIZ BLOKLANDINGIZ!</b>\n\n"
                "Ikkinchi marta haqoratli so'z ishlatganingiz sababli botdan avtomatik chetlatildingiz."
            )
            try:
                bot.send_message(
                    ADMIN_ID,
                    f"🔨 <b>AVTO-BLOK (2/2):</b>\n"
                    f"👤 {u['name']} (<code>{uid}</code>) bloklandi!\n"
                    f"💬 Matn: <i>{text}</i>"
                )
            except Exception:
                pass
        return True
    return False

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
    if room.get("group_id"):
        try:
            bot.send_message(room["group_id"], text)
        except Exception:
            pass

def build_certificate(winner_name, wins_count, cat_name, stability, cert_num):
    rank = get_rank(wins_count)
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
    if code not in ROOMS or not SETTINGS["ai_bots"]:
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
    room["history"] = []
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

# ==================== KLAVIATURA VA EKRAN MATNLARI ====================
def main_kb(uid):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if uid in USER_ROOM and USER_ROOM[uid] in ROOMS:
        code = USER_ROOM[uid]
        room = ROOMS[code]
        is_host = (room["host"] == uid)
        if not room["started"]:
            if is_host:
                kb.add("🚀 O'yinni boshlash", "🎭 Rejimni tanlash")
                if SETTINGS["ai_bots"]:
                    kb.add("🤖 + AI Bot qo'shish", "🚫 O'yinchini haydash")
                kb.add("📲 Do'stlarni taklif qilish", "👑 Boshlovchilikni berish")
            kb.add("👥 Xonadagilar", "🚪 Xonadan chiqish")
        else:
            p = room["players"].get(uid, {})
            if p.get("alive"):
                kb.add("🃏 Mening kartalarim", "📋 Ochilgan kartalar")
                if SETTINGS["whisper"]:
                    kb.add("🤫 Yashirin maktub")
            else:
                kb.add("📋 Ochilgan kartalar")
            if is_host:
                if SETTINGS["voting"]:
                    kb.add("🗳️ Ovoz berishni boshlash")
                if SETTINGS["timer"]:
                    kb.add("⏳ Muhokama taymeri")
                if SETTINGS["round_event"]:
                    kb.add("🌪️ Raund hodisasi")
                if SETTINGS["ai_bots"]:
                    kb.add("🤖 AI navbatini yurish")
                kb.add("🔄 Yangi raund", "🚫 O'yinchini haydash")
            kb.add("🚪 Xonadan chiqish")
    else:
        kb.add("➕ Xona yaratish", "🔑 Kod bilan kirish")
        if SETTINGS["random_room"]:
            kb.add("🎲 Tasodifiy xona")
        kb.add("👤 Mening profilim", "🏆 Top 10 reyting")
        if SETTINGS["referral"]:
            kb.add("🎁 Do'st taklif qilish")
        kb.add("📖 O'yin qoidalari")
        if uid == ADMIN_ID:
            kb.add("👑 Admin panel")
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
    if SETTINGS["reroll"] and u.get("rerolls", 0) > 0:
        kb.add(types.InlineKeyboardButton(f"🔄 Kartani almashtirish ({u['rerolls']} ta)", callback_data="use_reroll"))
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
        if param.startswith("ref_") and is_new and SETTINGS["referral"]:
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
                        bot.send_message(ref_id, "🔄 <b>Super bonus!</b> 5 ta do'st taklif qilganingiz uchun <b>1 ta Karta almashtirish</b> huquqi berildi!")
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
    if uid in USER_ROOM:
        bot.send_message(uid, "⚠️ Avval joriy xonadan chiqing!", reply_markup=main_kb(uid))
        return
    room = ROOMS[code]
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
    bot.send_message(uid, f"✅ <b>{code}</b>-xonaga qo'shildingiz! Boshlovchi o'yinni boshlashini kuting.", reply_markup=main_kb(uid))
    broadcast_room(code, f"👤 <b>{name}</b> xonaga qo'shildi! (Jami: {len(room['players'])} kishi)", exclude_uid=uid)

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
        "players": {
            uid: {
                "name": message.from_user.first_name,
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
    if code not in ROOMS:
        bot.send_message(uid, "❌ Bunday xona topilmadi.", reply_markup=main_kb(uid))
        return
    if ROOMS[code]["started"]:
        bot.send_message(uid, "⚠️ Bu xonada o'yin allaqachon boshlangan!", reply_markup=main_kb(uid))
        return
    join_room_logic(uid, message.from_user.first_name, code)

@bot.message_handler(func=lambda m: m.text == "🎲 Tasodifiy xona")
def btn_random_room(message):
    uid = message.from_user.id
    if not SETTINGS["random_room"] or is_banned(uid):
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
            "players": {}
        }
        for pid in players_batch:
            pname = get_user(pid)["name"]
            ROOMS[code]["players"][pid] = {
                "name": pname, "is_ai": False, "alive": True,
                "cards": {}, "revealed": set(), "special_used": False,
                "immunity": False, "double_vote": False, "muted_vote": False
            }
            USER_ROOM[pid] = code
            bot.send_message(pid, f"🎲 <b>Tasodifiy xona topildi! (Xona: {code})</b>\nO'yinchilar yig'ildi!", reply_markup=main_kb(pid))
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
    if not code or ROOMS[code]["host"] != uid or not SETTINGS["ai_bots"]:
        return
    if len(ROOMS[code]["players"]) >= 21:
        bot.send_message(uid, "⚠️ Xonada maksimal 21 ta o'yinchi bo'lishi mumkin!")
        return
    ai_name = add_ai_to_room(code)
    broadcast_room(code, f"🤖 Xonaga sun'iy o'yinchi qo'shildi: <b>{ai_name}</b> (Jami: {len(ROOMS[code]['players'])} kishi)")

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

@bot.message_handler(func=lambda m: m.text == "🤖 AI navbatini yurish")
def btn_ai_turn(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if code and ROOMS[code]["host"] == uid:
        ai_take_turn(code)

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
    if k in p["revealed"]:
        bot.answer_callback_query(call.id, "Bu karta ochilgan!")
        return
    p["revealed"].add(k)
    room["history"].append(f"• {p['name']}: {CARD_TITLES[k]} ({p['cards'][k]}) ochdi")
    bot.answer_callback_query(call.id, f"{CARD_TITLES[k]} ochildi!")
    bot.edit_message_text(secret_cards_text(p), uid, call.message.message_id, reply_markup=secret_cards_kb(uid, p))
    broadcast_room(code, f"🔓 <b>{p['name']}</b> o'z kartasini ochdi:\n<b>{CARD_TITLES[k]}:</b> {p['cards'][k]}")

@bot.callback_query_handler(func=lambda c: c.data == "use_special")
def cb_use_special(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or code not in ROOMS:
        return
    room = ROOMS[code]
    p = room["players"].get(uid)
    if not p or not p["alive"] or p.get("special_used"):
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
    if p.get("special_used"):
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

@bot.callback_query_handler(func=lambda c: c.data == "use_reroll")
def cb_use_reroll(call):
    uid = call.from_user.id
    u = get_user(uid)
    if u.get("rerolls", 0) <= 0:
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
    if not code or u.get("rerolls", 0) <= 0:
        return
    k = call.data.split("_")[1]
    u["rerolls"] -= 1
    room = ROOMS[code]
    bank = DATA_UZBEK if room["mode"] == "uzbek" else (DATA_COSMIC if room["mode"] == "cosmic" else DATA_CLASSIC)
    mapping = {"prof": "professions", "health": "health", "hobby": "hobbies", "phobia": "phobias", "luggage": "luggage", "trait": "traits"}
    room["players"][uid]["cards"][k] = random.choice(bank[mapping[k]])
    bot.delete_message(uid, call.message.message_id)
    bot.send_message(uid, f"✅ <b>{CARD_TITLES[k]}</b> kartangiz muvaffaqiyatli almashtirildi!\n\n" + secret_cards_text(room["players"][uid]))

# ==================== OVOZ BERISH, 40 SONIYALIK OXIRGI SO'Z VA YAKUN ====================
@bot.message_handler(func=lambda m: m.text == "🗳️ Ovoz berishni boshlash")
def btn_start_vote(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if not code or ROOMS[code]["host"] != uid or not SETTINGS["voting"]:
        return
    room = ROOMS[code]
    room["votes"] = {}
    room["voting_active"] = True
    alive = [(pid, p) for pid, p in room["players"].items() if p["alive"]]

    for pid, p in alive:
        if p.get("is_ai") and not p.get("muted_vote"):
            targets = [tid for tid, _ in alive if tid != pid]
            if targets:
                room["votes"][pid] = (random.choice(targets), 1)

    kb = types.InlineKeyboardMarkup(row_width=1)
    for pid, p in alive:
        kb.add(types.InlineKeyboardButton(f"❌ {p['name']}", callback_data=f"vote_{pid}"))

    for pid, p in alive:
        if p.get("is_ai"):
            continue
        if p.get("muted_vote"):
            p["muted_vote"] = False
            bot.send_message(pid, "🚫 Siz maxsus karta tufayli bu raundda ovoz bera olmaysiz!")
        else:
            bot.send_message(pid, "🗳️ <b>OVOZ BERISH BOSHLANDI!</b>\nBunkerga kirmasligi kerak bo'lgan odamni tanlang:", reply_markup=kb)

    if SETTINGS["auto_timer"]:
        threading.Thread(target=vote_timeout_worker, args=(code,), daemon=True).start()

def vote_timeout_worker(code):
    time.sleep(60)
    if code not in ROOMS or not ROOMS[code].get("voting_active"):
        return
    broadcast_room(code, "⏳ <b>OGOHLANTIRISH:</b> Ovoz berish yakunlanishiga <b>10 soniya</b> qoldi!")
    time.sleep(10)
    if code in ROOMS and ROOMS[code].get("voting_active"):
        finish_voting(code)

@bot.callback_query_handler(func=lambda c: c.data.startswith("vote_"))
def cb_cast_vote(call):
    uid = call.from_user.id
    code = USER_ROOM.get(uid)
    if not code or not ROOMS[code].get("voting_active"):
        return
    room = ROOMS[code]
    p = room["players"].get(uid)
    if not p or not p["alive"] or uid in room["votes"]:
        bot.answer_callback_query(call.id, "Siz ovoz berib bo'lgansiz!")
        return
    tid = int(call.data.split("_")[1])
    weight = 2 if p.get("double_vote") else 1
    p["double_vote"] = False
    room["votes"][uid] = (tid, weight)
    bot.answer_callback_query(call.id, "✅ Ovozingiz qabul qilindi!")
    bot.edit_message_text("✅ Siz yashirin ovoz berdingiz. Qolganlar kutilmoqda...", uid, call.message.message_id)

    alive_humans = [pid for pid, pl in room["players"].items() if pl["alive"] and not pl.get("is_ai")]
    if all(pid in room["votes"] for pid in alive_humans):
        finish_voting(code)

def finish_voting(code):
    room = ROOMS[code]
    room["voting_active"] = False
    tally = {}
    for voter, (tid, w) in room["votes"].items():
        tp = room["players"].get(tid)
        if tp and tp.get("immunity"):
            continue
        tally[tid] = tally.get(tid, 0) + w

    for p in room["players"].values():
        p["immunity"] = False

    if not tally:
        broadcast_room(code, "⚖️ Hech kimga ovoz o'tmadi! Keyingi raundga o'ting.")
        return

    max_v = max(tally.values())
    tied = [tid for tid, v in tally.items() if v == max_v]
    if len(tied) > 1 and SETTINGS.get("duel", True):
        names_tied = " va ".join([room["players"][tid]["name"] for tid in tied])
        broadcast_room(code, f"⚖️ <b>DURANG (SUD DUELI):</b> {names_tied} teng ovoz oldi! 30 soniya himoya nutqi va qayta ovoz bering!")
        return

    kicked_id = tied[0]
    kp = room["players"][kicked_id]
    kp["alive"] = False

    all_cards = "\n".join([f"• <b>{CARD_TITLES[k]}:</b> {kp['cards'][k]}" for k in CARD_TITLES])
    broadcast_room(
        code,
        f"🚪 <b>OVOZ BERISH NATIJASI:</b>\n\n"
        f"❌ <b>{kp['name']}</b> bunkerdan chiqarib yuborildi! ({tally[kicked_id]} ovoz)\n\n"
        f"🔓 <b>Uning BARCHA kartalari ochildi:</b>\n{all_cards}\n\n"
        f"👻 <i>{kp['name']} endi Kuzatuvchi sifatida xona chatida qolishi va kuzatishi mumkin!</i>"
    )
    if not kp.get("is_ai"):
        u = get_user(kicked_id)
        u["losses"] += 1
        bot.send_message(kicked_id, "👻 Siz o'yindan chiqdingiz, lekin <b>Kuzatuvchi</b> sifatida xonada qolib chatda yozishingiz mumkin!", reply_markup=main_kb(kicked_id))
        if SETTINGS["last_word"]:
            bot.send_message(kicked_id, "🎤 <b>OXIRGI SO'Z (40 soniya):</b> Chatga oxirgi fikringizni yozishingiz mumkin!")
            threading.Thread(target=last_word_timer, args=(code, kp["name"]), daemon=True).start()

    alive_now = [(pid, p) for pid, p in room["players"].items() if p["alive"]]
    slots = max(1, len(room["players"]) // 2)
    if len(alive_now) <= slots:
        end_game_winners(code, alive_now)

def last_word_timer(code, name):
    time.sleep(30)
    if code in ROOMS:
        broadcast_room(code, f"⏳ <b>{name}</b> ning oxirgi so'ziga <b>10 soniya</b> qoldi!")
    time.sleep(10)
    if code in ROOMS:
        broadcast_room(code, f"🔇 <b>{name}</b> ning oxirgi so'z vaqti tugadi.")

def end_game_winners(code, winners):
    room = ROOMS[code]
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
        cert_text = build_certificate(p["name"], u["wins"], room["catastrophe"], stability, cert_num)
        u["certs"].append(cert_text)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("📣 Sertifikatni ulashish", url=f"https://t.me/share/url?url=https://t.me/{bot_user}&text=🏆 Men Bunker o'yinida g'olib bo'ldim! Harbiy unvonim: {get_rank(u['wins'])}"))
        bot.send_message(pid, cert_text, reply_markup=kb)
        bot.send_message(pid, "🎖️ Yangi o'yin boshlash uchun tugmalardan foydalaning:", reply_markup=main_kb(pid))

# ==================== TAYMER, RAUND HODISASI, HAYDASH, BOSHLOVCHILIK ====================
@bot.message_handler(func=lambda m: m.text == "⏳ Muhokama taymeri")
def btn_timer_menu(message):
    uid = message.from_user.id
    code = USER_ROOM.get(uid)
    if code and ROOMS[code]["host"] == uid and SETTINGS["timer"]:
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
    if not code or ROOMS[code]["host"] != uid or not SETTINGS["round_event"]:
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
    if not code or not SETTINGS["whisper"]:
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
        f"👤 <b>SHAXSIY PROFIL: {u['name']}</b>\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"🎖️ <b>Harbiy unvon:</b> {get_rank(u['wins'])}\n\n"
        f"🎮 Jami o'yinlar: <b>{total}</b>\n"
        f"🏆 G'alabalar: <b>{u['wins']}</b>\n"
        f"💀 Mag'lubiyatlar: <b>{u['losses']}</b>\n"
        f"📈 G'alaba foizi: <b>{win_rate}%</b>\n"
        f"📜 Sertifikatlar: <b>{len(u['certs'])} ta</b>\n"
        f"👥 Taklif qilgan do'stlar: <b>{u['refs']} ta</b>\n\n"
        f"🎰 Omad barabani zaxirasi: <b>{u['wheel_spins']} ta</b>\n"
        f"🔄 Karta almashtirish zaxirasi: <b>{u['rerolls']} ta</b>"
    )
    kb = types.InlineKeyboardMarkup()
    if SETTINGS["wheel"] and u["wheel_spins"] > 0:
        kb.add(types.InlineKeyboardButton("🎰 OMAD BARABANINI AYLANTIRISH!", callback_data="spin_wheel"))
    if u["certs"]:
        kb.add(types.InlineKeyboardButton("📜 Oxirgi sertifikatni ko'rish", callback_data="view_cert"))
    bot.send_message(uid, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "spin_wheel")
def cb_spin_wheel(call):
    uid = call.from_user.id
    u = get_user(uid)
    if u["wheel_spins"] <= 0:
        return
    u["wheel_spins"] -= 1
    prizes = [
        ("win", "🏆 +1 G'alaba ochkosi qo'shildi!"),
        ("reroll", "🔄 +1 ta Kartani almashtirish huquqi berildi!"),
        ("spin", "🎰 Yana +1 ta bepul Omad Barabani tushdi!"),
        ("empty", "💨 Afsus, bu safar bo'sh katak tushdi!")
    ]
    code_p, desc = random.choice(prizes)
    if code_p == "win":
        u["wins"] += 1
    elif code_p == "reroll":
        u["rerolls"] += 1
    elif code_p == "spin":
        u["wheel_spins"] += 1
    bot.answer_callback_query(call.id, "Baraban aylandi!")
    bot.send_message(uid, f"🎰 <b>OMAD BARABANI NATIJASI:</b>\n\n{desc}")

@bot.callback_query_handler(func=lambda c: c.data == "view_cert")
def cb_view_cert(call):
    u = get_user(call.from_user.id)
    if u["certs"]:
        bot.send_message(call.from_user.id, u["certs"][-1])

@bot.message_handler(func=lambda m: m.text == "🏆 Top 10 reyting")
def btn_top10(message):
    sorted_u = sorted(USERS.values(), key=lambda x: x["wins"], reverse=True)[:10]
    lines = ["🏆 <b>ENG KUCHLI 10 TA O'YINCHI:</b>\n"]
    medals = ["🥇", "🥈", "🥉"]
    for idx, u in enumerate(sorted_u):
        m = medals[idx] if idx < 3 else f"{idx+1}."
        lines.append(f"{m} <b>{u['name']}</b> — {u['wins']} g'alaba ({get_rank(u['wins'])})")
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

@bot.message_handler(func=lambda m: m.text == "👥 Xonadagilar")
def btn_room_players(message):
    code = USER_ROOM.get(message.from_user.id)
    if code and code in ROOMS:
        plist = [f"{'🟢' if p['alive'] else '👻'} {p['name']}" for p in ROOMS[code]["players"].values()]
        bot.send_message(message.from_user.id, f"👥 <b>Xonadagilar ({code}):</b>\n\n" + "\n".join(plist))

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
        p = ROOMS[code]["players"].pop(uid, None)
        humans_left = [pid for pid, pl in ROOMS[code]["players"].items() if not pl.get("is_ai")]
        if not humans_left:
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
    if message.chat.type == "private" or not SETTINGS["group_mode"]:
        return
    gid = message.chat.id
    code = generate_room_code()
    uid = message.from_user.id
    ROOMS[code] = {
        "host": uid, "mode": "classic", "started": False, "group_id": gid,
        "catastrophe": "", "bunker": "", "votes": {}, "voting_active": False, "history": [],
        "players": {
            uid: {"name": message.from_user.first_name, "is_ai": False, "alive": True,
                  "cards": {}, "revealed": set(), "special_used": False, "immunity": False, "double_vote": False, "muted_vote": False}
        }
    }
    USER_ROOM[uid] = code
    GROUP_ROOM[gid] = code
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
    if uid in ROOMS[code]["players"]:
        bot.answer_callback_query(call.id, "Siz allaqachon o'yindasiz!")
        return
    try:
        bot.send_message(uid, f"✅ Siz guruhdagi <b>{code}</b>-xonaga qo'shildingiz!", reply_markup=main_kb(uid))
    except Exception:
        bot.answer_callback_query(call.id, "⚠️ Avval botga kirib START tugmasini bosing!", show_alert=True)
        return
    ROOMS[code]["players"][uid] = {
        "name": call.from_user.first_name, "is_ai": False, "alive": True,
        "cards": {}, "revealed": set(), "special_used": False, "immunity": False, "double_vote": False, "muted_vote": False
    }
    USER_ROOM[uid] = code
    bot.answer_callback_query(call.id, "✅ Qo'shildingiz!")
    bot.send_message(call.message.chat.id, f"👤 <b>{call.from_user.first_name}</b> qo'shildi! (Jami: {len(ROOMS[code]['players'])} kishi)")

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
        "ai_bots": "🤖 AI Botlar",
        "random_room": "🎲 Tasodifiy xona",
        "group_mode": "👥 Guruh rejimi",
        "referral": "🎁 Referal",
        "wheel": "🎰 Omad barabani",
        "reroll": "🔄 Almashtirish",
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
    kb.add(
        types.InlineKeyboardButton("📢 Kanal o'rnatish", callback_data="adm_setchan"),
        types.InlineKeyboardButton("🔓 Blokdan chiqarish", callback_data="adm_unban")
    )
    return kb

@bot.message_handler(func=lambda m: m.text == "👑 Admin panel" and m.from_user.id == ADMIN_ID)
def btn_admin_panel(message):
    bot.send_message(ADMIN_ID, "👑 <b>ADMIN BOSHQARUV MARKAZI:</b>\nBarcha funksiyalarni shu yerdan yoqib-o'chiring:", reply_markup=admin_panel_kb())

@bot.callback_query_handler(func=lambda c: c.data.startswith("adm_") and c.from_user.id == ADMIN_ID)
def cb_admin_actions(call):
    data_str = call.data
    if data_str.startswith("adm_tog_"):
        key = data_str.replace("adm_tog_", "")
        SETTINGS[key] = not SETTINGS[key]
        bot.answer_callback_query(call.id, f"{key} -> {'YOQILDI ✅' if SETTINGS[key] else 'OCHIRILDI ❌'}")
        bot.edit_message_reply_markup(ADMIN_ID, call.message.message_id, reply_markup=admin_panel_kb())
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
        msg = bot.send_message(ADMIN_ID, "📢 Majburiy obuna kanalini kiriting (masalan: @kanal_nomi):")
        bot.register_next_step_handler(msg, step_admin_setchan)
    elif data_str == "adm_unban":
        msg = bot.send_message(ADMIN_ID, "🔓 Blokdan chiqariladigan foydalanuvchi ID raqamini kiriting:")
        bot.register_next_step_handler(msg, step_admin_unban)

def step_admin_broadcast(message):
    sent = 0
    for uid in list(USERS.keys()):
        try:
            bot.send_message(uid, f"📢 <b>ADMIN XABARI:</b>\n\n{message.text}")
            sent += 1
        except Exception:
            pass
    bot.send_message(ADMIN_ID, f"✅ Xabar <b>{sent}</b> ta foydalanuvchiga yuborildi!")

def step_admin_setchan(message):
    global REQUIRED_CHANNEL
    REQUIRED_CHANNEL = (message.text or "").strip()
    bot.send_message(ADMIN_ID, f"✅ Majburiy obuna kanali saqlandi: <b>{REQUIRED_CHANNEL}</b>")

def step_admin_unban(message):
    try:
        tid = int((message.text or "").strip())
        BANNED_USERS.discard(tid)
        if tid in USERS:
            USERS[tid]["warnings"] = 0
        bot.send_message(ADMIN_ID, f"✅ <code>{tid}</code> blokdan chiqarildi!")
    except Exception:
        bot.send_message(ADMIN_ID, "❌ Noto'g'ri ID kiritildi.")

# ==================== XONA ICHIDAGI UMUMIY CHAT VA ANTIMAT ====================
@bot.message_handler(func=lambda m: True, content_types=["text"])
def handle_all_messages(message):
    uid = message.from_user.id
    if is_banned(uid):
        return
    if handle_antimat(message):
        return

    if message.chat.type == "private" and SETTINGS["chat"]:
        code = USER_ROOM.get(uid)
        if code and code in ROOMS:
            p = ROOMS[code]["players"].get(uid)
            if p:
                tag = "👻 [Kuzatuvchi]" if not p["alive"] else "💬"
                broadcast_room(code, f"{tag} <b>{p['name']}:</b> {message.text}", exclude_uid=uid)

# ==================== ISHGA TUSHIRISH ====================
if __name__ == "__main__":
    if not TOKEN:
        raise ValueError("BOT_TOKEN topilmadi! Render Environment bo'limiga BOT_TOKEN ni kiriting.")
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(skip_pending=True)

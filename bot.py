import os
import random
from threading import Thread
from flask import Flask
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = 6643384657

bot = telebot.TeleBot(TOKEN)

# Render Web Service uchun veb-server
app = Flask(__name__)

@app.route('/')
def home():
    return "Bunker O'yin Boti faol ishlamoqda!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# ================= KENGAYTIRILGAN O'YIN BAZASI =================

CATASTROPHES = [
    "🧟‍♂️ ZOMBI APOKALIPSISI: Noma'lum virus odamlarni zombiga aylantirmoqda. Tashqariga 1 yil chiqib bo'lmaydi.",
    "☢️ YADROVIY URUSH: Yer yuzida radiatsiya darajasi o'ta yuqori. Bunkerdan 2 yil chiqish imkonsiz.",
    "🥶 ABADIY QISH: Harorat -65°C gacha tushib ketdi. Muzlik davri boshlandi, 1.5 yil chidash kerak.",
    "🌊 BUYUK SUV TOSHQINI: Butun quruqlikni suv bosdi. Bunker suv ostida qolgan, 1 yildan keyin suv pasayadi.",
    "🤖 SUN'IY INTELLEKT ISYONI: Aqlli mashinalar insoniyatni ovlamoqda. 1 yil yashirinib yashash shart.",
    "☄️ METEORIT QULASHI: Osmonni qalin chang qopladi, quyosh nuri yo'q. O'simliklar o'smayapti (2 yil).",
    "🌋 SUPER VULQONLAR UYG'ONISHI: Havo zaharli gaz va kul bilan to'lgan. Filtrsiz nafas olish o'limga olib keladi (1.5 yil).",
    "👽 O'ZGA SAYYORAlIKLAR BOSQINI: Noma'lum kemalar barcha shaharlarni vayron qilmoqda. 1 yil yer ostida yashirinish shart.",
    "🦠 QADIMIY MUZLIK VIRUSI: Muzliklar erib, davosi yo'q xavfli infeksiya tarqaldi. Karantin muddati — 1 yil.",
    "☀️ QUYOSH BO'RONI: Kuchli radiatsiya barcha elektr tarmoqlarini kuydirdi va quyosh nuri terini kuydirmoqda (1 yil).",
    "🦗 MUTANT HASHAROTLAR BOSQINI: Ulkan va zaharli hasharotlar barcha ekinlar va tirik jonlarni yeb bitirmoqda (1.5 yil).",
    "🌪️ TINIMSIZ BO'RONLAR DAVRI: Tashqarida soatiga 250 km tezlikdagi dovul va kislotali yomg'irlar yog'moqda (1 yil)."
]

BUNKER_INFO = [
    "🏠 Bunker 50 kv.m. Oziq-ovqat 2 yilga yetadi, lekin suv tozalash filtri buzilgan.",
    "🏠 Bunker juda keng, issiqxona (teplitsa) bor, lekin tibbiy dorilar umuman yo'q.",
    "🏠 Bunkerda qurol-yarog' ombori va generator bor, biroq havo almashtirish tizimi tez-tez o'chib qoladi.",
    "🏠 Bunker eski, devorlaridan suv sizib kiradi, lekin ichida mukammal jarrohlik xonasi bor.",
    "🏠 Bunker zamonaviy, hamma sharoit bor, lekin elektr energiyasi faqat qo'l generatori orqali olinadi.",
    "🏠 Bunkerda ulkan kutubxona va ustaxona bor, lekin oziq-ovqat zaxirasi faqat yarim yilga yetadi.",
    "🏠 Bunker yerning juda chuqur qismida joylashgan, juda issiq, lekin qurol-yarog' va himoya vositalari yo'q.",
    "🏠 Bunkerda baliq yetishtirish hovuzi va quyosh batareyalari bor, lekin eshik qulfi buzilgan (ichkaridan ta'mirlash kerak).",
    "🏠 Bunker sobiq harbiy baza: o'q-dori va konserva ko'p, lekin chiroqlar ishlamaydi (doimiy qorong'ulik).",
    "🏠 Bunkerda 5 yillik toza suv va dori-darmon bor, lekin isitish tizimi ishlamaydi (ichkari juda sovuq).",
    "🏠 Bunker kichik va tor, lekin tashqari bilan aloqa qiluvchi kuchli radiostansiya va kompyuterlar bor.",
    "🏠 Bunkerda barcha qulayliklar bor, lekin omborda kalamushlar ko'payib ketgan, ovqatni asrash qiyin."
]

PROFESSIONS = [
    "Jarroh (10 yillik tajriba)", "Somsapaz", "Taksist (Cobalt'i bor)",
    "Elektrik", "Harbiy snayper", "Veterinar", "Quruvchi-muhandis",
    "TikToker (1 mln obunachisi bor)", "Kimyogar", "Psixolog",
    "O't o'chiruvchi", "Fermer (dehqon)", "Payvandchi (svarkachi)",
    "Dasturchi", "Oshpaz", "Sartarosh", "Siyosatchi (deputat)",
    "Biolog-olim", "Mexanik (avtousta)", "Musiqachi",
    "Stomatolog (tish shifokori)", "Santexnik", "Novvoy",
    "Geolog (yer osti mutaxassisi)", "Hamshira", "Qassob",
    "Buxgalter", "Sport murabbiyi (fitnes)", "Ovchi-o'rmonchi",
    "Duradgor (mebel ustasi)", "Farmatsevt (dorishunos)", "Sudya",
    "To'y boshlovchisi (tamada)", "Astronom", "Harbiy uchuvchi",
    "Ekolog", "Tikuvchi-dizayner", "Qo'riqchi (oxrana)"
]

HEALTH = [
    "Mutlaqo sog'lom (100%)", "Astma (nafas qisishi bor)", "Ko'zi -5 (ko'zoynaksiz ko'rmaydi)",
    "Yuragi zaif (asabiylashish mumkin emas)", "Allergiya (chang va hayvonlarga)",
    "Bepusht (farzand ko'ra olmaydi)", "Oshqozon yarasi (parhez kerak)",
    "Immuniteti juda kuchli", "Oyog'i singan (gipsda)", "Qandli diabet",
    "Uyqusizlik (insomniya)", "Sog'lom, lekin tez shamollaydi",
    "Gipertoniya (qon bosimi tez ko'tariladi)", "Karlik (bir qulog'i eshitmaydi)",
    "Bel churrasi (grija — og'ir ko'tarish mumkin emas)", "Zaharlanishga qarshi kuchli immunitet",
    "Kamqonlik (tez charchab qoladi)", "Qo'li singan (bir qo'li ishlamaydi)",
    "A'lo darajadagi ko'rish va eshitish qobiliyati", "Tishlari og'riydi (davolash kerak)",
    "Migren (tez-tez boshi qattiq og'riydi)", "Juda baquvvat va chidamli tana",
    "Yengil shamollash (yo'tali bor)", "Panik ataka (qo'rqqanda qotib qoladi)",
    "Rang ajrata olmaydi (daltonik)", "Sog'lom, lekin juda kam ovqat yeydi",
    "Buyrak og'rig'i (sovuqda yurish mumkin emas)", "O'tmishdagi jarohat sabab oqsoqlanib yuradi",
    "Gastrit (achchiq va quruq ovqat yeya olmaydi)", "Asab tizimi juda mustahkam"
]

HOBBIES = [
    "Ovchilik va merganlik", "Birinchi tibbiy yordam ko'rsatish", "Gitara chalish va qo'shiq aytish",
    "Shaxmat o'ynash", "Qo'l jangi (karate)", "O'simliklar yetishtirish",
    "Buzilgan texnikalarni tuzatish", "Pazandachilik", "Tikuvchilik",
    "Hech qanday xobbisi yo'q", "Baliq ovlash", "Kitob o'qish (ensiklopediyalar)",
    "Boks va og'ir atletika", "Qulflarni kalitsiz ochish", "Dorivor o'tlarni bilish",
    "Rasm chizish", "Yoga va meditatsiya", "Kompyuter o'yinlari",
    "Zamburug'larni ajratish (zaharli va yeyishli)", "Radio va ratsiya yig'ish",
    "Kulolchilik (idish yasash)", "Asalarichilik", "Latifa va hikoyalar aytish",
    "Yugurish (marafonchi)", "Kimyoviy tajribalar o'tkazish", "Kartada fokus ko'rsatish",
    "Qilichbozlik va pichoq uloqtirish", "Munajjimlik (yulduzlarga qarab yo'l topish)",
    "Uyda pishloq va yogurt tayyorlash", "Duradgorlik (yog'ochdan narsa yasash)"
]

PHOBIAS = [
    "Klaustrofobiya (yopiq va tor joydan qo'rqadi)", "Niktofobiya (qorong'ulikdan qo'rqadi)",
    "Gemofobiya (qondan qo'rqadi)", "Araxnofobiya (o'rgimchaklardan qo'rqadi)",
    "Akvafobiya (suvdan qo'rqadi)", "Fobiyasi yo'q (hech narsadan qo'rqmaydi)",
    "Odamlar ko'p joydan qo'rqadi", "Balandlikdan qo'rqadi",
    "Mikroblardan qo'rqadi (mizofobiya)", "Yolg'izlikdan qo'rqadi",
    "Pirofobiya (olovdan qattiq qo'rqadi)", "Kalamush va sichqonlardan qo'rqadi",
    "Baland ovoz va portlashlardan qo'rqadi", "Ukol va tibbiy asboblardan qo'rqadi",
    "Begona ovqatdan zaharlanishdan qo'rqadi", "O'lim haqida gapirishdan vahimaga tushadi",
    "Hasharotlardan qo'rqadi (entomofobiya)", "Qaror qabul qilishdan qo'rqadi",
    "Texnika va elektr tokidan qo'rqadi", "Uxlashdan qo'rqadi (tushida o'lib qolishdan)",
    "Soyalardan qo'rqadi", "O'tkir tig'li narsalardan (pichoq, qaychi) qo'rqadi",
    "Chang va ifloslikdan qo'rqadi", "Fobiyasi yo'q (temir asabli)",
    "Shovqindan asabi buziladi", "Yopiq eshiklardan vahimaga tushadi",
    "Sovuqdan qattiq qo'rqadi (kriofobiya)", "Begona odamlarga ishonishdan qo'rqadi",
    "Hech narsadan qo'rqmaydi (mutlaqo qo'rqmas)", "Zulmat va sukunatdan qo'rqadi"
]

LUGGAGE = [
    "Katta dori qutisi (aptechka)", "O'tkir bolta", "20 litr toza ichimlik suvi",
    "Sabzavot urug'lari to'plami", "Payvandlash apparati (svarka)", "1 blok Rolton va konservalar",
    "To'pponcha (6 ta o'qi bilan)", "Fonarik va 10 ta batareyka", "Gitara",
    "3 litrli bankada tuzlangan bodring", "Usta asboblari jamlanmasi (otvyortka, bolg'a)",
    "Ratsiya (2 dona)", "Filtr-ko'za (suv tozalagich)",
    "Tibbiy ensiklopediya kitobi", "Issiq adyol va qishki kiyimlar", "Quyosh batareyali zaryadlovchi",
    "5 kg guruch va 3 litr yog'", "Protivogaz (2 dona)", "O't o'chirgich (ognetushitel)",
    "Shaxmat va o'yin kartalari", "Ko'zoynak va linzalar to'plami", "10 litr benzin",
    "Zaharli gazlarni aniqlovchi datchik", "Arqon (30 metr) va karabin", "5 kg asal va yong'oq",
    "Tikuv mashinasi (qo'lda ishlaydigan)", "Antibiotiklar va og'riq qoldiruvchi dorilar",
    "Kichik ko'chma pechka", "Durbin (binokl) va kompas", "1 quti gugurt va 5 ta zajigalka",
    "Qarmoq va baliq ovlash to'ri", "Toza spirt (5 litr — dezinfeksiya uchun)"
]

SPECIAL_CARDS = [
    "🔄 ALMASHTIRISH: Istalgan o'yinchining Kasbini o'zingizniki bilan almashtiring.",
    "🛡 IMMUNITET: Bu raundda sizga qarshi ovoz berish mumkin emas.",
    "🔍 TEKSHIRUV: Istalgan 1 ta o'yinchini majburan Sog'lig'i kartasini ochishga majbur qiling.",
    "🤐 SUKUT: Tanlangan 1 ta o'yinchi bu raundda umuman gapirmaydi (faqat imo-ishora).",
    "🎲 TOZALANISH: O'zingizning Fobiya kartangizni bekor qiling (fobiyangiz yo'q deb hisoblanadi).",
    "🚫 OVOZNI OLIB QO'YISH: Istalgan 1 ta o'yinchini bu raundda ovoz berish huquqidan mahrum qiling.",
    "💊 DAVOLANISH: O'zingizning kasalligingizni bekor qiling (mutlaqo sog'lomsiz).",
    "🎁 TORTIB OLISH: Istalgan o'yinchining Yukxaltasidagi buyumni o'zingizga olib qo'ying.",
    "🔁 YUKXALTA ALMASHISH: Istalgan o'yinchining Yukxaltasini o'zingizniki bilan almashtiring.",
    "📢 MAJBURIY OCHISH: Tanlangan o'yinchi o'zining Kasb kartasini darhol ochishi shart.",
    "⚖️ IKKI BAROBAR OVOZ: Bu raundda sizning ovozingiz 2 ta ovoz sifatida hisoblanadi.",
    "🩺 DO'STNI DAVOLASH: Tanlangan 1 ta o'yinchining kasalligini bekor qiling (u sog'lom bo'ladi).",
    "🧳 QO'SHIMCHA YUK: Sizga tasodifiy yana bitta foydali buyum berildi deb hisoblanadi (o'zingiz o'ylab toping).",
    "🔄 SOG'LIQ ALMASHISH: Istalgan o'yinchining Sog'liq kartasini o'zingizniki bilan almashtiring.",
    "🛡️ DO'STGA HIMOYA: Tanlangan 1 ta boshqa o'yinchiga bu raundda immunitet bering.",
    "👁️ SIRLI KO'RISH: Istalgan 1 ta o'yinchining yopiq turgan 1 ta kartasini faqat o'zingiz ko'rishingiz mumkin."
]

# ================= BOT LOGIKASI =================

rooms = {}          # code: room_dict
user_room = {}      # user_id: code
all_users = set()   # barcha botga kirgan foydalanuvchilar ID si

CARD_NAMES = {
    "prof": "💼 Kasb",
    "health": "❤️ Sog'liq",
    "age": "🎂 Yosh va Jins",
    "hobby": "🎯 Xobbi",
    "phobia": "😱 Fobiya",
    "luggage": "🎒 Yukxalta",
    "special": "⚡ Maxsus karta"
}

def main_keyboard(uid, in_room=False, is_host=False, started=False):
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
    if uid == ADMIN_ID:
        kb.add("👑 Admin panel")
    return kb

def admin_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add("📊 Statistika", "🏠 Faol xonalar")
    kb.add("📢 Hammaga xabar yuborish")
    kb.add("🔙 Asosiy menyu")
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
    lines = [
        "🤫 **SIZNING MAXFIY KARTALARINGIZ:**",
        "*(✅ - ochilgan, 🔒 - yopiq)*",
        "",
        f"{mark('prof')} **Kasb:** {c['prof']}",
        f"{mark('health')} **Sog'liq:** {c['health']}",
        f"{mark('age')} **Yosh/Jins:** {c['age']}",
        f"{mark('hobby')} **Xobbi:** {c['hobby']}",
        f"{mark('phobia')} **Fobiya:** {c['phobia']}",
        f"{mark('luggage')} **Yukxalta:** {c['luggage']}",
        "",
        f"{mark('special')} **Maxsus karta:** {c['special']}",
        "",
        "👇 *Navbatingiz kelganda kerakli kartani ochish uchun tugmani bosing:*"
    ]
    return chr(10).join(lines)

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
    room["catastrophe"] = random.choice(CATASTROPHES)
    room["bunker"] = random.choice(BUNKER_INFO)

    p_ids = list(room["players"].keys())
    n = len(p_ids)

    if n == 2:
        genders = ["Erkak", "Ayol"]
    else:
        min_each = max(1, n // 3)
        males = random.randint(min_each, n - min_each)
        females = n - males
        genders = ["Erkak"] * males + ["Ayol"] * females
    random.shuffle(genders)

    profs = random.sample(PROFESSIONS, min(n, len(PROFESSIONS)))
    healths = random.sample(HEALTH, min(n, len(HEALTH)))
    hobbies = random.sample(HOBBIES, min(n, len(HOBBIES)))
    phobias = random.sample(PHOBIAS, min(n, len(PHOBIAS)))
    luggages = random.sample(LUGGAGE, min(n, len(LUGGAGE)))
    specials = random.sample(SPECIAL_CARDS, min(n, len(SPECIAL_CARDS)))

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
    intro_lines = [
        f"🚨 **O'YIN BOSHLANDI! (Xona: {code})**",
        "",
        room["catastrophe"],
        "",
        room["bunker"],
        "",
        f"🏆 **Bunkerga joylar soni:** {n} kishidan faqat **{bunker_slots} kishi** kira oladi!"
    ]
    intro_text = chr(10).join(intro_lines)

    for pid in p_ids:
        is_h = (pid == room["host"])
        bot.send_message(pid, intro_text, parse_mode="Markdown", reply_markup=main_keyboard(pid, True, is_h, True))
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
    all_users.add(uid)
    if uid in user_room:
        code = user_room[uid]
        if code in rooms:
            r = rooms[code]
            bot.send_message(
                uid,
                f"Siz **{code}**-xonadasiz.",
                parse_mode="Markdown",
                reply_markup=main_keyboard(uid, True, r["host"] == uid, r["started"])
            )
            return
        else:
            del user_room[uid]

    welcome_lines = [
        "👋 **BUNKER o'yiniga xush kelibsiz!**",
        "",
        "• Bir kishi **'➕ Xona yaratish'** tugmasini bosib kod oladi.",
        "• Qolganlar **'🔑 Xonaga qo'shilish'** orqali o'sha kodni kiritadi."
    ]
    bot.send_message(
        uid,
        chr(10).join(welcome_lines),
        parse_mode="Markdown",
        reply_markup=main_keyboard(uid, False)
    )

# ================= ADMIN PANEL HANDLERLARI =================

@bot.message_handler(func=lambda m: m.text == "👑 Admin panel" and m.from_user.id == ADMIN_ID)
def open_admin_panel(message):
    bot.send_message(
        ADMIN_ID,
        "👑 **Admin paneliga xush kelibsiz!**" + chr(10) + "Kerakli bo'limni tanlang:",
        parse_mode="Markdown",
        reply_markup=admin_keyboard()
    )

@bot.message_handler(func=lambda m: m.text == "🔙 Asosiy menyu" and m.from_user.id == ADMIN_ID)
def back_to_main(message):
    uid = message.from_user.id
    if uid in user_room and user_room[uid] in rooms:
        code = user_room[uid]
        r = rooms[code]
        bot.send_message(uid, "Asosiy menyu:", reply_markup=main_keyboard(uid, True, r["host"] == uid, r["started"]))
    else:
        bot.send_message(uid, "Asosiy menyu:", reply_markup=main_keyboard(uid, False))

@bot.message_handler(func=lambda m: m.text == "📊 Statistika" and m.from_user.id == ADMIN_ID)
def admin_stats(message):
    total_players_in_rooms = sum(len(r["players"]) for r in rooms.values())
    stat_lines = [
        "📊 **BOT STATISTIKASI:**",
        "",
        f"👤 **Jami foydalanuvchilar:** {len(all_users)} ta",
        f"🏠 **Faol xonalar soni:** {len(rooms)} ta",
        f"🎮 **Hozir o'ynayotganlar:** {total_players_in_rooms} kishi"
    ]
    bot.send_message(ADMIN_ID, chr(10).join(stat_lines), parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "🏠 Faol xonalar" and m.from_user.id == ADMIN_ID)
def admin_rooms(message):
    if not rooms:
        bot.send_message(ADMIN_ID, "Hozircha faol xonalar yo'q.")
        return
    lines = ["🏠 **FAOL XONALAR RO'YXATI:**"]
    for code, r in rooms.items():
        status = "🟢 O'yin ketmoqda" if r["started"] else "🟡 Kutilmoqda"
        p_names = ", ".join([p["name"] for p in r["players"].values()])
        lines.append(f"🔑 **Xona {code}** ({status})" + chr(10) + f"👥 O'yinchilar ({len(r['players'])}): {p_names}")
    bot.send_message(ADMIN_ID, (chr(10) * 2).join(lines), parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "📢 Hammaga xabar yuborish" and m.from_user.id == ADMIN_ID)
def admin_broadcast_prompt(message):
    msg = bot.send_message(
        ADMIN_ID,
        "✍️ Barcha foydalanuvchilarga yuboriladigan xabar matnini yozing:" + chr(10) + "*(Bekor qilish uchun 'bekor' deb yozing)*",
        parse_mode="Markdown"
    )
    bot.register_next_step_handler(msg, process_admin_broadcast)

def process_admin_broadcast(message):
    if message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").strip()
    if text.lower() == "bekor" or not text:
        bot.send_message(ADMIN_ID, "❌ Xabar yuborish bekor qilindi.", reply_markup=admin_keyboard())
        return

    sent = 0
    for uid in list(all_users):
        try:
            bot.send_message(uid, "📢 **ADMIN XABARI:**" + chr(10) * 2 + text, parse_mode="Markdown")
            sent += 1
        except Exception:
            pass

    bot.send_message(ADMIN_ID, f"✅ Xabar **{sent}** ta foydalanuvchiga muvaffaqiyatli yuborildi!", parse_mode="Markdown", reply_markup=admin_keyboard())

# ================= O'YIN HANDLERLARI =================

@bot.message_handler(func=lambda m: m.text == "➕ Xona yaratish (Boshlovchi)")
def create_room(message):
    uid = message.from_user.id
    all_users.add(uid)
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

    room_lines = [
        "✅ **Xona yaratildi!**",
        "",
        f"🔑 Xona kodi: `{code}`",
        "*(Ushbu kodni do'stlaringizga ayting, ular botga kirib qo'shilishsin)*",
        "",
        "Hamma qo'shilgach **'🚀 O'yinni boshlash'** tugmasini bosing."
    ]
    bot.send_message(
        uid,
        chr(10).join(room_lines),
        parse_mode="Markdown",
        reply_markup=main_keyboard(uid, True, is_host=True, started=False)
    )

@bot.message_handler(func=lambda m: m.text == "🔑 Xonaga qo'shilish")
def join_prompt(message):
    uid = message.from_user.id
    all_users.add(uid)
    if uid in user_room:
        bot.send_message(uid, "Siz allaqachon xonadasiz!")
        return
    msg = bot.send_message(uid, "🔢 4 xonali xona kodini kiriting:")
    bot.register_next_step_handler(msg, process_join_code)

def process_join_code(message):
    uid = message.from_user.id
    code = (message.text or "").strip()
    if code not in rooms:
        bot.send_message(uid, "❌ Bunday xona topilmadi. Kodni tekshirib qayta urining.", reply_markup=main_keyboard(uid, False))
        return
    if rooms[code]["started"]:
        bot.send_message(uid, "⚠️ Bu xonada o'yin allaqachon boshlangan!", reply_markup=main_keyboard(uid, False))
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
        f"✅ **{code}**-xonaga muvaffaqiyatli qo'shildingiz!" + chr(10) + "Boshlovchi o'yinni boshlashini kuting.",
        parse_mode="Markdown",
        reply_markup=main_keyboard(uid, True, is_host=False, started=False)
    )
    broadcast(code, f"👤 **{message.from_user.first_name}** xonaga qo'shildi! (Jami: {count} kishi)")

@bot.message_handler(func=lambda m: m.text == "👥 Xonadagilar")
def list_players(message):
    uid = message.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms:
        return
    players = rooms[code]["players"]
    names = chr(10).join([f"• {p['name']}" for p in players.values()])
    bot.send_message(uid, f"👥 **Xonadagi o'yinchilar ({len(players)} kishi):**" + chr(10) * 2 + names, parse_mode="Markdown")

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

@bot.message_handler(func=lambda m: m.text == "📋 Ochilgan kartalar")
def show_revealed_cards(message):
    uid = message.from_user.id
    code = user_room.get(uid)
    if not code or code not in rooms or not rooms[code]["started"]:
        return
    room = rooms[code]
    lines = ["📋 **BARCHA OCHILGAN KARTALAR:**"]
    for p in room["players"].values():
        rev_list = [f"• {CARD_NAMES[k]}: {p['cards'][k]}" for k in CARD_NAMES if k in p["revealed"]]
        if rev_list:
            lines.append(f"👤 **{p['name']}:**" + chr(10) + chr(10).join(rev_list))
        else:
            lines.append(f"👤 **{p['name']}:** *hali karta ochmagan*")
    bot.send_message(uid, (chr(10) * 2).join(lines), parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text in ["🚪 Xonadan chiqish", "🚪 O'yindan chiqish"])
def leave_room(message):
    uid = message.from_user.id
    code = user_room.pop(uid, None)
    if code and code in rooms:
        name = rooms[code]["players"].pop(uid, {}).get("name", "O'yinchi")
        if not rooms[code]["players"]:
            del rooms[code]
        else:
            if rooms[code]["host"] == uid:
                new_host = next(iter(rooms[code]["players"]))
                rooms[code]["host"] = new_host
            broadcast(code, f"🚪 **{name}** xonadan chiqdi.")
    bot.send_message(uid, "Siz xonadan chiqdingiz.", reply_markup=main_keyboard(uid, False))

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
    if key in player["revealed"]:
        bot.answer_callback_query(call.id, "Bu karta allaqachon ochilgan!")
        return

    player["revealed"].add(key)
    card_title = CARD_NAMES.get(key, key)
    card_val = player["cards"].get(key, "")

    bot.answer_callback_query(call.id, f"{card_title} ochildi!")
    bot.edit_message_text(
        build_secret_card_text(player),
        chat_id=uid,
        message_id=call.message.message_id,
        parse_mode="Markdown",
        reply_markup=build_secret_keyboard(player)
    )
    broadcast(code, f"🔓 **{player['name']}** o'z kartasini ochdi:" + chr(10) + f"**{card_title}:** {card_val}")

if __name__ == "__main__":
    if not TOKEN:
        raise ValueError("BOT_TOKEN topilmadi! Render Environment bo'limiga BOT_TOKEN ni kiriting.")
    Thread(target=run_web, daemon=True).start()
    bot.infinity_polling(skip_pending=True)

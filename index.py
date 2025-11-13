from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    ContextTypes, MessageHandler, filters, CallbackContext
)
import statistics, datetime, gspread, unicodedata, re
from google.oauth2.service_account import Credentials

# ==========================
# --- CONFIGURATION BOT ---
# ==========================
TOKEN = "8034061936:AAEkmdRh0d3UPKUro2AnAYk_-lzLih7DrGk"  # <<< Remplace ton token ici
CHANNEL_ID = "-1003485254003"     # <<< ID de ton canal Telegram

# ==========================
# --- GOOGLE SHEETS CONFIG ---
# ==========================
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
client = gspread.authorize(creds)
sheet = client.open("CineChocs_Notes").worksheet("Notes")

# ==========================
# --- VARIABLES GLOBALES ---
# ==========================
films = {}
concours_en_cours = False
film_concours = None
phrase_concours = ""
gagnants = []
selection_en_cours = False
top3_films = []

# ==========================
# --- FONCTIONS UTILES ---
# ==========================
def normalize(text: str) -> str:
    """Normalise une chaîne pour comparaison robuste"""
    if not isinstance(text, str):
        return ""
    s = text.strip()
    s = re.sub(r"^[<\[\(\"']+|[>\]\)\"']+$", "", s)
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^0-9A-Za-zÀ-ÖØ-öø-ÿ\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()

# ==========================
# --- COMMANDES BOT ---
# ==========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Bienvenue sur *CinéChocs Challenge Bot !*\n\n"
        "🎬 Tu pourras voter pour des films et participer aux concours mensuels.\n\n"
        "👉 Reste connecté pour le prochain challenge !",
        parse_mode="Markdown"
    )

# --- POST FILM ---
async def postfilm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) == 0:
        await context.bot.send_message(chat_id=CHANNEL_ID, text="⚠️ Utilise comme ceci : /postfilm <nom du film>")
        return

    film_name = " ".join(context.args)
    films.setdefault(film_name, [])

    keyboard = [[
        InlineKeyboardButton("⭐1", callback_data=f"rate|{film_name}|1"),
        InlineKeyboardButton("⭐2", callback_data=f"rate|{film_name}|2"),
        InlineKeyboardButton("⭐3", callback_data=f"rate|{film_name}|3"),
        InlineKeyboardButton("⭐4", callback_data=f"rate|{film_name}|4"),
        InlineKeyboardButton("⭐5", callback_data=f"rate|{film_name}|5")
    ]]

    await context.bot.send_message(
        chat_id=CHANNEL_ID,
        text=f"🎬 *{film_name}*\nDonne ta note sur 5 étoiles 👇",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# --- GESTION DES VOTES ---
async def rate_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    await query.answer()

    _, film, note = query.data.split("|")
    note = int(note)

    films.setdefault(film, [])

    if any(v['user_id'] == user.id for v in films[film]):
        await query.answer("❌ Tu as déjà voté pour ce film !", show_alert=True)
        return

    films[film].append({"user_id": user.id, "note": note})
    notes = [v['note'] for v in films[film]]
    avg = statistics.mean(notes)
    votes = len(notes)

    sheet.append_row([
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        film, note, user.full_name, user.id
    ])

    keyboard = [[
        InlineKeyboardButton("⭐1", callback_data=f"rate|{film}|1"),
        InlineKeyboardButton("⭐2", callback_data=f"rate|{film}|2"),
        InlineKeyboardButton("⭐3", callback_data=f"rate|{film}|3"),
        InlineKeyboardButton("⭐4", callback_data=f"rate|{film}|4"),
        InlineKeyboardButton("⭐5", callback_data=f"rate|{film}|5")
    ]]

    await query.edit_message_text(
        f"🎬 *{film}*\n⭐ Moyenne : {avg:.1f}/5 ({votes} votes)",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# --- CLASSEMENT ---
async def classement(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not films:
        await context.bot.send_message(chat_id=CHANNEL_ID, text="📊 Aucun film noté pour le moment.")
        return

    classement_text = "🏆 *Classement actuel des films :*\n\n"
    moyennes = [(film, statistics.mean([v['note'] for v in notes])) for film, notes in films.items()]
    moyennes.sort(key=lambda x: x[1], reverse=True)

    for i, (film, avg) in enumerate(moyennes[:3], 1):
        classement_text += f"{i}️⃣ {film} — ⭐{avg:.1f}/5\n"

    await context.bot.send_message(chat_id=CHANNEL_ID, text=classement_text, parse_mode="Markdown")

# ==========================
# --- CONCOURS DU MOIS ---
# ==========================
async def start_concours(update: Update, context: CallbackContext):
    global selection_en_cours, top3_films, gagnants, concours_en_cours

    data = sheet.get_all_records()
    if not data:
        await context.bot.send_message(chat_id=CHANNEL_ID, text="📊 Aucun film pour lancer le concours.")
        return

    # Calcul des moyennes
    film_notes = {}
    for row in data:
        film = row['Film']
        note = float(row['Note'])
        film_notes.setdefault(film, []).append(note)

    film_moyennes = [{"Film": f, "Note": round(sum(n)/len(n), 1)} for f, n in film_notes.items()]
    film_moyennes_sorted = sorted(film_moyennes, key=lambda x: x['Note'], reverse=True)
    top3_films = film_moyennes_sorted[:3]

    classement_text = "🏆 Sélection des 3 meilleurs films pour le concours 🏆\n\n"
    for i, film in enumerate(top3_films, 1):
        classement_text += f"{i}. {film['Film']} — ⭐{film['Note']}\n"
    classement_text += "\n✅ Réponds avec le numéro du film choisi pour le concours."

    await update.message.reply_text(classement_text, parse_mode="Markdown")
    selection_en_cours = True
    gagnants = []
    concours_en_cours = False

# --- CHOIX DU FILM ---
async def choose_film(update: Update, context: CallbackContext):
    global film_concours, selection_en_cours
    try:
        choix = int(update.message.text.strip())
        if 1 <= choix <= len(top3_films):
            film_concours = top3_films[choix-1]['Film']
            await update.message.reply_text(
                f"✅ Film choisi : {film_concours}\n"
                f"Maintenant, envoie la phrase du concours avec /phrase <texte>"
            )
            selection_en_cours = False
        else:
            await update.message.reply_text("⚠️ Choix invalide, entre un nombre entre 1 et 3.")
    except ValueError:
        await update.message.reply_text("⚠️ Entre le numéro correspondant au film choisi.")

# --- SAISIE DE LA PHRASE DU CONCOURS ---
async def set_phrase(update: Update, context: CallbackContext):
    global phrase_concours, concours_en_cours
    if len(context.args) == 0:
        await update.message.reply_text("⚠️ Utilisation : /phrase <texte de la phrase>")
        return

    phrase_concours = " ".join(context.args)
    concours_en_cours = True

    BOT_USERNAME = "CinechocsChallengeBot"
    keyboard = [[InlineKeyboardButton("💬 Répondre au bot", url=f"https://t.me/{BOT_USERNAME}")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await context.bot.send_message(
        chat_id=CHANNEL_ID,
        text=(
            f"🎬 **CHALLENGE CINECHOCS DU MOIS !** 🎬\n\n"
            f"Essaie de trouver le film correspondant à cette phrase :\n\n"
            f"🗣️ _« {phrase_concours} »_\n\n"
            f"Les 2 premiers à répondre correctement en **privé** au bot remportent un dépôt Mobile Money 💸 !"
        ),
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

# --- RÉPONSES DES PARTICIPANTS ---
async def handle_response_private(update: Update, context: CallbackContext):
    global concours_en_cours, film_concours, gagnants

    if not concours_en_cours:
        await update.message.reply_text("❌ Aucun concours en cours pour le moment.")
        return

    user = update.message.from_user
    raw_reponse = update.message.text or ""
    reponse = raw_reponse.strip()

    # Vérifier si déjà répondu
    if user.id in [g['id'] for g in gagnants]:
        await update.message.reply_text("⚠️ Tu as déjà répondu au concours. Ta réponse est finale !")
        return

    normalized_response = normalize(reponse)
    normalized_answer = normalize(film_concours or "")

    gagnants.append({'id': user.id, 'username': user.username, 'reponse': reponse})

    is_correct = (
        normalized_response == normalized_answer
        or (normalized_answer and normalized_answer in normalized_response)
    )

    if is_correct:
        correct_count = len([g for g in gagnants if normalize(g['reponse']) == normalized_answer])
        if correct_count == 1:
            await update.message.reply_text("🎉 Bravo ! Tu es le 1er gagnant 🥇")
        elif correct_count == 2:
            await update.message.reply_text("🎉 Bravo ! Tu es le 2ᵉ gagnant 🥈")
            concours_en_cours = False
            date_next = (datetime.datetime.now() + datetime.timedelta(days=30)).strftime("%d %B %Y")

            await context.bot.send_message(
                chat_id=CHANNEL_ID,
                text=(
                    f"🏁 Le challenge est terminé !\n\n"
                    f"🥇 @{gagnants[0]['username']}\n"
                    f"🥈 @{gagnants[1]['username']}\n\n"
                    f"🎥 Film mystère : *{film_concours}*\n"
                    f"💬 Phrase : _« {phrase_concours} »_\n\n"
                    f"📅 Prochain concours : {date_next}\n"
                    f"Merci à tous ! 🙌"
                ),
                parse_mode="Markdown"
            )
    else:
        await update.message.reply_text("❌ Mauvaise réponse, mais bien essayé !")

# --- ANNULATION DU CONCOURS ---
async def cancel_concours(update: Update, context: CallbackContext):
    global concours_en_cours
    concours_en_cours = False
    await context.bot.send_message(chat_id=CHANNEL_ID, text="❌ Le concours en cours a été annulé.")

# ==========================
# --- LANCEMENT DU BOT ---
# ==========================
app = ApplicationBuilder().token(TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("postfilm", postfilm))
app.add_handler(CommandHandler("classement", classement))
app.add_handler(CallbackQueryHandler(rate_callback, pattern="^rate"))
app.add_handler(CommandHandler("concours", start_concours))
app.add_handler(CommandHandler("phrase", set_phrase))
app.add_handler(CommandHandler("cancel", cancel_concours))

# Route dynamique
async def route_message(update: Update, context: CallbackContext):
    global selection_en_cours, concours_en_cours
    if selection_en_cours and update.message.text.isdigit():
        await choose_film(update, context)
        return
    if concours_en_cours:
        await handle_response_private(update, context)
        return
    await update.message.reply_text("ℹ️ Aucune action en cours actuellement.")

app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, route_message))

print("✅ CinéChocs Bot connecté à Google Sheets et prêt à fonctionner !")
app.run_polling()

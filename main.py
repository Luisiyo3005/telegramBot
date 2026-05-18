{\rtf1\ansi\ansicpg1252\cocoartf2865
\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fswiss\fcharset0 Helvetica;}
{\colortbl;\red255\green255\blue255;}
{\*\expandedcolortbl;;}
\margl1440\margr1440\vieww11520\viewh8400\viewkind0
\pard\tx720\tx1440\tx2160\tx2880\tx3600\tx4320\tx5040\tx5760\tx6480\tx7200\tx7920\tx8640\pardirnatural\partightenfactor0

\f0\fs24 \cf0 import os\
import io\
import json\
import random\
import traceback\
import logging\
from telegram import InlineKeyboardButton, InlineKeyboardMarkup\
from datetime import date as _date\
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup\
from telegram.ext import (\
    ApplicationBuilder,\
    CommandHandler,\
    CallbackQueryHandler,\
    ConversationHandler,\
    MessageHandler,\
    filters,\
    ContextTypes,\
)\
\
WAITING_CUSTOM_BET = 1\
\
logging.basicConfig(level=logging.INFO)\
logger = logging.getLogger(__name__)\
\
TOKEN = os.environ.get("TELEGRAM_TOKEN")\
if not TOKEN:\
    raise ValueError("Falta la variable de entorno TELEGRAM_TOKEN")\
\
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))\
DATA_FILE = "data.json"\
\
blackjack_games = \{\}\
pending_duels = \{\}\
roulette_games = \{\}\
bot_locked = False\
menu_owners = \{\}  # (chat_id, message_id) -> user_id\
dice_games = \{\}  # chat_id -> \{"players": [\{user_id, name, bet\}], "pot": int\}\
\
# Acciones que CUALQUIERA puede usar (no est\'e1n bloqueadas al due\'f1o del men\'fa)\
SHARED_ACTIONS = \{\
    "duel_accept",\
    "jalar",\
    "lanzar",\
    "marry_accept",\
    "marry_reject",\
    "pet_feed",\
    "pet_pet",\
    "pet_play",\
    "pet_game",\
    "pet_refresh",\
    "pet_shop",\
    "petshop_buy",\
    "pet_cooldown",\
\}\
\
\
# ---------- PERSISTENCIA ----------\
def load_data():\
    if os.path.exists(DATA_FILE):\
        with open(DATA_FILE, "r") as f:\
            data = json.load(f)\
        b = \{int(k): v for k, v in data.get("balances", \{\}).items()\}\
        n = \{int(k): v for k, v in data.get("names", \{\}).items()\}\
        r = \{int(k): v for k, v in data.get("ranks", \{\}).items()\}\
        p = \{int(k): v for k, v in data.get("powerups", \{\}).items()\}\
        k = data.get("kisses", \{\})\
        m = \{int(k2): int(v2) for k2, v2 in data.get("marriages", \{\}).items()\}\
        mm = data.get("marriage_meta", \{\})\
        return b, n, r, p, k, m, mm, data.get("pet", None)\
    return \{\}, \{\}, \{\}, \{\}, \{\}, \{\}, \{\}, None\
\
\
def save_data():\
    with open(DATA_FILE, "w") as f:\
        json.dump(\
            \{\
                "balances": balances,\
                "names": names,\
                "ranks": ranks,\
                "powerups": powerups,\
                "kisses": kisses,\
                "marriages": marriages,\
                "marriage_meta": marriage_meta,\
                "pet": pet,\
            \},\
            f,\
        )\
\
\
balances, names, ranks, powerups, kisses, marriages, marriage_meta, _pet_raw = (\
    load_data()\
)\
\
_DEFAULT_PET = \{\
    "name": None,\
    "hunger": 100,\
    "happiness": 100,\
    "health": 100,\
    "birth_date": str(_date.today()),\
    "last_fed": \{\},\
    "last_petted": \{\},\
    "last_played": \{\},\
    "last_decay": None,\
    "last_event": 0,\
    "total_feeds": 0,\
    "total_pets": 0,\
    "total_played": 0,\
    "care_by_user": \{\},\
\}\
pet = _pet_raw if _pet_raw is not None else dict(_DEFAULT_PET)\
\
\
# ---------- HELPERS ----------\
def get_balance(user_id):\
    if user_id not in balances:\
        balances[user_id] = 100\
        save_data()\
    return balances[user_id]\
\
\
def save_name(user):\
    if user.username:\
        names[user.id] = f"@\{user.username\}"\
    elif user.first_name:\
        names[user.id] = user.first_name\
    else:\
        names[user.id] = str(user.id)\
    save_data()\
\
\
def get_name(user_id):\
    return names.get(user_id, str(user_id))\
\
\
def find_user_by_name(query):\
    query = query.lstrip("@").lower()\
    for uid, name in names.items():\
        if name.lstrip("@").lower() == query:\
            return uid\
    return None\
\
\
async def check_locked(update, user_id):\
    if bot_locked and user_id != OWNER_ID:\
        msg = "\uc0\u55357 \u56594  DREAM CASINO est\'e1 cerrado temporalmente. Vuelve pronto, Dream Girl \u55357 \u56462 "\
        if update.callback_query:\
            await update.callback_query.answer(msg, show_alert=True)\
        else:\
            await update.message.reply_text(msg)\
        return True\
    return False\
\
\
# ---------- TIENDA \'97 CONSTANTES ----------\
RANK_ORDER = ["plata", "oro", "diamante", "rey"]\
SHOP_RANKS = \{\
    "plata": \{"emoji": "\uc0\u55358 \u56648 ", "name": "Plata", "price": 25_000\},\
    "oro": \{"emoji": "\uc0\u55358 \u56647 ", "name": "Oro", "price": 100_000\},\
    "diamante": \{"emoji": "\uc0\u55357 \u56462 ", "name": "Diamante", "price": 400_000\},\
    "rey": \{"emoji": "\uc0\u55357 \u56401 ", "name": "Rey", "price": 1_000_000\},\
\}\
SHOP_POWERUPS = \{\
    "racha": \{\
        "emoji": "\uc0\u55357 \u56613 ",\
        "name": "Racha x2",\
        "price": 20_000_000,\
        "desc": "Pr\'f3ximas 3 victorias en Slots pagan el doble",\
    \},\
    "suerte": \{\
        "emoji": "\uc0\u55356 \u57152 ",\
        "name": "Suerte",\
        "price": 10_000_000,\
        "desc": "Pr\'f3xima p\'e9rdida en Ruleta te devuelve la mitad",\
    \},\
    "escudo": \{\
        "emoji": "\uc0\u55357 \u57057 \u65039 ",\
        "name": "Escudo",\
        "price": 100_000_000,\
        "desc": "Tu pr\'f3xima derrota no te quita fichas (m\'e1x. 5 por d\'eda)",\
    \},\
\}\
POWERUP_MAX = 3\
SHIELD_DAILY_LIMIT = 5\
\
\
def rank_badge(user_id):\
    r = ranks.get(user_id)\
    return SHOP_RANKS[r]["emoji"] + " " if r in SHOP_RANKS else ""\
\
\
def get_powerup_charges(user_id, key):\
    return powerups.get(user_id, \{\}).get(key, 0)\
\
\
def consume_powerup(user_id, key):\
    if powerups.get(user_id, \{\}).get(key, 0) > 0:\
        powerups[user_id][key] -= 1\
        save_data()\
        return True\
    return False\
\
\
def add_powerup(user_id, key, amount=1):\
    if user_id not in powerups:\
        powerups[user_id] = \{\}\
    current = powerups[user_id].get(key, 0)\
    powerups[user_id][key] = min(current + amount, POWERUP_MAX)\
    save_data()\
\
\
def get_shield_buys_today(user_id):\
    pu = powerups.get(user_id, \{\})\
    today = str(_date.today())\
    if pu.get("escudo_fecha", "") != today:\
        return 0\
    return pu.get("escudo_compras_hoy", 0)\
\
\
def record_shield_buy(user_id):\
    today = str(_date.today())\
    if user_id not in powerups:\
        powerups[user_id] = \{\}\
    pu = powerups[user_id]\
    if pu.get("escudo_fecha", "") != today:\
        pu["escudo_compras_hoy"] = 0\
        pu["escudo_fecha"] = today\
    pu["escudo_compras_hoy"] = pu.get("escudo_compras_hoy", 0) + 1\
    pu["escudo"] = pu.get("escudo", 0) + 1\
    save_data()\
\
\
# ---------- MEN\'da PRINCIPAL ----------\
def main_menu_keyboard():\
    return InlineKeyboardMarkup(\
        [\
            [\
                InlineKeyboardButton("\uc0\u55356 \u57264  Tragamonedas", callback_data="slots_menu"),\
                InlineKeyboardButton("\uc0\u55356 \u56527  Black Jack", callback_data="bj_menu"),\
            ],\
            [\
                InlineKeyboardButton("\uc0\u55356 \u57249  Ruleta", callback_data="ruleta_menu"),\
                InlineKeyboardButton("\uc0\u55357 \u56619  Ruleta Rusa", callback_data="rusa_menu"),\
            ],\
            [\
                InlineKeyboardButton("\uc0\u55356 \u57266  Dados", callback_data="dados_menu"),\
                InlineKeyboardButton("\uc0\u9876 \u65039  Duelo", callback_data="duel_menu"),\
            ],\
            [\
                InlineKeyboardButton("\uc0\u55357 \u56504  Transferir", callback_data="give_menu"),\
                InlineKeyboardButton("\uc0\u55357 \u57042  Boutique", callback_data="tienda_menu"),\
            ],\
            [\
                InlineKeyboardButton("\uc0\u55357 \u56499  Mis Fichas", callback_data="balance"),\
                InlineKeyboardButton("\uc0\u55357 \u56401  Top Jugadores", callback_data="ranking"),\
            ],\
        ]\
    )\
\
\
def bet_keyboard(prefix, bets=(10, 25, 50, 100, 500)):\
    row = [InlineKeyboardButton(str(b), callback_data=f"\{prefix\}:\{b\}") for b in bets]\
    return InlineKeyboardMarkup(\
        [\
            row,\
            [InlineKeyboardButton("\uc0\u9999 \u65039  Personalizada", callback_data=f"custom:\{prefix\}")],\
            [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
        ]\
    )\
\
\
async def reset_balances(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user.id\
    if user != OWNER_ID:\
        await update.message.reply_text("\uc0\u10060  No tienes permiso para usar este comando.")\
        return\
    for user_id in balances:\
        balances[user_id] = 1000\
    save_data()\
    await update.message.reply_text(\
        "\uc0\u55357 \u56401  DREAM CASINO: Todos los saldos han sido reiniciados por la administraci\'f3n."\
    )\
\
\
# ---------- START / MENU ----------\
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    save_name(user)\
    balance = get_balance(user.id)\
    name = get_name(user.id)\
    msg = await update.message.reply_text(\
        f"\uc0\u55357 \u56401  DREAM CASINO \u55357 \u56401 \\n"\
        f"\uc0\u55357 \u56462  Dream Girls \u55357 \u56462 \\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  Bienvenida, \{name\}\\n"\
        f"\uc0\u55357 \u56499  Fichas: \{balance:,\}\\n"\
        f"\\n"\
        f"Elige tu mesa, Dream Girl:",\
        reply_markup=main_menu_keyboard(),\
    )\
    menu_owners[(update.effective_chat.id, msg.message_id)] = user.id\
\
\
async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    save_name(user)\
    balance = get_balance(user.id)\
    name = get_name(user.id)\
    msg = await update.message.reply_text(\
        f"\uc0\u55357 \u56401  DREAM CASINO \u55357 \u56401 \\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\}  \'b7  \u55357 \u56499  \{balance:,\} fichas\\n"\
        f"\\n"\
        f"\'bfA qu\'e9 jugamos hoy?",\
        reply_markup=main_menu_keyboard(),\
    )\
    menu_owners[(update.effective_chat.id, msg.message_id)] = user.id\
\
\
async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    save_name(user)\
    name = get_name(user.id)\
    await update.message.reply_text(\
        f"\uc0\u55357 \u56401  DREAM CASINO\\n\u55357 \u56462  Jugadora: \{name\}\\n\u55358 \u57002  ID: \{user.id\}"\
    )\
\
\
async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    save_name(user)\
    name = get_name(user.id)\
    bal = get_balance(user.id)\
    await update.message.reply_text(f"\uc0\u55357 \u56401  DREAM CASINO\\n\u55357 \u56462  \{name\}\\n\u55357 \u56499  Fichas: \{bal:,\}")\
\
\
# ---------- SLOTS LOGIC ----------\
def play_slots(user_id, bet):\
    symbols = ["\uc0\u55357 \u56401 ", "\u55357 \u56462 ", "\u55358 \u56647 ", "\u55356 \u57145 ", "\u55356 \u57257 ", "\u55356 \u57214 "]\
    roll = [random.choice(symbols) for _ in range(3)]\
    powerup_note = ""\
    if roll[0] == roll[1] == roll[2]:\
        win = bet * 5\
        if consume_powerup(user_id, "racha"):\
            win *= 2\
            powerup_note = "\\n\uc0\u55357 \u56613  \'a1Racha x2 activada!"\
        balances[user_id] += win\
        outcome = f"\uc0\u55357 \u56401  \'a1JACKPOT REAL! +\{win:,\} fichas\{powerup_note\}"\
    elif roll[0] == roll[1] or roll[1] == roll[2]:\
        win = bet * 2\
        if consume_powerup(user_id, "racha"):\
            win *= 2\
            powerup_note = "\\n\uc0\u55357 \u56613  \'a1Racha x2 activada!"\
        balances[user_id] += win\
        outcome = f"\uc0\u10024  \'a1Par Ganador! +\{win:,\} fichas\{powerup_note\}"\
    else:\
        if consume_powerup(user_id, "escudo"):\
            outcome = f"\uc0\u55357 \u56504  Sin suerte... \u55357 \u57057 \u65039  \'a1Escudo activado! Apuesta protegida"\
        else:\
            balances[user_id] -= bet\
            outcome = f"\uc0\u55357 \u56504  Sin suerte esta vez. -\{bet:,\} fichas"\
    save_data()\
    return roll, outcome\
\
\
async def slots(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user.id\
    name = get_name(user)\
    if await check_locked(update, user):\
        return\
    bet = 10\
    if context.args:\
        try:\
            bet = int(context.args[0])\
        except ValueError:\
            await update.message.reply_text(\
                "\uc0\u10060  La apuesta debe ser un n\'famero. Ejemplo: /slots 20"\
            )\
            return\
        if bet <= 0:\
            await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
            return\
    if get_balance(user) < bet:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{name\}\\nSin fichas suficientes \u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user]:,\}"\
        )\
        return\
    roll, outcome = play_slots(user, bet)\
    await update.message.reply_text(\
        f"\uc0\u55356 \u57264  DREAM CASINO \'b7 Tragamonedas\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\}\\n"\
        f"\{roll[0]\} \{roll[1]\} \{roll[2]\}\\n"\
        f"\\n"\
        f"\{outcome\}\\n"\
        f"\uc0\u55357 \u56499  Fichas: \{balances[user]:,\}",\
        reply_markup=InlineKeyboardMarkup(\
            [\
                [\
                    InlineKeyboardButton(\
                        f"\uc0\u55357 \u56580  Repetir (\{bet\})", callback_data=f"slots:\{bet\}"\
                    ),\
                    InlineKeyboardButton(\
                        "\uc0\u55356 \u57264  Cambiar apuesta", callback_data="slots_menu"\
                    ),\
                ],\
                [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
            ]\
        ),\
    )\
\
\
# ---------- BLACKJACK LOGIC ----------\
def draw_card():\
    return random.choices(\
        [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],\
        weights=[4, 4, 4, 4, 4, 4, 4, 4, 4, 16, 4],\
        k=1,\
    )[0]\
\
\
def total(hand):\
    return sum(hand)\
\
\
def fmt_cards(hand):\
    suits = ["\uc0\u9824 ", "\u9829 ", "\u9830 ", "\u9827 "]\
    return "  ".join(\
        f"[\{'A' if c == 11 else c\}\{suits[i % 4]\}]" for i, c in enumerate(hand)\
    )\
\
\
def bj_table(player, dealer, name, hide_dealer=True):\
    if hide_dealer:\
        d_cards = fmt_cards([dealer[0]]) + "  [\uc0\u55356 \u56480 ]"\
        d_total = "?"\
    else:\
        d_cards = fmt_cards(dealer)\
        d_total = str(total(dealer))\
    return (\
        f"\uc0\u55356 \u56527  DREAM CASINO \'b7 BlackJack\\n"\
        f"\\n"\
        f"\uc0\u55358 \u56598  Dealer \'b7 Total: \{d_total\}\\n"\
        f"\{d_cards\}\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\} \'b7 Total: \{total(player)\}\\n"\
        f"\{fmt_cards(player)\}"\
    )\
\
\
def bj_action_keyboard():\
    return InlineKeyboardMarkup(\
        [\
            [\
                InlineKeyboardButton("\uc0\u55357 \u56393  Pedir carta", callback_data="bj_hit"),\
                InlineKeyboardButton("\uc0\u9995  Plantarse", callback_data="bj_stand"),\
            ]\
        ]\
    )\
\
\
async def blackjack(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user.id\
    name = get_name(user)\
    if await check_locked(update, user):\
        return\
    bet = 10\
    if context.args:\
        try:\
            bet = int(context.args[0])\
        except ValueError:\
            await update.message.reply_text(\
                "\uc0\u10060  La apuesta debe ser un n\'famero. Ejemplo: /blackjack 50"\
            )\
            return\
        if bet <= 0:\
            await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
            return\
    if get_balance(user) < bet:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{name\}\\nSin fichas suficientes \u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user]:,\}"\
        )\
        return\
    player = [draw_card(), draw_card()]\
    dealer = [draw_card(), draw_card()]\
    blackjack_games[user] = \{"player": player, "dealer": dealer, "bet": bet\}\
    await update.message.reply_text(\
        f"\{bj_table(player, dealer, name)\}\\n\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}",\
        reply_markup=bj_action_keyboard(),\
    )\
\
\
async def hit(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user.id\
    name = get_name(user)\
    if await check_locked(update, user):\
        return\
    game = blackjack_games.get(user)\
    if not game:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{name\}\\nNo tienes partida activa. Usa /blackjack para empezar."\
        )\
        return\
    game["player"].append(draw_card())\
    bet = game["bet"]\
    if total(game["player"]) > 21:\
        if consume_powerup(user, "escudo"):\
            bust_outcome = f"\uc0\u55357 \u56485  \'a1Te pasaste! \u55357 \u57057 \u65039  Escudo activado \'97 apuesta protegida"\
        else:\
            balances[user] -= bet\
            bust_outcome = f"\uc0\u55357 \u56485  \'a1Te pasaste! -\{bet:,\} fichas"\
        blackjack_games.pop(user)\
        save_data()\
        await update.message.reply_text(\
            f"\{bj_table(game['player'], game['dealer'], name, hide_dealer=False)\}\\n"\
            f"\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}\\n\{bust_outcome\}\\n\u55357 \u56499  Fichas: \{balances[user]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u56527  Jugar de nuevo", callback_data=f"bj:\{bet\}"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57266  Cambiar apuesta", callback_data="bj_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
    else:\
        await update.message.reply_text(\
            f"\{bj_table(game['player'], game['dealer'], name)\}\\n\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}",\
            reply_markup=bj_action_keyboard(),\
        )\
\
\
async def stand(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user.id\
    name = get_name(user)\
    if await check_locked(update, user):\
        return\
    game = blackjack_games.get(user)\
    if not game:\
        await update.message.reply_text(f"\uc0\u55357 \u56462  \{name\}\\nNo tienes partida activa.")\
        return\
    dealer = game["dealer"]\
    while total(dealer) < 17:\
        dealer.append(draw_card())\
    bet = game["bet"]\
    player_total = total(game["player"])\
    dealer_total = total(dealer)\
    if dealer_total > 21 or player_total > dealer_total:\
        balances[user] += bet * 2\
        outcome = f"\uc0\u55356 \u57225  \'a1Ganaste! +\{bet * 2:,\} fichas"\
    elif player_total < dealer_total:\
        if consume_powerup(user, "escudo"):\
            outcome = f"\uc0\u55357 \u56866  Perdiste... \u55357 \u57057 \u65039  Escudo activado \'97 apuesta protegida"\
        else:\
            balances[user] -= bet\
            outcome = f"\uc0\u55357 \u56866  Perdiste -\{bet:,\} fichas"\
    else:\
        outcome = "\uc0\u55358 \u56605  Empate \'97 fichas devueltas."\
    blackjack_games.pop(user)\
    save_data()\
    await update.message.reply_text(\
        f"\uc0\u55356 \u56527  DREAM CASINO \'b7 BlackJack\\n"\
        f"\\n"\
        f"\uc0\u55358 \u56598  Dealer \'b7 Total: \{dealer_total\}\\n"\
        f"\{fmt_cards(dealer)\}\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\} \'b7 Total: \{player_total\}\\n"\
        f"\{fmt_cards(game['player'])\}\\n"\
        f"\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}\\n\{outcome\}\\n\u55357 \u56499  Fichas: \{balances[user]:,\}",\
        reply_markup=InlineKeyboardMarkup(\
            [\
                [\
                    InlineKeyboardButton(\
                        "\uc0\u55356 \u56527  Jugar de nuevo", callback_data=f"bj:\{bet\}"\
                    ),\
                    InlineKeyboardButton("\uc0\u55356 \u57266  Cambiar apuesta", callback_data="bj_menu"),\
                ],\
                [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
            ]\
        ),\
    )\
\
\
# ---------- RULETA ----------\
RED_NUMBERS = \{1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36\}\
\
\
def get_color(n):\
    if n == 0:\
        return "\uc0\u55357 \u57314 ", "verde"\
    return ("\uc0\u55357 \u56628 ", "rojo") if n in RED_NUMBERS else ("\u9899 ", "negro")\
\
\
async def ruleta(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user.id\
    name = get_name(user)\
    if await check_locked(update, user):\
        return\
    if len(context.args) < 2:\
        await update.message.reply_text(\
            "Uso: /ruleta <apuesta> <tipo>\\n\\nTipos: rojo, negro, par, impar, 1-12, 13-24, 25-36, o un n\'famero 0-36\\n"\
            "Ejemplo: /ruleta 50 rojo",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57249  Abrir men\'fa ruleta", callback_data="ruleta_menu"\
                        )\
                    ]\
                ]\
            ),\
        )\
        return\
    try:\
        bet = int(context.args[0])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser un n\'famero.")\
        return\
    if bet <= 0:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
        return\
    if get_balance(user) < bet:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{name\}\\nSin fichas suficientes \u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user]:,\}"\
        )\
        return\
    tipo = context.args[1].lower()\
    await _play_ruleta(update, user, name, bet, tipo)\
\
\
async def _play_ruleta(update, user_id, name, bet, tipo, query=None):\
    numero = random.randint(0, 36)\
    emoji, color = get_color(numero)\
    es_par = numero != 0 and numero % 2 == 0\
    win_mult = 0\
    if tipo == "rojo" and color == "rojo":\
        win_mult = 2\
    elif tipo == "negro" and color == "negro":\
        win_mult = 2\
    elif tipo == "par" and es_par:\
        win_mult = 2\
    elif tipo == "impar" and numero != 0 and not es_par:\
        win_mult = 2\
    elif tipo == "1-12" and 1 <= numero <= 12:\
        win_mult = 3\
    elif tipo == "13-24" and 13 <= numero <= 24:\
        win_mult = 3\
    elif tipo == "25-36" and 25 <= numero <= 36:\
        win_mult = 3\
    else:\
        try:\
            if int(tipo) == numero:\
                win_mult = 36\
        except ValueError:\
            pass\
    par_str = "Par" if es_par else ("Impar" if numero != 0 else "\'97")\
    docena = (\
        "1-12"\
        if 1 <= numero <= 12\
        else (\
            "13-24" if 13 <= numero <= 24 else ("25-36" if 25 <= numero <= 36 else "\'97")\
        )\
    )\
    if win_mult > 0:\
        ganancia = bet * win_mult\
        balances[user_id] += ganancia - bet\
        outcome = f"\uc0\u55356 \u57225  \'a1Ganaste! +\{ganancia - bet:,\} fichas"\
    else:\
        if consume_powerup(user_id, "suerte"):\
            half = bet // 2\
            balances[user_id] -= half\
            outcome = f"\uc0\u55357 \u56866  Perdiste... pero \u55356 \u57152  Suerte activada \'97 solo -\{half:,\} fichas"\
        elif consume_powerup(user_id, "escudo"):\
            outcome = f"\uc0\u55357 \u56866  Perdiste... \u55357 \u57057 \u65039  Escudo activado \'97 apuesta protegida"\
        else:\
            balances[user_id] -= bet\
            outcome = f"\uc0\u55357 \u56866  Perdiste -\{bet:,\} fichas"\
    save_data()\
    text = (\
        f"\uc0\u55356 \u57249  DREAM CASINO \'b7 Ruleta\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\}\\n"\
        f"N\'famero: \{emoji\} \{numero\}  \'b7  \{color\}  \'b7  \{par_str\}  \'b7  \{docena\}\\n"\
        f"\\n"\
        f"Apostaste: \{bet:,\} fichas \uc0\u8594  \{tipo\}\\n"\
        f"\{outcome\}\\n"\
        f"\uc0\u55357 \u56499  Fichas: \{balances[user_id]:,\}"\
    )\
    kb = InlineKeyboardMarkup(\
        [\
            [\
                InlineKeyboardButton(\
                    f"\uc0\u55357 \u56580  Repetir (\{bet\}\u8594 \{tipo\})", callback_data=f"ruleta:\{bet\}:\{tipo\}"\
                ),\
                InlineKeyboardButton("\uc0\u55356 \u57249  Cambiar", callback_data="ruleta_menu"),\
            ],\
            [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
        ]\
    )\
    if query:\
        await query.edit_message_text(text, reply_markup=kb)\
    else:\
        await update.message.reply_text(text, reply_markup=kb)\
\
\
# ---------- DUELO ----------\
CARD_NAMES = \{1: "A", 11: "J", 12: "Q", 13: "K"\}\
\
\
def draw_duel_card():\
    val = random.randint(1, 13)\
    return val, CARD_NAMES.get(val, str(val))\
\
\
async def duel(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    if await check_locked(update, user.id):\
        return\
    if chat_id in pending_duels:\
        challenger = pending_duels[chat_id]\
        if challenger["user_id"] == user.id:\
            await update.message.reply_text(\
                "\uc0\u9876 \u65039  Ya tienes un duelo pendiente. Espera a que alguien lo acepte."\
            )\
        else:\
            await update.message.reply_text(\
                f"Ya hay un duelo abierto de \{challenger['name']\}.",\
                reply_markup=InlineKeyboardMarkup(\
                    [\
                        [\
                            InlineKeyboardButton(\
                                "\uc0\u9876 \u65039  \'a1Aceptar duelo!", callback_data="duel_accept"\
                            )\
                        ]\
                    ]\
                ),\
            )\
        return\
    if not context.args:\
        await update.message.reply_text(\
            "Uso: /duel <cantidad>\\nEjemplo: /duel 50",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u9876 \u65039  Abrir men\'fa duelo", callback_data="duel_menu"\
                        )\
                    ]\
                ]\
            ),\
        )\
        return\
    try:\
        bet = int(context.args[0])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  La cantidad debe ser un n\'famero.")\
        return\
    if bet <= 0:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
        return\
    if get_balance(user.id) < bet:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}\\n"\
            f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
        )\
        return\
    pending_duels[chat_id] = \{"user_id": user.id, "name": get_name(user.id), "bet": bet\}\
    await update.message.reply_text(\
        f"\uc0\u9876 \u65039  DREAM CASINO \'b7 Duelo\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{get_name(user.id)\} lanza un reto de \{bet:,\} fichas\\n"\
        f"\'bfQui\'e9n se atreve?",\
        reply_markup=InlineKeyboardMarkup(\
            [\
                [\
                    InlineKeyboardButton(\
                        "\uc0\u9876 \u65039  \'a1Aceptar duelo!", callback_data="duel_accept"\
                    )\
                ],\
                [InlineKeyboardButton("\uc0\u10060  Cancelar", callback_data="duel_cancel")],\
            ]\
        ),\
    )\
\
\
async def aceptar(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    if await check_locked(update, user.id):\
        return\
    if chat_id not in pending_duels:\
        await update.message.reply_text("No hay ning\'fan duelo pendiente.")\
        return\
    await _resolve_duel(update, user, chat_id)\
\
\
async def _resolve_duel(update, user, chat_id, query=None):\
    duel_data = pending_duels[chat_id]\
    if duel_data["user_id"] == user.id:\
        msg = "No puedes aceptar tu propio duelo \uc0\u55357 \u56836 "\
        if query:\
            await query.answer(msg, show_alert=True)\
        else:\
            await update.message.reply_text(msg)\
        return\
    bet = duel_data["bet"]\
    challenger_id = duel_data["user_id"]\
    challenger_name = duel_data["name"]\
    rival_name = get_name(user.id)\
    if get_balance(user.id) < bet:\
        msg = (\
            f"Sin fichas suficientes para aceptar \uc0\u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
        )\
        if query:\
            await query.answer(msg, show_alert=True)\
        else:\
            await update.message.reply_text(msg)\
        return\
    del pending_duels[chat_id]\
    c_val, c_name = draw_duel_card()\
    r_val, r_name = draw_duel_card()\
    if c_val > r_val:\
        balances[challenger_id] = get_balance(challenger_id) + bet\
        balances[user.id] = get_balance(user.id) - bet\
        outcome = f"\uc0\u55356 \u57286  \'a1\{challenger_name\} gana! +\{bet:,\} fichas"\
    elif r_val > c_val:\
        balances[user.id] = get_balance(user.id) + bet\
        balances[challenger_id] = get_balance(challenger_id) - bet\
        outcome = f"\uc0\u55356 \u57286  \'a1\{rival_name\} gana! +\{bet:,\} fichas"\
    else:\
        outcome = "\uc0\u55358 \u56605  \'a1Empate! Nadie pierde nada."\
    save_data()\
    text = (\
        f"\uc0\u9876 \u65039  DREAM CASINO \'b7 Duelo\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{challenger_name\}  \u8594   [\{c_name\}]\\n"\
        f"\uc0\u55357 \u56462  \{rival_name\}  \u8594   [\{r_name\}]\\n"\
        f"\\n"\
        f"Apuesta: \{bet:,\} fichas\\n"\
        f"\{outcome\}"\
    )\
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]])\
    if query:\
        await query.edit_message_text(text, reply_markup=kb)\
    else:\
        await update.message.reply_text(text, reply_markup=kb)\
\
\
async def rechazar(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    if chat_id not in pending_duels:\
        await update.message.reply_text("No hay ning\'fan duelo pendiente.")\
        return\
    if pending_duels[chat_id]["user_id"] != user.id and user.id != OWNER_ID:\
        await update.message.reply_text("Solo quien lanz\'f3 el reto puede cancelarlo.")\
        return\
    del pending_duels[chat_id]\
    await update.message.reply_text("\uc0\u10060  Duelo cancelado.")\
\
\
# ---------- RULETA RUSA ----------\
async def rusa(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    name = get_name(user.id)\
    if await check_locked(update, user.id):\
        return\
    if not context.args:\
        if chat_id in roulette_games:\
            game = roulette_games[chat_id]\
            lines = ["\uc0\u55357 \u56619  DREAM CASINO \'b7 Ruleta Rusa\\nJugadores en la mesa:\\n"]\
            for p in game["players"]:\
                lines.append(f"\uc0\u55357 \u56462  \{p['name'].lstrip('@')\}  \'b7  \{p['bet']:,\} fichas")\
            lines.append(f"\\nPozo total: \{game['pot']:,\} fichas")\
            kb = []\
            if len(game["players"]) >= 2:\
                kb.append([InlineKeyboardButton("\uc0\u55357 \u56619  \'a1JALAR!", callback_data="jalar")])\
            kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
            await update.message.reply_text(\
                "\\n".join(lines), reply_markup=InlineKeyboardMarkup(kb)\
            )\
        else:\
            await update.message.reply_text(\
                "No hay partida activa.\\nUsa /rusa <apuesta> para crear una.",\
                reply_markup=InlineKeyboardMarkup(\
                    [\
                        [\
                            InlineKeyboardButton(\
                                "\uc0\u55357 \u56619  Abrir men\'fa ruleta rusa", callback_data="rusa_menu"\
                            )\
                        ]\
                    ]\
                ),\
            )\
        return\
    try:\
        bet = int(context.args[0])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser un n\'famero.")\
        return\
    if bet <= 0:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
        return\
    await _join_rusa(update, user, chat_id, name, bet)\
\
\
async def _join_rusa(update, user, chat_id, name, bet, query=None):\
    if get_balance(user.id) < bet:\
        msg = f"\uc0\u55357 \u56462  \{name\}\\nSin fichas suficientes \u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
        if query:\
            await query.edit_message_text(\
                msg,\
                reply_markup=InlineKeyboardMarkup(\
                    [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
                ),\
            )\
        else:\
            await update.message.reply_text(msg)\
        return\
    if chat_id in roulette_games:\
        for p in roulette_games[chat_id]["players"]:\
            if p["user_id"] == user.id:\
                msg = f"\uc0\u55357 \u56462  \{name\}\\nYa est\'e1s en la partida con \{p['bet']:,\} fichas apostadas."\
                if query:\
                    await query.answer(msg, show_alert=True)\
                else:\
                    await update.message.reply_text(msg)\
                return\
    else:\
        roulette_games[chat_id] = \{"players": [], "pot": 0\}\
    balances[user.id] -= bet\
    save_data()\
    roulette_games[chat_id]["players"].append(\
        \{"user_id": user.id, "name": name, "bet": bet\}\
    )\
    roulette_games[chat_id]["pot"] += bet\
    game = roulette_games[chat_id]\
    n = len(game["players"])\
    kb = []\
    if n >= 2:\
        kb.append([InlineKeyboardButton("\uc0\u55357 \u56619  \'a1JALAR!", callback_data="jalar")])\
    kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
    text = (\
        f"\uc0\u55357 \u56619  DREAM CASINO \'b7 Ruleta Rusa\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\} entra con \{bet:,\} fichas\\n"\
        f"Pozo: \{game['pot']:,\}  \'b7  Jugadoras: \{n\}\\n"\
        f"\\n"\
        f"\{'\'a1Presiona JALAR para disparar!' if n >= 2 else 'Esperando m\'e1s jugadoras... (m\'edn. 2)'\}"\
    )\
    if query:\
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))\
    else:\
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))\
\
\
async def jalar(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    if await check_locked(update, user.id):\
        return\
    if chat_id not in roulette_games:\
        await update.message.reply_text("No hay ninguna partida activa.")\
        return\
    await _fire_rusa(update, chat_id)\
\
\
async def _fire_rusa(update, chat_id, query=None):\
    game = roulette_games[chat_id]\
    if len(game["players"]) < 2:\
        msg = "\uc0\u10060  Se necesitan al menos 2 jugadoras para disparar."\
        if query:\
            await query.answer(msg, show_alert=True)\
        else:\
            await update.message.reply_text(msg)\
        return\
    winner = random.choice(game["players"])\
    pot = game["pot"]\
    balances[winner["user_id"]] = get_balance(winner["user_id"]) + pot\
    save_data()\
    del roulette_games[chat_id]\
    losers = [p for p in game["players"] if p["user_id"] != winner["user_id"]]\
    loser_lines = "\\n".join(\
        [f"\uc0\u55357 \u56448  \{p['name'].lstrip('@')\}  \'b7  -\{p['bet']:,\} fichas" for p in losers]\
    )\
    text = (\
        f"\uc0\u55357 \u56619  DREAM CASINO \'b7 Ruleta Rusa\\n"\
        f"\\n"\
        f"\uc0\u55356 \u57266  Girando el tambor...\\n"\
        f"\uc0\u55357 \u56485  \'a1BANG!\\n"\
        f"\\n"\
        f"Eliminadas:\\n\{loser_lines\}\\n"\
        f"\\n"\
        f"\uc0\u55356 \u57286  \'a1\{winner['name'].lstrip('@')\} sobrevive y gana todo!\\n"\
        f"+\{pot:,\} fichas\\n"\
        f"\uc0\u55357 \u56499  Fichas: \{balances[winner['user_id']]:,\}"\
    )\
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]])\
    if query:\
        await query.edit_message_text(text, reply_markup=kb)\
    else:\
        await update.message.reply_text(text, reply_markup=kb)\
\
\
# ---------- RANKING ----------\
async def ranking(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    if not balances:\
        await update.message.reply_text("No hay jugadoras a\'fan \uc0\u55358 \u56631 ")\
        return\
    sorted_players = sorted(balances.items(), key=lambda x: x[1], reverse=True)[:10]\
    lines = ["\uc0\u55357 \u56401  DREAM CASINO \'b7 Top Jugadores\\n"]\
    medals = ["\uc0\u55358 \u56647 ", "\u55358 \u56648 ", "\u55358 \u56649 "]\
    for i, (user_id, bal) in enumerate(sorted_players):\
        medal = medals[i] if i < 3 else f"\{i + 1\}."\
        badge = rank_badge(user_id)\
        lines.append(\
            f"\{medal\} \{badge\}\{get_name(user_id).lstrip('@')\}  \'b7  \{bal:,\} fichas"\
        )\
    await update.message.reply_text(\
        "\\n".join(lines),\
        reply_markup=InlineKeyboardMarkup(\
            [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
        ),\
    )\
\
\
# ---------- GIVE ----------\
async def give(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    sender = update.effective_user\
    sender_name = get_name(sender.id)\
    if await check_locked(update, sender.id):\
        return\
    if len(context.args) < 2:\
        await update.message.reply_text(\
            "Uso: /give <@usuario> <cantidad>\\nEjemplo: /give @pepito 100",\
            reply_markup=InlineKeyboardMarkup(\
                [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
            ),\
        )\
        return\
    target_query = context.args[0]\
    try:\
        amount = int(context.args[1])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  La cantidad debe ser un n\'famero.")\
        return\
    if amount <= 0:\
        await update.message.reply_text("\uc0\u10060  La cantidad debe ser mayor a 0.")\
        return\
    target_id = find_user_by_name(target_query)\
    if target_id is None:\
        await update.message.reply_text(\
            f"\uc0\u10060  No encontr\'e9 al usuario \{target_query\}.\\nEl usuario debe haber usado el bot al menos una vez."\
        )\
        return\
    if target_id == sender.id:\
        await update.message.reply_text("\uc0\u10060  No puedes enviarte fichas a ti misma.")\
        return\
    if get_balance(sender.id) < amount:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56462  \{sender_name\}\\n"\
            f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[sender.id]:,\}"\
        )\
        return\
    balances[sender.id] -= amount\
    balances[target_id] = get_balance(target_id) + amount\
    save_data()\
    target_name = get_name(target_id)\
    await update.message.reply_text(\
        f"\uc0\u55357 \u56504  DREAM CASINO \'b7 Transferencia\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{sender_name\} \u8594  \{target_name.lstrip('@')\}\\n"\
        f"Fichas enviadas: \{amount:,\}\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56499  \{sender_name\}: \{balances[sender.id]:,\}\\n"\
        f"\uc0\u55357 \u56499  \{target_name.lstrip('@')\}: \{balances[target_id]:,\}",\
        reply_markup=InlineKeyboardMarkup(\
            [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
        ),\
    )\
\
\
# ---------- ADDBALANCE ----------\
async def addbalance(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user.id\
    if user != OWNER_ID:\
        await update.message.reply_text("\uc0\u9940  No tienes permiso para usar este comando.")\
        return\
    if len(context.args) != 2:\
        await update.message.reply_text("Uso: /addbalance <user_id> <cantidad>")\
        return\
    try:\
        target_id = int(context.args[0])\
        amount = int(context.args[1])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  user_id y cantidad deben ser n\'fameros.")\
        return\
    get_balance(target_id)\
    balances[target_id] += amount\
    save_data()\
    await update.message.reply_text(\
        f"\uc0\u9989  Se agregaron \{amount:,\} fichas a \{get_name(target_id)\}.\\n"\
        f"\uc0\u55357 \u56499  Fichas: \{balances[target_id]:,\}"\
    )\
\
\
async def tienda_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    if await check_locked(update, user.id):\
        return\
    r = ranks.get(user.id)\
    badge = (\
        SHOP_RANKS[r]["emoji"] + " " + SHOP_RANKS[r]["name"]\
        if r in SHOP_RANKS\
        else "Ninguno"\
    )\
    pu = powerups.get(user.id, \{\})\
    inv_lines = "\\n".join(\
        [\
            f"\uc0\u55357 \u56613  Racha x2: \{pu.get('racha', 0)\} cargas",\
            f"\uc0\u55356 \u57152  Suerte: \{pu.get('suerte', 0)\} cargas",\
        ]\
    )\
    msg = await update.message.reply_text(\
        f"\uc0\u55357 \u57042  DREAM CASINO \'b7 Boutique\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
        f"\uc0\u55356 \u57238 \u65039  Rango: \{badge\}\\n"\
        f"\\n"\
        f"Inventario:\\n\{inv_lines\}\\n"\
        f"\\n\'bfQu\'e9 quer\'e9s comprar?",\
        reply_markup=InlineKeyboardMarkup(\
            [\
                [\
                    InlineKeyboardButton("\uc0\u55356 \u57238 \u65039  Rangos", callback_data="tienda_rangos"),\
                    InlineKeyboardButton(\
                        "\uc0\u9889  Power-ups", callback_data="tienda_powerups"\
                    ),\
                ],\
                [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
            ]\
        ),\
    )\
    menu_owners[(update.effective_chat.id, msg.message_id)] = user.id\
\
\
# ---------- KISS ----------\
\
import aiohttp\
\
\
def _display(user_obj=None, handle_text=None):\
    """Devuelve '@handle' si tiene username, si no el primer nombre."""\
    if user_obj:\
        return f"@\{user_obj.username\}" if user_obj.username else user_obj.first_name\
    if handle_text:\
        return f"@\{handle_text\}"\
    return "alguien"\
\
\
async def kiss(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _run_social(\
        update,\
        context,\
        cmd="kiss",\
        category="kiss",\
        fallback=[f"https://nekos.best/api/v2/kiss/000\{i\}.gif" for i in range(1, 6)],\
        texts=[\
            "\uc0\u55357 \u56459  \'a1\{s\} le dio un besito a \{t\}! \u55357 \u56856 ",\
            "\uc0\u55357 \u56856  \{s\} se acerc\'f3 y le plant\'f3 un beso a \{t\} \u55357 \u56459 ",\
            "\uc0\u55357 \u56469  \{s\} \u8594  \u55357 \u56459  \u8594  \{t\}  \'a1qu\'e9 rom\'e1ntico!",\
            "\uc0\u55356 \u57145  \{s\} le rob\'f3 un beso a \{t\} \u55357 \u56459 ",\
            "\uc0\u55357 \u56459  \'a1Mua! \{s\} bes\'f3 a \{t\} con todo el amor \u55357 \u56469 ",\
        ],\
        count_label="\uc0\u55357 \u56459  Se han besado",\
        usage_hint="",\
    )\
\
\
# ---------- SOCIAL COMMANDS ----------\
\
\
async def _get_social_gif(category: str, fallback: list) -> str:\
    """Obtiene GIF de nekos.best si la categor\'eda existe, si no usa fallback."""\
    if category:\
        try:\
            async with aiohttp.ClientSession() as session:\
                async with session.get(\
                    f"https://nekos.best/api/v2/\{category\}",\
                    timeout=aiohttp.ClientTimeout(total=5),\
                ) as resp:\
                    if resp.status == 200:\
                        data = await resp.json()\
                        return data["results"][0]["url"]\
        except Exception:\
            pass\
    return random.choice(fallback)\
\
\
def _resolve_target(msg, context, sender_id):\
    """Single-target resolver (usado por _nsfw_social)."""\
    target_display = None\
    target_user = None\
    if context.args:\
        if context.args[0].lower() == "random":\
            candidates = [uid for uid in names if uid != sender_id]\
            if not candidates:\
                return None, None\
            rid = random.choice(candidates)\
\
            class _F:\
                id = rid\
                first_name = names[rid]\
                username = None\
\
            return _F(), names[rid]\
        else:\
            if msg.entities:\
                for ent in msg.entities:\
                    if ent.type == "text_mention" and ent.user:\
                        save_name(ent.user)\
                        return ent.user, _display(user_obj=ent.user)\
                    elif ent.type == "mention":\
                        handle = msg.text[ent.offset + 1 : ent.offset + ent.length]\
                        return None, _display(handle_text=handle)\
            return None, _display(handle_text=context.args[0].lstrip("@"))\
    elif msg.reply_to_message and msg.reply_to_message.from_user:\
        t = msg.reply_to_message.from_user\
        save_name(t)\
        return t, _display(user_obj=t)\
    return target_user, target_display\
\
\
def _resolve_targets(msg, context, sender_id):\
    """Multi-target resolver \'97 devuelve lista de (user_or_fake, display_str)."""\
    if context.args:\
        if context.args[0].lower() == "random":\
            candidates = [uid for uid in names if uid != sender_id]\
            if not candidates:\
                return []\
            rid = random.choice(candidates)\
\
            class _F:\
                id = rid\
                first_name = names[rid]\
                username = None\
\
            return [(_F(), names[rid])]\
        # Parsear TODAS las menciones del mensaje\
        seen = set()\
        targets = []\
        if msg.entities:\
            for ent in msg.entities:\
                if ent.type == "text_mention" and ent.user:\
                    if ent.user.id != sender_id and ent.user.id not in seen:\
                        save_name(ent.user)\
                        targets.append((ent.user, _display(user_obj=ent.user)))\
                        seen.add(ent.user.id)\
                elif ent.type == "mention":\
                    handle = msg.text[ent.offset + 1 : ent.offset + ent.length]\
                    if handle.lower() not in seen:\
                        targets.append((None, _display(handle_text=handle)))\
                        seen.add(handle.lower())\
        # fallback: interpretar cada arg como handle\
        if not targets:\
            for arg in context.args:\
                handle = arg.lstrip("@")\
                if handle.lower() not in seen:\
                    targets.append((None, _display(handle_text=handle)))\
                    seen.add(handle.lower())\
        return targets\
    elif msg.reply_to_message and msg.reply_to_message.from_user:\
        t = msg.reply_to_message.from_user\
        save_name(t)\
        return [(t, _display(user_obj=t))]\
    return []\
\
\
def _join_names(displays: list) -> str:\
    """Une una lista de nombres: 'A', 'A y B', 'A, B y C'."""\
    if len(displays) == 1:\
        return displays[0]\
    if len(displays) == 2:\
        return f"\{displays[0]\} y \{displays[1]\}"\
    return ", ".join(displays[:-1]) + f" y \{displays[-1]\}"\
\
\
async def _run_social(\
    update, context, *, cmd, category, fallback, texts, count_label, usage_hint\
):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    # Detectar "sin argumentos" \uc0\u8594  mostrar usage\
    has_args = bool(context.args)\
    has_reply = bool(msg.reply_to_message and msg.reply_to_message.from_user)\
    if not has_args and not has_reply:\
        await msg.reply_text(\
            f"Uso: /\{cmd\} @usuario @usuario2 ...  \'97  o respond\'e9 el mensaje de alguien, o /\{cmd\} random\\n\{usage_hint\}"\
        )\
        return\
\
    targets = _resolve_targets(msg, context, sender.id)\
\
    if not targets:\
        if has_args and context.args[0].lower() == "random":\
            await msg.reply_text("\uc0\u55357 \u56837  No hay nadie m\'e1s por aqu\'ed todav\'eda...")\
        else:\
            await msg.reply_text(\
                f"Uso: /\{cmd\} @usuario @usuario2 ...  \'97  o respond\'e9 el mensaje de alguien, o /\{cmd\} random\\n\{usage_hint\}"\
            )\
        return\
\
    sender_display = _display(user_obj=sender)\
    gif_url = await _get_social_gif(category, fallback)\
    joined = _join_names([d for _, d in targets])\
\
    # Actualizar contador para cada par\
    for target_user, target_disp in targets:\
        target_key = (\
            str(target_user.id) if target_user else target_disp.lower().lstrip("@")\
        )\
        pair_key = f"\{cmd\}_" + "_".join(sorted([str(sender.id), target_key]))\
        kisses[pair_key] = kisses.get(pair_key, 0) + 1\
    save_data()\
\
    if len(targets) == 1:\
        target_user, target_disp = targets[0]\
        target_key = (\
            str(target_user.id) if target_user else target_disp.lower().lstrip("@")\
        )\
        pair_key = f"\{cmd\}_" + "_".join(sorted([str(sender.id), target_key]))\
        total = kisses[pair_key]\
        count_line = f"\\n\{count_label\} \{total\} \{'vez' if total == 1 else 'veces'\}"\
    else:\
        count_line = f"\\n\'a1Todo a la vez! \uc0\u55356 \u57225 "\
\
    caption = random.choice(texts).format(s=sender_display, t=joined) + count_line\
\
    try:\
        await msg.reply_animation(animation=gif_url, caption=caption)\
    except Exception:\
        await msg.reply_text(caption)\
\
\
# ---- HUG ----\
async def hug(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _run_social(\
        update,\
        context,\
        cmd="hug",\
        category="hug",\
        fallback=[f"https://nekos.best/api/v2/hug/000\{i\}.gif" for i in range(1, 6)],\
        texts=[\
            "\uc0\u55358 \u56599  \'a1\{s\} le dio un abrazo enorme a \{t\}!",\
            "\uc0\u55357 \u56475  \{s\} abraz\'f3 fuerte a \{t\} \'97 \'a1qu\'e9 ternura!",\
            "\uc0\u55358 \u57026  \{s\} \u8594  \u55358 \u56599  \u8594  \{t\}",\
            "\uc0\u55357 \u56469  \{s\} no pudo evitarlo y abraz\'f3 a \{t\}",\
            "\uc0\u55358 \u56599  \'a1Mua! \{s\} envolvi\'f3 a \{t\} en un abrazo",\
        ],\
        count_label="\uc0\u55358 \u56599  Se han abrazado",\
        usage_hint="",\
    )\
\
\
# ---- REDGIFS HELPER ----\
async def _get_redgifs_gif(search_text: str) -> str | None:\
    """Busca un GIF animado en Rule34.xxx para el t\'e9rmino dado."""\
    try:\
        async with aiohttp.ClientSession() as session:\
            params = \{\
                "page": "dapi",\
                "s": "post",\
                "q": "index",\
                "json": "1",\
                "tags": f"\{search_text\} animated",\
                "limit": "100",\
            \}\
            async with session.get(\
                "https://rule34.xxx/index.php",\
                params=params,\
                timeout=aiohttp.ClientTimeout(total=8),\
            ) as resp:\
                if resp.status != 200:\
                    return None\
                data = await resp.json(content_type=None)\
                if not data:\
                    return None\
                # Filtrar solo GIFs o MP4\
                media = [\
                    p["file_url"]\
                    for p in data\
                    if p.get("file_url", "").endswith((".gif", ".mp4"))\
                ]\
                if not media:\
                    return None\
                return random.choice(media)\
    except Exception:\
        return None\
\
\
# ---- SLAP ----\
async def slap(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _run_social(\
        update,\
        context,\
        cmd="slap",\
        category="slap",\
        fallback=[f"https://nekos.best/api/v2/slap/000\{i\}.gif" for i in range(1, 6)],\
        texts=[\
            "\uc0\u55357 \u56395  \'a1\{s\} le peg\'f3 una cachetada a \{t\}! \u55357 \u56868 ",\
            "\uc0\u55357 \u56868  \{s\} \u8594  \u55357 \u56395  \u8594  \{t\}  \'a1PAF!",\
            "\uc0\u55357 \u56482  \{s\} perdi\'f3 la paciencia y le cachet\'f3 a \{t\}",\
            "\uc0\u55357 \u56395  \'a1\{t\} recibi\'f3 una bofetada de \{s\}! \u55357 \u56881 ",\
            "\uc0\u55357 \u56864  \{s\} le mand\'f3 un guantazo a \{t\} \'97 \'a1zas!",\
        ],\
        count_label="\uc0\u55357 \u56395  Se han abofeteado",\
        usage_hint="",\
    )\
\
\
# ---- PUNCH ----\
async def punch(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _run_social(\
        update,\
        context,\
        cmd="punch",\
        category="yeet",\
        fallback=[f"https://nekos.best/api/v2/yeet/000\{i\}.gif" for i in range(1, 6)],\
        texts=[\
            "\uc0\u55357 \u56394  \'a1\{s\} le meti\'f3 un pu\'f1etazo a \{t\}! \u55357 \u56485 ",\
            "\uc0\u55357 \u56485  \{s\} \u8594  \u55357 \u56394  \u8594  \{t\}  \'a1BOOM!",\
            "\uc0\u55357 \u56868  \{s\} se cans\'f3 y le dio un pi\'f1azo a \{t\}",\
            "\uc0\u55357 \u56394  \'a1\{t\} recibi\'f3 un golpe de \{s\}! \u55357 \u56885 ",\
            "\uc0\u55357 \u56482  \{s\} le mand\'f3 un derechazo a \{t\} \'97 \'a1crack!",\
        ],\
        count_label="\uc0\u55357 \u56394  Se han golpeado",\
        usage_hint="",\
    )\
\
\
# ---- SQUIRT ----\
async def _squirt_get_video() -> bytes | None:\
    try:\
        async with aiohttp.ClientSession() as s:\
            async with s.get(\
                "https://api.redgifs.com/v2/auth/temporary",\
                headers=\{"User-Agent": "Mozilla/5.0"\},\
                timeout=aiohttp.ClientTimeout(total=7),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[squirt] token status=\{r.status\}")\
                    return None\
                token = (await r.json()).get("token", "")\
            if not token:\
                logger.error("[squirt] token vac\'edo")\
                return None\
            async with s.get(\
                "https://api.redgifs.com/v2/gifs/search",\
                params=\{\
                    "search_text": "squirting",\
                    "tags": "squirting",\
                    "count": 20,\
                    "order": "trending",\
                \},\
                headers=\{\
                    "Authorization": f"Bearer \{token\}",\
                    "User-Agent": "Mozilla/5.0",\
                \},\
                timeout=aiohttp.ClientTimeout(total=10),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[squirt] search status=\{r.status\}")\
                    return None\
                gifs = (await r.json()).get("gifs", [])\
                pool = [g for g in gifs if g.get("urls", \{\}).get("sd")]\
                if not pool:\
                    logger.error("[squirt] sin resultados con sd url")\
                    return None\
                sd_url = random.choice(pool)["urls"]["sd"]\
                logger.info(f"[squirt] descargando \{sd_url\}")\
            async with s.get(\
                sd_url,\
                headers=\{\
                    "User-Agent": "Mozilla/5.0",\
                    "Referer": "https://www.redgifs.com",\
                \},\
                timeout=aiohttp.ClientTimeout(total=30),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[squirt] download status=\{r.status\}")\
                    return None\
                data = await r.read()\
                logger.info(f"[squirt] OK \{len(data)\} bytes")\
                return data\
    except Exception as e:\
        logger.error(f"[squirt] excepci\'f3n: \{e\}")\
        return None\
\
\
async def squirt(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
    target_user, target_display = _resolve_target(msg, context, sender.id)\
    if target_display is None and target_user is None:\
        await msg.reply_text("\uc0\u55357 \u56837  No hay nadie m\'e1s por aqu\'ed todav\'eda...")\
        return\
    if not target_display:\
        await msg.reply_text(\
            "Uso: /squirt @usuario  \'97  o respond\'e9 el mensaje de alguien, o /squirt random"\
        )\
        return\
    sender_display = _display(user_obj=sender)\
    target_key = (\
        str(target_user.id) if target_user else target_display.lower().lstrip("@")\
    )\
    pair_key = "squirt_" + "_".join(sorted([str(sender.id), target_key]))\
    kisses[pair_key] = kisses.get(pair_key, 0) + 1\
    save_data()\
    count = kisses[pair_key]\
    count_line = f"\\n\uc0\u55357 \u56486  Han squirteado \{count\} \{'vez' if count == 1 else 'veces'\}"\
    texts = [\
        "\uc0\u55357 \u56486  \'a1\{s\} hizo squirt sobre \{t\}! \u55357 \u56840 ",\
        "\uc0\u55357 \u56619 \u55357 \u56486  \{s\} apunt\'f3 directo a \{t\} sin piedad \u55357 \u56834 ",\
        "\uc0\u55357 \u56487  \'a1\{t\} no lo vio venir! \{s\} le dio con todo \u55357 \u56486 ",\
        "\uc0\u55357 \u56847  \{s\} \u8594  \u55357 \u56486  \u8594  \{t\}  sin frenos",\
        "\uc0\u55357 \u56486  \'a1\{s\} empap\'f3 a \{t\} de pies a cabeza! \u55357 \u56834 ",\
        "\uc0\u55356 \u57098  \{s\} hizo explotar todo sobre \{t\} \u55357 \u56486 \u55357 \u56840 ",\
    ]\
    caption = (\
        random.choice(texts).format(s=sender_display, t=target_display) + count_line\
    )\
    data = await _squirt_get_video()\
    if data:\
        try:\
            from telegram import InputFile\
\
            await msg.reply_animation(\
                animation=InputFile(io.BytesIO(data), filename="squirt.mp4"),\
                caption=caption,\
            )\
            return\
        except Exception as e:\
            logger.error(f"[squirt] error enviando: \{e\}")\
    await msg.reply_text(caption)\
\
\
# ---- SPANK ----\
async def _spank_get_video() -> bytes | None:\
    try:\
        async with aiohttp.ClientSession() as s:\
            async with s.get(\
                "https://api.redgifs.com/v2/auth/temporary",\
                headers=\{"User-Agent": "Mozilla/5.0"\},\
                timeout=aiohttp.ClientTimeout(total=7),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[spank] token status=\{r.status\}")\
                    return None\
                token = (await r.json()).get("token", "")\
            if not token:\
                logger.error("[spank] token vac\'edo")\
                return None\
            async with s.get(\
                "https://api.redgifs.com/v2/niches/ass-slap/gifs?count=20&page=1&order=trending",\
                headers=\{\
                    "Authorization": f"Bearer \{token\}",\
                    "User-Agent": "Mozilla/5.0",\
                \},\
                timeout=aiohttp.ClientTimeout(total=10),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[spank] niche status=\{r.status\}")\
                    return None\
                gifs = (await r.json()).get("gifs", [])\
                _NO = \{\
                    "sex",\
                    "pussy",\
                    "cumshot",\
                    "blowjob",\
                    "bbc",\
                    "anal",\
                    "dildo",\
                    "cum",\
                    "asshole",\
                    "gay",\
                    "masturbating",\
                    "solo",\
                    "penetration",\
                    "pounding",\
                    "wet pussy",\
                    "big dick",\
                \}\
                pool = [\
                    g\
                    for g in gifs\
                    if g.get("urls", \{\}).get("sd")\
                    and g.get("duration", 999) <= 15\
                    and not any(t.lower() in _NO for t in g.get("tags", []))\
                ]\
                if not pool:\
                    pool = [\
                        g\
                        for g in gifs\
                        if g.get("urls", \{\}).get("sd") and g.get("duration", 999) <= 10\
                    ]\
                if not pool:\
                    logger.error("[spank] sin resultados")\
                    return None\
                sd_url = random.choice(pool)["urls"]["sd"]\
                logger.info(f"[spank] descargando \{sd_url\}")\
            async with s.get(\
                sd_url,\
                headers=\{\
                    "User-Agent": "Mozilla/5.0",\
                    "Referer": "https://www.redgifs.com",\
                \},\
                timeout=aiohttp.ClientTimeout(total=30),\
            ) as r:\
                if r.status != 200:\
                    logger.error(f"[spank] download status=\{r.status\}")\
                    return None\
                data = await r.read()\
                logger.info(f"[spank] OK \{len(data)\} bytes")\
                return data\
    except Exception as e:\
        logger.error(f"[spank] excepci\'f3n: \{e\}")\
        return None\
\
\
async def spank(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
    target_user, target_display = _resolve_target(msg, context, sender.id)\
    if target_display is None and target_user is None:\
        await msg.reply_text("\uc0\u55357 \u56837  No hay nadie m\'e1s por aqu\'ed todav\'eda...")\
        return\
    if not target_display:\
        await msg.reply_text(\
            "Uso: /spank @usuario  \'97  o respond\'e9 el mensaje de alguien, o /spank random"\
        )\
        return\
    sender_display = _display(user_obj=sender)\
    target_key = (\
        str(target_user.id) if target_user else target_display.lower().lstrip("@")\
    )\
    pair_key = "spank_" + "_".join(sorted([str(sender.id), target_key]))\
    kisses[pair_key] = kisses.get(pair_key, 0) + 1\
    save_data()\
    count = kisses[pair_key]\
    count_line = f"\\n\uc0\u55357 \u56395  Han nalgadeado \{count\} \{'vez' if count == 1 else 'veces'\}"\
    texts = [\
        "\uc0\u55357 \u56395  \'a1\{s\} le dio una nalgada a \{t\}! \u55357 \u56840 ",\
        "\uc0\u55356 \u57169 \u55357 \u56485  \{s\} \u8594  nalgada \u8594  \{t\}  \'a1PAF!",\
        "\uc0\u55357 \u56847  \{s\} no pudo resistirse y le nalgade\'f3 a \{t\} \u55357 \u56395 ",\
        "\uc0\u55356 \u57169  \'a1\{t\} recibi\'f3 una buena nalgada de \{s\}! \u55357 \u56834 ",\
        "\uc0\u55357 \u56485  \{s\} le dio duro en la cola a \{t\} \u55357 \u56395 \u55357 \u56840 ",\
        "\uc0\u55356 \u57169  \'a1\{s\} castig\'f3 a \{t\} con una buena nalgada!",\
    ]\
    caption = (\
        random.choice(texts).format(s=sender_display, t=target_display) + count_line\
    )\
    data = await _spank_get_video()\
    if data:\
        try:\
            from telegram import InputFile\
\
            await msg.reply_animation(\
                animation=InputFile(io.BytesIO(data), filename="spank.mp4"),\
                caption=caption,\
            )\
            return\
        except Exception as e:\
            logger.error(f"[spank] error enviando: \{e\}")\
    await msg.reply_text(caption)\
\
\
# ---- PAT ----\
async def pat(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _run_social(\
        update,\
        context,\
        cmd="pat",\
        category="pat",\
        fallback=[f"https://nekos.best/api/v2/pat/000\{i\}.gif" for i in range(1, 6)],\
        texts=[\
            "\uc0\u9995  \{s\} le dio unos palmaditas en la cabeza a \{t\} \u55358 \u56697 ",\
            "\uc0\u55357 \u56395  \{s\} \u8594  \u9995  \u8594  \{t\}  \'a1buena persona!",\
            "\uc0\u55358 \u56697  \{s\} palme\'f3 la cabeza de \{t\} con cari\'f1o",\
            "\uc0\u10024  \{s\} le hizo un pat pat a \{t\}",\
            "\uc0\u55357 \u56475  \{s\} consol\'f3 a \{t\} con palmaditas",\
        ],\
        count_label="\uc0\u9995  Se han dado palmaditas",\
        usage_hint="",\
    )\
\
\
# Nichos de Redgifs \'97 curados para coherencia con el comando\
_SEX_NICHES = [\
    "rough-sex",\
    "real-couples",\
    "anal-sex",\
    "she-fucks-him",\
    "when-it-goes-in",\
    "lips-that-grip",\
    "pussy-from-behind",\
    "hotwife-lifestyle",\
]\
_CUM_NICHES = [\
    "money-shots",\
    "covered-in-cum",\
    "girls-finishing-the-job",\
]\
\
\
# Cach\'e9 del token temporal de Redgifs (v\'e1lido ~30 min)\
_rg_token_cache: dict = \{"token": "", "expires": 0.0\}\
\
\
async def _redgifs_token() -> str:\
    import time\
\
    if time.time() < _rg_token_cache["expires"]:\
        return _rg_token_cache["token"]\
    try:\
        async with aiohttp.ClientSession() as s:\
            async with s.get(\
                "https://api.redgifs.com/v2/auth/temporary",\
                headers=\{"User-Agent": "Mozilla/5.0"\},\
                timeout=aiohttp.ClientTimeout(total=7),\
            ) as r:\
                if r.status == 200:\
                    d = await r.json()\
                    tok = d.get("token", "")\
                    _rg_token_cache["token"] = tok\
                    _rg_token_cache["expires"] = time.time() + 1800\
                    return tok\
    except Exception:\
        pass\
    return ""\
\
\
async def _redgifs_mp4(niches: list) -> bytes | None:\
    """\
    Descarga un clip corto de Redgifs del nicho elegido al azar.\
    Usa el SD (~1-3 MB) para no pasarse del l\'edmite de Telegram.\
    """\
    token = await _redgifs_token()\
    if not token:\
        return None\
    niche = random.choice(niches)\
    page = random.randint(1, 30)\
    try:\
        async with aiohttp.ClientSession() as s:\
            async with s.get(\
                f"https://api.redgifs.com/v2/niches/\{niche\}/gifs?count=20&page=\{page\}&order=trending",\
                headers=\{\
                    "User-Agent": "Mozilla/5.0",\
                    "Authorization": f"Bearer \{token\}",\
                \},\
                timeout=aiohttp.ClientTimeout(total=8),\
            ) as r:\
                if r.status != 200:\
                    return None\
                d = await r.json()\
                gifs = d.get("gifs", [])\
                short = [\
                    g\
                    for g in gifs\
                    if g.get("duration", 999) <= 20 and g.get("urls", \{\}).get("sd")\
                ]\
                pool = (\
                    short if short else [g for g in gifs if g.get("urls", \{\}).get("sd")]\
                )\
                if not pool:\
                    return None\
                chosen = random.choice(pool)\
                sd_url = chosen["urls"]["sd"]\
                async with s.get(\
                    sd_url,\
                    headers=\{\
                        "User-Agent": "Mozilla/5.0",\
                        "Referer": "https://www.redgifs.com",\
                    \},\
                    timeout=aiohttp.ClientTimeout(total=20),\
                ) as vid_r:\
                    if vid_r.status == 200:\
                        return await vid_r.read()\
    except Exception:\
        pass\
    return None\
\
\
async def _nsfw_social(update, context, *, cmd, niches, texts, count_label):\
    """Handler gen\'e9rico para comandos NSFW \'97 clips reales de Redgifs."""\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    target_user, target_display = _resolve_target(msg, context, sender.id)\
    if target_display is None and target_user is None:\
        await msg.reply_text("\uc0\u55357 \u56837  No hay nadie m\'e1s por aqu\'ed todav\'eda...")\
        return\
    if not target_display:\
        await msg.reply_text(\
            f"Uso: /\{cmd\} @usuario  \'97  o respond\'e9 el mensaje de alguien, o /\{cmd\} random"\
        )\
        return\
\
    sender_display = _display(user_obj=sender)\
    target_key = (\
        str(target_user.id) if target_user else target_display.lower().lstrip("@")\
    )\
    pair_key = f"\{cmd\}_" + "_".join(sorted([str(sender.id), target_key]))\
    kisses[pair_key] = kisses.get(pair_key, 0) + 1\
    save_data()\
    total_count = kisses[pair_key]\
    count_line = (\
        f"\\n\{count_label\} \{total_count\} \{'vez' if total_count == 1 else 'veces'\}"\
    )\
    caption = (\
        random.choice(texts).format(s=sender_display, t=target_display) + count_line\
    )\
\
    data = await _redgifs_mp4(niches)\
    if data:\
        try:\
            from telegram import InputFile\
\
            await msg.reply_animation(\
                animation=InputFile(io.BytesIO(data), filename="nsfw.mp4"),\
                caption=caption,\
            )\
            return\
        except Exception:\
            pass\
    await msg.reply_text(caption)\
\
\
async def _redgifs_search_mp4(search_text: str) -> bytes | None:\
    """Busca por keyword en RedGifs (m\'e1s flexible que niches)."""\
    token = await _redgifs_token()\
    if not token:\
        return None\
    try:\
        async with aiohttp.ClientSession() as s:\
            async with s.get(\
                "https://api.redgifs.com/v2/gifs/search",\
                params=\{\
                    "search_text": search_text,\
                    "count": 20,\
                    "order": "trending",\
                    "page": random.randint(1, 5),\
                \},\
                headers=\{\
                    "User-Agent": "Mozilla/5.0",\
                    "Authorization": f"Bearer \{token\}",\
                \},\
                timeout=aiohttp.ClientTimeout(total=10),\
            ) as r:\
                if r.status != 200:\
                    return None\
                d = await r.json()\
                gifs = d.get("gifs", [])\
                short = [\
                    g\
                    for g in gifs\
                    if g.get("duration", 999) <= 20 and g.get("urls", \{\}).get("sd")\
                ]\
                pool = (\
                    short if short else [g for g in gifs if g.get("urls", \{\}).get("sd")]\
                )\
                if not pool:\
                    return None\
                chosen = random.choice(pool)\
                sd_url = chosen["urls"]["sd"]\
                async with s.get(\
                    sd_url,\
                    headers=\{\
                        "User-Agent": "Mozilla/5.0",\
                        "Referer": "https://www.redgifs.com",\
                    \},\
                    timeout=aiohttp.ClientTimeout(total=25),\
                ) as vid_r:\
                    if vid_r.status == 200:\
                        return await vid_r.read()\
    except Exception:\
        pass\
    return None\
\
\
# ---- SEX ----\
async def sex(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _nsfw_social(\
        update,\
        context,\
        cmd="sex",\
        niches=_SEX_NICHES,\
        texts=[\
            "\uc0\u55357 \u56486  \'a1\{s\} le dio como cajon que no cierra a \{t\}! \u55357 \u56847 ",\
            "\uc0\u55357 \u56840  \{s\} se follo sin condon a \{t\} ... \u55357 \u56384 \u55357 \u56486 ",\
            "\uc0\u55357 \u56613  \{s\} \u8594  \u55357 \u57039 \u65039  \u8594  \{t\}  \'a1que lo pasen bien! \u55357 \u56847 ",\
            "\uc0\u55357 \u56459  \{s\} arrastr\'f3 a \{t\} al cuarto sin decir nada \u55357 \u57002 \u55357 \u56613 ",\
            "\uc0\u55357 \u56847  \{s\} le susurr\'f3 algo al o\'eddo a \{t\}... y se fueron \u55357 \u56486 ",\
        ],\
        count_label="\uc0\u55357 \u56613  Lo han hecho",\
    )\
\
\
# ---- CUM ----\
async def cum(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    await _nsfw_social(\
        update,\
        context,\
        cmd="cum",\
        niches=_CUM_NICHES,\
        texts=[\
            "\uc0\u55357 \u56486  \'a1\{s\} se vino encima de \{t\}! \u55357 \u56840 \u55357 \u56486 ",\
            "\uc0\u55356 \u57158 \u55357 \u56486  \{s\} lleno de leche a \{t\}  Que puelco",\
            "\uc0\u55357 \u56847  \{s\} no aguanto m\'e1s y se vino en \{t\}... \u55357 \u56486 ",\
            "\uc0\u55357 \u56486  \{s\} dej\'f3 a \{t\} cumeada/o \u55357 \u56840 ",\
            "\uc0\u55357 \u56613  \{s\} le dio un lechazo a \{t\}  \u55357 \u56486 \u55357 \u56840 ",\
        ],\
        count_label="\uc0\u55357 \u56486  Se han venido juntos",\
    )\
\
\
# ---------- MARRY / DIVORCIO / PAREJA / BONUSPAREJA ----------\
\
\
def _marriage_key(uid1: int, uid2: int) -> str:\
    return f"m_\{min(uid1, uid2)\}_\{max(uid1, uid2)\}"\
\
\
async def marry(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    if sender.id in marriages:\
        partner_name = get_name(marriages[sender.id])\
        await msg.reply_text(\
            f"\uc0\u55357 \u56461  Ya est\'e1s casado/a con \{partner_name\}. Usa /divorcio primero."\
        )\
        return\
\
    target_user, target_display = _resolve_target(msg, context, sender.id)\
    if not target_display or target_user is None:\
        await msg.reply_text(\
            "Uso: /marry @usuario  \'97  o respond\'e9 el mensaje de alguien"\
        )\
        return\
    if target_user.id == sender.id:\
        await msg.reply_text("\uc0\u55357 \u56834  No te puedes casar contigo mismo...")\
        return\
    if target_user.id in marriages:\
        await msg.reply_text(f"\uc0\u55357 \u56468  \{target_display\} ya est\'e1 casado/a con alguien m\'e1s.")\
        return\
\
    sender_display = _display(user_obj=sender)\
    keyboard = InlineKeyboardMarkup(\
        [\
            [\
                InlineKeyboardButton(\
                    "\uc0\u55357 \u56461  Aceptar",\
                    callback_data=f"marry_accept:\{sender.id\}:\{target_user.id\}",\
                ),\
                InlineKeyboardButton(\
                    "\uc0\u55357 \u56468  Rechazar",\
                    callback_data=f"marry_reject:\{sender.id\}:\{target_user.id\}",\
                ),\
            ]\
        ]\
    )\
    await msg.reply_text(\
        f"\uc0\u55357 \u56460  \{sender_display\} le propuso matrimonio a \{target_display\}!\\n\\n"\
        f"\{target_display\}, \'bfaceptas casarte? \uc0\u55357 \u56461 ",\
        reply_markup=keyboard,\
    )\
\
\
async def divorcio(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    if sender.id not in marriages:\
        await msg.reply_text("\uc0\u55357 \u56468  No est\'e1s casado/a con nadie.")\
        return\
\
    partner_id = marriages[sender.id]\
    partner_name = get_name(partner_id)\
    sender_display = _display(user_obj=sender)\
\
    mk = _marriage_key(sender.id, partner_id)\
    marriages.pop(sender.id, None)\
    marriages.pop(partner_id, None)\
    marriage_meta.pop(mk, None)\
    save_data()\
\
    await msg.reply_text(\
        f"\uc0\u55357 \u56468  \{sender_display\} se divorci\'f3 de \{partner_name\}...\\n"\
        f"Espero que hayan sido felices mientras dur\'f3. \uc0\u55357 \u56866 "\
    )\
\
\
async def pareja(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    if sender.id not in marriages:\
        await msg.reply_text(\
            "\uc0\u55357 \u56468  No est\'e1s casado/a con nadie. Usa /marry @usuario para proponer matrimonio."\
        )\
        return\
\
    partner_id = marriages[sender.id]\
    partner_name = get_name(partner_id)\
    mk = _marriage_key(sender.id, partner_id)\
    meta = marriage_meta.get(mk, \{\})\
    wed_date = meta.get("date", "?")\
    days = "?"\
    if wed_date != "?":\
        try:\
            d0 = _date.fromisoformat(wed_date)\
            days = (_date.today() - d0).days\
        except Exception:\
            pass\
\
    sender_display = _display(user_obj=sender)\
    await msg.reply_text(\
        f"\uc0\u55357 \u56461  \{sender_display\} est\'e1 casado/a con \{partner_name\}\\n"\
        f"\uc0\u55357 \u56517  Desde: \{wed_date\}\\n"\
        f"\uc0\u10084 \u65039  Llevan \{days\} d\'edas juntos"\
    )\
\
\
async def bonuspareja(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    sender = update.effective_user\
    save_name(sender)\
    msg = update.message\
\
    if sender.id not in marriages:\
        await msg.reply_text(\
            "\uc0\u55357 \u56468  Solo las parejas casadas pueden reclamar este bonus. Usa /marry @usuario."\
        )\
        return\
\
    partner_id = marriages[sender.id]\
    mk = _marriage_key(sender.id, partner_id)\
    meta = marriage_meta.setdefault(mk, \{\})\
    today = str(_date.today())\
\
    if meta.get("last_bonus") == today:\
        await msg.reply_text(\
            "\uc0\u9203  Ya reclamaste el bonus de hoy con tu pareja. Vuelve ma\'f1ana \u55357 \u56465 "\
        )\
        return\
\
    bonus = 100\
    balances[sender.id] = get_balance(sender.id) + bonus\
    balances[partner_id] = get_balance(partner_id) + bonus\
    meta["last_bonus"] = today\
    save_data()\
\
    sender_display = _display(user_obj=sender)\
    partner_name = get_name(partner_id)\
    await msg.reply_text(\
        f"\uc0\u55357 \u56465  \'a1Bonus de pareja reclamado!\\n"\
        f"\uc0\u55357 \u56462  \{sender_display\} y \{partner_name\} recibieron +\{bonus\} fichas cada uno \u55356 \u57225 "\
    )\
\
\
# ---------- INFO ----------\
\
\
async def info(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    text = (\
        "\uc0\u55357 \u56534  *Comandos del grupo*\\n"\
        "\\n"\
        "\uc0\u55357 \u56478  *Interacci\'f3n social*\\n"\
        "\uc0\u55357 \u56459  `/kiss @user @user2 ...` \'97 dar besos _(pueden ser varios a la vez)_\\n"\
        "\uc0\u55358 \u56599  `/hug @user @user2 ...` \'97 dar abrazos\\n"\
        "\uc0\u55357 \u56395  `/slap @user @user2 ...` \'97 cachetada\\n"\
        "\uc0\u55357 \u56394  `/punch @user @user2 ...` \'97 pu\'f1etazo\\n"\
        "\uc0\u9995  `/pat @user @user2 ...` \'97 palmadita en la cabeza\\n"\
        "\uc0\u55357 \u56613  `/sex @user` \'97 ... ya saben \u55357 \u56847 \\n"\
        "\uc0\u55357 \u56486  `/cum @user` \'97 ya saben tambi\'e9n \u55357 \u56840 \\n"\
        "\\n"\
        "_Todos aceptan_ `/comando random` _para elegir alguien al azar_\\n"\
        "_o respond\'e9 el mensaje de alguien sin poner @_\\n"\
        "\\n"\
        "\uc0\u55357 \u56461  *Matrimonio*\\n"\
        "\uc0\u55357 \u56460  `/marry @user` \'97 proponer matrimonio _(el otro acepta o rechaza)_\\n"\
        "\uc0\u55357 \u56468  `/divorcio` \'97 separarse\\n"\
        "\uc0\u10084 \u65039  `/pareja` \'97 ver tu pareja y d\'edas juntos\\n"\
        "\uc0\u55357 \u56499  `/bonuspareja` \'97 reclamar +100 fichas diarias con tu pareja\\n"\
        "\\n"\
        "\uc0\u55357 \u56382  *Mascota del grupo*\\n"\
        "\uc0\u55357 \u56374  `/mascota` \'97 ver a la mascota y cuidarla _(comer, acariciar, jugar)_\\n"\
        "\uc0\u9999 \u65039  `/nombrar <nombre>` \'97 ponerle nombre a la mascota\\n"\
        "\uc0\u55357 \u56522  `/statspet` \'97 ver estad\'edsticas y top cuidadores\\n"\
    )\
    await update.message.reply_text(text, parse_mode="Markdown")\
\
\
# ---------- LOCK / UNLOCK ----------\
\
\
async def lock(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    global bot_locked\
    if update.effective_user.id != OWNER_ID:\
        await update.message.reply_text("\uc0\u9940  No tienes permiso para usar este comando.")\
        return\
    bot_locked = True\
    await update.message.reply_text(\
        "\uc0\u55357 \u56594  DREAM CASINO cerrado. Nadie puede jugar hasta que uses /unlock."\
    )\
\
\
async def unlock(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    global bot_locked\
    if update.effective_user.id != OWNER_ID:\
        await update.message.reply_text("\uc0\u9940  No tienes permiso para usar este comando.")\
        return\
    bot_locked = False\
    await update.message.reply_text("\uc0\u55357 \u56595  DREAM CASINO abierto. \'a1A jugar, Dream Girls!")\
\
\
# ---------- CALLBACK HANDLER ----------\
# ---------- MASCOTA (TAMAGOTCHI) ----------\
import time as _time\
\
PET_FEED_COOLDOWN = 600\
PET_PET_COOLDOWN = 300\
PET_PLAY_COOLDOWN = 900\
\
# ---------- NIVELES ----------\
PET_LEVELS = [\
    (0, "\uc0\u55357 \u56355  Cachorro"),\
    (25, "\uc0\u55357 \u56374  Perrito"),\
    (70, "\uc0\u55357 \u56341  Joven"),\
    (150, "\uc0\u55358 \u56750  Adulto"),\
    (300, "\uc0\u11088  Experto"),\
    (600, "\uc0\u55357 \u56401  Leyenda"),\
]\
\
\
def pet_xp():\
    return (\
        pet.get("total_feeds", 0)\
        + pet.get("total_pets", 0)\
        + pet.get("total_played", 0)\
    )\
\
\
def pet_level_info():\
    xp = pet_xp()\
    current_idx = 0\
    for i, (thresh, _) in enumerate(PET_LEVELS):\
        if xp >= thresh:\
            current_idx = i\
    current = PET_LEVELS[current_idx]\
    next_lvl = (\
        PET_LEVELS[current_idx + 1] if current_idx + 1 < len(PET_LEVELS) else None\
    )\
    return current, next_lvl, xp\
\
\
def level_bar(xp, current, next_lvl, length=8):\
    if next_lvl is None:\
        return "\uc0\u9619 " * length + "  MAX"\
    start = current[0]\
    end = next_lvl[0]\
    pct = (xp - start) / max(1, end - start)\
    filled = round(min(1.0, pct) * length)\
    return "\uc0\u9619 " * filled + "\u9617 " * (length - filled) + f"  \{xp\}/\{end\}"\
\
\
# ---------- EVENTOS ALEATORIOS ----------\
PET_EVENTS = [\
    \{\
        "text": "\uc0\u55358 \u56756  \'a1\{name\} encontr\'f3 un hueso enterrado! Se pone muy contenta.",\
        "happiness": 15,\
        "health": 0,\
        "hunger": 0,\
        "reward": 0,\
        "prob": 20,\
    \},\
    \{\
        "text": "\uc0\u55357 \u56341  \'a1\{name\} hizo un nuevo amigo en el parque! Volvi\'f3 feliz y cansada.",\
        "happiness": 12,\
        "health": 0,\
        "hunger": -8,\
        "reward": 0,\
        "prob": 20,\
    \},\
    \{\
        "text": "\uc0\u55358 \u56995  \'a1\{name\} se revolc\'f3 en el lodo! Est\'e1 feliz pero necesita un ba\'f1o.",\
        "happiness": 8,\
        "health": -5,\
        "hunger": 0,\
        "reward": 0,\
        "prob": 18,\
    \},\
    \{\
        "text": "\uc0\u55358 \u56594  \{name\} no se ve bien hoy... parece que comi\'f3 algo malo.",\
        "happiness": -8,\
        "health": -12,\
        "hunger": 0,\
        "reward": 0,\
        "prob": 10,\
    \},\
    \{\
        "text": "\uc0\u55357 \u56484  \{name\} estaba durmiendo muy tranquila. La despertaste con cari\'f1o.",\
        "happiness": 10,\
        "health": 5,\
        "hunger": 0,\
        "reward": 0,\
        "prob": 18,\
    \},\
    \{\
        "text": "\uc0\u55357 \u56462  \'a1\{name\} encontr\'f3 una ficha del casino al escarbar! +500 fichas para ti.",\
        "happiness": 5,\
        "health": 0,\
        "hunger": 0,\
        "reward": 500,\
        "prob": 8,\
    \},\
    \{\
        "text": "\uc0\u55356 \u57127 \u65039  \{name\} se moj\'f3 en la lluvia y ahora estornuda. Cu\'eddala bien.",\
        "happiness": -5,\
        "health": -8,\
        "hunger": 0,\
        "reward": 0,\
        "prob": 6,\
    \},\
]\
\
\
def maybe_random_event(user_id):\
    now = _time.time()\
    if now - pet.get("last_event", 0) < 1800:\
        return None\
    pool = [e for e in PET_EVENTS if random.randint(1, 100) <= e["prob"] * 3]\
    if not pool:\
        pool = PET_EVENTS\
    event = random.choice(pool)\
    pet["last_event"] = now\
    pet["happiness"] = max(0, min(100, pet["happiness"] + event["happiness"]))\
    pet["health"] = max(0, min(100, pet["health"] + event["health"]))\
    pet["hunger"] = max(0, min(100, pet["hunger"] + event["hunger"]))\
    reward = event.get("reward", 0)\
    if reward:\
        balances[user_id] = get_balance(user_id) + reward\
    save_data()\
    name = pet.get("name") or "tu mascota"\
    return event["text"].format(name=name), reward\
\
\
# ---------- REACCIONES ----------\
def pet_reaction_feed(nombre):\
    h = pet["hunger"]\
    if h >= 90:\
        return f"\uc0\u55357 \u56844  \{nombre\} ya est\'e1 llena, pero acepta el bocado por cortes\'eda."\
    if h > 60:\
        return f"\uc0\u55357 \u56374  \{nombre\} come feliz. \'a1Le encanta que la cuides!"\
    if h > 30:\
        return f"\uc0\u55356 \u57174  \{nombre\} devora la comida con ansias. \'a1Ten\'eda hambre!"\
    return f"\uc0\u55357 \u56877  \{nombre\} estaba hambrienta. Come con desesperaci\'f3n... \'a1gracias por acordarte!"\
\
\
def pet_reaction_pet(nombre):\
    h, hp = pet["hunger"], pet["happiness"]\
    if h < 20:\
        return f"\uc0\u55357 \u56850  \{nombre\} te mira fijamente... solo piensa en comida, no caricias."\
    if hp >= 85:\
        return f"\uc0\u55357 \u56836  \{nombre\} mueve la cola y te lame la cara. \'a1Est\'e1 felic\'edsima!"\
    if hp > 55:\
        return f"\uc0\u10084 \u65039  \{nombre\} se acurruca contigo. Le encanta el cari\'f1o."\
    return f"\uc0\u55357 \u56848  \{nombre\} acepta la caricia pero parece distra\'edda..."\
\
\
def pet_reaction_game(nombre, game_name):\
    h, hp = pet["hunger"], pet["happiness"]\
    if h < 20:\
        return f"\uc0\u55357 \u56884  \{nombre\} intenta jugar \{game_name\} pero se queda sin energ\'eda... necesita comer."\
    if hp >= 80:\
        return f"\uc0\u55356 \u57225  \{nombre\} enloquece jugando \{game_name\}. \'a1Nunca la hab\'edas visto tan emocionada!"\
    return f"\uc0\u55356 \u57262  \{nombre\} juega \{game_name\} contigo. Se divierte aunque est\'e1 un poco cansada."\
\
\
def pet_reaction_view():\
    nombre = pet.get("name") or "la mascota"\
    h, hp, hl = pet["hunger"], pet["happiness"], pet["health"]\
    if hl < 25:\
        return random.choice(\
            [\
                f"\uc0\u55358 \u56594  \{nombre\} no se ve bien... parece enferma.",\
                f"\uc0\u55357 \u56458  \{nombre\} necesita atenci\'f3n urgente.",\
            ]\
        )\
    if h < 20:\
        return random.choice(\
            [\
                f"\uc0\u55357 \u56877  \{nombre\} te mira con ojos de hambre. \'a1Dale de comer!",\
                f"\uc0\u55356 \u57174  \{nombre\} huele el aire... solo piensa en comida.",\
            ]\
        )\
    if hp > 80 and h > 70:\
        return random.choice(\
            [\
                f"\uc0\u55357 \u56836  \{nombre\} mueve la cola en cuanto te ve llegar.",\
                f"\uc0\u10024  \{nombre\} est\'e1 muy feliz hoy.",\
                f"\uc0\u55357 \u56374  \{nombre\} da vueltas emocionada a tu alrededor.",\
                f"\uc0\u55357 \u56469  \{nombre\} se acuesta boca arriba pidiendo caricias.",\
            ]\
        )\
    if hp < 40:\
        return random.choice(\
            [\
                f"\uc0\u55357 \u56848  \{nombre\} est\'e1 aburrida. \'a1Juega con ella!",\
                f"\uc0\u55357 \u56852  \{nombre\} se ve un poco melanc\'f3lica hoy...",\
            ]\
        )\
    return random.choice(\
        [\
            f"\uc0\u55357 \u56374  \{nombre\} descansa tranquila.",\
            f"\uc0\u55357 \u56844  \{nombre\} te saluda moviendo la cola.",\
            f"\uc0\u55357 \u56382  \{nombre\} olfatea el aire curiosamente.",\
            f"\uc0\u55357 \u56484  \{nombre\} dormita pero abre un ojo al escuchar tu voz.",\
        ]\
    )\
\
\
# ---------- MINI-JUEGOS ----------\
MINI_GAMES = \{\
    "pelota": \{\
        "name": "\uc0\u55356 \u57278  Pelota",\
        "happiness": 20,\
        "hunger_cost": 12,\
        "health": 0,\
        "pts": 2,\
    \},\
    "hueso": \{\
        "name": "\uc0\u55358 \u56756  Esconder hueso",\
        "happiness": 15,\
        "hunger_cost": 8,\
        "health": 5,\
        "pts": 2,\
    \},\
    "correr": \{\
        "name": "\uc0\u55356 \u57283  Correr juntos",\
        "happiness": 28,\
        "hunger_cost": 22,\
        "health": 0,\
        "pts": 3,\
    \},\
    "banar": \{\
        "name": "\uc0\u55357 \u57025  Hora del ba\'f1o",\
        "happiness": 10,\
        "hunger_cost": 5,\
        "health": 15,\
        "pts": 2,\
    \},\
\}\
\
# ---------- TIENDA DE MASCOTA ----------\
PET_SHOP_ITEMS = \{\
    "golosina": \{\
        "emoji": "\uc0\u55358 \u56756 ",\
        "name": "Golosina Premium",\
        "price": 5_000,\
        "desc": "+40 \uc0\u55356 \u57174  hambre al instante",\
        "effect": \{"hunger": 40\},\
    \},\
    "juguete": \{\
        "emoji": "\uc0\u55358 \u56824 ",\
        "name": "Juguete Especial",\
        "price": 8_000,\
        "desc": "+35 \uc0\u10084 \u65039  felicidad al instante",\
        "effect": \{"happiness": 35\},\
    \},\
    "vitaminas": \{\
        "emoji": "\uc0\u55357 \u56458 ",\
        "name": "Vitaminas",\
        "price": 3_000,\
        "desc": "+20 \uc0\u55357 \u56458  salud al instante",\
        "effect": \{"health": 20\},\
    \},\
    "spa": \{\
        "emoji": "\uc0\u55357 \u57025 ",\
        "name": "D\'eda de Spa",\
        "price": 20_000,\
        "desc": "+25 a todos los stats",\
        "effect": \{"hunger": 25, "happiness": 25, "health": 25\},\
    \},\
    "festin": \{\
        "emoji": "\uc0\u55356 \u57175 ",\
        "name": "Fest\'edn Royal",\
        "price": 50_000,\
        "desc": "Todos los stats al 100 \uc0\u10024 ",\
        "effect": \{"full": True\},\
    \},\
\}\
\
TENOR_KEY = "LIVDSRZULELA"  # Clave p\'fablica demo de Tenor\
\
PET_MOOD_QUERIES = \{\
    "feliz": "happy dog excited wagging tail",\
    "normal": "dog relaxed chill calm",\
    "triste": "sad dog puppy eyes crying",\
\}\
\
PET_ACTION_QUERIES = \{\
    "feed": "dog eating food hungry",\
    "pet": "dog cuddle petting cute affection",\
    "pelota": "dog fetch ball playing",\
    "hueso": "dog bone treat hiding",\
    "correr": "dog running fast excited",\
    "banar": "dog bath funny wet",\
\}\
\
PET_ACTION_TEXTS = \{\
    "feed": [\
        "\uc0\u55356 \u57174  \{name\} se lanza sobre el plato y devora todo en segundos. \'a1Ten\'eda mucha hambre!",\
        "\uc0\u55357 \u56843  \{name\} mastica feliz y te mira con ojos agradecidos.",\
        "\uc0\u55358 \u56675  \{name\} come hasta el \'faltimo bocado y lame el plato. \'a1Le encant\'f3!",\
        "\uc0\u55357 \u56374  \{name\} mueve la cola mientras come. \'a1Eres su persona favorita!",\
    ],\
    "pet": [\
        "\uc0\u10084 \u65039  \{name\} cierra los ojos y se acurruca en tu regazo.",\
        "\uc0\u55357 \u56382  \{name\} pone su patita en tu mano pidiendo m\'e1s caricias.",\
        "\uc0\u55357 \u56842  \{name\} mueve la cola tan r\'e1pido que casi despega. \'a1Est\'e1 felic\'edsima!",\
        "\uc0\u55357 \u56469  \{name\} se voltea boca arriba para que le rasques la panza.",\
    ],\
    "pelota": [\
        "\uc0\u55356 \u57278  \'a1\{name\} te trajo la pelota! La deja a tus pies y espera emocionada.",\
        "\uc0\u55356 \u57278  \{name\} corre a toda velocidad y atrapa la pelota al vuelo. \'a1Incre\'edble!",\
        "\uc0\u55357 \u56341  \{name\} trae la pelota baboseada pero muy orgullosa del logro.",\
    ],\
    "hueso": [\
        "\uc0\u55358 \u56756  \{name\} entierra el hueso con cuidado... y lo desentierra de inmediato para ver si sigue ah\'ed.",\
        "\uc0\u55358 \u56756  \{name\} esconde el hueso y finge que no sabe d\'f3nde qued\'f3. Muy convincente.",\
    ],\
    "correr": [\
        "\uc0\u55356 \u57283  \'a1\{name\} sale disparada y te deja muy atr\'e1s en segundos!",\
        "\uc0\u55357 \u56488  \{name\} corre y corre hasta que saca la lengua. \'a1Completamente feliz!",\
        "\uc0\u9889  \{name\} da tres vueltas completas al parque sin parar. Tiene energ\'eda infinita.",\
    ],\
    "banar": [\
        "\uc0\u55357 \u57025  \{name\} entra al ba\'f1o... muy lentamente. Pero al final disfruta el chapuz\'f3n.",\
        "\uc0\u55357 \u57023  \{name\} sale del ba\'f1o toda esponjada y se sacude el agua encima de todos.",\
        "\uc0\u55358 \u56828  \{name\} huele a champ\'fa de fresa. \'a1Est\'e1 preciosa y lo sabe!",\
    ],\
\}\
\
\
async def _get_dog_gif(mood: str) -> str | None:\
    query = PET_MOOD_QUERIES.get(mood, "dog")\
    try:\
        async with aiohttp.ClientSession() as session:\
            async with session.get(\
                "https://api.tenor.com/v1/search",\
                params=\{\
                    "q": query,\
                    "key": TENOR_KEY,\
                    "limit": 20,\
                    "contentfilter": "medium",\
                    "media_filter": "minimal",\
                \},\
                timeout=aiohttp.ClientTimeout(total=8),\
            ) as r:\
                if r.status == 200:\
                    data = await r.json()\
                    results = data.get("results", [])\
                    if results:\
                        item = random.choice(results[:10])\
                        media = item.get("media", [\{\}])[0]\
                        url = (\
                            media.get("gif", \{\}).get("url")\
                            or media.get("mediumgif", \{\}).get("url")\
                            or media.get("tinygif", \{\}).get("url")\
                        )\
                        return url\
    except Exception as e:\
        logger.warning(f"Error obteniendo GIF de perrito: \{e\}")\
    return None\
\
\
async def _send_pet_reaction(context, chat_id, action_key, nombre, thread_id=None):\
    gif_query = PET_ACTION_QUERIES.get(action_key, "dog happy")\
    gif_url = await _get_dog_gif(gif_query)\
    texts = PET_ACTION_TEXTS.get(action_key, ["\uc0\u55357 \u56374  \{name\} reacciona!"])\
    text = random.choice(texts).format(name=nombre)\
    try:\
        if gif_url:\
            await context.bot.send_animation(\
                chat_id=chat_id,\
                animation=gif_url,\
                caption=text,\
                message_thread_id=thread_id,\
            )\
        else:\
            await context.bot.send_message(\
                chat_id=chat_id,\
                text=text,\
                message_thread_id=thread_id,\
            )\
    except Exception as e:\
        logger.warning(f"Error enviando reacci\'f3n de mascota: \{e\}")\
\
\
def pet_gif_mood():\
    h, hp, hl = pet["hunger"], pet["happiness"], pet["health"]\
    if hl < 25 or h < 20 or hp < 30:\
        return "triste"\
    if hp > 70 and h > 60:\
        return "feliz"\
    return "normal"\
\
\
def pet_decay():\
    now = _time.time()\
    last = pet.get("last_decay")\
    if last:\
        hours = (now - last) / 3600\
        pet["hunger"] = max(0, pet["hunger"] - int(hours * 20))  # antes 8\
        if pet["hunger"] < 30:\
            pet["happiness"] = max(0, pet["happiness"] - int(hours * 12))  # antes 5\
        if pet["hunger"] == 0:\
            pet["health"] = max(0, pet["health"] - int(hours * 8))  # antes 3\
    pet["last_decay"] = now\
\
\
def pet_face():\
    h, hp, hl = pet["hunger"], pet["happiness"], pet["health"]\
    if hl < 25:\
        return "\uc0\u55357 \u56374 \u55358 \u56594 "\
    if h == 0:\
        return "\uc0\u55357 \u56374 \u55357 \u56885 "\
    if h < 20:\
        return "\uc0\u55357 \u56374 \u55357 \u56877 "\
    if h < 40:\
        return "\uc0\u55357 \u56374 \u55357 \u56866 "\
    if hp > 70 and h > 60:\
        return "\uc0\u55357 \u56374 \u55357 \u56836 "\
    if hp > 50:\
        return "\uc0\u55357 \u56374 \u55357 \u56898 "\
    return "\uc0\u55357 \u56374 \u55357 \u56848 "\
\
\
def stat_bar(value, length=8):\
    filled = round(max(0, min(100, value)) / 100 * length)\
    return "\uc0\u9619 " * filled + "\u9617 " * (length - filled)\
\
\
def pet_status_text():\
    name = pet.get("name") or "Sin nombre"\
    birth = pet.get("birth_date", str(_date.today()))\
    age = (_date.today() - _date.fromisoformat(birth)).days\
    h, hp, hl = pet["hunger"], pet["happiness"], pet["health"]\
    if hp > 80 and h > 70:\
        estado = "\uc0\u10024   Muy feliz"\
    elif h < 20:\
        estado = "\uc0\u55357 \u56877   \'a1Tiene mucha hambre!"\
    elif h < 40:\
        estado = "\uc0\u55357 \u56866   Tiene hambre"\
    elif hp < 40:\
        estado = "\uc0\u55357 \u56848   Un poco triste"\
    else:\
        estado = "\uc0\u55357 \u56898   Tranquila"\
    age_str = f"\{age\} \{'d\'eda' if age == 1 else 'd\'edas'\}"\
    current_lvl, next_lvl, xp = pet_level_info()\
    lvl_label = current_lvl[1]\
    lvl_bar = level_bar(xp, current_lvl, next_lvl)\
    return (\
        f"\uc0\u10022   \u55349 \u56479 \u55349 \u56519 \u55349 \u56402 \u55349 \u56502 \u55349 \u56514 '\u55349 \u56520  \u55349 \u56491 \u55349 \u56402 \u55349 \u56521   \u10022 \\n"\
        f"\\n"\
        f"\{pet_face()\}  \{name\}  \'b7  \uc0\u55356 \u57218  \{age_str\}\\n"\
        f"\{lvl_label\}\\n"\
        f"\\n"\
        f"\uc0\u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \\n"\
        f"\uc0\u55356 \u57174   Hambre       \{stat_bar(h)\}  \{h\}\\n"\
        f"\uc0\u10084 \u65039    Felicidad   \{stat_bar(hp)\}  \{hp\}\\n"\
        f"\uc0\u55357 \u56458   Salud        \{stat_bar(hl)\}  \{hl\}\\n"\
        f"\uc0\u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \\n"\
        f"\\n"\
        f"\uc0\u55349 \u56428 \u55349 \u56468 \u55349 \u56469 \u55349 \u56450 \u55349 \u56453 \u55349 \u56464   \'b7  \{estado\}\\n"\
        f"\uc0\u11088   Nivel         \{lvl_bar\}\\n"\
        f"\\n"\
        f"\uc0\u55356 \u57174  \{pet['total_feeds']\} comidas  \'b7  \u10084 \u65039  \{pet['total_pets']\} caricias  \'b7  \u55356 \u57262  \{pet.get('total_played', 0)\} juegos"\
    )\
\
\
def pet_keyboard(uid_str=None):\
    now = _time.time()\
\
    def _btn_feed():\
        if uid_str:\
            left = PET_FEED_COOLDOWN - (now - pet["last_fed"].get(uid_str, 0))\
            if left > 0:\
                m, s = int(left // 60), int(left % 60)\
                return InlineKeyboardButton(\
                    f"\uc0\u55356 \u57174  \{m\}m \{s\}s \u9203 ", callback_data="pet_cooldown"\
                )\
        return InlineKeyboardButton("\uc0\u55356 \u57174   Alimentar", callback_data="pet_feed")\
\
    def _btn_pet():\
        if uid_str:\
            left = PET_PET_COOLDOWN - (now - pet["last_petted"].get(uid_str, 0))\
            if left > 0:\
                m, s = int(left // 60), int(left % 60)\
                return InlineKeyboardButton(\
                    f"\uc0\u10084 \u65039  \{m\}m \{s\}s \u9203 ", callback_data="pet_cooldown"\
                )\
        return InlineKeyboardButton("\uc0\u10084 \u65039   Acariciar", callback_data="pet_pet")\
\
    def _btn_play():\
        if uid_str:\
            left = PET_PLAY_COOLDOWN - (now - pet["last_played"].get(uid_str, 0))\
            if left > 0:\
                m, s = int(left // 60), int(left % 60)\
                return InlineKeyboardButton(\
                    f"\uc0\u55356 \u57262  \{m\}m \{s\}s \u9203 ", callback_data="pet_cooldown"\
                )\
        return InlineKeyboardButton("\uc0\u55356 \u57262   Jugar", callback_data="pet_play")\
\
    return InlineKeyboardMarkup(\
        [\
            [_btn_feed(), _btn_pet()],\
            [_btn_play(), InlineKeyboardButton("\uc0\u55357 \u57037 \u65039   Tienda", callback_data="pet_shop")],\
            [InlineKeyboardButton("\uc0\u55357 \u56580   Actualizar", callback_data="pet_refresh")],\
            [InlineKeyboardButton("\'8b  Volver al men\'fa", callback_data="menu")],\
        ]\
    )\
\
\
def pet_play_keyboard():\
    return InlineKeyboardMarkup(\
        [\
            [\
                InlineKeyboardButton("\uc0\u55356 \u57278  Pelota", callback_data="pet_game:pelota"),\
                InlineKeyboardButton(\
                    "\uc0\u55358 \u56756  Esconder hueso", callback_data="pet_game:hueso"\
                ),\
            ],\
            [\
                InlineKeyboardButton(\
                    "\uc0\u55356 \u57283  Correr juntos", callback_data="pet_game:correr"\
                ),\
                InlineKeyboardButton(\
                    "\uc0\u55357 \u57025  Hora del ba\'f1o", callback_data="pet_game:banar"\
                ),\
            ],\
            [InlineKeyboardButton("\uc0\u8592  Volver", callback_data="pet_refresh")],\
        ]\
    )\
\
\
def pet_shop_keyboard():\
    rows = []\
    for key, item in PET_SHOP_ITEMS.items():\
        rows.append(\
            [\
                InlineKeyboardButton(\
                    f"\{item['emoji']\}  \{item['name']\}  \'97  \{item['price']:,\} \uc0\u55357 \u56499 ",\
                    callback_data=f"petshop_buy:\{key\}",\
                )\
            ]\
        )\
    rows.append(\
        [InlineKeyboardButton("\uc0\u8592  Volver a la mascota", callback_data="pet_refresh")]\
    )\
    return InlineKeyboardMarkup(rows)\
\
\
def pet_shop_text(user_id):\
    bal = get_balance(user_id)\
    lines = [\
        "\uc0\u55357 \u57037 \u65039   \u55349 \u56495 \u55349 \u56510 \u55349 \u56402 \u55349 \u56515 \u55349 \u56505 \u55349 \u56502  \u55349 \u56505 \u55349 \u56402  \u55349 \u56513 \u55349 \u56502  \u55349 \u56384 \u55349 \u56502 \u55349 \u56520 \u55349 \u56504 \u8500 \u55349 \u56521 \u55349 \u56502 \\n",\
        "\uc0\u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 ",\
    ]\
    for item in PET_SHOP_ITEMS.values():\
        lines.append(f"\{item['emoji']\}  \{item['name']\}")\
        lines.append(f"     \{item['desc']\}")\
        lines.append(f"     \uc0\u55357 \u56499  \{item['price']:,\} fichas\\n")\
    lines.append("\uc0\u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 \u9473 ")\
    lines.append(f"\\nTus fichas: \uc0\u55357 \u56499  \{bal:,\}")\
    return "\\n".join(lines)\
\
\
async def _update_pet_msg(query, uid_str):\
    kb = pet_keyboard(uid_str)\
    txt = pet_status_text()\
    try:\
        await query.edit_message_text(txt, reply_markup=kb)\
    except Exception:\
        try:\
            await query.edit_message_caption(caption=txt, reply_markup=kb)\
        except Exception:\
            pass\
\
\
async def mascota_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    pet_decay()\
    save_data()\
    uid_str = str(update.effective_user.id)\
    event_result = maybe_random_event(update.effective_user.id)\
    reaction = pet_reaction_view()\
    mood = pet_gif_mood()\
    gif_url = await _get_dog_gif(mood)\
    caption = pet_status_text()\
    header = f"\uc0\u55357 \u56492  \{reaction\}\\n"\
    if event_result:\
        event_text, reward = event_result\
        header += f"\\n\uc0\u55356 \u57119  Evento: \{event_text\}\\n"\
    caption = header + "\\n" + caption\
    sent = False\
    if gif_url:\
        try:\
            await update.message.reply_animation(\
                animation=gif_url,\
                caption=caption,\
                reply_markup=pet_keyboard(uid_str),\
            )\
            sent = True\
        except Exception as e:\
            logger.warning(f"Error enviando GIF de perrito: \{e\}")\
    if not sent:\
        await update.message.reply_text(caption, reply_markup=pet_keyboard(uid_str))\
\
\
async def nombrar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    if not context.args:\
        await update.message.reply_text("Uso: /nombrar <nombre>  Ej: /nombrar Coco")\
        return\
    nombre = " ".join(context.args)[:20]\
    viejo = pet.get("name")\
    pet["name"] = nombre\
    save_data()\
    if viejo:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56382  \'a1La mascota ahora se llama *\{nombre\}*! (antes: \{viejo\})",\
            parse_mode="Markdown",\
        )\
    else:\
        await update.message.reply_text(\
            f"\uc0\u55357 \u56382  \'a1Bienvenida *\{nombre\}* al grupo! \u55356 \u57225 \u55357 \u56374 ",\
            parse_mode="Markdown",\
        )\
\
\
async def statspet_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    pet_decay()\
    save_data()\
    name_pet = pet.get("name") or "Sin nombre a\'fan"\
    birth = pet.get("birth_date", str(_date.today()))\
    age = (_date.today() - _date.fromisoformat(birth)).days\
    h, hp, hl = pet["hunger"], pet["happiness"], pet["health"]\
    cuidadores = pet.get("care_by_user", \{\})\
    top = sorted(cuidadores.items(), key=lambda x: x[1], reverse=True)[:5]\
    if top:\
        ranking_lines = []\
        medals = ["\uc0\u55358 \u56647 ", "\u55358 \u56648 ", "\u55358 \u56649 ", "4.", "5."]\
        for i, (uid_str, puntos) in enumerate(top):\
            try:\
                uid = int(uid_str)\
            except ValueError:\
                uid = uid_str\
            nombre_cuidador = get_name(uid).lstrip("@")\
            ranking_lines.append(f"\{medals[i]\} \{nombre_cuidador\}  \'b7  \{puntos\} pts")\
        ranking_text = "\\n".join(ranking_lines)\
    else:\
        ranking_text = "Nadie ha cuidado a la mascota a\'fan \uc0\u55358 \u56698 "\
    await update.message.reply_text(\
        f"\uc0\u55357 \u56382  STATS DE LA MASCOTA\\n"\
        f"\\n"\
        f"\{pet_face()\}  \{name_pet\}\\n"\
        f"\uc0\u55356 \u57218  Edad: \{age\} \{'d\'eda' if age == 1 else 'd\'edas'\}\\n"\
        f"\\n"\
        f"\uc0\u55356 \u57174  Hambre:    \{stat_bar(h)\}\\n"\
        f"\uc0\u10084 \u65039   Felicidad: \{stat_bar(hp)\}\\n"\
        f"\uc0\u55357 \u56458  Salud:     \{stat_bar(hl)\}\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56522  Total comidas: \{pet['total_feeds']\}\\n"\
        f"\uc0\u55357 \u56522  Total caricias: \{pet['total_pets']\}\\n"\
        f"\\n"\
        f"\uc0\u55356 \u57286  TOP CUIDADORES\\n"\
        f"\{ranking_text\}",\
        reply_markup=InlineKeyboardMarkup(\
            [[InlineKeyboardButton("\uc0\u55357 \u56382  Ver mascota", callback_data="pet_refresh")]]\
        ),\
    )\
\
\
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    query = update.callback_query\
    await query.answer()\
    user = query.from_user\
    save_name(user)\
    chat_id = query.message.chat_id\
    msg_id = query.message.message_id\
    data = query.data\
\
    if await check_locked(update, user.id):\
        return\
\
    # Verificar propiedad del men\'fa (excepto acciones compartidas)\
    action_key = data.split(":")[0]\
    if action_key not in SHARED_ACTIONS:\
        owner = menu_owners.get((chat_id, msg_id))\
        if owner is None:\
            menu_owners[(chat_id, msg_id)] = user.id\
        elif owner != user.id:\
            await query.answer(\
                "\uc0\u9888 \u65039  Este men\'fa le pertenece a otra jugadora. Abre el tuyo con /menu",\
                show_alert=True,\
            )\
            return\
\
    # --- Men\'fa principal ---\
    if data == "menu":\
        balance = get_balance(user.id)\
        name = get_name(user.id)\
        await query.edit_message_text(\
            f"\uc0\u55357 \u56401  DREAM CASINO \u55357 \u56401 \\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\}  \'b7  \u55357 \u56499  \{balance:,\} fichas\\n"\
            f"\\n"\
            f"\'bfA qu\'e9 jugamos hoy?",\
            reply_markup=main_menu_keyboard(),\
        )\
\
    # --- Balance ---\
    elif data == "balance":\
        bal = get_balance(user.id)\
        name = get_name(user.id)\
        await query.edit_message_text(\
            f"\uc0\u55357 \u56401  DREAM CASINO\\n\\n\u55357 \u56462  \{name\}\\n\u55357 \u56499  Fichas: \{bal:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
            ),\
        )\
\
    # --- Ranking ---\
    elif data == "ranking":\
        if not balances:\
            await query.edit_message_text(\
                "No hay jugadores a\'fan \uc0\u55358 \u56631 ",\
                reply_markup=InlineKeyboardMarkup(\
                    [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
                ),\
            )\
            return\
        sorted_players = sorted(balances.items(), key=lambda x: x[1], reverse=True)[:10]\
        lines = ["\uc0\u55357 \u56401  DREAM CASINO \'b7 Top Jugadores\\n"]\
        medals = ["\uc0\u55358 \u56647 ", "\u55358 \u56648 ", "\u55358 \u56649 "]\
        for i, (uid, bal) in enumerate(sorted_players):\
            medal = medals[i] if i < 3 else f"\{i + 1\}."\
            badge = rank_badge(uid)\
            lines.append(\
                f"\{medal\} \{badge\}\{get_name(uid).lstrip('@')\}  \'b7  \{bal:,\} fichas"\
            )\
        try:\
            await query.edit_message_text(\
                "\\n".join(lines),\
                reply_markup=InlineKeyboardMarkup(\
                    [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
                ),\
            )\
        except Exception:\
            await query.answer("\uc0\u55357 \u56401  Top Jugadores actualizado.", show_alert=False)\
\
    # --- Slots men\'fa ---\
    elif data == "slots_menu":\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57264  DREAM CASINO \'b7 Tragamonedas\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
            f"\\n\'bfCu\'e1nto apost\'e1s?",\
            reply_markup=bet_keyboard("slots"),\
        )\
\
    # --- Slots jugar ---\
    elif data.startswith("slots:"):\
        bet = int(data.split(":")[1])\
        name = get_name(user.id)\
        if get_balance(user.id) < bet:\
            await query.answer(\
                f"Sin fichas suficientes (\uc0\u55357 \u56499  \{balances[user.id]:,\})",\
                show_alert=True,\
            )\
            return\
        roll, outcome = play_slots(user.id, bet)\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57264  DREAM CASINO \'b7 Tragamonedas\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\}\\n"\
            f"\{roll[0]\} \{roll[1]\} \{roll[2]\}\\n"\
            f"\\n"\
            f"\{outcome\}\\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            f"\uc0\u55357 \u56580  Repetir (\{bet\})", callback_data=f"slots:\{bet\}"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57264  Cambiar apuesta", callback_data="slots_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    # --- Blackjack men\'fa ---\
    elif data == "bj_menu":\
        await query.edit_message_text(\
            f"\uc0\u55356 \u56527  DREAM CASINO \'b7 BlackJack\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
            f"\\n\'bfCu\'e1nto apost\'e1s?",\
            reply_markup=bet_keyboard("bj", (10, 25, 50, 100, 250)),\
        )\
\
    # --- Blackjack iniciar ---\
    elif data.startswith("bj:"):\
        bet = int(data.split(":")[1])\
        name = get_name(user.id)\
        if get_balance(user.id) < bet:\
            await query.answer(\
                f"Sin fichas suficientes (\uc0\u55357 \u56499  \{balances[user.id]:,\})",\
                show_alert=True,\
            )\
            return\
        player = [draw_card(), draw_card()]\
        dealer = [draw_card(), draw_card()]\
        blackjack_games[user.id] = \{"player": player, "dealer": dealer, "bet": bet\}\
        await query.edit_message_text(\
            f"\{bj_table(player, dealer, name)\}\\n\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}",\
            reply_markup=bj_action_keyboard(),\
        )\
\
    # --- Blackjack hit ---\
    elif data == "bj_hit":\
        name = get_name(user.id)\
        game = blackjack_games.get(user.id)\
        if not game:\
            await query.answer("No tienes partida activa.", show_alert=True)\
            return\
        game["player"].append(draw_card())\
        bet = game["bet"]\
        if total(game["player"]) > 21:\
            if consume_powerup(user.id, "escudo"):\
                bust_outcome = f"\uc0\u55357 \u56485  \'a1Te pasaste! \u55357 \u57057 \u65039  Escudo activado \'97 apuesta protegida"\
            else:\
                balances[user.id] -= bet\
                bust_outcome = f"U\uc0\u65533 \u65533 \u65533  \'a1Te pasaste! -\{bet:,\} fichas"\
            blackjack_games.pop(user.id)\
            save_data()\
            await query.edit_message_text(\
                f"\{bj_table(game['player'], game['dealer'], name, hide_dealer=False)\}\\n"\
                f"\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}\\n\{bust_outcome\}\\n\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
                reply_markup=InlineKeyboardMarkup(\
                    [\
                        [\
                            InlineKeyboardButton(\
                                "\uc0\u55356 \u56527  Jugar de nuevo", callback_data=f"bj:\{bet\}"\
                            ),\
                            InlineKeyboardButton(\
                                "\uc0\u55356 \u57266  Cambiar apuesta", callback_data="bj_menu"\
                            ),\
                        ],\
                        [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                    ]\
                ),\
            )\
        else:\
            await query.edit_message_text(\
                f"\{bj_table(game['player'], game['dealer'], name)\}\\n\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}",\
                reply_markup=bj_action_keyboard(),\
            )\
\
    # --- Blackjack stand ---\
    elif data == "bj_stand":\
        name = get_name(user.id)\
        game = blackjack_games.get(user.id)\
        if not game:\
            await query.answer("No tienes partida activa.", show_alert=True)\
            return\
        dealer = game["dealer"]\
        while total(dealer) < 17:\
            dealer.append(draw_card())\
        bet = game["bet"]\
        pt = total(game["player"])\
        dt = total(dealer)\
        if dt > 21 or pt > dt:\
            balances[user.id] += bet * 2\
            outcome = f"\uc0\u55356 \u57225  \'a1Ganaste! +\{bet * 2:,\} fichas"\
        elif pt < dt:\
            if consume_powerup(user.id, "escudo"):\
                outcome = f"\uc0\u55357 \u56866  Perdiste... \u55357 \u57057 \u65039  Escudo activado \'97 apuesta protegida"\
            else:\
                balances[user.id] -= bet\
                outcome = f"\uc0\u55357 \u56866  Perdiste -\{bet:,\} fichas"\
        else:\
            outcome = "\uc0\u55358 \u56605  Empate \'97 fichas devueltas."\
        blackjack_games.pop(user.id)\
        save_data()\
        await query.edit_message_text(\
            f"\uc0\u55356 \u56527  DREAM CASINO \'b7 BlackJack\\n"\
            f"\\n"\
            f"\uc0\u55358 \u56598  Dealer \'b7 Total: \{dt\}\\n"\
            f"\{fmt_cards(dealer)\}\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\} \'b7 Total: \{pt\}\\n"\
            f"\{fmt_cards(game['player'])\}\\n"\
            f"\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}\\n\{outcome\}\\n\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u56527  Jugar de nuevo", callback_data=f"bj:\{bet\}"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57266  Cambiar apuesta", callback_data="bj_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    # --- Ruleta men\'fa ---\
    elif data == "ruleta_menu":\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57249  DREAM CASINO \'b7 Ruleta\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
            f"\\n\'bfCu\'e1nto apost\'e1s?",\
            reply_markup=bet_keyboard("ruleta_bet"),\
        )\
\
    elif data.startswith("ruleta_bet:"):\
        bet = int(data.split(":")[1])\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57249  DREAM CASINO \'b7 Ruleta\\nApuesta: \{bet:,\} fichas\\n\\nElige tipo:",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56628  Rojo (x2)", callback_data=f"ruleta:\{bet\}:rojo"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u9899  Negro (x2)", callback_data=f"ruleta:\{bet\}:negro"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56610  Par (x2)", callback_data=f"ruleta:\{bet\}:par"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56610  Impar (x2)", callback_data=f"ruleta:\{bet\}:impar"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "1-12 (x3)", callback_data=f"ruleta:\{bet\}:1-12"\
                        ),\
                        InlineKeyboardButton(\
                            "13-24 (x3)", callback_data=f"ruleta:\{bet\}:13-24"\
                        ),\
                        InlineKeyboardButton(\
                            "25-36 (x3)", callback_data=f"ruleta:\{bet\}:25-36"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56601  Cambiar apuesta", callback_data="ruleta_menu"\
                        )\
                    ],\
                ]\
            ),\
        )\
\
    elif data.startswith("ruleta:"):\
        parts = data.split(":")\
        bet = int(parts[1])\
        tipo = parts[2]\
        name = get_name(user.id)\
        if get_balance(user.id) < bet:\
            await query.answer(\
                f"Sin fichas suficientes (\uc0\u55357 \u56499  \{balances[user.id]:,\})",\
                show_alert=True,\
            )\
            return\
        await _play_ruleta(update, user.id, name, bet, tipo, query=query)\
\
    # --- Duelo men\'fa ---\
    elif data == "duel_menu":\
        if chat_id in pending_duels:\
            challenger = pending_duels[chat_id]\
            if challenger["user_id"] == user.id:\
                await query.edit_message_text(\
                    f"\uc0\u9876 \u65039  Ya tienes un duelo pendiente de \{challenger['bet']:,\} fichas\\nEspera a que alguien lo acepte.",\
                    reply_markup=InlineKeyboardMarkup(\
                        [\
                            [\
                                InlineKeyboardButton(\
                                    "\uc0\u10060  Cancelar duelo", callback_data="duel_cancel"\
                                )\
                            ],\
                            [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                        ]\
                    ),\
                )\
            else:\
                await query.edit_message_text(\
                    f"\uc0\u9876 \u65039  Duelo abierto de \{challenger['name']\}  \'b7  \{challenger['bet']:,\} fichas",\
                    reply_markup=InlineKeyboardMarkup(\
                        [\
                            [\
                                InlineKeyboardButton(\
                                    "\uc0\u9876 \u65039  \'a1Aceptar duelo!", callback_data="duel_accept"\
                                )\
                            ],\
                            [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                        ]\
                    ),\
                )\
            return\
        await query.edit_message_text(\
            f"\uc0\u9876 \u65039  DREAM CASINO \'b7 Duelo\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
            f"\\n\'bfCu\'e1nto apost\'e1s?",\
            reply_markup=bet_keyboard("duel_create"),\
        )\
\
    elif data.startswith("duel_create:"):\
        bet = int(data.split(":")[1])\
        uid = user.id\
        name = get_name(uid)\
        if get_balance(uid) < bet:\
            await query.answer(\
                f"Sin fichas suficientes (\uc0\u55357 \u56499  \{balances[uid]:,\})",\
                show_alert=True,\
            )\
            return\
        if chat_id in pending_duels:\
            await query.answer(\
                "Ya hay un duelo pendiente en este chat.", show_alert=True\
            )\
            return\
        pending_duels[chat_id] = \{"user_id": uid, "name": name, "bet": bet\}\
        await query.edit_message_text(\
            f"\uc0\u9876 \u65039  DREAM CASINO \'b7 Duelo\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\} lanza un reto de \{bet:,\} fichas\\n"\
            f"\'bfQui\'e9n se atreve?",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u9876 \u65039  \'a1Aceptar duelo!", callback_data="duel_accept"\
                        )\
                    ],\
                    [InlineKeyboardButton("\uc0\u10060  Cancelar", callback_data="duel_cancel")],\
                ]\
            ),\
        )\
\
    elif data == "duel_accept":\
        if chat_id not in pending_duels:\
            await query.answer("No hay ning\'fan duelo pendiente.", show_alert=True)\
            return\
        await _resolve_duel(update, user, chat_id, query=query)\
\
    elif data == "duel_cancel":\
        if chat_id not in pending_duels:\
            await query.answer("No hay ning\'fan duelo pendiente.", show_alert=True)\
            return\
        if pending_duels[chat_id]["user_id"] != user.id and user.id != OWNER_ID:\
            await query.answer(\
                "Solo quien lanz\'f3 el reto puede cancelarlo.", show_alert=True\
            )\
            return\
        del pending_duels[chat_id]\
        await query.edit_message_text(\
            "\uc0\u10060  Duelo cancelado.",\
            reply_markup=InlineKeyboardMarkup(\
                [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
            ),\
        )\
\
    # --- Ruleta Rusa men\'fa ---\
    elif data == "rusa_menu":\
        if chat_id in roulette_games:\
            game = roulette_games[chat_id]\
            lines = ["\uc0\u55357 \u56619  DREAM CASINO \'b7 Ruleta Rusa\\nJugadoras en la mesa:\\n"]\
            for p in game["players"]:\
                lines.append(f"\uc0\u55357 \u56462  \{p['name'].lstrip('@')\}  \'b7  \{p['bet']:,\} fichas")\
            lines.append(f"\\nPozo: \{game['pot']:,\} fichas")\
            kb = []\
            if len(game["players"]) >= 2:\
                kb.append([InlineKeyboardButton("\uc0\u55357 \u56619  \'a1JALAR!", callback_data="jalar")])\
            kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
            await query.edit_message_text(\
                "\\n".join(lines), reply_markup=InlineKeyboardMarkup(kb)\
            )\
        else:\
            await query.edit_message_text(\
                f"\uc0\u55357 \u56619  DREAM CASINO \'b7 Ruleta Rusa\\n"\
                f"\\n"\
                f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
                f"\\n\'bfCu\'e1nto apost\'e1s para entrar?",\
                reply_markup=bet_keyboard("rusa"),\
            )\
\
    elif data.startswith("rusa:"):\
        bet = int(data.split(":")[1])\
        name = get_name(user.id)\
        await _join_rusa(update, user, chat_id, name, bet, query=query)\
\
    elif data == "jalar":\
        if chat_id not in roulette_games:\
            await query.answer("No hay partida activa.", show_alert=True)\
            return\
        await _fire_rusa(update, chat_id, query=query)\
\
    # --- Dados men\'fa ---\
    elif data == "dados_menu":\
        if chat_id in dice_games:\
            game = dice_games[chat_id]\
            lines = ["\uc0\u55356 \u57266  DREAM CASINO \'b7 Dados\\nJugadoras en la mesa:\\n"]\
            for p in game["players"]:\
                lines.append(f"\uc0\u55357 \u56462  \{p['name'].lstrip('@')\}  \'b7  \{p['bet']:,\} fichas")\
            lines.append(f"\\nPozo: \{game['pot']:,\} fichas")\
            kb = []\
            if len(game["players"]) >= 2:\
                kb.append(\
                    [InlineKeyboardButton("\uc0\u55356 \u57266  \'a1LANZAR DADOS!", callback_data="lanzar")]\
                )\
            kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
            await query.edit_message_text(\
                "\\n".join(lines), reply_markup=InlineKeyboardMarkup(kb)\
            )\
        else:\
            await query.edit_message_text(\
                f"\uc0\u55356 \u57266  DREAM CASINO \'b7 Dados\\n"\
                f"\\n"\
                f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
                f"\\n\'bfCu\'e1nto apost\'e1s para entrar?",\
                reply_markup=bet_keyboard("dados"),\
            )\
\
    elif data.startswith("dados:"):\
        bet = int(data.split(":")[1])\
        name = get_name(user.id)\
        await _join_dados(update, user, chat_id, name, bet, query=query)\
\
    elif data == "lanzar":\
        if chat_id not in dice_games:\
            await query.answer("No hay partida activa.", show_alert=True)\
            return\
        await _fire_dados(update, chat_id, query=query)\
\
    # --- Tienda ---\
    elif data == "tienda_menu":\
        r = ranks.get(user.id)\
        badge = (\
            SHOP_RANKS[r]["emoji"] + " " + SHOP_RANKS[r]["name"]\
            if r in SHOP_RANKS\
            else "Ninguno"\
        )\
        pu = powerups.get(user.id, \{\})\
        inv_lines = "\\n".join(\
            [\
                f"\uc0\u55357 \u56613  Racha x2: \{pu.get('racha', 0)\} cargas",\
                f"\uc0\u55356 \u57152  Suerte: \{pu.get('suerte', 0)\} cargas",\
            ]\
        )\
        await query.edit_message_text(\
            f"\uc0\u55357 \u57042  DREAM CASINO \'b7 Boutique\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
            f"\uc0\u55356 \u57238 \u65039  Rango: \{badge\}\\n"\
            f"\\n"\
            f"Inventario:\\n\{inv_lines\}\\n"\
            f"\\n\'bfQu\'e9 quer\'e9s comprar?",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton("\uc0\u55356 \u57238 \u65039  Rangos", callback_data="tienda_rangos"),\
                        InlineKeyboardButton(\
                            "\uc0\u9889  Power-ups", callback_data="tienda_powerups"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    elif data == "tienda_rangos":\
        current = ranks.get(user.id)\
        cur_idx = RANK_ORDER.index(current) if current in RANK_ORDER else -1\
        buttons = []\
        for key in RANK_ORDER:\
            info_r = SHOP_RANKS[key]\
            idx = RANK_ORDER.index(key)\
            if idx <= cur_idx:\
                label = f"\uc0\u9989  \{info_r['emoji']\} \{info_r['name']\} (ya tienes)"\
                cb = "tienda_ya_tienes"\
            else:\
                label = (\
                    f"\{info_r['emoji']\} \{info_r['name']\}  \'b7  \{info_r['price']:,\} fichas"\
                )\
                cb = f"tienda_buy_rank:\{key\}"\
            buttons.append([InlineKeyboardButton(label, callback_data=cb)])\
        buttons.append(\
            [InlineKeyboardButton("\uc0\u55357 \u56601  Boutique", callback_data="tienda_menu")]\
        )\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57238 \u65039  DREAM CASINO \'b7 Rangos\\n\\n"\
            f"Tu rango: \{SHOP_RANKS[current]['emoji'] + ' ' + SHOP_RANKS[current]['name'] if current in SHOP_RANKS else 'Ninguno'\}\\n\\n"\
            f"Los rangos se muestran en el ranking y en tus jugadas.\\n"\
            f"Solo pod\'e9s comprar rangos superiores al tuyo.",\
            reply_markup=InlineKeyboardMarkup(buttons),\
        )\
\
    elif data == "tienda_ya_tienes":\
        await query.answer("Ya tienes este rango o uno superior.", show_alert=True)\
\
    elif data.startswith("tienda_buy_rank:"):\
        key = data.split(":")[1]\
        info_r = SHOP_RANKS[key]\
        bal = get_balance(user.id)\
        if bal < info_r["price"]:\
            await query.answer(\
                f"Sin fichas suficientes. Necesit\'e1s \{info_r['price']:,\} (tienes \{bal:,\})",\
                show_alert=True,\
            )\
            return\
        balances[user.id] -= info_r["price"]\
        ranks[user.id] = key\
        save_data()\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57225  \'a1Compraste el rango \{info_r['emoji']\} \{info_r['name']\}!\\n\\n"\
            f"Aparecer\'e1s con \{info_r['emoji']\} en el ranking.\\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57238 \u65039  Ver rangos", callback_data="tienda_rangos"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56601  Boutique", callback_data="tienda_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    elif data == "tienda_powerups":\
        pu = powerups.get(user.id, \{\})\
        lines = [\
            f"\uc0\u9889  DREAM CASINO \'b7 Power-ups\\n\\n\u55357 \u56462  \{get_name(user.id)\}  \'b7  \u55357 \u56499  \{get_balance(user.id):,\} fichas\\n"\
        ]\
        for key, info_p in SHOP_POWERUPS.items():\
            charges = pu.get(key, 0)\
            lines.append(\
                f"\{info_p['emoji']\} \{info_p['name']\}  \'b7  \{info_p['price']:,\} fichas\\n"\
                f"   \{info_p['desc']\}\\n"\
                f"   Tienes: \{charges\} cargas\\n"\
            )\
        buttons = [\
            [\
                InlineKeyboardButton(\
                    f"Comprar \{SHOP_POWERUPS[k]['emoji']\} \{SHOP_POWERUPS[k]['name']\} (\{SHOP_POWERUPS[k]['price']:,\})",\
                    callback_data=f"tienda_buy_pu:\{k\}",\
                )\
            ]\
            for k in SHOP_POWERUPS\
        ]\
        buttons.append(\
            [InlineKeyboardButton("\uc0\u55357 \u56601  Boutique", callback_data="tienda_menu")]\
        )\
        await query.edit_message_text(\
            "\\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons)\
        )\
\
    # --- Mascota ---\
    elif data == "pet_feed":\
        pet_decay()\
        uid_str = str(user.id)\
        now = _time.time()\
        cooldown_left = PET_FEED_COOLDOWN - (now - pet["last_fed"].get(uid_str, 0))\
        if cooldown_left > 0:\
            mins = int(cooldown_left // 60)\
            await query.answer(\
                f"Ya le diste de comer. Espera \{mins\} min \uc0\u55356 \u57174 ", show_alert=True\
            )\
            return\
        pet["hunger"] = min(100, pet["hunger"] + 25)\
        pet["health"] = min(100, pet["health"] + 3)\
        pet["last_fed"][uid_str] = now\
        pet["total_feeds"] = pet.get("total_feeds", 0) + 1\
        pet.setdefault("care_by_user", \{\})[uid_str] = (\
            pet["care_by_user"].get(uid_str, 0) + 2\
        )\
        save_data()\
        nombre = pet.get("name") or "la mascota"\
        await query.answer("\uc0\u55356 \u57174  \'a1Alimentada!", show_alert=False)\
        await _update_pet_msg(query, uid_str)\
        await _send_pet_reaction(\
            context,\
            query.message.chat_id,\
            "feed",\
            nombre,\
            query.message.message_thread_id,\
        )\
\
    elif data == "pet_pet":\
        pet_decay()\
        uid_str = str(user.id)\
        now = _time.time()\
        cooldown_left = PET_PET_COOLDOWN - (now - pet["last_petted"].get(uid_str, 0))\
        if cooldown_left > 0:\
            secs = int(cooldown_left)\
            await query.answer(\
                f"Ya acariciaste a la mascota. Espera \{secs // 60\}m \{secs % 60\}s \uc0\u10084 \u65039 ",\
                show_alert=True,\
            )\
            return\
        pet["happiness"] = min(100, pet["happiness"] + 15)\
        pet["last_petted"][uid_str] = now\
        pet["total_pets"] = pet.get("total_pets", 0) + 1\
        pet.setdefault("care_by_user", \{\})[uid_str] = (\
            pet["care_by_user"].get(uid_str, 0) + 1\
        )\
        save_data()\
        nombre = pet.get("name") or "la mascota"\
        await query.answer("\uc0\u10084 \u65039  \'a1Caricias!", show_alert=False)\
        await _update_pet_msg(query, uid_str)\
        await _send_pet_reaction(\
            context,\
            query.message.chat_id,\
            "pet",\
            nombre,\
            query.message.message_thread_id,\
        )\
\
    elif data == "pet_play":\
        pet_decay()\
        uid_str = str(user.id)\
        now = _time.time()\
        cooldown_left = PET_PLAY_COOLDOWN - (now - pet["last_played"].get(uid_str, 0))\
        if cooldown_left > 0:\
            mins = int(cooldown_left // 60)\
            await query.answer(\
                f"Ya jugaste con la mascota. Espera \{mins\} min \uc0\u55356 \u57262 ", show_alert=True\
            )\
            return\
        txt = f"\uc0\u10022   \u55349 \u56479 \u55349 \u56519 \u55349 \u56402 \u55349 \u56502 \u55349 \u56514 '\u55349 \u56520  \u55349 \u56491 \u55349 \u56402 \u55349 \u56521   \u10022 \\n\\n\{pet_face()\}  \{pet.get('name') or 'la mascota'\}\\n\\n\u55356 \u57262   \'bfA qu\'e9 quieres jugar?"\
        kb = pet_play_keyboard()\
        try:\
            await query.edit_message_text(txt, reply_markup=kb)\
        except Exception:\
            try:\
                await query.edit_message_caption(caption=txt, reply_markup=kb)\
            except Exception:\
                pass\
\
    elif data.startswith("pet_game:"):\
        game_key = data.split(":")[1]\
        game = MINI_GAMES.get(game_key)\
        if not game:\
            await query.answer("Juego no encontrado.", show_alert=True)\
            return\
        pet_decay()\
        uid_str = str(user.id)\
        now = _time.time()\
        cooldown_left = PET_PLAY_COOLDOWN - (now - pet["last_played"].get(uid_str, 0))\
        if cooldown_left > 0:\
            mins = int(cooldown_left // 60)\
            await query.answer(\
                f"La mascota est\'e1 cansada. Espera \{mins\} min \uc0\u55356 \u57262 ", show_alert=True\
            )\
            return\
        pet["happiness"] = min(100, pet["happiness"] + game["happiness"])\
        pet["hunger"] = max(0, pet["hunger"] - game["hunger_cost"])\
        if game["health"]:\
            pet["health"] = min(100, pet["health"] + game["health"])\
        pet["last_played"][uid_str] = now\
        pet["total_played"] = pet.get("total_played", 0) + 1\
        pet.setdefault("care_by_user", \{\})[uid_str] = (\
            pet["care_by_user"].get(uid_str, 0) + game["pts"]\
        )\
        save_data()\
        nombre = pet.get("name") or "la mascota"\
        await query.answer(f"\uc0\u55356 \u57262  \'a1Jugando \{game['name']\}!", show_alert=False)\
        await _update_pet_msg(query, uid_str)\
        await _send_pet_reaction(\
            context,\
            query.message.chat_id,\
            game_key,\
            nombre,\
            query.message.message_thread_id,\
        )\
\
    elif data == "pet_refresh":\
        uid_str = str(user.id)\
        pet_decay()\
        save_data()\
        await _update_pet_msg(query, uid_str)\
    elif data == "pet_shop":\
        txt = pet_shop_text(user.id)\
        kb = pet_shop_keyboard()\
        try:\
            await query.edit_message_text(txt, reply_markup=kb)\
        except Exception:\
            try:\
                await query.edit_message_caption(caption=txt, reply_markup=kb)\
            except Exception:\
                pass\
    elif data == "pet_cooldown":\
        await query.answer(\
            "\uc0\u9203  Todav\'eda en cooldown. Actualiza para ver el tiempo exacto.",\
            show_alert=True,\
        )\
\
    elif data.startswith("petshop_buy:"):\
        item_key = data.split(":")[1]\
        item = PET_SHOP_ITEMS.get(item_key)\
        if not item:\
            await query.answer("Art\'edculo no encontrado.", show_alert=True)\
            return\
        price = item["price"]\
        if get_balance(user.id) < price:\
            await query.answer(\
                f"No tienes fichas suficientes \uc0\u55357 \u56499  (necesitas \{price:,\})",\
                show_alert=True,\
            )\
            return\
        balances[user.id] -= price\
        effect = item["effect"]\
        if effect.get("full"):\
            pet["hunger"] = pet["happiness"] = pet["health"] = 100\
        else:\
            pet["hunger"] = min(100, pet["hunger"] + effect.get("hunger", 0))\
            pet["happiness"] = min(100, pet["happiness"] + effect.get("happiness", 0))\
            pet["health"] = min(100, pet["health"] + effect.get("health", 0))\
        save_data()\
        nombre = pet.get("name") or "la mascota"\
        await query.answer(\
            f"\{item['emoji']\} \'a1Compraste \{item['name']\} para \{nombre\}! -\{price:,\} fichas",\
            show_alert=True,\
        )\
        txt = pet_shop_text(user.id)\
        kb = pet_shop_keyboard()\
        try:\
            await query.edit_message_text(txt, reply_markup=kb)\
        except Exception:\
            try:\
                await query.edit_message_caption(caption=txt, reply_markup=kb)\
            except Exception:\
                pass\
\
    elif data.startswith("tienda_buy_pu:"):\
        key = data.split(":")[1]\
        info_p = SHOP_POWERUPS[key]\
\
        if key == "escudo":\
            buys_today = get_shield_buys_today(user.id)\
            if buys_today >= SHIELD_DAILY_LIMIT:\
                await query.answer(\
                    f"\uc0\u55357 \u57057 \u65039  Ya compraste el m\'e1ximo de \{SHIELD_DAILY_LIMIT\} escudos hoy. Vuelve ma\'f1ana.",\
                    show_alert=True,\
                )\
                return\
            bal = get_balance(user.id)\
            if bal < info_p["price"]:\
                await query.answer(\
                    f"Sin fichas suficientes. Necesit\'e1s \{info_p['price']:,\} (tienes \{bal:,\})",\
                    show_alert=True,\
                )\
                return\
            balances[user.id] -= info_p["price"]\
            record_shield_buy(user.id)\
            charges = get_powerup_charges(user.id, "escudo")\
            remaining = SHIELD_DAILY_LIMIT - get_shield_buys_today(user.id)\
            await query.edit_message_text(\
                f"\uc0\u9989  \'a1Compraste \u55357 \u57057 \u65039  Escudo!\\n\\n"\
                f"\{info_p['desc']\}\\n"\
                f"Cargas totales: \{charges\}\\n"\
                f"Puedes comprar \{remaining\} m\'e1s hoy.\\n\\n"\
                f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
                reply_markup=InlineKeyboardMarkup(\
                    [\
                        [\
                            InlineKeyboardButton(\
                                "\uc0\u9889  M\'e1s power-ups", callback_data="tienda_powerups"\
                            ),\
                            InlineKeyboardButton(\
                                "\uc0\u55357 \u56601  Boutique", callback_data="tienda_menu"\
                            ),\
                        ],\
                        [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                    ]\
                ),\
            )\
            return\
\
        current_charges = get_powerup_charges(user.id, key)\
        if current_charges >= POWERUP_MAX:\
            await query.answer(\
                f"Ya ten\'e9s el m\'e1ximo de \{POWERUP_MAX\} cargas de \{info_p['name']\}.",\
                show_alert=True,\
            )\
            return\
        bal = get_balance(user.id)\
        if bal < info_p["price"]:\
            await query.answer(\
                f"Sin fichas suficientes. Necesit\'e1s \{info_p['price']:,\} (tienes \{bal:,\})",\
                show_alert=True,\
            )\
            return\
        balances[user.id] -= info_p["price"]\
        add_powerup(user.id, key)\
        charges = get_powerup_charges(user.id, key)\
        await query.edit_message_text(\
            f"\uc0\u9989  \'a1Compraste \{info_p['emoji']\} \{info_p['name']\}!\\n\\n"\
            f"\{info_p['desc']\}\\n"\
            f"Cargas: \{charges\}\\n\\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u9889  M\'e1s power-ups", callback_data="tienda_powerups"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56601  Boutique", callback_data="tienda_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    # --- Give men\'fa ---\
    elif data == "give_menu":\
        await query.edit_message_text(\
            f"\uc0\u55357 \u56504  DREAM CASINO \'b7 Transferencia\\n\\n"\
            f"Usa el comando:\\n/give @usuario cantidad\\n\\nEjemplo: /give @pepito 100",\
            reply_markup=InlineKeyboardMarkup(\
                [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
            ),\
        )\
\
    # --- Propuesta de matrimonio ---\
    elif action_key == "marry_accept":\
        parts = data.split(":")\
        proposer_id = int(parts[1])\
        target_id = int(parts[2])\
\
        if user.id != target_id:\
            await query.answer("\uc0\u55357 \u56461  Esta propuesta no es para ti.", show_alert=True)\
            return\
        if proposer_id in marriages or target_id in marriages:\
            await query.edit_message_text(\
                "\uc0\u55357 \u56468  Parece que alguien ya no est\'e1 disponible..."\
            )\
            return\
\
        marriages[proposer_id] = target_id\
        marriages[target_id] = proposer_id\
        mk = _marriage_key(proposer_id, target_id)\
        marriage_meta[mk] = \{"date": str(_date.today()), "last_bonus": ""\}\
        save_data()\
\
        proposer_name = get_name(proposer_id)\
        target_name = get_name(target_id)\
        await query.edit_message_text(\
            f"\uc0\u55356 \u57226  \'a1\{proposer_name\} y \{target_name\} se casaron! \u55357 \u56461 \\n\\n"\
            f"\uc0\u10084 \u65039  \'a1Que sean muy felices juntos!\\n"\
            f"Usa /bonuspareja cada d\'eda para recibir fichas juntos \uc0\u55357 \u56499 "\
        )\
\
    elif action_key == "marry_reject":\
        parts = data.split(":")\
        proposer_id = int(parts[1])\
        target_id = int(parts[2])\
\
        if user.id != target_id:\
            await query.answer("\uc0\u55357 \u56468  Esta propuesta no es para ti.", show_alert=True)\
            return\
\
        proposer_name = get_name(proposer_id)\
        target_name = get_name(target_id)\
        await query.edit_message_text(\
            f"\uc0\u55357 \u56468  \{target_name\} rechaz\'f3 la propuesta de \{proposer_name\}...\\n"\
            f"Hay m\'e1s peces en el mar. \uc0\u55357 \u56351 "\
        )\
\
\
# ---------- DADOS ----------\
async def dados(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    name = get_name(user.id)\
    if await check_locked(update, user.id):\
        return\
\
    if not context.args:\
        if chat_id in dice_games:\
            game = dice_games[chat_id]\
            lines = ["\uc0\u55356 \u57266  DREAM CASINO \'b7 Dados\\nJugadoras en la mesa:\\n"]\
            for p in game["players"]:\
                lines.append(f"\uc0\u55357 \u56462  \{p['name'].lstrip('@')\}  \'b7  \{p['bet']:,\} fichas")\
            lines.append(f"\\nPozo total: \{game['pot']:,\} fichas")\
            n = len(game["players"])\
            kb = []\
            if n >= 2:\
                kb.append(\
                    [InlineKeyboardButton("\uc0\u55356 \u57266  \'a1LANZAR DADOS!", callback_data="lanzar")]\
                )\
            kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
            await update.message.reply_text(\
                "\\n".join(lines), reply_markup=InlineKeyboardMarkup(kb)\
            )\
        else:\
            await update.message.reply_text(\
                "No hay partida activa.\\nUsa /dados <apuesta> para crear una.",\
                reply_markup=InlineKeyboardMarkup(\
                    [\
                        [\
                            InlineKeyboardButton(\
                                "\uc0\u55356 \u57266  Abrir men\'fa dados", callback_data="dados_menu"\
                            )\
                        ]\
                    ]\
                ),\
            )\
        return\
\
    try:\
        bet = int(context.args[0])\
    except ValueError:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser un n\'famero.")\
        return\
    if bet <= 0:\
        await update.message.reply_text("\uc0\u10060  La apuesta debe ser mayor a 0.")\
        return\
    await _join_dados(update, user, chat_id, name, bet)\
\
\
async def _join_dados(update, user, chat_id, name, bet, query=None):\
    if get_balance(user.id) < bet:\
        msg = f"\uc0\u55357 \u56462  \{name\}\\nSin fichas suficientes \u55357 \u56866 \\n\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
        if query:\
            await query.edit_message_text(\
                msg,\
                reply_markup=InlineKeyboardMarkup(\
                    [[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]]\
                ),\
            )\
        else:\
            await update.message.reply_text(msg)\
        return\
    if chat_id in dice_games:\
        for p in dice_games[chat_id]["players"]:\
            if p["user_id"] == user.id:\
                msg = f"\uc0\u55357 \u56462  \{name\}\\nYa est\'e1s en la partida con \{p['bet']:,\} fichas apostadas."\
                if query:\
                    await query.answer(msg, show_alert=True)\
                else:\
                    await update.message.reply_text(msg)\
                return\
    else:\
        dice_games[chat_id] = \{"players": [], "pot": 0\}\
\
    balances[user.id] -= bet\
    save_data()\
    dice_games[chat_id]["players"].append(\
        \{"user_id": user.id, "name": name, "bet": bet\}\
    )\
    dice_games[chat_id]["pot"] += bet\
    game = dice_games[chat_id]\
    n = len(game["players"])\
    kb = []\
    if n >= 2:\
        kb.append([InlineKeyboardButton("\uc0\u55356 \u57266  \'a1LANZAR DADOS!", callback_data="lanzar")])\
    kb.append([InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")])\
    text = (\
        f"   \uc0\u65533  DREAM CASINO \'b7 Dados\\n"\
        f"\\n"\
        f"\uc0\u55357 \u56462  \{name\} entra con \{bet:,\} fichas\\n"\
        f"Pozo: \{game['pot']:,\}  \'b7  Jugadoras: \{n\}\\n"\
        f"\\n"\
        f"\{'\'a1Presiona LANZAR para tirar!' if n >= 2 else 'Esperando m\'e1s jugadoras... (m\'edn. 2)'\}"\
    )\
    if query:\
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))\
    else:\
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))\
\
\
async def lanzar(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    save_name(update.effective_user)\
    user = update.effective_user\
    chat_id = update.effective_chat.id\
    if await check_locked(update, user.id):\
        return\
    if chat_id not in dice_games:\
        await update.message.reply_text("No hay ninguna partida de dados activa.")\
        return\
    await _fire_dados(update, chat_id)\
\
\
async def _fire_dados(update, chat_id, query=None):\
    game = dice_games[chat_id]\
    if len(game["players"]) < 2:\
        msg = "\uc0\u10060  Se necesitan al menos 2 jugadoras para lanzar."\
        if query:\
            await query.answer(msg, show_alert=True)\
        else:\
            await update.message.reply_text(msg)\
        return\
\
    # Cada jugador tira 2 dados (m\'e1s emocionante que 1)\
    rolls = \{\}\
    for p in game["players"]:\
        d1, d2 = random.randint(1, 6), random.randint(1, 6)\
        rolls[p["user_id"]] = (d1, d2, d1 + d2)\
\
    # Buscar el m\'e1ximo y posibles empates\
    max_total = max(v[2] for v in rolls.values())\
    winners = [p for p in game["players"] if rolls[p["user_id"]][2] == max_total]\
\
    pot = game["pot"]\
    if len(winners) == 1:\
        winner = winners[0]\
        balances[winner["user_id"]] = get_balance(winner["user_id"]) + pot\
        save_data()\
        winner_line = (\
            f"\uc0\u55356 \u57286  \'a1\{winner['name'].lstrip('@')\} gana el pozo de \{pot:,\} fichas!"\
        )\
    else:\
        share = pot // len(winners)\
        for w in winners:\
            balances[w["user_id"]] = get_balance(w["user_id"]) + share\
        save_data()\
        winner_line = f"\uc0\u55358 \u56605  \'a1Empate entre \{', '.join(w['name'].lstrip('@') for w in winners)\}!\\nCada una recibe \{share:,\} fichas"\
\
    del dice_games[chat_id]\
\
    DICE_FACES = \{1: "\uc0\u9856 ", 2: "\u9857 ", 3: "\u9858 ", 4: "\u9859 ", 5: "\u9860 ", 6: "\u9861 "\}\
    roll_lines = []\
    for p in sorted(game["players"], key=lambda x: -rolls[x["user_id"]][2]):\
        d1, d2, total_val = rolls[p["user_id"]]\
        crown = " \uc0\u55357 \u56401 " if rolls[p["user_id"]][2] == max_total else ""\
        roll_lines.append(\
            f"\uc0\u55357 \u56462  \{p['name'].lstrip('@')\}: \{DICE_FACES[d1]\}\{DICE_FACES[d2]\} = \{total_val\}\{crown\}"\
        )\
\
    text = (\
        f"\uc0\u55356 \u57266  DREAM CASINO \'b7 Dados\\n"\
        f"\\n"\
        f"\'a1Los dados han rodado!\\n"\
        f"\\n" + "\\n".join(roll_lines) + f"\\n\\n\{winner_line\}"\
    )\
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")]])\
    if query:\
        await query.edit_message_text(text, reply_markup=kb)\
    else:\
        await update.message.reply_text(text, reply_markup=kb)\
\
\
# ---------- APUESTA PERSONALIZADA ----------\
GAME_LABELS = \{\
    "slots": "\uc0\u55356 \u57264  Tragamonedas",\
    "bj": "\uc0\u55356 \u56527  BlackJack",\
    "ruleta_bet": "\uc0\u55356 \u57249  Ruleta",\
    "rusa": "\uc0\u55357 \u56619  Ruleta Rusa",\
    "duel_create": "\uc0\u9876 \u65039  Duelo",\
    "dados": "\uc0\u55356 \u57266  Dados",\
\}\
\
\
async def custom_bet_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    query = update.callback_query\
    await query.answer()\
    user = query.from_user\
    save_name(user)\
    if await check_locked(update, user.id):\
        return ConversationHandler.END\
    game_key = query.data.split(":")[1]\
    context.user_data["pending_game"] = game_key\
    context.user_data["pending_chat_id"] = query.message.chat_id\
    label = GAME_LABELS.get(game_key, game_key)\
    await query.edit_message_text(\
        f"\uc0\u55357 \u56401  DREAM CASINO \'b7 \{label\}\\n\\n\u9999 \u65039  \'bfCu\'e1nto quer\'e9s apostar?\\nEscrib\'ed la cantidad:",\
        reply_markup=InlineKeyboardMarkup(\
            [[InlineKeyboardButton("\uc0\u10060  Cancelar", callback_data="cancel_custom")]]\
        ),\
    )\
    return WAITING_CUSTOM_BET\
\
\
async def handle_custom_bet(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    user = update.effective_user\
    save_name(user)\
    chat_id = update.effective_chat.id\
    if await check_locked(update, user.id):\
        return ConversationHandler.END\
    text = update.message.text.strip()\
    try:\
        bet = int(text)\
    except ValueError:\
        await update.message.reply_text(\
            "\uc0\u10060  Ingres\'e1 solo un n\'famero entero. Intenta de nuevo:"\
        )\
        return WAITING_CUSTOM_BET\
    if bet <= 0:\
        await update.message.reply_text(\
            "\uc0\u10060  La apuesta debe ser mayor a 0. Intenta de nuevo:"\
        )\
        return WAITING_CUSTOM_BET\
\
    game_key = context.user_data.get("pending_game")\
    name = get_name(user.id)\
\
    if game_key == "slots":\
        if get_balance(user.id) < bet:\
            await update.message.reply_text(\
                f"\uc0\u55357 \u56462  \{name\}\\n"\
                f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
                f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
            )\
            return ConversationHandler.END\
        roll, outcome = play_slots(user.id, bet)\
        await update.message.reply_text(\
            f"\uc0\u55356 \u57264  DREAM CASINO \'b7 Tragamonedas\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\}\\n"\
            f"\{roll[0]\} \{roll[1]\} \{roll[2]\}\\n"\
            f"\\n"\
            f"\{outcome\}\\n"\
            f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            f"\uc0\u55357 \u56580  Repetir (\{bet\})", callback_data=f"slots:\{bet\}"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55356 \u57264  Cambiar apuesta", callback_data="slots_menu"\
                        ),\
                    ],\
                    [InlineKeyboardButton("\uc0\u55357 \u56601  Men\'fa", callback_data="menu")],\
                ]\
            ),\
        )\
\
    elif game_key == "bj":\
        if get_balance(user.id) < bet:\
            await update.message.reply_text(\
                f"\uc0\u55357 \u56462  \{name\}\\n"\
                f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
                f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
            )\
            return ConversationHandler.END\
        player = [draw_card(), draw_card()]\
        dealer = [draw_card(), draw_card()]\
        blackjack_games[user.id] = \{"player": player, "dealer": dealer, "bet": bet\}\
        await update.message.reply_text(\
            f"\{bj_table(player, dealer, name)\}\\n\\n\uc0\u55357 \u56499  Apuesta: \{bet:,\}",\
            reply_markup=bj_action_keyboard(),\
        )\
\
    elif game_key == "ruleta_bet":\
        if get_balance(user.id) < bet:\
            await update.message.reply_text(\
                f"\uc0\u55357 \u56462  \{name\}\\n"\
                f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
                f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
            )\
            return ConversationHandler.END\
        await update.message.reply_text(\
            f"\uc0\u55356 \u57249  DREAM CASINO \'b7 Ruleta\\nApuesta: \{bet:,\} fichas\\n\\nElige tipo:",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56628  Rojo (x2)", callback_data=f"ruleta:\{bet\}:rojo"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u9899  Negro (x2)", callback_data=f"ruleta:\{bet\}:negro"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56610  Par (x2)", callback_data=f"ruleta:\{bet\}:par"\
                        ),\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56610  Impar (x2)", callback_data=f"ruleta:\{bet\}:impar"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "1-12 (x3)", callback_data=f"ruleta:\{bet\}:1-12"\
                        ),\
                        InlineKeyboardButton(\
                            "13-24 (x3)", callback_data=f"ruleta:\{bet\}:13-24"\
                        ),\
                        InlineKeyboardButton(\
                            "25-36 (x3)", callback_data=f"ruleta:\{bet\}:25-36"\
                        ),\
                    ],\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u55357 \u56601  Cambiar apuesta", callback_data="ruleta_menu"\
                        )\
                    ],\
                ]\
            ),\
        )\
\
    elif game_key == "rusa":\
        await _join_rusa(update, user, chat_id, name, bet)\
\
    elif game_key == "dados":\
        await _join_dados(update, user, chat_id, name, bet)\
\
    elif game_key == "duel_create":\
        if get_balance(user.id) < bet:\
            await update.message.reply_text(\
                f"\uc0\u55357 \u56462  \{name\}\\n"\
                f"Sin fichas suficientes \uc0\u55357 \u56866 \\n"\
                f"\uc0\u55357 \u56499  Fichas: \{balances[user.id]:,\}"\
            )\
            return ConversationHandler.END\
        if chat_id in pending_duels:\
            await update.message.reply_text("Ya hay un duelo pendiente en este chat.")\
            return ConversationHandler.END\
        pending_duels[chat_id] = \{"user_id": user.id, "name": name, "bet": bet\}\
        await update.message.reply_text(\
            f"\uc0\u9876 \u65039  DREAM CASINO \'b7 Duelo\\n"\
            f"\\n"\
            f"\uc0\u55357 \u56462  \{name\} lanza un reto de \{bet:,\} fichas\\n"\
            f"\'bfQui\'e9n se atreve?",\
            reply_markup=InlineKeyboardMarkup(\
                [\
                    [\
                        InlineKeyboardButton(\
                            "\uc0\u9876 \u65039  \'a1Aceptar duelo!", callback_data="duel_accept"\
                        )\
                    ],\
                    [InlineKeyboardButton("\uc0\u10060  Cancelar", callback_data="duel_cancel")],\
                ]\
            ),\
        )\
\
    return ConversationHandler.END\
\
\
async def cancel_custom_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):\
    query = update.callback_query\
    await query.answer()\
    game_key = context.user_data.get("pending_game", "slots")\
    menu_map = \{\
        "slots": "slots_menu",\
        "bj": "bj_menu",\
        "ruleta_bet": "ruleta_menu",\
        "rusa": "rusa_menu",\
        "duel_create": "duel_menu",\
    \}\
    back = menu_map.get(game_key, "menu")\
    balance = get_balance(query.from_user.id)\
    name = get_name(query.from_user.id)\
    label = GAME_LABELS.get(game_key, "Juego")\
    await query.edit_message_text(\
        f"\uc0\u55357 \u56401  DREAM CASINO \'b7 \{label\}\\n\\n\u55357 \u56462  \{name\}  \'b7  \u55357 \u56499  \{balance:,\} fichas\\n\\n\'bfCu\'e1nto apost\'e1s?",\
        reply_markup=bet_keyboard(game_key),\
    )\
    return ConversationHandler.END\
\
\
# ---------- ERROR HANDLER ----------\
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):\
    logger.error("Exception while handling update:", exc_info=context.error)\
    traceback.print_exc()\
\
\
# ---------- MAIN ----------\
app = ApplicationBuilder().token(TOKEN).build()\
\
\
from telegram.ext import CallbackQueryHandler\
\
app.add_handler(CommandHandler("start", start))\
app.add_handler(CommandHandler("menu", menu_cmd))\
app.add_handler(CommandHandler("myid", myid))\
app.add_handler(CommandHandler("balance", balance_cmd))\
app.add_handler(CommandHandler("slots", slots))\
app.add_handler(CommandHandler("blackjack", blackjack))\
app.add_handler(CommandHandler("hit", hit))\
app.add_handler(CommandHandler("stand", stand))\
app.add_handler(CommandHandler("ranking", ranking))\
app.add_handler(CommandHandler("ruleta", ruleta))\
app.add_handler(CommandHandler("duel", duel))\
app.add_handler(CommandHandler("aceptar", aceptar))\
app.add_handler(CommandHandler("rechazar", rechazar))\
app.add_handler(CommandHandler("addbalance", addbalance))\
app.add_handler(CommandHandler("give", give))\
app.add_handler(CommandHandler("tienda", tienda_cmd))\
app.add_handler(CommandHandler("rusa", rusa))\
app.add_handler(CommandHandler("jalar", jalar))\
app.add_handler(CommandHandler("dados", dados))\
app.add_handler(CommandHandler("lanzar", lanzar))\
app.add_handler(CommandHandler("kiss", kiss))\
app.add_handler(CommandHandler("hug", hug))\
app.add_handler(CommandHandler("slap", slap))\
app.add_handler(CommandHandler("punch", punch))\
app.add_handler(CommandHandler("pat", pat))\
app.add_handler(CommandHandler("sex", sex))\
app.add_handler(CommandHandler("cum", cum))\
app.add_handler(CommandHandler("marry", marry))\
app.add_handler(CommandHandler("divorcio", divorcio))\
app.add_handler(CommandHandler("pareja", pareja))\
app.add_handler(CommandHandler("bonuspareja", bonuspareja))\
app.add_handler(CommandHandler("info", info))\
app.add_handler(CommandHandler("lock", lock))\
app.add_handler(CommandHandler("unlock", unlock))\
app.add_handler(CommandHandler("resetbalances", reset_balances))\
app.add_handler(CommandHandler("resetbalance", reset_balances))\
app.add_handler(CommandHandler("squirt", squirt))\
app.add_handler(CommandHandler("spank", spank))\
app.add_handler(CommandHandler("mascota", mascota_cmd))\
app.add_handler(CommandHandler("nombrar", nombrar_cmd))\
app.add_handler(CommandHandler("statspet", statspet_cmd))\
\
\
# ConversationHandler para apuesta personalizada (debe ir antes del button_handler gen\'e9rico)\
custom_bet_conv = ConversationHandler(\
    entry_points=[CallbackQueryHandler(custom_bet_prompt, pattern=r"^custom:")],\
    states=\{\
        WAITING_CUSTOM_BET: [\
            MessageHandler(filters.TEXT & ~filters.COMMAND, handle_custom_bet),\
            CallbackQueryHandler(cancel_custom_handler, pattern=r"^cancel_custom$"),\
        ],\
    \},\
    fallbacks=[CallbackQueryHandler(cancel_custom_handler, pattern=r"^cancel_custom$")],\
    per_chat=False,\
    per_user=True,\
)\
app.add_handler(custom_bet_conv)\
app.add_handler(CallbackQueryHandler(button_handler))\
app.add_error_handler(error_handler)\
\
print("Bot corriendo...")\
app.run_polling()\
}
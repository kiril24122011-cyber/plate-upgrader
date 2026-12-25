import asyncio, random, os, asyncpg, re
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import LabeledPrice, PreCheckoutQuery, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = "9135048031:AAE4CPrA0OINwboxbBiOTRQgMFffCxv5D2I"
BOT_USERNAME = "PlateMoneyUpgrader_bot"
ADMIN_ID = 5916757244
WEBAPP_URL = "https://plate-upgrader.onrender.com"
ROBLOX_NICK = "GHJKL246T678"
DATABASE_URL = "postgresql://neondb_owner:npg_zPmyxBX8qH7N@ep-holy-waterfall-bh1s5ypn-pooler.c-10.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = FastAPI()
pool = None

PACKAGES = {
    "p1": {"amount": 50000000, "stars": 10, "title": "50 000 000 валюты"},
    "p2": {"amount": 125000000, "stars": 25, "title": "125 000 000 валюты"},
    "p3": {"amount": 250000000, "stars": 50, "title": "250 000 000 валюты"},
    "p4": {"amount": 500000000, "stars": 100, "title": "500 000 000 валюты"},
}

CASES = {
    "c1": {"name": "Кейс Новичка", "price": 5000000, "drops": [(1000000, 60), (2500000, 25), (6000000, 12), (12000000, 3)]},
    "c2": {"name": "Кейс Блатных", "price": 20000000, "drops": [(7000000, 60), (14000000, 25), (28000000, 12), (45000000, 3)]},
    "c3": {"name": "Кейс Миллиардера", "price": 75000000, "drops": [(30000000, 60), (55000000, 25), (110000000, 12), (250000000, 3)]},
}

async def init_db():
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL)
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                balance BIGINT DEFAULT 5000000,
                referrer_id BIGINT DEFAULT NULL,
                ref_earned BIGINT DEFAULT 0,                 
                snowflakes INT DEFAULT 0
            );
                        CREATE TABLE IF NOT EXISTS market_lots (
                id SERIAL PRIMARY KEY,
                seller_id BIGINT,
                seller_nick TEXT,
                plate TEXT,
                rarity TEXT,
                luck TEXT DEFAULT 'Нет',
                gov_price BIGINT,
                price BIGINT,
                status TEXT DEFAULT 'active',
                buyer_id BIGINT DEFAULT 0,
                buyer_nick TEXT DEFAULT ''
            );

        """)

async def get_user_data(user_id: int):
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO users (user_id, balance) VALUES ($1, 5000000) ON CONFLICT (user_id) DO NOTHING", user_id)
        await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS snowflakes INT DEFAULT 0")
        row = await conn.fetchrow("SELECT balance, ref_earned, COALESCE(snowflakes, 0) as snowflakes FROM users WHERE user_id = $1", user_id)
        refs = await conn.fetchval("SELECT COUNT(*) FROM users WHERE referrer_id = $1", user_id)
        return {"balance": row["balance"], "ref_earned": row["ref_earned"], "refs_count": refs, "snowflakes": row["snowflakes"]}
async def add_bal(user_id: int, delta: int):
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO users (user_id, balance) VALUES ($1, 5000000) ON CONFLICT (user_id) DO NOTHING", user_id)
        await conn.execute("UPDATE users SET balance = balance + $1 WHERE user_id = $2", delta, user_id)
async def add_snow(user_id: int, amt: int):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE users SET snowflakes = GREATEST(0, COALESCE(snowflakes, 0) + $1) WHERE user_id = $2", amt, user_id)

def roll_snow():
    return random.randint(1, 3) if random.random() < 0.25 else 0

async def reward_referrer(user_id: int, deposit_amount: int):
    async with pool.acquire() as conn:
        ref_id = await conn.fetchval("SELECT referrer_id FROM users WHERE user_id = $1", user_id)
        if ref_id:
            bonus = int(deposit_amount * 0.10)
            await conn.execute("UPDATE users SET balance = balance + $1, ref_earned = ref_earned + $1 WHERE user_id = $2", bonus, ref_id)
            try:
                await bot.send_message(ref_id, f"🤝 Ваш реферал пополнил баланс! Вам начислено <b>+{bonus:,}</b> (10%).".replace(",", " "), parse_mode="HTML")
            except Exception:
                pass

@app.get("/", response_class=HTMLResponse)
async def serve_app():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/api/user/{user_id}")
async def api_user(user_id: int):
    data = await get_user_data(user_id)
    data["rbx_nick"] = ROBLOX_NICK
    data["ref_link"] = f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
    return data
class InvoiceReq(BaseModel):
    user_id: int
    pack_id: str

@app.post("/api/invoice")
async def api_invoice(req: InvoiceReq):
    pack = PACKAGES.get(req.pack_id)
    if not pack:
        return {"error": "Invalid pack"}
    link = await bot.create_invoice_link(
        title=pack["title"],
        description=f"Пополнение баланса на {pack['title']}",
        payload=f"{req.user_id}:{req.pack_id}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=pack["title"], amount=pack["stars"])]
    )
    return {"link": link}

class RbxDepReq(BaseModel):
    user_id: int
    username: str
    nick: str
    amount: int

pending_deps = {}

@app.post("/api/rbx_deposit")
async def api_rbx_deposit(req: RbxDepReq):
    if req.amount < 10000000:
        return {"error": "Минимум 10 000 000"}
    pending_deps[req.user_id] = {"nick": req.nick, "amount": req.amount, "username": req.username}
    try:
        await bot.send_message(
            req.user_id,
            f"📸 <b>ПОДТВЕРЖДЕНИЕ ПЕРЕВОДА</b>\n\n"
            f"Чтобы заявка на <b>{req.amount:,}</b> (ник: <code>{req.nick}</code>) ушла на проверку, "
            f"<b>отправьте в этот чат скриншот</b> успешного перевода в Roblox!".replace(",", " "),
            parse_mode="HTML"
        )
    except Exception:
        pass
    return {"ok": True}

class SpinReq(BaseModel):
    user_id: int
    bet: int
    target: int

@app.post("/api/spin")
async def api_spin(req: SpinReq):
    data = await get_user_data(req.user_id)
    if req.bet < 1000000 or req.bet > data["balance"] or req.target <= req.bet:
        return {"error": "Ошибка ставки или баланса"}
    chance = min(70.0, max(1.0, (req.bet / req.target) * 76.0))
    roll = random.uniform(0, 100)
    win = roll <= chance
    await add_bal(req.user_id, -req.bet)
    if win:
        await add_bal(req.user_id, req.target)
    snow = roll_snow() if req.bet >= 5000000 else 0
    if snow:
        await add_snow(req.user_id, snow)
    upd = await get_user_data(req.user_id)
    return {"win": win, "roll": roll, "balance": upd["balance"], "snowflakes": upd["snowflakes"], "snow_drop": snow}

class CaseReq(BaseModel):
    user_id: int
    case_id: str

@app.post("/api/open_case")
async def api_open_case(req: CaseReq):
    case = CASES.get(req.case_id)
    if not case:
        return {"error": "Кейс не найден"}
    data = await get_user_data(req.user_id)
    if data["balance"] < case["price"]:
        return {"error": "Недостаточно валюты"}
    await add_bal(req.user_id, -case["price"])
    amounts = [d[0] for d in case["drops"]]
    weights = [d[1] for d in case["drops"]]
    prize = random.choices(amounts, weights=weights, k=1)[0]
    await add_bal(req.user_id, prize)
    snow = roll_snow()
    if snow:
        await add_snow(req.user_id, snow)
    upd = await get_user_data(req.user_id)
    return {"prize": prize, "balance": upd["balance"], "snowflakes": upd["snowflakes"], "snow_drop": snow}
crash_games = {}

class CrashStartReq(BaseModel):
    user_id: int
    bet: int


@app.post("/api/open_snow_case")
async def api_open_snow_case(req: CrashStartReq):
    data = await get_user_data(req.user_id)
    if data.get("snowflakes", 0) < 25:
        return {"error": "Нужно 25 ❄️ снежинок!"}
    await add_snow(req.user_id, -25)
    prize = random.choices([15000000, 35000000, 80000000, 200000000], weights=[55, 28, 14, 3])[0]
    await add_bal(req.user_id, prize)
    upd = await get_user_data(req.user_id)
    return {"ok": True, "prize": prize, "balance": upd["balance"], "snowflakes": upd["snowflakes"]}

@app.post("/api/crash_start")
async def api_crash_start(req: CrashStartReq):
    data = await get_user_data(req.user_id)
    if req.bet < 1000000 or req.bet > data["balance"]:
        return {"error": "Недостаточно валюты или ставка меньше 1M"}
    await add_bal(req.user_id, -req.bet)
    r = random.random()
    # Честный генератор точки взрыва (с небольшим преимуществом дома ~5%)
    crash_at = 1.00 if r < 0.15 else round(min(15.0, max(1.01, 0.85 / (1.0 - r))), 2)
    crash_games[req.user_id] = {"bet": req.bet, "crash_at": crash_at}
    upd = await get_user_data(req.user_id)
    return {"ok": True, "crash_at": crash_at, "balance": upd["balance"]}

class CrashCashoutReq(BaseModel):
    user_id: int
    mult: float

@app.post("/api/crash_cashout")
async def api_crash_cashout(req: CrashCashoutReq):
    game = crash_games.pop(req.user_id, None)
    if not game or req.mult > game["crash_at"] or req.mult < 1.01:
        return {"error": "Не успели забрать!"}
    win_amt = int(game["bet"] * req.mult)
    await add_bal(req.user_id, win_amt)
    snow = roll_snow() if game["bet"] >= 5000000 else 0
    if snow:
        await add_snow(req.user_id, snow)
    upd = await get_user_data(req.user_id)
    return {"ok": True, "win": win_amt, "balance": upd["balance"], "snowflakes": upd["snowflakes"], "snow_drop": snow}

class WithdrawReq(BaseModel):
    user_id: int
    username: str
    nick: str
    amount: int
OPERATORS = [5916757244, 9177280329]
@app.post("/api/withdraw") 
async def api_withdraw(req: WithdrawReq):
    data = await get_user_data(req.user_id)
    if req.amount < 30000000 or req.amount > data["balance"]:
        return {"error": "Минимум 30 000 000 и не больше баланса"}
    net_payout = int(req.amount * 0.90)
    await add_bal(req.user_id, -req.amount)
    for op_id in OPERATORS:
        try:
            await bot.send_message(
                op_id,
                f"📤 <b>НОВАЯ ЗАЯВКА НА ВЫВОД</b>\n\n"
                f"👤 Игрок: @{req.username} (ID: <code>{req.user_id}</code>)\n"
                f"🎮 Ник в Roblox: <code>{req.nick}</code>\n"
                f"📉 Списано с баланса: <b>{req.amount:,}</b>\n"
                f"💸 Выдать в Roblox (-10%): <b>{net_payout:,}</b>".replace(",", " "),
                parse_mode="HTML"
            )
        except Exception:
            pass

    upd = await get_user_data(req.user_id)
    return {"ok": True, "balance": upd["balance"]}

import time
done_deps = {}
@dp.message(F.photo)
async def handle_deposit_screenshot(msg: types.Message):
    if msg.forward_origin or msg.forward_date:
        return await msg.answer("❌ Нельзя пересылать сообщения! Отправьте оригинальный скриншот перевода.")
    dep = pending_deps.pop(msg.from_user.id, None)
    if not dep:
        return await msg.answer("⚠️ Сначала создайте заявку на пополнение в мини-приложении (нажмите «Я перевёл»), а затем отправьте скриншот.")
    dep_id = str(int(time.time() * 1000))
    net_amount = dep["amount"]
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Зачислить {net_amount:,}".replace(",", " "), callback_data=f"ok:{msg.from_user.id}:{net_amount}:{dep_id}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"no:{msg.from_user.id}:{dep_id}")
    ]])
    photo_id = msg.photo[-1].file_id
    for op_id in OPERATORS:
        try:
            await bot.send_photo(
                op_id,
                photo=photo_id,
                caption=(
                    f"📥 <b>ПОПОЛНЕНИЕ ИЗ ROBLOX (ЧЕК)</b>\n\n"
                    f"👤 Игрок: @{dep['username']} (ID: <code>{msg.from_user.id}</code>)\n"
                    f"🎮 Ник в Roblox: <code>{dep['nick']}</code>\n"
                    f"💰 К зачислению (100%): <b>{net_amount:,}</b>".replace(",", " ")
                ),
                parse_mode="HTML",
                reply_markup=kb
            )
        except Exception:
            pass
    await msg.answer("✅ Скриншот получен и отправлен оператору! Ожидайте зачисления валюты.")

@dp.callback_query(F.data.startswith("ok:"))
async def approve_dep(call: types.CallbackQuery):
    if call.from_user.id not in OPERATORS:
        return await call.answer("Нет доступа", show_alert=True)
    parts = call.data.split(":")
    uid, amt = int(parts[1]), int(parts[2])
    dep_id = parts[3] if len(parts) > 3 else f"{uid}_{amt}_{call.message.date}"
    if dep_id in done_deps:
        old_txt = call.message.caption or call.message.text or ""
        new_txt = old_txt + f"\n\n⚠️ <b>УЖЕ ОБРАБОТАНО:</b> {done_deps[dep_id]}"
        if call.message.caption:
            await call.message.edit_caption(caption=new_txt, parse_mode="HTML")
        else:
            await call.message.edit_text(text=new_txt, parse_mode="HTML")
        return await call.answer(f"Уже выполнил: {done_deps[dep_id]}", show_alert=True)
    who = f"@{call.from_user.username}" if call.from_user.username else str(call.from_user.id)
    done_deps[dep_id] = f"✅ Одобрил {who}"
    await add_bal(uid, amt)
    await reward_referrer(uid, amt)
    old_txt = call.message.caption or call.message.text or ""
    new_txt = old_txt + f"\n\n✅ <b>ОДОБРЕНО И НАЧИСЛЕНО</b> ({who})"
    if call.message.caption:
        await call.message.edit_caption(caption=new_txt, parse_mode="HTML")
    else:
        await call.message.edit_text(text=new_txt, parse_mode="HTML")
    await bot.send_message(uid, f"🎉 Ваш перевод из Roblox подтверждён! Зачислено <b>{amt:,}</b> валюты.".replace(",", " "), parse_mode="HTML")
    await call.answer("Зачислено!")

@dp.callback_query(F.data.startswith("no:"))
async def reject_dep(call: types.CallbackQuery):
    if call.from_user.id not in OPERATORS:
        return await call.answer("Нет доступа", show_alert=True)
    parts = call.data.split(":")
    uid = int(parts[1])
    dep_id = parts[2] if len(parts) > 2 else f"{uid}_no_{call.message.date}"
    if dep_id in done_deps:
        old_txt = call.message.caption or call.message.text or ""
        new_txt = old_txt + f"\n\n⚠️ <b>УЖЕ ОБРАБОТАНО:</b> {done_deps[dep_id]}"
        if call.message.caption:
            await call.message.edit_caption(caption=new_txt, parse_mode="HTML")
        else:
            await call.message.edit_text(text=new_txt, parse_mode="HTML")
        return await call.answer(f"Уже выполнил: {done_deps[dep_id]}", show_alert=True)
    who = f"@{call.from_user.username}" if call.from_user.username else str(call.from_user.id)
    done_deps[dep_id] = f"❌ Отклонил {who}"
    old_txt = call.message.caption or call.message.text or ""
    new_txt = old_txt + f"\n\n❌ <b>ОТКЛОНЕНО</b> ({who})"
    if call.message.caption:
        await call.message.edit_caption(caption=new_txt, parse_mode="HTML")
    else:
        await call.message.edit_text(text=new_txt, parse_mode="HTML")
    await bot.send_message(uid, "❌ Ваша заявка на пополнение из Roblox отклонена (проверьте скриншот).")
    await call.answer("Отклонено")

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def on_paid(message: types.Message):
    payload = message.successful_payment.invoice_payload
    user_id_str, pack_id = payload.split(":")
    uid = int(user_id_str)
    pack = PACKAGES.get(pack_id)
    if pack:
        await add_bal(uid, pack["amount"])
        await reward_referrer(uid, pack["amount"])
        await message.answer(f"✅ Оплата прошла! На ваш баланс зачислено <b>{pack['title']}</b>.", parse_mode="HTML")

@dp.message(F.text.startswith("/give"))
async def cmd_give(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    try:
        if len(parts) == 2:
            target_id, amount = message.from_user.id, int(parts[1])
        elif len(parts) == 3:
            target_id, amount = int(parts[1]), int(parts[2])
        else:
            await message.answer("Формат: <code>/give 100000000</code> или <code>/give ID СУММА</code>", parse_mode="HTML")
            return
        await add_bal(target_id, amount)
        upd = await get_user_data(target_id)
        await message.answer(f"✅ Начислено <b>{amount:,}</b> игроку <code>{target_id}</code>.\nБаланс: <b>{upd['balance']:,}</b>".replace(",", " "), parse_mode="HTML")
    except ValueError:
        await message.answer("❌ Введите числа без пробелов.")

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    uid = message.from_user.id
    args = message.text.split()
    async with pool.acquire() as conn:
        exists = await conn.fetchval("SELECT 1 FROM users WHERE user_id = $1", uid)
        if not exists:
            ref_id = None
            if len(args) > 1 and args[1].startswith("ref_"):
                try:
                    cand = int(args[1].replace("ref_", ""))
                    if cand != uid:
                        ref_id = cand
                except ValueError:
                    pass
            await conn.execute("INSERT INTO users (user_id, balance, referrer_id) VALUES ($1, 5000000, $2)", uid, ref_id)
            if ref_id:
                try:
                    await bot.send_message(ref_id, "🎉 По вашей ссылке зарегистрировался новый друг! Вы будете получать 10% от всех его пополнений.")
                except Exception:
                    pass
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🚀 Открыть Апгрейдер", web_app=WebAppInfo(url=WEBAPP_URL))
    ]])
    await message.answer("🔥 Добро пожаловать! Курс: 1 ⭐ = 5 000 000 валюты.\nЖми кнопку ниже, чтобы крутить апгрейды и открывать кейсы:", reply_markup=kb)
    
class MarketCreateReq(BaseModel):
    user_id: int
    nick: str
    plate: str
    rarity: str
    luck: str = "Нет"
    gov_price: int
    price: int

class MarketActionReq(BaseModel):
    user_id: int
    lot_id: int
    nick: str = ""

@app.get("/api/market/list")
async def api_market_list(user_id: int = 0):
    async with pool.acquire() as conn:
        await conn.execute("ALTER TABLE market_lots ADD COLUMN IF NOT EXISTS luck TEXT DEFAULT 'Нет'")
        rows = await conn.fetch(
            "SELECT * FROM market_lots WHERE status = 'active' OR (status = 'escrow' AND (seller_id = $1 OR buyer_id = $1)) ORDER BY id DESC LIMIT 50",
            user_id
        )
    return {"lots": [dict(r) for r in rows]}

LAT_TO_CYR = str.maketrans("ABEKMHOPCTYX", "АВЕКМНОРСТУХ")
RESTRICTED_COMBOS = {"ХУЙ", "БЛЯ", "СУК", "ЛОХ"}

@app.post("/api/market/create")
async def api_market_create(req: MarketCreateReq):
    if req.rarity not in ["Мифический", "Легендарный"]:
        return {"error": "Доступны только Мифический и Легендарный номера"}
    raw = req.plate.strip().upper().replace(" ", "").translate(LAT_TO_CYR)
    if not re.fullmatch(r"[АВЕКМНОРСТУХ]\d{3}[АВЕКМНОРСТУХ]{2}\d{2}", raw):
        return {"error": "Неверный формат! Пишите строго: Буква, 3 цифры, 2 буквы, 2 цифры (например: А777АА77)"}
    if (raw[0] + raw[4:6]) in RESTRICTED_COMBOS:
        return {"error": "Такое сочетание букв запрещено!"}
    plate = f"{raw[0]}{raw[1:4]}{raw[4:6]} {raw[6:8]}"
    if not req.nick.strip() or len(req.nick.strip()) > 25:
        return {"error": "Укажите корректный ник в Roblox"}
    if req.price < 1000000 or req.price > 100000000000 or req.gov_price < 0 or req.gov_price > 100000000000:
        return {"error": "Цена должна быть от 1 000 000 до 100 000 000 000"}
    async with pool.acquire() as conn:
        cnt = await conn.fetchval("SELECT COUNT(*) FROM market_lots WHERE seller_id = $1 AND status = 'active'", req.user_id)
        if cnt >= 2:
            return {"error": "Можно выставить максимум 2 номера одновременно"}
        await conn.execute(
            "INSERT INTO market_lots (seller_id, seller_nick, plate, rarity, luck, gov_price, price) VALUES ($1, $2, $3, $4, $5, $6, $7)",
            req.user_id, req.nick.strip(), plate, req.rarity, req.luck.strip()[:12] or "Нет", req.gov_price, req.price
        )
    return {"ok": True}

@app.post("/api/market/admin_del")
async def api_market_admin_del(req: MarketActionReq):
    if req.user_id not in OPERATORS:
        return {"error": "Нет доступа"}
    async with pool.acquire() as conn:
        await conn.execute("UPDATE market_lots SET status = 'cancelled' WHERE id = $1", req.lot_id)
    return {"ok": True}

@app.post("/api/market/buy")
async def api_market_buy(req: MarketActionReq):
    if not req.nick.strip():
        return {"error": "Укажите ваш ник в Roblox"}
    data = await get_user_data(req.user_id)
    async with pool.acquire() as conn:
        lot = await conn.fetchrow("SELECT * FROM market_lots WHERE id = $1 AND status = 'active'", req.lot_id)
        if not lot:
            return {"error": "Лот уже куплен или снят"}
        if lot["seller_id"] == req.user_id:
            return {"error": "Нельзя купить свой же лот"}
        if data["balance"] < lot["price"]:
            return {"error": "Недостаточно валюты на балансе"}
        await add_bal(req.user_id, -lot["price"])
        await conn.execute("UPDATE market_lots SET status = 'escrow', buyer_id = $1, buyer_nick = $2 WHERE id = $3", req.user_id, req.nick.strip(), req.lot_id)
    try:
        await bot.send_message(
            lot["seller_id"],
            f"🏪 <b>ВАШ НОМЕР КУПИЛИ НА РЫНКЕ!</b>\n\n"
            f"🚘 Номер: <code>{lot['plate']}</code> ({lot['rarity']} | 🍀 Удача: {lot['luck']})\n"
            f"💰 Сумма в гаранте: <b>{lot['price']:,}</b>\n"
            f"🎮 Ник покупателя в Roblox: <code>{req.nick.strip()}</code>\n\n"
            f"Зайдите в игру и передайте номер покупателю — как только он нажмёт «Номер получен», валюта поступит вам на баланс!".replace(",", " "),
            parse_mode="HTML"
        )
    except Exception:
        pass
    upd = await get_user_data(req.user_id)
    return {"ok": True, "balance": upd["balance"]}

@app.post("/api/market/confirm")
async def api_market_confirm(req: MarketActionReq):
    async with pool.acquire() as conn:
        lot = await conn.fetchrow("SELECT * FROM market_lots WHERE id = $1 AND status = 'escrow' AND buyer_id = $2", req.lot_id, req.user_id)
        if not lot:
            return {"error": "Сделка не найдена"}
        payout = lot["price"]
        await add_bal(lot["seller_id"], payout)
        await conn.execute("UPDATE market_lots SET status = 'sold' WHERE id = $1", req.lot_id)
    try:
        await bot.send_message(lot["seller_id"], f"✅ Покупатель подтвердил получение номера <code>{lot['plate']}</code>! Вам зачислено <b>{payout:,}</b> (0% комиссии).".replace(",", " "), parse_mode="HTML")
    except Exception:
        pass
    return {"ok": True}

@app.post("/api/market/cancel")
async def api_market_cancel(req: MarketActionReq):
    async with pool.acquire() as conn:
        lot = await conn.fetchrow("SELECT * FROM market_lots WHERE id = $1", req.lot_id)
        if not lot:
            return {"error": "Лот не найден"}
        if lot["status"] == "active" and lot["seller_id"] == req.user_id:
            await conn.execute("UPDATE market_lots SET status = 'cancelled' WHERE id = $1", req.lot_id)
            return {"ok": True, "msg": "Лот снят с продажи"}
        if lot["status"] == "escrow" and lot["buyer_id"] == req.user_id:
            await conn.execute("UPDATE market_lots SET status = 'dispute' WHERE id = $1", req.lot_id)
            for op_id in OPERATORS:
                try:
                    await bot.send_message(op_id, f"🚨 <b>СПОР ПО СДЕЛКЕ НА РЫНКЕ #{lot['id']}</b>\nНомер: <code>{lot['plate']}</code> | Цена: <b>{lot['price']:,}</b>\nПродавец: <code>{lot['seller_id']}</code> ({lot['seller_nick']})\nПокупатель: <code>{lot['buyer_id']}</code> ({lot['buyer_nick']})".replace(",", " "), parse_mode="HTML")
                except Exception:
                    pass
            return {"ok": True, "msg": "🚨 Спор отправлен администрации! Средства заморожены до разбора."}
    return {"error": "Нет прав"}


class AdminActionReq(BaseModel):
    admin_id: int
    target_id: int = 0
    action: str
    value: str = ""

@app.post("/api/admin/stats")
async def api_admin_stats(req: AdminActionReq):
    if req.admin_id != ADMIN_ID:
        return {"error": "Нет доступа"}
    async with pool.acquire() as conn:
        users_cnt = await conn.fetchval("SELECT COUNT(*) FROM users")
        total_bal = await conn.fetchval("SELECT COALESCE(SUM(balance), 0) FROM users")
        total_snow = await conn.fetchval("SELECT COALESCE(SUM(snowflakes), 0) FROM users")
    return {"ok": True, "users": users_cnt, "total_bal": total_bal, "total_snow": total_snow}

@app.post("/api/admin/action")
async def api_admin_action(req: AdminActionReq):
    if req.admin_id != ADMIN_ID:
        return {"error": "Нет доступа"}
    if req.action == "give_bal":
        await add_bal(req.target_id, int(req.value))
        return {"ok": True, "msg": f"Баланс игрока {req.target_id} изменён на {req.value}"}
    elif req.action == "give_snow":
        await add_snow(req.target_id, int(req.value))
        return {"ok": True, "msg": f"Снежинки игрока {req.target_id} изменены на {req.value}"}
    elif req.action == "set_nick":
        global RBX_NICK
        RBX_NICK = req.value.strip()
        return {"ok": True, "msg": f"Ник Roblox обновлён на: {RBX_NICK}"}
    return {"error": "Неизвестное действие"}

@dp.message(F.text == "/admin")
async def cmd_admin(msg: types.Message):
    if msg.from_user.id != ADMIN_ID:
        return
    async with pool.acquire() as conn:
        users_cnt = await conn.fetchval("SELECT COUNT(*) FROM users")
        total_bal = await conn.fetchval("SELECT COALESCE(SUM(balance), 0) FROM users")
    await msg.answer(
        f"👑 <b>АДМИН-ПАНЕЛЬ</b>\n\n"
        f"👥 Всего игроков: <b>{users_cnt}</b>\n"
        f"💰 Валюты на руках: <b>{total_bal:,}</b>\n\n"
        f"📢 Рассылка всем игрокам:\n<code>/broadcast Ваш текст</code>".replace(",", " "),
        parse_mode="HTML"
    )

@dp.message(F.text.startswith("/broadcast"))
async def cmd_broadcast(msg: types.Message):
    if msg.from_user.id != ADMIN_ID:
        return
    text = msg.text.replace("/broadcast", "", 1).strip()
    if not text:
        return await msg.answer("Напишите текст после команды: <code>/broadcast Всем привет!</code>", parse_mode="HTML")
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT user_id FROM users")
    sent = 0
    for r in rows:
        try:
            await bot.send_message(r["user_id"], text, parse_mode="HTML")
            sent += 1
        except Exception:
            pass
    await msg.answer(f"✅ Рассылка завершена! Доставлено: <b>{sent}</b> из <b>{len(rows)}</b>.", parse_mode="HTML")

async def main():
    await init_db()
    port = int(os.environ.get("PORT", 8000))
    config = uvicorn.Config(app, host="0.0.0.0", port=port)
    server = uvicorn.Server(config)
    await asyncio.gather(server.serve(), dp.start_polling(bot))

if __name__ == "__main__":
    asyncio.run(main())

import asyncio, random, os, aiosqlite
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import LabeledPrice, PreCheckoutQuery, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = "9135048031:AAE4CPrA0OINwboxbBiOTRQgMFffCxv5D2I"
ADMIN_ID = 5916757244  # ВСТАВЬТЕ СЮДА ВАШ TELEGRAM ID
WEBAPP_URL = "https://plate-upgrader.onrender.com"
ROBLOX_NICK = "GHJKL246T678"  # ВПИШИТЕ СЮДА СВОЙ НИК В ROBLOX

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = FastAPI()

PACKAGES = {
    "p1": {"amount": 50000000, "stars": 10, "title": "50 000 000 валюты"},
    "p2": {"amount": 125000000, "stars": 25, "title": "125 000 000 валюты"},
    "p3": {"amount": 250000000, "stars": 50, "title": "250 000 000 валюты"},
    "p4": {"amount": 500000000, "stars": 100, "title": "500 000 000 валюты"},
}

async def init_db():
    async with aiosqlite.connect("game.db") as db:
        await db.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0)")
        await db.commit()

async def get_bal(user_id: int) -> int:
    async with aiosqlite.connect("game.db") as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id, balance) VALUES (?, 0)", (user_id,))
        await db.commit()
        async with db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0

async def add_bal(user_id: int, delta: int):
    async with aiosqlite.connect("game.db") as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id, balance) VALUES (?, 0)", (user_id,))
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (delta, user_id))
        await db.commit()

@app.get("/", response_class=HTMLResponse)
async def serve_app():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/api/user/{user_id}")
async def api_user(user_id: int):
    return {"balance": await get_bal(user_id), "rbx_nick": ROBLOX_NICK}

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
        description=f"Пополнение баланса в апгрейдере на {pack['title']}",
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

@app.post("/api/rbx_deposit")
async def api_rbx_deposit(req: RbxDepReq):
    if req.amount < 10000000:
        return {"error": "Минимум 10 000 000"}
    net_amount = int(req.amount * 0.90)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Зачислить {net_amount:,}".replace(",", " "), callback_data=f"ok:{req.user_id}:{net_amount}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"no:{req.user_id}")
    ]])
    await bot.send_message(
        ADMIN_ID,
        f"📥 <b>ПОПОЛНЕНИЕ ИЗ ROBLOX</b>\n\n"
        f"👤 Игрок: @{req.username} (ID: <code>{req.user_id}</code>)\n"
        f"🎮 Его ник в Roblox: <code>{req.nick}</code>\n"
        f"💸 Перевёл в игре: <b>{req.amount:,}</b>\n"
        f"💰 К зачислению (-10%): <b>{net_amount:,}</b>".replace(",", " "),
        parse_mode="HTML",
        reply_markup=kb
    )
    return {"ok": True}

class SpinReq(BaseModel):
    user_id: int
    bet: int
    target: int

@app.post("/api/spin")
async def api_spin(req: SpinReq):
    bal = await get_bal(req.user_id)
    if req.bet < 1000000 or req.bet > bal or req.target <= req.bet:
        return {"error": "Ошибка ставки (минимум 1 000 000) или баланса"}
    chance = min(80.0, max(1.0, (req.bet / req.target) * 95.0))
    roll = random.uniform(0, 100)
    win = roll <= chance
    await add_bal(req.user_id, -req.bet)
    if win:
        await add_bal(req.user_id, req.target)
    return {"win": win, "roll": roll, "chance": chance, "balance": await get_bal(req.user_id)}

class WithdrawReq(BaseModel):
    user_id: int
    username: str
    nick: str
    amount: int

@app.post("/api/withdraw")
async def api_withdraw(req: WithdrawReq):
    bal = await get_bal(req.user_id)
    if req.amount < 30000000 or req.amount > bal:
        return {"error": "Минимум 30 000 000 и не больше баланса"}
    await add_bal(req.user_id, -req.amount)
    await bot.send_message(
        ADMIN_ID,
        f"📤 <b>НОВАЯ ЗАЯВКА НА ВЫВОД</b>\n\n"
        f"👤 Игрок: @{req.username} (ID: <code>{req.user_id}</code>)\n"
        f"🎮 Ник в Roblox: <code>{req.nick}</code>\n"
        f"💰 Сумма: <b>{req.amount:,}</b>".replace(",", " "),
        parse_mode="HTML"
    )
    return {"ok": True, "balance": await get_bal(req.user_id)}

@dp.callback_query(F.data.startswith("ok:"))
async def approve_dep(call: types.CallbackQuery):
    _, uid_s, amt_s = call.data.split(":")
    uid, amt = int(uid_s), int(amt_s)
    await add_bal(uid, amt)
    await call.message.edit_text(text=call.message.text + "\n\n✅ <b>ОДОБРЕНО И НАЧИСЛЕНО</b>", parse_mode="HTML")
    await bot.send_message(uid, f"✅ Ваш перевод из Roblox подтверждён! С учётом комиссии 10% зачислено <b>{amt:,}</b> валюты.".replace(",", " "), parse_mode="HTML")

@dp.callback_query(F.data.startswith("no:"))
async def reject_dep(call: types.CallbackQuery):
    uid = int(call.data.split(":")[1])
    await call.message.edit_text(text=call.message.text + "\n\n❌ <b>ОТКЛОНЕНО</b>", parse_mode="HTML")
    await bot.send_message(uid, "❌ Ваша заявка на пополнение из Roblox отклонена (перевод не найден).")

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def on_paid(message: types.Message):
    payload = message.successful_payment.invoice_payload
    user_id_str, pack_id = payload.split(":")
    pack = PACKAGES.get(pack_id)
    if pack:
        await add_bal(int(user_id_str), pack["amount"])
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
            await message.answer("Формат:\n<code>/give 100000000</code> — себе\n<code>/give ID_ИГРОКА 50000000</code> — игроку", parse_mode="HTML")
            return
        await add_bal(target_id, amount)
        new_bal = await get_bal(target_id)
        await message.answer(f"✅ Начислено <b>{amount:,}</b> игроку <code>{target_id}</code>.\nНовый баланс: <b>{new_bal:,}</b>".replace(",", " "), parse_mode="HTML")
    except ValueError:
        await message.answer("❌ Сумма и ID должны быть числами без пробелов.")

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🚀 Открыть Апгрейдер", web_app=WebAppInfo(url=WEBAPP_URL))
    ]])
    await message.answer("Добро пожаловать! Курс: 1 ⭐ = 5 000 000 валюты.\nНажмите кнопку ниже, чтобы играть:", reply_markup=kb)

async def main():
    await init_db()
    port = int(os.environ.get("PORT", 8000))
    config = uvicorn.Config(app, host="0.0.0.0", port=port)
    server = uvicorn.Server(config)
    await asyncio.gather(server.serve(), dp.start_polling(bot))

if __name__ == "__main__":
    asyncio.run(main())

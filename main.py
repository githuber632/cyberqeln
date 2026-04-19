import asyncio
import logging
import os
import json
from telethon import TelegramClient, functions, errors, types
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, ReplyKeyboardRemove
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# --- НАСТРОЙКИ ---
API_ID = 38981258
API_HASH = "38bf9123a5b5a10c38578aec44e2b39d"
BOT_TOKEN = "8648652017:AAGHiMtOdyulNEHWHpYRhM6gwVV79e0ww7Q"
OWNER_ID = 7517039097

ADMINS_FILE = "admins.json"
SESSIONS_DIR = "sessions"
os.makedirs(SESSIONS_DIR, exist_ok=True)

def load_admins():
    if os.path.exists(ADMINS_FILE):
        try:
            with open(ADMINS_FILE, "r") as f: return json.load(f)
        except: return [OWNER_ID]
    return [OWNER_ID]

ADMINS = load_admins()
logging.basicConfig(level=logging.ERROR) # Убрали лишние логи для скорости

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
active_clients = {} # {user_id: TelegramClient}
temp_sessions = {}

# --- КЛАВИАТУРЫ ---
main_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💬 Написать"), KeyboardButton(text="📢 Рассылка")],
        [KeyboardButton(text="📋 Группы"), KeyboardButton(text="📅 Отложенка")],
        [KeyboardButton(text="📥 Вступить"), KeyboardButton(text="📤 Выйти")],
        [KeyboardButton(text="📱 Аккаунты"), KeyboardButton(text="👤 Админы")]
    ],
    resize_keyboard=True
)

acc_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="➕ Добавить акк"), KeyboardButton(text="🔄 Выбрать акк")],
        [KeyboardButton(text="📜 Список акков"), KeyboardButton(text="🔙 Назад")]
    ],
    resize_keyboard=True
)

class Form(StatesGroup):
    add_phone = State()
    add_code = State()
    add_2fa = State()
    switch_acc = State()
    target = State()
    text = State()
    broadcast_text = State()
    sched_time = State()
    join_link = State()
    leave_idx = State()

async def get_client(user_id):
    client = active_clients.get(user_id)
    if client:
        if not client.is_connected():
            await client.connect()
        return client
    return None

def is_admin(user_id): return user_id in ADMINS

# --- ОБРАБОТЧИКИ ---
@dp.message(Command("start"))
@dp.message(F.text == "🔙 Назад")
async def cmd_start(message: Message, state: FSMContext):
    if is_admin(message.from_user.id):
        await state.clear()
        await message.answer("🎮 Меню управления", reply_markup=main_kb)

@dp.message(F.text == "📱 Аккаунты")
async def acc_menu(message: Message, state: FSMContext):
    if is_admin(message.from_user.id):
        await state.clear()
        await message.answer("Управление аккаунтами:", reply_markup=acc_kb)

# --- РАССЫЛКА (ПОЧИНЕНО И УСКОРЕНО) ---
@dp.message(F.text == "📢 Рассылка")
async def broad_start(message: Message, state: FSMContext):
    client = await get_client(message.from_user.id)
    if not client: return await message.answer("❌ Сначала выберите аккаунт!")
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Группы", callback_data="br_groups"), InlineKeyboardButton(text="👤 ЛС", callback_data="br_users")],
        [InlineKeyboardButton(text="🌍 Все чаты", callback_data="br_all"), InlineKeyboardButton(text="🎯 Выбор чатов", callback_data="br_select")]
    ])
    await message.answer("Выберите тип рассылки:", reply_markup=kb)

@dp.callback_query(F.data.startswith("br_"))
async def broad_pick(call: CallbackQuery, state: FSMContext):
    action = call.data.replace("br_", "")
    await state.update_data(b_type=action)
    
    if action == "select":
        client = await get_client(call.from_user.id)
        await call.message.edit_text("🔎 Загружаю список чатов...")
        chats = []
        async for dialog in client.iter_dialogs(limit=25):
            chats.append({"id": dialog.id, "name": dialog.name, "sel": False})
        await state.update_data(chats=chats)
        await update_selector(call.message, chats)
    else:
        await call.message.answer("Введите текст рассылки:")
        await state.set_state(Form.broadcast_text)

async def update_selector(message: Message, chats):
    kb = []
    for i, c in enumerate(chats):
        kb.append([InlineKeyboardButton(text=f"{'✅' if c['sel'] else '❌'} {c['name']}", callback_data=f"sel_{i}")])
    kb.append([InlineKeyboardButton(text="🚀 ЗАПУСТИТЬ", callback_data="run_sel")])
    await message.edit_text("Выберите чаты для рассылки:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

@dp.callback_query(F.data.startswith("sel_"))
async def toggle_sel(call: CallbackQuery, state: FSMContext):
    idx = int(call.data.split("_")[1])
    data = await state.get_data()
    chats = data['chats']
    chats[idx]['sel'] = not chats[idx]['sel']
    await state.update_data(chats=chats)
    await update_selector(call.message, chats)

@dp.callback_query(F.data == "run_sel")
async def run_sel_broad(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Введите текст рассылки:")
    await state.set_state(Form.broadcast_text)

@dp.message(Form.broadcast_text)
async def broad_final(message: Message, state: FSMContext):
    data = await state.get_data()
    client = await get_client(message.from_user.id)
    text = message.text
    b_type = data.get("b_type")
    
    await message.answer("🚀 Рассылка запущена в фоновом режиме!", reply_markup=main_kb)
    
    async def task():
        count = 0
        if b_type == "select":
            for c in [x for x in data['chats'] if x['sel']]:
                try: 
                    await client.send_message(c['id'], text)
                    count += 1
                    await asyncio.sleep(2.5)
                except: pass
        else:
            async for d in client.iter_dialogs():
                do_send = False
                if b_type == "all": do_send = True
                elif b_type == "groups" and (d.is_group or d.is_channel): do_send = True
                elif b_type == "users" and d.is_user: do_send = True
                
                if do_send:
                    try:
                        await client.send_message(d.id, text)
                        count += 1
                        await asyncio.sleep(2.5)
                    except: continue
        await bot.send_message(message.from_user.id, f"🏁 Рассылка завершена! Отправлено: {count}")

    asyncio.create_task(task())
    await state.clear()

# --- ОСТАЛЬНЫЕ ФУНКЦИИ ---
@dp.message(F.text == "💬 Написать")
async def direct_start(message: Message, state: FSMContext):
    if not await get_client(message.from_user.id): return await message.answer("❌ Выберите аккаунт!")
    await message.answer("Кому (Username/ID):", reply_markup=ReplyKeyboardRemove())
    await state.set_state(Form.target)

@dp.message(Form.target)
async def direct_target(message: Message, state: FSMContext):
    await state.update_data(target=message.text)
    await message.answer("Текст сообщения:")
    await state.set_state(Form.text)

@dp.message(Form.text)
async def direct_done(message: Message, state: FSMContext):
    data = await state.get_data()
    if 'target' not in data: return
    client = await get_client(message.from_user.id)
    try:
        await client.send_message(data['target'], message.text)
        await message.answer("✅ Отправлено!", reply_markup=main_kb)
    except Exception as e: await message.answer(f"❌ {e}", reply_markup=main_kb)
    await state.clear()

@dp.message(F.text == "➕ Добавить акк")
async def add_acc_cmd(message: Message, state: FSMContext):
    await message.answer("Введите номер телефона (+7...):", reply_markup=ReplyKeyboardRemove())
    await state.set_state(Form.add_phone)

@dp.message(Form.add_phone)
async def add_phone_done(message: Message, state: FSMContext):
    phone = message.text.replace(" ", "")
    client = TelegramClient(os.path.join(SESSIONS_DIR, phone), API_ID, API_HASH)
    await client.connect()
    try:
        req = await client.send_code_request(phone)
        active_clients[f"temp_{message.from_user.id}"] = client
        await state.update_data(phone=phone, hash=req.phone_code_hash)
        await message.answer("Введите код:")
        await state.set_state(Form.add_code)
    except Exception as e: await message.answer(f"❌ {e}", reply_markup=acc_kb); await state.clear()

@dp.message(Form.add_code)
async def add_code_done(message: Message, state: FSMContext):
    data = await state.get_data(); client = active_clients.get(f"temp_{message.from_user.id}")
    try:
        await client.sign_in(data['phone'], message.text, phone_code_hash=data['hash'])
        await message.answer(f"✅ Аккаунт {data['phone']} добавлен!", reply_markup=acc_kb)
        active_clients[message.from_user.id] = client
        await state.clear()
    except Exception as e: await message.answer(f"❌ {e}", reply_markup=acc_kb); await state.clear()

@dp.message(F.text == "🔄 Выбрать акк")
async def switch_acc_cmd(message: Message, state: FSMContext):
    accs = [f.replace(".session", "") for f in os.listdir(SESSIONS_DIR) if f.endswith(".session") and not f.startswith("🔙")]
    if not accs: return await message.answer("Нет аккаунтов.", reply_markup=acc_kb)
    temp_sessions[message.from_user.id] = accs
    text = "🔢 **Выберите номер:**\n\n"
    for i, p in enumerate(accs, 1): text += f"{i}. {p}\n"
    await message.answer(text, reply_markup=ReplyKeyboardRemove()); await state.set_state(Form.switch_acc)

@dp.message(Form.switch_acc)
async def switch_acc_done(message: Message, state: FSMContext):
    try:
        idx = int(message.text) - 1
        accs = temp_sessions.get(message.from_user.id)
        client = TelegramClient(os.path.join(SESSIONS_DIR, accs[idx]), API_ID, API_HASH)
        await client.connect()
        active_clients[message.from_user.id] = client
        await message.answer(f"✅ Выбран: {accs[idx]}", reply_markup=main_kb)
    except: await message.answer("❌ Ошибка", reply_markup=acc_kb)
    await state.clear()

@dp.message(F.text == "📋 Группы")
async def list_groups(message: Message):
    client = await get_client(message.from_user.id)
    if not client: return await message.answer("❌ Выберите аккаунт!")
    await message.answer("🔎 Загружаю список чатов...")
    text = "📂 **Ваши группы:**\n\n"
    async for d in client.iter_dialogs():
        if d.is_group or d.is_channel:
            text += f"▪️ {d.name}\n`ID: {d.id}`\n\n"
            if len(text) > 3000: await message.answer(text, parse_mode="Markdown"); text = ""
    if text: await message.answer(text, parse_mode="Markdown")

async def main():
    print("--- БОТ ОПТИМИЗИРОВАН И ЗАПУЩЕН ---")
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())

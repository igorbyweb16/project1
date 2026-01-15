import asyncio
import sqlite3
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.enums import ParseMode

BOT_TOKEN = "TOKEN TG"
ADMIN_ID = 6781274472

logging.basicConfig(level=logging.INFO)


logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
storage = MemoryStorage()
dp = Dispatcher(storage=storage)


def init_db():
    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        full_name TEXT,
        role TEXT CHECK(role IN ('student', 'tutor', 'admin')),
        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE
    )
    ''')

    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tutor_ads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        full_name TEXT NOT NULL,
        subject_id INTEGER NOT NULL,
        price INTEGER NOT NULL,
        tg_contact TEXT NOT NULL,
        is_active BOOLEAN DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(user_id),
        FOREIGN KEY (subject_id) REFERENCES subjects(id)
    )
    ''')

    subjects = ['Математика', 'Физика', 'Химия', 'Информатика',
                'Английский язык', 'Русский язык', 'История', 'Биология']
    for subject in subjects:
        cursor.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (subject,))

    cursor.execute("INSERT OR IGNORE INTO users (user_id, role) VALUES (?, 'admin')", (ADMIN_ID,))

    conn.commit()
    conn.close()


class TutorRegistration(StatesGroup):
    waiting_for_subject = State()
    waiting_for_price = State()
    waiting_for_name = State()
    waiting_for_contact = State()


class TutorEdit(StatesGroup):
    waiting_for_subject = State()
    waiting_for_price = State()
    waiting_for_name = State()
    waiting_for_contact = State()


class AdminAddSubject(StatesGroup):
    waiting_for_subject_name = State()


class AdminDeleteSubject(StatesGroup):
    waiting_for_subject_id = State()


def get_main_keyboard(user_id=None):
    if user_id == ADMIN_ID:
        keyboard = [
            [KeyboardButton(text="👨‍🎓 Ученик"), KeyboardButton(text="👨‍🏫 Учитель")],
            [KeyboardButton(text="⚙️ Админ-панель")]
        ]
    else:
        keyboard = [
            [KeyboardButton(text="👨‍🎓 Ученик"), KeyboardButton(text="👨‍🏫 Учитель")]
        ]

    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def get_admin_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="👨‍🏫 Все объявления", callback_data="admin_all_ads")],
        [InlineKeyboardButton(text="📚 Управление предметами", callback_data="admin_subjects")],
        [InlineKeyboardButton(text="👥 Все пользователи", callback_data="admin_users")],
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="admin_back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_subjects_keyboard(action="student"):
    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM subjects ORDER BY name")
    subjects = cursor.fetchall()
    conn.close()

    keyboard = []
    row = []
    for i, (subject_id, subject_name) in enumerate(subjects, 1):
        if action == "student":
            callback_data = f"st_sub_{subject_id}"
        else:
            callback_data = f"tu_sub_{subject_id}"

        row.append(InlineKeyboardButton(text=subject_name, callback_data=callback_data))

        if i % 2 == 0 or i == len(subjects):
            keyboard.append(row)
            row = []

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_subjects_for_delete_keyboard():
    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("""
        SELECT s.id, s.name 
        FROM subjects s 
        LEFT JOIN tutor_ads ta ON s.id = ta.subject_id 
        WHERE ta.id IS NULL 
        ORDER BY s.name
    """)
    subjects = cursor.fetchall()
    conn.close()

    keyboard = []
    row = []
    for i, (subject_id, subject_name) in enumerate(subjects, 1):
        callback_data = f"del_sub_{subject_id}"
        row.append(InlineKeyboardButton(text=subject_name, callback_data=callback_data))

        if i % 2 == 0 or i == len(subjects):
            keyboard.append(row)
            row = []

    keyboard.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_delete_subject")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# Клавиатура для учителя (свои объявление)
def get_tutor_ad_keyboard():
    keyboard = [
        [InlineKeyboardButton(text="✏️ Редактировать объявление", callback_data="edit_my_ad")],
        [InlineKeyboardButton(text="❌ Удалить объявление", callback_data="delete_my_ad")],
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# Клавиатура для админа — управление КОНКРЕТНЫМ объявлением
# ВАЖНО: уникальные префиксы admin_activate_, admin_deactivate_, admin_ad_delete_
def get_ad_management_keyboard(ad_id: int):
    keyboard = [
        [
            InlineKeyboardButton(text="✅ Активировать", callback_data=f"admin_activate_{ad_id}"),
            InlineKeyboardButton(text="❌ Деактивировать", callback_data=f"admin_deactivate_{ad_id}")
        ],
        [
            InlineKeyboardButton(text="🗑️ Удалить", callback_data=f"admin_ad_delete_{ad_id}"),
            InlineKeyboardButton(text="🔙 Назад к списку", callback_data="admin_all_ads")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    full_name = message.from_user.full_name

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT role FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()

    if not user:
        await message.answer(
            "👋 Добро пожаловать в бот поиска репетиторов!\n"
            "Пожалуйста, выберите вашу роль:",
            reply_markup=get_main_keyboard(user_id)
        )
    else:
        role = user[0]
        if role == 'admin':
            await message.answer(
                f"👋 Добро пожаловать, администратор {full_name}!",
                reply_markup=get_main_keyboard(user_id)
            )
        elif role == 'tutor':
            cursor.execute("SELECT * FROM tutor_ads WHERE user_id = ?", (user_id,))
            ad = cursor.fetchone()

            if ad:
                await message.answer(
                    f"👨‍🏫 Добро пожаловать обратно, {full_name}!",
                    reply_markup=get_main_keyboard(user_id)
                )
            else:
                await message.answer(
                    f"👨‍🏫 Добро пожаловать, {full_name}!\n"
                    f"У вас еще нет объявления. Хотите создать?",
                    reply_markup=get_main_keyboard(user_id)
                )
        else:
            await message.answer(
                f"👨‍🎓 Добро пожаловать, {full_name}!",
                reply_markup=get_main_keyboard(user_id)
            )

    conn.close()


@dp.message(Command("cancel"))
async def cmd_cancel(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None:
        return

    await state.clear()
    await message.answer(
        "❌ Действие отменено.",
        reply_markup=get_main_keyboard(message.from_user.id)
    )


@dp.message(Command("admin"))
async def cmd_admin(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("⛔ У вас нет доступа к этой команде.")
        return

    await message.answer(
        "⚙️ Панель администратора\n"
        "Выберите действие:",
        reply_markup=get_admin_keyboard()
    )


@dp.message(F.text == "👨‍🎓 Ученик")
async def student_mode(message: types.Message):
    user_id = message.from_user.id

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO users (user_id, username, full_name, role)
        VALUES (?, ?, ?, 'student')
    ''', (user_id, message.from_user.username, message.from_user.full_name))
    conn.commit()
    conn.close()

    await message.answer(
        "📚 Вы выбрали роль ученика\n"
        "Выберите предмет для поиска репетиторов:",
        reply_markup=get_subjects_keyboard("student")
    )


@dp.message(F.text == "👨‍🏫 Учитель")
async def teacher_mode(message: types.Message, state: FSMContext):
    user_id = message.from_user.id

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM tutor_ads WHERE user_id = ?", (user_id,))
    existing_ad = cursor.fetchone()

    if existing_ad:
        cursor.execute('''
            SELECT ta.full_name, s.name, ta.price, ta.tg_contact, ta.is_active
            FROM tutor_ads ta
            JOIN subjects s ON ta.subject_id = s.id
            WHERE ta.user_id = ?
        ''', (user_id,))
        ad_info = cursor.fetchone()

        status = "✅ Активно" if ad_info[4] else "❌ Неактивно"

        response = (
            f"📋 Ваше текущее объявление:\n\n"
            f"👤 ФИО: {ad_info[0]}\n"
            f"📚 Предмет: {ad_info[1]}\n"
            f"💰 Цена: {ad_info[2]} руб./занятие\n"
            f"📞 Контакт: {ad_info[3]}\n"
            f"📊 Статус: {status}\n\n"
            f"Выберите действие:"
        )

        await message.answer(response, reply_markup=get_tutor_ad_keyboard())
        conn.close()
        return

    cursor.execute('''
        INSERT OR REPLACE INTO users (user_id, username, full_name, role)
        VALUES (?, ?, ?, 'tutor')
    ''', (user_id, message.from_user.username, message.from_user.full_name))
    conn.commit()
    conn.close()

    await message.answer(
        "👨‍🏫 Вы выбрали роль учителя\n"
        "Теперь создадим ваше объявление.\n\n"
        "📚 Выберите предмет, который вы преподаете:",
        reply_markup=get_subjects_keyboard("tutor")
    )
    await state.set_state(TutorRegistration.waiting_for_subject)


@dp.callback_query(F.data == "edit_my_ad")
async def edit_my_ad_start(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM tutor_ads WHERE user_id = ?", (user_id,))
    ad_id_result = cursor.fetchone()

    if not ad_id_result:
        await callback.answer("❌ Объявление не найдено")
        conn.close()
        return

    ad_id = ad_id_result[0]

    cursor.execute('''
        SELECT ta.full_name, ta.subject_id, ta.price, ta.tg_contact, s.name
        FROM tutor_ads ta
        JOIN subjects s ON ta.subject_id = s.id
        WHERE ta.id = ?
    ''', (ad_id,))

    ad_info = cursor.fetchone()
    conn.close()

    await state.update_data(
        ad_id=ad_id,
        current_full_name=ad_info[0],
        current_subject_id=ad_info[1],
        current_price=ad_info[2],
        current_contact=ad_info[3],
        current_subject_name=ad_info[4]
    )

    await callback.message.edit_text(
        f"✏️ Редактирование объявления\n\n"
        f"Текущие данные:\n"
        f"👤 ФИО: {ad_info[0]}\n"
        f"📚 Предмет: {ad_info[4]}\n"
        f"💰 Цена: {ad_info[2]} руб.\n"
        f"📞 Контакт: {ad_info[3]}\n\n"
        f"Выберите предмет, который вы преподаете:",
        reply_markup=get_subjects_keyboard("tutor")
    )
    await state.set_state(TutorEdit.waiting_for_subject)
    await callback.answer()


@dp.callback_query(F.data == "delete_my_ad")
async def delete_my_ad(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("DELETE FROM tutor_ads WHERE user_id = ?", (user_id,))
    conn.commit()

    cursor.execute("UPDATE users SET role = 'student' WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

    await callback.answer("🗑️ Ваше объявление успешно удалено.")
    await callback.message.answer(
        "Теперь вы можете выбрать другую роль.",
        reply_markup=get_main_keyboard(user_id)
    )


@dp.callback_query(F.data == "back_to_main")
async def back_to_main(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    await callback.message.answer(
        "Главное меню:",
        reply_markup=get_main_keyboard(user_id)
    )
    await callback.answer()


@dp.message(F.text == "⚙️ Админ-панель")
async def admin_panel_button(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("⛔ У вас нет доступа к этой функции.")
        return

    await cmd_admin(message)


@dp.callback_query(F.data.startswith("tu_sub_"))
async def process_tutor_subject(callback: types.CallbackQuery, state: FSMContext):
    subject_id = int(callback.data.split("_")[2])

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,))
    subject_name = cursor.fetchone()[0]
    conn.close()

    current_state = await state.get_state()

    if current_state == TutorRegistration.waiting_for_subject.state:
        await state.update_data(subject_id=subject_id, subject_name=subject_name)
        await callback.message.edit_text(
            f"📚 Выбран предмет: {subject_name}\n\n"
            f"💰 Теперь введите цену за одно занятие (в рублях):"
        )
        await state.set_state(TutorRegistration.waiting_for_price)
    elif current_state == TutorEdit.waiting_for_subject.state:
        user_data = await state.get_data()
        current_price = user_data.get('current_price', '')

        await state.update_data(subject_id=subject_id, subject_name=subject_name)
        await callback.message.edit_text(
            f"📚 Выбран предмет: {subject_name}\n\n"
            f"💰 Введите новую цену за одно занятие (в рублях):\n"
            f"Текущая цена: {current_price} руб."
        )
        await state.set_state(TutorEdit.waiting_for_price)

    await callback.answer()


@dp.message(TutorRegistration.waiting_for_price)
async def process_tutor_price(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ Пожалуйста, введите цену цифрами (например: 1500):")
        return

    price = int(message.text)
    if price <= 0 or price > 100000:
        await message.answer("❌ Пожалуйста, введите реальную цену (от 1 до 100000 руб.):")
        return

    await state.update_data(price=price)
    await message.answer("👤 Введите ваше ФИО (например: Иванов Иван Иванович):")
    await state.set_state(TutorRegistration.waiting_for_name)


@dp.message(TutorEdit.waiting_for_price)
async def process_edit_tutor_price(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ Пожалуйста, введите цену цифрами (например: 1500):")
        return

    price = int(message.text)
    if price <= 0 or price > 100000:
        await message.answer("❌ Пожалуйста, введите реальную цену (от 1 до 100000 руб.):")
        return

    await state.update_data(price=price)

    user_data = await state.get_data()
    current_name = user_data.get('current_full_name', '')

    await message.answer(
        f"👤 Введите ваше ФИО (например: Иванов Иван Иванович):\n"
        f"Текущее ФИО: {current_name}"
    )
    await state.set_state(TutorEdit.waiting_for_name)


@dp.message(TutorRegistration.waiting_for_name)
async def process_tutor_name(message: types.Message, state: FSMContext):
    full_name = message.text.strip()

    if len(full_name) < 5 or len(full_name) > 100:
        await message.answer("❌ ФИО должно быть от 5 до 100 символов. Попробуйте снова:")
        return

    await state.update_data(full_name=full_name)
    await message.answer(
        "🔗 Введите ваш контакт в Telegram для связи:\n\n"
        "Можно указать:\n"
        "• Ваш @username\n"
        "• Ссылку: https://t.me/username\n"
        "• Или 'Написать в личные сообщения'"
    )
    await state.set_state(TutorRegistration.waiting_for_contact)


@dp.message(TutorEdit.waiting_for_name)
async def process_edit_tutor_name(message: types.Message, state: FSMContext):
    full_name = message.text.strip()

    if len(full_name) < 5 or len(full_name) > 100:
        await message.answer("❌ ФИО должно быть от 5 до 100 символов. Попробуйте снова:")
        return

    await state.update_data(full_name=full_name)

    user_data = await state.get_data()
    current_contact = user_data.get('current_contact', '')

    await message.answer(
        f"🔗 Введите ваш контакт в Telegram для связи:\n\n"
        f"Текущий контакт: {current_contact}\n\n"
        f"Можно указать:\n"
        "• Ваш @username\n"
        "• Ссылку: https://t.me/username\n"
        "• Или 'Написать в личные сообщения'"
    )
    await state.set_state(TutorEdit.waiting_for_contact)


@dp.message(TutorRegistration.waiting_for_contact)
async def process_tutor_contact(message: types.Message, state: FSMContext):
    tg_contact = message.text.strip()

    if len(tg_contact) < 3:
        await message.answer("❌ Контакт слишком короткий. Попробуйте снова:")
        return

    user_data = await state.get_data()
    user_id = message.from_user.id

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO tutor_ads (user_id, full_name, subject_id, price, tg_contact)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, user_data['full_name'], user_data['subject_id'],
              user_data['price'], tg_contact))

        conn.commit()

        await message.answer(
            f"✅ Объявление успешно создано!\n\n"
            f"📋 Ваше объявление:\n"
            f"👤 ФИО: {user_data['full_name']}\n"
            f"📚 Предмет: {user_data['subject_name']}\n"
            f"💰 Цена: {user_data['price']} руб./занятие\n"
            f"📞 Контакт: {tg_contact}\n\n"
            f"Теперь ученики смогут найти вас через раздел '👨‍🎓 Ученик'",
            reply_markup=get_main_keyboard(user_id)
        )

    except sqlite3.IntegrityError:
        await message.answer(
            "❌ Ошибка!\n"
            "У вас уже есть активное объявление. Один учитель может иметь только одно объявление.",
            reply_markup=get_main_keyboard(user_id)
        )
    finally:
        conn.close()

    await state.clear()


@dp.message(TutorEdit.waiting_for_contact)
async def process_edit_tutor_contact(message: types.Message, state: FSMContext):
    tg_contact = message.text.strip()

    if len(tg_contact) < 3:
        await message.answer("❌ Контакт слишком короткий. Попробуйте снова:")
        return

    user_data = await state.get_data()
    user_id = message.from_user.id
    ad_id = user_data['ad_id']

    full_name = user_data.get('full_name', user_data.get('current_full_name'))
    subject_id = user_data.get('subject_id', user_data.get('current_subject_id'))
    price = user_data.get('price', user_data.get('current_price'))

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,))
    subject_name_result = cursor.fetchone()
    subject_name = subject_name_result[0] if subject_name_result else user_data.get('subject_name', 'Неизвестно')

    cursor.execute('''
        UPDATE tutor_ads 
        SET full_name = ?, subject_id = ?, price = ?, tg_contact = ?
        WHERE id = ? AND user_id = ?
    ''', (full_name, subject_id, price, tg_contact, ad_id, user_id))

    conn.commit()
    conn.close()

    await message.answer(
        f"✅ Объявление успешно обновлено!\n\n"
        f"📋 Ваше обновленное объявление:\n"
        f"👤 ФИО: {full_name}\n"
        f"📚 Предмет: {subject_name}\n"
        f"💰 Цена: {price} руб./занятие\n"
        f"📞 Контакт: {tg_contact}",
        reply_markup=get_main_keyboard(user_id)
    )

    await state.clear()


@dp.callback_query(F.data.startswith("st_sub_"))
async def show_tutors_for_subject(callback: types.CallbackQuery):
    subject_id = int(callback.data.split("_")[2])

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,))
    subject_result = cursor.fetchone()

    if not subject_result:
        await callback.message.edit_text("❌ Предмет не найден.")
        await callback.answer()
        conn.close()
        return

    subject_name = subject_result[0]

    cursor.execute('''
        SELECT ta.full_name, ta.price, ta.tg_contact
        FROM tutor_ads ta
        WHERE ta.subject_id = ? AND ta.is_active = 1
        ORDER BY ta.price
    ''', (subject_id,))

    tutors = cursor.fetchall()
    conn.close()

    if not tutors:
        await callback.message.edit_text(
            f"😔 По предмету {subject_name} пока нет активных репетиторов.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Выбрать другой предмет", callback_data="back_to_subjects")]
            ])
        )
        await callback.answer()
        return

    response = f"👨‍🏫 Репетиторы по предмету {subject_name}:\n\n"

    for i, (full_name, price, tg_contact) in enumerate(tutors, 1):
        response += f"{i}. {full_name}\n"
        response += f"   💰 {price} руб. за занятие\n"
        response += f"   📞 {tg_contact}\n\n"

    response += f"Найдено репетиторов: {len(tutors)}"

    await callback.message.edit_text(
        response,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Выбрать другой предмет", callback_data="back_to_subjects")]
        ])
    )
    await callback.answer()


@dp.callback_query(F.data == "back_to_subjects")
async def back_to_subjects(callback: types.CallbackQuery):
    await callback.message.edit_text(
        "📚 Выберите предмет для поиска репетиторов:",
        reply_markup=get_subjects_keyboard("student")
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM users")
    total_users = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'student'")
    students = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'tutor'")
    tutors = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM tutor_ads")
    total_ads = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM tutor_ads WHERE is_active = 1")
    active_ads = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM subjects")
    subjects_count = cursor.fetchone()[0]

    conn.close()

    stats_text = (
        f"📊 Статистика бота:\n\n"
        f"👥 Пользователи:\n"
        f"• Всего: {total_users}\n"
        f"• Ученики: {students}\n"
        f"• Учителя: {tutors}\n\n"
        f"📋 Объявления:\n"
        f"• Всего: {total_ads}\n"
        f"• Активных: {active_ads}\n"
        f"• Неактивных: {total_ads - active_ads}\n\n"
        f"📚 Предметы: {subjects_count}"
    )

    await callback.message.edit_text(stats_text, reply_markup=get_admin_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "admin_all_ads")
async def admin_all_ads(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT ta.id, ta.full_name, s.name, ta.price, ta.is_active, 
               u.username, ta.created_at
        FROM tutor_ads ta
        JOIN subjects s ON ta.subject_id = s.id
        LEFT JOIN users u ON ta.user_id = u.user_id
        ORDER BY ta.created_at DESC
        LIMIT 20
    ''')

    ads = cursor.fetchall()
    conn.close()

    if not ads:
        await callback.message.edit_text(
            "📭 Пока нет объявлений.",
            reply_markup=get_admin_keyboard()
        )
        await callback.answer()
        return

    response = "📋 Последние объявления (до 20):\n\n"
    for ad in ads:
        ad_id, full_name, subject, price, is_active, username, created_at = ad
        status = "✅" if is_active else "❌"
        username_display = f"@{username}" if username else "без username"
        response += (
            f"{status} ID{ad_id}: {full_name}\n"
            f"   📚 {subject} | 💰 {price} руб.\n"
            f"   👤 {username_display} | 📅 {created_at[:10]}\n\n"
        )

    # Кнопки: по одному объявлению на строку для управления
    keyboard_rows = []
    for ad in ads:
        ad_id, full_name, subject, price, is_active, username, created_at = ad
        status = "✅" if is_active else "❌"
        button_text = f"{status} ID{ad_id}: {full_name}"
        keyboard_rows.append([
            InlineKeyboardButton(text=button_text, callback_data=f"admin_manage_{ad_id}")
        ])

    keyboard_rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)

    await callback.message.edit_text(response, reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data.startswith("admin_manage_"))
async def admin_manage_ad_callback(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    try:
        ad_id = int(callback.data.split("_")[2])
    except (IndexError, ValueError):
        await callback.answer("❌ Ошибка в ID объявления")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT ta.id, ta.full_name, s.name, ta.price, ta.tg_contact, 
               ta.is_active, u.username, u.user_id, ta.created_at
        FROM tutor_ads ta
        JOIN subjects s ON ta.subject_id = s.id
        LEFT JOIN users u ON ta.user_id = u.user_id
        WHERE ta.id = ?
    ''', (ad_id,))

    ad = cursor.fetchone()
    conn.close()

    if not ad:
        await callback.answer("❌ Объявление не найдено")
        return

    (ad_id, full_name, subject, price, tg_contact,
     is_active, username, user_id, created_at) = ad

    status = "✅ Активно" if is_active else "❌ Неактивно"
    username_display = f"@{username}" if username else "нет"

    ad_info = (
        f"📋 Управление объявлением ID{ad_id}\n\n"
        f"👤 ФИО: {full_name}\n"
        f"🆔 User ID: {user_id}\n"
        f"👥 Username: {username_display}\n\n"
        f"📚 Предмет: {subject}\n"
        f"💰 Цена: {price} руб./занятие\n"
        f"📞 Контакт: {tg_contact}\n\n"
        f"📊 Статус: {status}\n"
        f"📅 Создано: {created_at}"
    )

    await callback.message.edit_text(ad_info, reply_markup=get_ad_management_keyboard(ad_id))
    await callback.answer()


@dp.message(Command("manage"))
async def manage_ad_command(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer("⛔ У вас нет доступа к этой команде.")
        return

    try:
        ad_id = int(message.text.split()[1])
    except (IndexError, ValueError):
        await message.answer("❌ Использование: /manage <id_объявления>")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT ta.id, ta.full_name, s.name, ta.price, ta.tg_contact, 
               ta.is_active, u.username, u.user_id, ta.created_at
        FROM tutor_ads ta
        JOIN subjects s ON ta.subject_id = s.id
        LEFT JOIN users u ON ta.user_id = u.user_id
        WHERE ta.id = ?
    ''', (ad_id,))

    ad = cursor.fetchone()
    conn.close()

    if not ad:
        await message.answer(f"❌ Объявление с ID {ad_id} не найдено.")
        return

    (ad_id, full_name, subject, price, tg_contact,
     is_active, username, user_id, created_at) = ad

    status = "✅ Активно" if is_active else "❌ Неактивно"
    username_display = f"@{username}" if username else "нет"

    ad_info = (
        f"📋 Управление объявлением ID{ad_id}\n\n"
        f"👤 ФИО: {full_name}\n"
        f"🆔 User ID: {user_id}\n"
        f"👥 Username: {username_display}\n\n"
        f"📚 Предмет: {subject}\n"
        f"💰 Цена: {price} руб./занятие\n"
        f"📞 Контакт: {tg_contact}\n\n"
        f"📊 Статус: {status}\n"
        f"📅 Создано: {created_at}"
    )

    await message.answer(ad_info, reply_markup=get_ad_management_keyboard(ad_id))


@dp.callback_query(F.data.startswith("admin_activate_"))
async def activate_ad(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    try:
        ad_id = int(callback.data.split("_")[2])
    except Exception:
        await callback.answer("❌ Ошибка в ID")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE tutor_ads SET is_active = 1 WHERE id = ?", (ad_id,))
    conn.commit()
    conn.close()

    await callback.answer("✅ Объявление активировано")
    await callback.message.answer(f"Объявление ID{ad_id} активировано.")


@dp.callback_query(F.data.startswith("admin_deactivate_"))
async def deactivate_ad(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    try:
        ad_id = int(callback.data.split("_")[2])
    except Exception:
        await callback.answer("❌ Ошибка в ID")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("UPDATE tutor_ads SET is_active = 0 WHERE id = ?", (ad_id,))
    conn.commit()
    conn.close()

    await callback.answer("❌ Объявление деактивировано")
    await callback.message.answer(f"Объявление ID{ad_id} деактивировано.")


# Удаление объявления админом
@dp.callback_query(F.data.startswith("admin_ad_delete_"))
async def delete_ad(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    try:
        # admin_ad_delete_<id>  -> ["admin", "ad", "delete", "<id>"]
        ad_id = int(callback.data.split("_")[3])
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка в ID")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tutor_ads WHERE id = ?", (ad_id,))
    conn.commit()
    conn.close()

    await callback.answer("🗑️ Объявление удалено")
    await callback.message.answer(f"Объявление ID{ad_id} удалено.")


@dp.callback_query(F.data == "admin_subjects")
async def admin_subjects(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT id, name FROM subjects ORDER BY name")
    subjects = cursor.fetchall()

    cursor.execute('''
        SELECT s.name, COUNT(ta.id) as ad_count
        FROM subjects s
        LEFT JOIN tutor_ads ta ON s.id = ta.subject_id
        GROUP BY s.id
        ORDER BY s.name
    ''')
    stats = cursor.fetchall()

    conn.close()

    subjects_text = "📚 Список предметов:\n\n"
    for subject_id, subject_name in subjects:
        subjects_text += f"• {subject_name} [ID: {subject_id}]\n"

    stats_text = "\n📊 Статистика по предметам:\n"
    for subject_name, ad_count in stats:
        stats_text += f"• {subject_name}: {ad_count} объявлений\n"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить предмет", callback_data="admin_add_subject")],
        [InlineKeyboardButton(text="➖ Удалить предмет", callback_data="admin_delete_subject_start")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
    ])

    await callback.message.edit_text(subjects_text + stats_text, reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "admin_add_subject")
async def admin_add_subject_start(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="admin_cancel_add_subject")]
    ])

    await callback.message.edit_text(
        "📝 Введите название нового предмета:",
        reply_markup=keyboard
    )
    await state.set_state(AdminAddSubject.waiting_for_subject_name)
    await callback.answer()


@dp.callback_query(F.data == "admin_cancel_add_subject")
async def admin_cancel_add_subject(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await admin_subjects(callback)


@dp.message(AdminAddSubject.waiting_for_subject_name)
async def admin_add_subject_finish(message: types.Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        await message.answer("⛔ У вас нет доступа.")
        await state.clear()
        return

    if message.text.startswith('/'):
        await state.clear()
        return

    subject_name = message.text.strip()

    if len(subject_name) < 2 or len(subject_name) > 50:
        await message.answer("❌ Название предмета должно быть от 2 до 50 символов.")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    try:
        cursor.execute("INSERT INTO subjects (name) VALUES (?)", (subject_name,))
        conn.commit()
        await message.answer(f"✅ Предмет '{subject_name}' успешно добавлен!")
    except sqlite3.IntegrityError:
        await message.answer(f"❌ Предмет '{subject_name}' уже существует.")
    finally:
        conn.close()

    await state.clear()


@dp.callback_query(F.data == "admin_delete_subject_start")
async def admin_delete_subject_start(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    keyboard = get_subjects_for_delete_keyboard()

    if len(keyboard.inline_keyboard) == 1 and keyboard.inline_keyboard[0][0].callback_data == "cancel_delete_subject":
        await callback.message.edit_text(
            "📭 Нет предметов для удаления (все предметы используются в объявлениях).",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_subjects")]
            ])
        )
    else:
        await callback.message.edit_text(
            "📝 Выберите предмет для удаления (можно удалить только предметы без объявлений):",
            reply_markup=keyboard
        )

    await callback.answer()


@dp.callback_query(F.data.startswith("del_sub_"))
async def admin_delete_subject_process(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    try:
        parts = callback.data.split('_')
        if len(parts) != 3:
            await callback.answer("❌ Неверный формат команды")
            return

        subject_id_str = parts[2]
        subject_id = int(subject_id_str)
    except (ValueError, IndexError):
        await callback.answer("❌ Ошибка в ID предмета")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,))
    subject = cursor.fetchone()

    if not subject:
        await callback.answer("❌ Предмет не найден")
        conn.close()
        return

    cursor.execute("SELECT COUNT(*) FROM tutor_ads WHERE subject_id = ?", (subject_id,))
    ad_count = cursor.fetchone()[0]

    if ad_count > 0:
        await callback.answer("❌ Нельзя удалить предмет, у которого есть объявления")
        conn.close()
        return

    cursor.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
    conn.commit()
    conn.close()

    await callback.answer(f"✅ Предмет '{subject[0]}' удален")
    await admin_subjects(callback)


@dp.callback_query(F.data == "cancel_delete_subject")
async def cancel_delete_subject(callback: types.CallbackQuery):
    await admin_subjects(callback)


@dp.callback_query(F.data == "admin_users")
async def admin_users(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    conn = sqlite3.connect('tutoring_bot.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT u.user_id, u.username, u.full_name, u.role, u.registered_at,
               COUNT(ta.id) as ad_count
        FROM users u
        LEFT JOIN tutor_ads ta ON u.user_id = ta.user_id
        GROUP BY u.user_id
        ORDER BY u.registered_at DESC
        LIMIT 20
    ''')

    users = cursor.fetchall()
    conn.close()

    if not users:
        await callback.message.edit_text("👥 Пока нет пользователей.")
        await callback.answer()
        return

    response = "👥 Последние пользователи:\n\n"

    for user in users:
        user_id, username, full_name, role, registered_at, ad_count = user
        role_icon = "👨‍🎓" if role == "student" else "👨‍🏫" if role == "tutor" else "👑"
        username_display = f"@{username}" if username else "без username"

        response += (
            f"{role_icon} {full_name or 'Без имени'}\n"
            f"   👤 {username_display} | 🆔 {user_id}\n"
            f"   🎭 {role} | 📅 {registered_at[:10]}\n"
            f"   📋 Объявлений: {ad_count}\n\n"
        )

    response += f"Всего пользователей (в этом списке): {len(users)}"

    await callback.message.edit_text(response, reply_markup=get_admin_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "admin_back")
async def admin_back(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Нет доступа")
        return

    await callback.message.edit_text(
        "⚙️ Панель администратора\n"
        "Выберите действие:",
        reply_markup=get_admin_keyboard()
    )
    await callback.answer()


async def main():
    init_db()

    print("🤖 Бот запущен...")
    print(f"👑 ID администратора: {ADMIN_ID}")
    print("📊 База данных: tutoring_bot.db")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

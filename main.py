import sqlite3
import datetime
import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
import logging
import traceback
import os

# ==================== НАСТРОЙКА ЛОГГИРОВАНИЯ ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ==================== КОНФИГУРАЦИЯ ====================
# ⚠️ ЗАМЕНИ НА СВОЙ ТОКЕН!
BOT_TOKEN = "8088810870:AAHbSpW8sSM1z3BXLvN5e1JUkxOvc7WLBD8"
DB_PATH = 'bot.db'


# ==================== ПРОСТАЯ БАЗА ДАННЫХ ====================
class SimpleDB:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        logger.info(f"✅ База данных инициализирована по пути: {self.db_path}")
        self.create_tables()

    def create_tables(self):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username TEXT,
                    type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    photo_id TEXT,
                    location TEXT,
                    created_at TEXT
                )
            ''')
            conn.commit()
            conn.close()
            logger.info("✅ Таблицы созданы")
        except Exception as e:
            logger.error(f"❌ Ошибка создания таблиц: {e}")
            logger.error(traceback.format_exc())

    def add_item(self, user_id, username, item_type, description, photo_id=None, location=None):
        """Добавляем предмет в базу данных"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            created_at = datetime.datetime.now().strftime("%d.%m %H:%M")

            cursor.execute('''
                INSERT INTO items (user_id, username, type, description, photo_id, location, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (user_id, username, item_type, description, photo_id, location, created_at))

            item_id = cursor.lastrowid
            conn.commit()
            conn.close()

            logger.info("✅ Добавлен предмет")
            return item_id
        except Exception as e:
            logger.error(f"❌ Ошибка добавления предмета: {e}")
            logger.error(traceback.format_exc())
            return None

    def find_matches(self, new_item_id, new_type, new_description):
        """Ищем совпадения"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            opposite_type = 'found' if new_type == 'lost' else 'lost'

            # Выбираем записи противоположного типа, исключая текущего пользователя
            cursor.execute('''
                SELECT * FROM items 
                WHERE type = ? AND user_id != (SELECT user_id FROM items WHERE id = ?)
                ORDER BY id DESC LIMIT 10
            ''', (opposite_type, new_item_id))

            items = cursor.fetchall()
            conn.close()

            matches = []
            for item in items:
                # item[4] - это description
                words1 = set(new_description.lower().split())
                words2 = set(item[4].lower().split())

                # Улучшение: убираем стоп-слова для более точного совпадения
                stop_words = {'и', 'в', 'на', 'с', 'у', 'а', 'я', 'он', 'она', 'это', 'был', 'была', 'за', 'под',
                              'рядом'}
                words1 = words1 - stop_words
                words2 = words2 - stop_words

                common_words = words1.intersection(words2)

                if len(common_words) >= 2:
                    matches.append(item)

            logger.info(f"✅ Найдено совпадений: {len(matches)}")
            return matches

        except Exception as e:
            logger.error(f"❌ Ошибка поиска совпадений: {e}")
            logger.error(traceback.format_exc())
            return []

    def get_user_items(self, user_id):
        """Получаем объявления пользователя"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute('''
                SELECT * FROM items WHERE user_id = ? ORDER BY id DESC LIMIT 10
            ''', (user_id,))

            items = cursor.fetchall()
            conn.close()
            return items

        except Exception as e:
            logger.error(f"❌ Ошибка получения объявлений: {e}")
            logger.error(traceback.format_exc())
            return []

# ==================== ПРОВЕРКА ТОКЕНА ====================
def check_bot_token(token):
    if len(token) < 30:
        return False, "❌ Токен слишком короткий! Проверь правильность"
    return True, "✅ Токен выглядит валидным"


# ==================== ИНИЦИАЛИЗАЦИЯ ====================
print("🔧 Инициализация бота...")

is_valid, token_message = check_bot_token(BOT_TOKEN)
print(token_message)

if not is_valid:
    print("\n📝 Как получить токен:")
    print("1. Найди @BotFather в Telegram")
    print("2. Отправь /newbot")
    print("3. Выбери имя для бота")
    print("4. Скопируй токен и вставь в BOT_TOKEN")
    print("5. Перезапусти бота")
    exit()

try:
    bot = telebot.TeleBot(BOT_TOKEN)
    db = SimpleDB()
    user_data = {}

    print("✅ Бот инициализирован")
except Exception as e:
    print(f"❌ Ошибка инициализации: {e}")
    exit()


# ==================== КЛАВИАТУРЫ ====================
def main_keyboard():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.row(KeyboardButton("🔍 Потерял"), KeyboardButton("🎯 Нашел"))
    keyboard.row(KeyboardButton("📋 Мои объявления"), KeyboardButton("ℹ️ Помощь"))
    return keyboard


def cancel_keyboard():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add(KeyboardButton("❌ Отмена"))
    return keyboard


def skip_keyboard():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add(KeyboardButton("⏭️ Пропустить фото"))
    return keyboard


# ==================== ФУНКЦИИ УВЕДОМЛЕНИЙ ====================

def notify_lost_item_owner(owner_user_id: int, found_item_type: str, found_description: str, finder_username: str):
    """
       Отправляет уведомление владельцу потерянной вещи о возможном совпадении.

       :param owner_user_id: ID Telegram-пользователя, который потерял вещь (кому отправляем уведомление)
       :param found_item_type: тип нового объявления ('lost' или 'found')
       :param found_description: описание найденной вещи
       :param finder_username: username пользователя, который нашёл вещь или разместил новое объявление
       """
    try:
        bot.send_message(
            owner_user_id,
            (
                "🎉 *Отличные новости! Возможно, ваша потеря найдена!* 🎉\n\n"
                f"Пользователь @{finder_username} сообщил о {found_item_type} вещи, похожей на вашу.\n\n"
                f"📝 *Описание:* {found_description}\n\n"
                "Если это ваша вещь, свяжитесь с пользователем."
            ),
            parse_mode='Markdown'
        )
        print(f"Уведомление отправлено владельцу (ID: {owner_user_id})")
    except Exception as e:
        print(f"Ошибка при отправке уведомления владельцу (ID {owner_user_id}): {e}")

# ==================== ОСНОВНЫЕ КОМАНДЫ ====================

@bot.message_handler(commands=['start', 'help'])
def start_message(message):
    logger.info(f"👤 Пользователь {message.from_user.id} запустил бота")
    bot.send_message(
        message.chat.id,
        f"👋 Привет, {message.from_user.first_name}!\n"
        "Я бот для поиска потерянных вещей в кампусе.\n\n"
        "Выбери действие:",
        reply_markup=main_keyboard()
    )

@bot.message_handler(func=lambda message: message.text in ["🔍 Потерял", "🎯 Нашел"])
def start_item_flow(message):
    chat_id = message.chat.id

    # Получаем юзернейм, если нет, используем имя
    username = message.from_user.username
    if not username:
        username = message.from_user.first_name

    user_data[chat_id] = {
        'type': 'lost' if 'Потерял' in message.text else 'found',
        'username': username
    }

    item_type = "потерю" if user_data[chat_id]['type'] == 'lost' else "находку"
    logger.info(f"📝 Пользователь {chat_id} начал добавление {item_type}")

    bot.send_message(
        chat_id,
        f"📝 Опиши {item_type} подробно:\n\n"
        "• Что это?\n• Цвет\n• Бренд\n• Особые приметы\n\n"
        "Пример: 'Черный кошелек, кожаный, внутри студенческий'",
        reply_markup=cancel_keyboard()
    )

    bot.register_next_step_handler(message, process_description)


def process_description(message):
    chat_id = message.chat.id

    if message.text == "❌ Отмена":
        bot.send_message(chat_id, "❌ Отменено", reply_markup=main_keyboard())
        if chat_id in user_data:
            del user_data[chat_id]
        return

    if chat_id not in user_data:
        bot.send_message(chat_id, "⚠️ Сессия устарела. Начни заново.", reply_markup=main_keyboard())
        return

    if not message.text:
        bot.send_message(chat_id, "⚠️ Пожалуйста, отправьте описание текстом.", reply_markup=cancel_keyboard())
        bot.register_next_step_handler(message, process_description)
        return

    user_data[chat_id]['description'] = message.text
    logger.info(f"📝 Пользователь {chat_id} добавил описание")

    bot.send_message(
        chat_id,
        "📷 Пришли фото предмета (если есть) или нажми 'Пропустить фото'",
        reply_markup=skip_keyboard()
    )

    bot.register_next_step_handler(message, process_photo)


def process_photo(message):
    chat_id = message.chat.id

    if message.text == "❌ Отмена":
        bot.send_message(chat_id, "❌ Отменено", reply_markup=main_keyboard())
        if chat_id in user_data:
            del user_data[chat_id]
        return

    user_data[chat_id]['photo_id'] = None

    # 1. Обработка пропуска
    if message.text == "⏭️ Пропустить фото":
        logger.info(f"📷 Пользователь {chat_id} пропустил фото")

    # 2. Обработка фото
    elif message.photo:
        user_data[chat_id]['photo_id'] = message.photo[-1].file_id
        logger.info(f"📷 Пользователь {chat_id} добавил фото: {user_data[chat_id]['photo_id']}")
        bot.send_message(chat_id, "✅ Фото сохранено!", reply_markup=ReplyKeyboardRemove())

    # 3. Неверный ввод
    else:
        bot.send_message(chat_id, "⚠️ Пришли фото или нажми кнопку 'Пропустить фото'", reply_markup=skip_keyboard())
        bot.register_next_step_handler(message, process_photo)
        return  # Остаемся на этом шаге

    # Переход к следующему шагу: Локация
    bot.send_message(
        chat_id,
        "📍 Укажи место:\n\n"
        "• Отправь геолокацию 📍\n"
        "• Или опиши текстом (например: 'Главный корпус, 2 этаж')",
        reply_markup=cancel_keyboard()
    )

    bot.register_next_step_handler(message, process_location)


def process_location(message):
    chat_id = message.chat.id

    if message.text == "❌ Отмена":
        bot.send_message(chat_id, "❌ Отменено", reply_markup=main_keyboard())
        if chat_id in user_data:
            del user_data[chat_id]
        return

    user_info = user_data.get(chat_id)
    if not user_info:
        bot.send_message(chat_id, "⚠️ Сессия устарела. Начни заново.", reply_markup=main_keyboard())
        return

    location_text = ""
    if message.location:
        location_text = f"📍 Геолокация: {message.location.latitude}, {message.location.longitude}"
        logger.info(f"📍 Пользователь {chat_id} отправил геолокацию")
    elif message.text:
        location_text = f"📍 {message.text}"
        logger.info(f"📍 Пользователь {chat_id} указал локацию: {message.text}")
    else:
        # Если не текст и не геолокация (например, стикер)
        bot.send_message(chat_id, "⚠️ Пожалуйста, укажи место текстом или геолокацией.", reply_markup=cancel_keyboard())
        bot.register_next_step_handler(message, process_location)
        return

    # --- Сохранение в БД ---
    item_id = db.add_item(
        user_id=message.from_user.id,
        username=user_info['username'],
        item_type=user_info['type'],
        description=user_info['description'],
        photo_id=user_info.get('photo_id'),
        location=location_text
    )

    if not item_id:
        bot.send_message(chat_id, "❌ Ошибка при сохранении объявления. Попробуйте позже.", reply_markup=main_keyboard())
        if chat_id in user_data: del user_data[chat_id]
        return

    item_type_ru = "потерю" if user_info['type'] == 'lost' else "находку"
    response_text = (
        f"✅ Объявление о {item_type_ru} добавлено!\n\n"
        f"📋 {user_info['description']}\n"
        f"{location_text}\n\n"
        "Ищу совпадения..."
    )

    # Отправка подтверждения
    if user_info.get('photo_id'):
        bot.send_photo(chat_id, user_info['photo_id'], caption=response_text, parse_mode='Markdown',
                       reply_markup=main_keyboard())
    else:
        bot.send_message(chat_id, response_text, parse_mode='Markdown', reply_markup=main_keyboard())

    # --- Поиск и отправка совпадений ---
    matches = send_matches(chat_id, item_id, user_info['type'], user_info['description'])

    # --- УВЕДОМЛЕНИЕ АВТОРОВ СОВПАДЕНИЙ ---
    current_user_username = user_info['username']

    # Форматируем юзернейм для ссылки, если это возможно
    match_link = f"@{current_user_username}" if '@' in current_user_username or not current_user_username.startswith(
        '@') else current_user_username

    if matches:
        for match in matches:
            # match: (id, user_id, username, type, description, photo_id, location, created_at)
            author_chat_id = match[1]  # user_id создателя объявления
            match_description = match[4]

            # Отправляем уведомление тому, кто оставил объявление (автору)
            notify_lost_item_owner(
                author_chat_id,
                user_info['type'],  # тип текущего объявления
                match_description,
                current_user_username  # username пользователя, оставившего объявление
            )

    # --- Очистка данных ---
    if chat_id in user_data:
        del user_data[chat_id]


def send_matches(chat_id, item_id, item_type, description):
    matches = db.find_matches(item_id, item_type, description)

    if not matches:
        bot.send_message(chat_id, "🔍 Пока совпадений нет, но я продолжу искать!", reply_markup=main_keyboard())
        return []
    else:
        opposite_type_ru = "находок" if item_type == 'lost' else "потерь"

    bot.send_message(
        chat_id,
        f"🎯 Нашел {len(matches)} возможных {opposite_type_ru}:\n"
        "────────────────────",
        reply_markup=ReplyKeyboardRemove()
    )

    for match in matches[:3]:
        # match structure: (id, user_id, username, type, description, photo_id, location, created_at)
        match_type_emoji = "🔍" if match[3] == 'lost' else "🎯"
        match_username = f"@{match[2]}" if match[2] and not match[2].startswith('@') else match[2]

        match_text = (
            f"{match_type_emoji} *{match[4]}*\n"
            f"📍 {match[6]}\n"
            f"👤 {match_username}\n"
            f"⏰ {match[7]}\n"
            "────────────────────"
        )

        if match[5]:
            bot.send_photo(chat_id, match[5], caption=match_text, parse_mode='Markdown')
        else:
            bot.send_message(chat_id, match_text, parse_mode='Markdown')

    return matches


@bot.message_handler(func=lambda message: message.text == "ℹ️ Помощь")
def show_help(message):
    logger.info(f"ℹ️ Пользователь {message.from_user.id} запросил помощь")
    help_text = (
        "🤖 *Как пользоваться ботом:*\n\n"
        "🔍 *Потерял* - создать объявление о потере\n"
        "🎯 *Нашел* - создать объявление о находке\n"
        "📋 *Мои объявления* - посмотреть ваши объявления\n\n"
        "💡 *Советы:*\n"
        "• Опиши предмет подробно\n"
        "• Укажи точное место\n"
        "• Добавь фото для лучшего результата\n\n"
        "Бот автоматически ищет совпадения!"
    )

    bot.send_message(message.chat.id, help_text, parse_mode='Markdown')


@bot.message_handler(func=lambda message: message.text == "📋 Мои объявления")
def show_my_items(message):
    logger.info(f"📋 Пользователь {message.from_user.id} запросил свои объявления")
    items = db.get_user_items(message.from_user.id)

    if not items:
        bot.send_message(message.chat.id, "📭 У вас пока нет объявлений.")
        return

    response = "📋 *Ваши объявления:*\n\n"

    for item in items[:5]:
        item_type_emoji = "🔍" if item[3] == 'lost' else "🎯"
        item_type_ru = "Потеря" if item[3] == 'lost' else "Находка"

        description = item[4] if len(item[4]) < 50 else item[4][:47] + "..."

        response += (
            f"{item_type_emoji} *{item_type_ru}*\n"
            f"📝 {description}\n"
            f"📍 {item[6]}\n"
            f"⏰ {item[7]}\n"
            "────────────────────\n"
        )

    bot.send_message(message.chat.id, response, parse_mode='Markdown')


@bot.message_handler(func=lambda message: True)
def handle_other_messages(message):
    bot.send_message(
        message.chat.id,
        "🤔 Используй кнопки для навигации 👆",
        reply_markup=main_keyboard()
    )


# ==================== ЗАПУСК БОТА ====================
if __name__ == "__main__":
    print("=" * 50)
    print("🚀 ЗАПУСК БОТА ДЛЯ ПОИСКА ПОТЕРЯННЫХ ВЕЩЕЙ")
    print("=" * 50)
    print(f"📁 База данных: {DB_PATH}")
    print("🔧 Логирование: включено")
    print("⏳ Запуск бота...")

    try:
        bot_info = bot.get_me()
        print(f"✅ Бот @{bot_info.username} успешно подключен!")
        print(f"👋 Имя бота: {bot_info.first_name}")
        print("📍 Бот запущен и ожидает сообщений...")
        print("⏹️  Для остановки нажми Ctrl+C")
        print("-" * 50)

        bot.infinity_polling()

    except telebot.apihelper.ApiTelegramException as e:
        print(f"❌ Ошибка Telegram API: {e}")
        print("🔧 Проверь:")
        print("  1. Правильность токена")
        print("  2. Интернет соединение")
        print("  3. Что бот активирован в @BotFather")
    except Exception as e:
        print(f"❌ Неожиданная ошибка: {e}")
        print(traceback.format_exc())
    finally:
        print("\n🛑 Бот остановлен")
import telebot
import ast
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
import sqlite3
from datetime import datetime, timedelta
from telebot import TeleBot, types

bot = TeleBot('8049245096:AAGA5visRd1e907WCNP1XR45-XNJMmkAaz4')


# Роли
ROLES = {
    'main_driver': [2032019717, 940396459],
    'driver': [],
}

# Инициализация базы данных
conn = sqlite3.connect('bot_data.db', check_same_thread=False)
cursor = conn.cursor()


try:
    cursor.execute("ALTER TABLE tickets ADD COLUMN accepted_by INTEGER")
    conn.commit()
except:
    pass
cursor.execute('''CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    data TEXT,
    status TEXT
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS drivers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER,
    full_name TEXT,
    phone TEXT
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    license_plate TEXT,
    description TEXT
)''')

cursor.execute("SELECT id, full_name FROM drivers")
drivers = cursor.fetchall()
print('Водители:', drivers)
conn.commit()

try:
    cursor.execute("ALTER TABLE tickets ADD COLUMN driver_status TEXT")
    conn.commit()
except:
    pass

# Временное хранилище заявок
user_forms = {}
user_states = {}

@bot.message_handler(commands=['id'])
def send_user_id(message):
    user_id = message.from_user.id
    bot.send_message(message.chat.id, f" {user_id}")

# Кнопка Заказчика
@bot.message_handler(commands=['start'])
def start_handler(message):
    user_id = message.from_user.id
    markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=False)

    # Удалим старую клавиатуру
    bot.send_message(message.chat.id, "🔄 Обновление меню...", reply_markup=types.ReplyKeyboardRemove())

    # Проверка по базе — есть ли в таблице drivers?
    cursor.execute("SELECT 1 FROM drivers WHERE telegram_id = ?", (user_id,))
    is_driver = cursor.fetchone() is not None

    if user_id in ROLES['main_driver']:
        markup.add(KeyboardButton("Заявки"), KeyboardButton("Изменить Данные"))
    elif is_driver:
        markup.add(KeyboardButton("Мои вызовы"))
    else:
        markup.add(KeyboardButton("Создать заявку"), KeyboardButton("Мои заявки"))

    bot.send_message(message.chat.id, "Добро пожаловать!\nВыберите действие:", reply_markup=markup)

# Создание заявки
@bot.message_handler(func=lambda m: m.text == 'Создать заявку')
def create_ticket(message):
    user_forms[message.chat.id] = {'step': 1, 'data': {}, 'user_id': message.from_user.id}
    bot.send_message(message.chat.id, f"Создание заявки на {datetime.now().date() + timedelta(days=1)}")
    bot.send_message(message.chat.id, "1. ФИО?")

@bot.message_handler(func=lambda m: m.chat.id in user_forms)
def collect_data(message):
    form = user_forms[message.chat.id]
    step = form['step']
    if step == 1:
        form['data']['ФИО'] = message.text
        bot.send_message(message.chat.id, "2. Должность")
    elif step == 2:
        form['data']['Должность'] = message.text

        markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        contact_button = KeyboardButton("📱 Отправить номер телефона", request_contact=True)
        markup.add(contact_button)

        bot.send_message(
            message.chat.id,
            "3. Пожалуйста, нажмите кнопку ниже, чтобы отправить ваш номер телефона(или можете ввести сами):",
            reply_markup=markup
        )

        form['step'] = 3
        return
    elif step == 3:
        form['data']['Телефон'] = message.text
        bot.send_message(message.chat.id, "4. Куда ехать и с какой целью?")
    elif step == 4:
        form['data']['Куда и цель'] = message.text
        bot.send_message(message.chat.id, "5. Откуда забрать?")
    elif step == 5:
        form['data']['Откуда'] = message.text
        bot.send_message(message.chat.id, "6. Во сколько увезти?")
    elif step == 6:
        form['data']['Время'] = message.text
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton('Да', callback_data='грузовая_да'))
        markup.add(InlineKeyboardButton('Нет', callback_data='грузовая_нет'))
        bot.send_message(message.chat.id, "7. Нужна ли грузовая машина?", reply_markup=markup)
    form['step'] += 1

@bot.message_handler(content_types=['contact'])
def handle_contact(message):
    form = user_forms.get(message.chat.id)
    if not form or form['step'] != 3:
        return

    if not message.contact or not message.contact.phone_number:
        bot.send_message(message.chat.id, "❌ Не удалось получить номер телефона.")
        return

    phone = message.contact.phone_number
    form['data']['Телефон'] = message.contact.phone_number
    form['step'] = 4

    # Убираем клавиатуру
    bot.send_message(message.chat.id, f"✅ Номер получен: {phone}", reply_markup=types.ReplyKeyboardRemove())
    bot.send_message(message.chat.id, "4. Куда ехать и с какой целью?")

@bot.callback_query_handler(func=lambda call: call.data.startswith('грузовая_'))
def process_gruzovaya(call):
    user_id = call.message.chat.id
    form = user_forms.get(user_id)
    if not form:
        return
    form['data']['Грузовая'] = 'Да' if call.data.endswith('да') else 'Нет'
    summary = "\n".join([f"{k}: {v}" for k, v in form['data'].items()])
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Да", callback_data='подтвердить'))
    markup.add(InlineKeyboardButton("Нет", callback_data='отменить'))
    bot.send_message(user_id, f"Проверьте заявку:\n{summary}", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data in ['подтвердить', 'отменить'])
def process_confirm(call):
    user_id = call.message.chat.id

    # --- готовим клавиатуру, которая должна появиться после обработки ---
    markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=False)
    markup.add(KeyboardButton("Создать заявку"), KeyboardButton("Мои заявки"))

    if call.data == 'отменить':
        user_forms.pop(user_id, None)
        bot.send_message(user_id, "Данные удалены. Пожалуйста, заполните заново.", reply_markup=markup)
    else:
        data = user_forms[user_id]['data']
        cursor.execute("INSERT INTO tickets (user_id, data, status) VALUES (?, ?, ?)",
                       (user_id, str(data), 'Новая'))
        conn.commit()
        bot.send_message(user_id, "✅ Заявка сохранена.", reply_markup=markup)
        for admin_id in ROLES['main_driver']:
            bot.send_message(admin_id, f"Появилась новая заявка от {data.get('ФИО')}.")
        user_forms.pop(user_id, None)

@bot.message_handler(func=lambda m: m.text == 'Заявки' and m.from_user.id in ROLES['main_driver'])
def show_zayavki_options(message):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🆕 Новые", callback_data='заявки_новые'))
    markup.add(InlineKeyboardButton("✅ Активные", callback_data='заявки_активные'))
    markup.add(InlineKeyboardButton("🏁 Завершенные", callback_data='заявки_завершенные'))
    bot.send_message(message.chat.id, "Выберите тип заявок:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('заявки_'))
def list_tickets(call):
    status_map = {
        'новые': ('Новая', '🆕 Новые заявки', 'новых'),
        'активные': ('Активная', '✅ Активные заявки', 'активных'),
        'завершенные': ('Завершенная', '🏁 Завершенные заявки', 'завершенных')
    }

    key = call.data.split('_')[1]
    if key not in status_map:
        return

    status_db, title_text, status_text = status_map[key]

    cursor.execute("SELECT id FROM tickets WHERE status = ?", (status_db,))
    tickets = cursor.fetchall()

    if not tickets:
        bot.send_message(call.message.chat.id, f"❗ Нет {status_text} заявок.")
        return

    # Одно сообщение с кнопками
    markup = InlineKeyboardMarkup()
    for ticket_id, in tickets:
        markup.add(InlineKeyboardButton(f"Заявка №{ticket_id}", callback_data=f"показать_заявку_{ticket_id}"))

    bot.send_message(call.message.chat.id, title_text, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('показать_заявку_'))
def show_ticket_details(call):
    try:
        ticket_id = int(call.data.split('_')[-1])
        cursor.execute("SELECT data, status FROM tickets WHERE id = ?", (ticket_id,))
        result = cursor.fetchone()
        if not result:
            bot.send_message(call.message.chat.id, f"❌ Заявка №{ticket_id} не найдена.")
            return

        raw_data, status = result
        data = ast.literal_eval(raw_data)

        text = (
            f"📄 Заявка №{ticket_id} (статус: {status})\n\n"
            f"ФИО: {data.get('ФИО', '-')}\n"
            f"Должность: {data.get('Должность', '-')}\n"
            f"Телефон: {data.get('Телефон', '-')}\n"
            f"Куда и цель: {data.get('Куда и цель', '-')}\n"
            f"Откуда: {data.get('Откуда', '-')}\n"
            f"Время: {data.get('Время', '-')}\n"
            f"Грузовая: {data.get('Грузовая', '-')}"
        )
        bot.send_message(call.message.chat.id, text)

        # === ВОТ ЭТОТ БЛОК ТЕПЕРЬ ЗДЕСЬ ===
        cursor.execute("SELECT id, full_name FROM drivers")
        drivers = cursor.fetchall()
        if drivers:
            markup = InlineKeyboardMarkup()
            for did, name in drivers:
                markup.add(InlineKeyboardButton(name, callback_data=f"назначить_{ticket_id}_{did}"))
            bot.send_message(call.message.chat.id, "🔻 Назначить водителя:", reply_markup=markup)

    except Exception as e:
        bot.send_message(call.message.chat.id, f"⚠️ Ошибка при показе заявки: {e}")

# === КНОПКА "Изменить данные" ===
def is_main_driver(user_id):
    return user_id in ROLES['main_driver']

@bot.message_handler(func=lambda m: m.text == 'Изменить Данные' and is_main_driver(m.from_user.id))
def change_data_menu(message):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("Водители", callback_data='edit_drivers'))
    markup.add(types.InlineKeyboardButton("Машины", callback_data='edit_vehicles'))
    markup.add(types.InlineKeyboardButton("Ничего", callback_data='cancel_edit'))
    bot.send_message(message.chat.id, "Что хотите изменить?", reply_markup=markup)

# === ОБРАБОТКА НАЖАТИЙ ===
@bot.callback_query_handler(func=lambda call: call.data.startswith('edit_'))
def handle_edit_options(call):
    if call.data == 'edit_drivers':
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Добавить", callback_data='add_driver'))
        markup.add(types.InlineKeyboardButton("Изменить", callback_data='change_driver'))
        markup.add(types.InlineKeyboardButton("Ничего", callback_data='cancel_edit'))
        bot.edit_message_text("Выберите действие с водителями:", call.message.chat.id, call.message.message_id, reply_markup=markup)

    elif call.data == 'edit_vehicles':
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Добавить", callback_data='add_vehicle'))
        markup.add(types.InlineKeyboardButton("Изменить", callback_data='change_vehicle'))
        markup.add(types.InlineKeyboardButton("Ничего", callback_data='cancel_edit'))
        bot.edit_message_text("Выберите действие с машинами:", call.message.chat.id, call.message.message_id, reply_markup=markup)



    elif call.data == "отмена_изменить":
        try:
            bot.edit_message_text(
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                text="Меню закрыто. Чтобы вернуться, нажмите 'Изменить Данные'.",
                reply_markup=None
            )
        except Exception as e:
            print(f"❌ Ошибка при попытке убрать кнопки: {e}")
            print("DEBUG:", call.message.text, call.data)

# === ДОБАВИТЬ ВОДИТЕЛЯ ===
@bot.callback_query_handler(func=lambda call: call.data == 'add_driver')
def ask_driver_telegram_id(call):
    user_states[call.from_user.id] = {'step': 'driver_telegram_id'}
    bot.send_message(call.message.chat.id, "Введите Telegram ID водителя:")

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'driver_telegram_id')
def get_driver_name(message):
    user_states[message.from_user.id]['telegram_id'] = int(message.text)
    user_states[message.from_user.id]['step'] = 'driver_full_name'
    bot.send_message(message.chat.id, "Введите ФИО водителя:")

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'driver_full_name')
def get_driver_phone(message):
    user_states[message.from_user.id]['full_name'] = message.text
    user_states[message.from_user.id]['step'] = 'driver_phone'
    bot.send_message(message.chat.id, "Введите номер телефона водителя:")

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'driver_phone')
def save_driver(message):
    data = user_states.pop(message.from_user.id)
    cursor.execute("INSERT INTO drivers (telegram_id, full_name, phone) VALUES (?, ?, ?)",
                   (data['telegram_id'], data['full_name'], message.text))
    conn.commit()
    bot.send_message(message.chat.id, "Водитель добавлен.")

# === ИЗМЕНИТЬ/УДАЛИТЬ ВОДИТЕЛЯ ===
@bot.callback_query_handler(func=lambda call: call.data == 'change_driver')
def show_driver_list(call):
    cursor.execute("SELECT full_name FROM drivers")
    drivers = cursor.fetchall()
    if not drivers:
        bot.send_message(call.message.chat.id, "❗ Водители не найдены.")
        return

    # Сохраняем список в состоянии
    user_states[call.from_user.id] = {
        'step': 'change_driver_number',
        'drivers': [name for (name,) in drivers]
    }

    text = "Введите номер водителя, которого хотите изменить или удалить:\n"
    for i, name in enumerate(user_states[call.from_user.id]['drivers'], start=1):
        text += f"{i}. {name}\n"

    bot.send_message(call.message.chat.id, text)

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'change_driver_number')
def ask_driver_action(message):
    try:
        index = int(message.text.strip()) - 1
        drivers = user_states[message.from_user.id]['drivers']
        if index < 0 or index >= len(drivers):
            raise IndexError
        name = drivers[index]
    except (ValueError, IndexError):
        bot.send_message(message.chat.id, "❌ Введите корректный номер из списка.")
        return
    cursor.execute("SELECT * FROM drivers WHERE full_name = ?", (name,))
    driver = cursor.fetchone()
    if not driver:
        bot.send_message(message.chat.id, "❌ Водитель не найден.")
        user_states.pop(message.from_user.id, None)
        return
    user_states[message.from_user.id] = {'step': 'driver_change_choice', 'name': name}
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("Удалить", callback_data='delete_driver'))
    markup.add(types.InlineKeyboardButton("Добавить нового", callback_data='add_driver'))
    bot.send_message(message.chat.id, f"Выберите действие с водителем {name}:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == 'delete_driver')
def delete_driver(call):
    name = user_states.pop(call.from_user.id, {}).get('name')
    cursor.execute("DELETE FROM drivers WHERE full_name = ?", (name,))
    conn.commit()
    bot.send_message(call.message.chat.id, f"Водитель {name} удалён.")

# === ДОБАВИТЬ МАШИНУ ===
@bot.callback_query_handler(func=lambda call: call.data == 'add_vehicle')
def ask_vehicle_plate(call):
    user_states[call.from_user.id] = {'step': 'vehicle_plate'}
    bot.send_message(call.message.chat.id, "Введите номер машины:")

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'vehicle_plate')
def get_vehicle_desc(message):
    user_states[message.from_user.id]['license_plate'] = message.text
    user_states[message.from_user.id]['step'] = 'vehicle_desc'
    bot.send_message(message.chat.id, "Введите модель машины:")

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'vehicle_desc')
def save_vehicle(message):
    data = user_states.pop(message.from_user.id)
    cursor.execute("INSERT INTO vehicles (license_plate, description) VALUES (?, ?)",
                   (data['license_plate'], message.text))
    conn.commit()
    bot.send_message(message.chat.id, "Машина добавлена.")

# === ИЗМЕНИТЬ/УДАЛИТЬ МАШИНУ ===
@bot.callback_query_handler(func=lambda call: call.data == 'change_vehicle')
def show_vehicle_list(call):
    cursor.execute("SELECT license_plate FROM vehicles")
    vehicles = cursor.fetchall()
    if not vehicles:
        bot.send_message(call.message.chat.id, "❗ Машины не найдены.")
        return

    text = "Введите номер машины, которую хотите изменить или удалить:\n"
    for i, (plate,) in enumerate(vehicles, start=1):
        text += f"{i}. {plate}\n"

    user_states[call.from_user.id] = {'step': 'vehicle_change'}
    bot.send_message(call.message.chat.id, text)

@bot.message_handler(func=lambda m: user_states.get(m.from_user.id, {}).get('step') == 'vehicle_change')
def handle_vehicle_action(message):
    plate = message.text
    cursor.execute("SELECT * FROM vehicles WHERE license_plate = ?", (plate,))
    vehicle = cursor.fetchone()
    if not vehicle:
        bot.send_message(message.chat.id, "Такая машина не найдена.")
        user_states.pop(message.from_user.id, None)
        return

    user_states[message.from_user.id] = {'step': 'vehicle_change_choice', 'plate': plate}
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("Удалить", callback_data='delete_vehicle'))
    markup.add(types.InlineKeyboardButton("Добавить новую", callback_data='add_vehicle'))
    bot.send_message(message.chat.id, f"Выберите действие с машиной {plate}:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == 'delete_vehicle')
def delete_vehicle(call):
    user_data = user_states.pop(call.from_user.id, None)
    if user_data:
        plate = user_data.get('plate')
    cursor.execute("DELETE FROM vehicles WHERE license_plate = ?", (plate,))
    conn.commit()
    bot.send_message(call.message.chat.id, f"Машина {plate} удалена.")

@bot.callback_query_handler(func=lambda call: call.data == 'cancel_edit')
def cancel_edit_menu(call):
    try:
        bot.edit_message_text(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            text="Меню закрыто. Чтобы вернуться, нажмите 'Изменить Данные'.",
            reply_markup=None
        )
    except Exception as e:
        print(f"❌ Ошибка при закрытии меню: {e}")

def require_role(role):
    def decorator(func):
        def wrapper(message_or_call, *args, **kwargs):
            user_id = message_or_call.from_user.id if hasattr(message_or_call, 'from_user') else message_or_call.message.from_user.id
            if user_id not in ROLES[role]:
                chat_id = message_or_call.chat.id if hasattr(message_or_call,'chat') else message_or_call.message.chat.id
                bot.send_message(chat_id, "❌ У вас нет доступа к этой команде.")
                return
            return func(message_or_call, *args, **kwargs)
        return wrapper
    return decorator

@bot.callback_query_handler(func=lambda call: call.data.startswith('назначить_'))
def assign_driver(call):
    try:
        _, ticket_id, driver_id = call.data.split('_')
        ticket_id = int(ticket_id)
        driver_id = int(driver_id)

        # Назначаем в базе
        cursor.execute("UPDATE tickets SET driver_id = ? WHERE id = ?", (driver_id, ticket_id))
        conn.commit()

        # Получим Telegram ID водителя
        cursor.execute("SELECT telegram_id FROM drivers WHERE id = ?", (driver_id,))
        row = cursor.fetchone()
        if row:
            driver_telegram_id = row[0]
            bot.send_message(call.message.chat.id, f"✅ Водитель назначен на заявку №{ticket_id}.")
            bot.send_message(driver_telegram_id, f"📌 Вам назначена заявка №{ticket_id}.")
        else:
            bot.send_message(call.message.chat.id, "❌ Ошибка: водитель не найден.")
    except Exception as e:
        bot.send_message(call.message.chat.id, f"⚠️ Ошибка при назначении: {e}")

@bot.message_handler(func=lambda m: m.text == "Мои вызовы")
def my_tickets(message):
    telegram_id = message.from_user.id

    # Проверка в базе: является ли водитель зарегистрированным
    cursor.execute("SELECT id FROM drivers WHERE telegram_id = ?", (telegram_id,))
    driver = cursor.fetchone()

    if not driver:
        bot.send_message(message.chat.id, "❗ Вы не зарегистрированы как водитель.")
        return

    driver_id = driver[0]
    cursor.execute("SELECT id FROM tickets WHERE driver_id = ? AND status != 'Завершенная'", (driver_id,))
    tickets = cursor.fetchall()

    if not tickets:
        bot.send_message(message.chat.id, "У вас пока нет назначенных заявок.")
        return

    markup = InlineKeyboardMarkup()
    for tid, in tickets:
        markup.add(InlineKeyboardButton(f"Заявка №{tid}", callback_data=f"моя_заявка_{tid}"))
    bot.send_message(message.chat.id, "📋 Ваши заявки:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('моя_заявка_'))
def show_my_ticket(call):
    ticket_id = int(call.data.split('_')[-1])
    driver_telegram_id = call.from_user.id

    # ← вот это должно быть единственным SELECT
    cursor.execute("SELECT data, status, driver_status, accepted_by FROM tickets WHERE id = ?", (ticket_id,))
    result = cursor.fetchone()

    if not result:
        bot.send_message(call.message.chat.id, "❌ Заявка не найдена.")
        return

    # ← обязательно добавь accepted_by
    raw_data, status, driver_status, accepted_by = result
    data = ast.literal_eval(raw_data)

    # Текст заявки
    text = (
        f"📄 Заявка №{ticket_id} (статус: {status})\n\n"
        f"ФИО: {data.get('ФИО', '-')}\n"
        f"Должность: {data.get('Должность', '-')}\n"
        f"Телефон: {data.get('Телефон', '-')}\n"
        f"Куда и цель: {data.get('Куда и цель', '-')}\n"
        f"Откуда: {data.get('Откуда', '-')}\n"
        f"Время: {data.get('Время', '-')}\n"
        f"Грузовая: {data.get('Грузовая', '-')}\n"
        f"Статус водителя: {driver_status or 'назначена'}"
    )

    # Кнопки
    markup = InlineKeyboardMarkup()
    if driver_status == 'принята' and accepted_by == driver_telegram_id:
        markup.add(InlineKeyboardButton("✅ Завершить", callback_data=f"завершить_{ticket_id}"))
    if driver_status is None or driver_status == 'назначена':
        markup.add(InlineKeyboardButton("✅ Принять", callback_data=f"принять_{ticket_id}"))
    markup.add(InlineKeyboardButton("❌ Отказаться", callback_data=f"отказаться_{ticket_id}"))


    # Отправка одним сообщением
    bot.send_message(call.message.chat.id, text + "\n\nВыберите действие:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('принять_'))
def accept_ticket(call):
    ticket_id = int(call.data.split('_')[-1])
    driver_telegram_id = call.from_user.id

    # Обновим статус заявки
    cursor.execute("UPDATE tickets SET driver_status = 'принята', accepted_by = ?, status = 'Активная' WHERE id = ?",
                   (driver_telegram_id, ticket_id))
    conn.commit()

    # Подтверждение
    bot.send_message(call.message.chat.id, f"✅ Вы приняли заявку №{ticket_id}")

    driver_id = call.from_user.id
    cursor.execute("SELECT full_name FROM drivers WHERE telegram_id = ?", (driver_id,))
    driver = cursor.fetchone()
    driver_name = driver[0] if driver else "Неизвестный водитель"

    for admin_id in ROLES['main_driver']:
        bot.send_message(admin_id, f"✅ {driver_name} принял заявку №{ticket_id}")

    # Получаем список машин
    cursor.execute("SELECT id, license_plate, description FROM vehicles")
    vehicles = cursor.fetchall()

    if not vehicles:
        bot.send_message(call.message.chat.id, "❗ Нет доступных машин.")
        return

    # Кнопки выбора машины
    markup = InlineKeyboardMarkup()
    for vid, plate, desc in vehicles:
        text = f"{plate} | {desc}"
        markup.add(InlineKeyboardButton(text, callback_data=f"машина_{ticket_id}_{vid}"))

    bot.send_message(call.message.chat.id, "🚗 Выберите машину для этой заявки:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('машина_'))
def assign_vehicle(call):
    try:
        _, ticket_id, vehicle_id = call.data.split('_')
        ticket_id = int(ticket_id)
        vehicle_id = int(vehicle_id)

        # Обновим заявку
        cursor.execute("UPDATE tickets SET vehicle_id = ? WHERE id = ?", (vehicle_id, ticket_id))
        conn.commit()

        # Получим info о машине
        cursor.execute("SELECT license_plate, description FROM vehicles WHERE id = ?", (vehicle_id,))
        vehicle = cursor.fetchone()
        if not vehicle:
            bot.send_message(call.message.chat.id, "❗ Ошибка: машина не найдена.")
            return
        plate, desc = vehicle

        # Получим user_id и driver_id из заявки
        cursor.execute("SELECT user_id, driver_id FROM tickets WHERE id = ?", (ticket_id,))
        result = cursor.fetchone()
        if not result:
            bot.send_message(call.message.chat.id, "❗ Заявка не найдена.")
            return
        user_id, driver_id = result

        # Получим info о водителе
        cursor.execute("SELECT full_name, phone FROM drivers WHERE id = ?", (driver_id,))
        driver = cursor.fetchone()
        if not driver:
            bot.send_message(call.message.chat.id, "❗ Водитель не найден.")
            return
        full_name, phone = driver

        # Отправим водителю подтверждение
        bot.send_message(call.message.chat.id, f"🚘 Машина назначена: {plate} | {desc}")

        # Уведомим заказчика
        bot.send_message(
            user_id,
            f"✅ Ваша заявка принята.\n"
            f"Вас заберет {full_name} на {desc} {plate}.\n"
            f"Контактные данные водителя: {phone}"
        )

    except Exception as e:
        bot.send_message(call.message.chat.id, f"⚠️ Ошибка при назначении машины: {e}")

@bot.callback_query_handler(func=lambda call: call.data.startswith('завершить_'))
def finish_ticket(call):
    ticket_id = int(call.data.split('_')[-1])
    driver_id = call.from_user.id

    # Проверим, что именно он принял заявку
    cursor.execute("SELECT accepted_by FROM tickets WHERE id = ?", (ticket_id,))
    result = cursor.fetchone()
    if not result or result[0] != driver_id:
        bot.send_message(call.message.chat.id, "❌ Только принявший водитель может завершить эту заявку.")
        return

    # Всё в порядке — завершаем
    cursor.execute("UPDATE tickets SET driver_status = 'завершена', status = 'Завершенная' WHERE id = ?", (ticket_id,))
    conn.commit()

    driver_id = call.from_user.id
    cursor.execute("SELECT full_name FROM drivers WHERE telegram_id = ?", (driver_id,))
    driver = cursor.fetchone()
    driver_name = driver[0] if driver else "Неизвестный водитель"

    for admin_id in ROLES['main_driver']:
        bot.send_message(admin_id, f"🏁 {driver_name} завершил заявку №{ticket_id}")

@bot.callback_query_handler(func=lambda call: call.data.startswith('отказаться_'))
def decline_ticket(call):
    ticket_id = int(call.data.split('_')[-1])
    driver_id = call.from_user.id

    cursor.execute("""
        UPDATE tickets 
        SET driver_id = NULL, driver_status = NULL, accepted_by = NULL
        WHERE id = ?
    """, (ticket_id,))
    conn.commit()

    bot.send_message(call.message.chat.id, f"❌ Вы отказались от заявки №{ticket_id}")
    driver_id = call.from_user.id
    cursor.execute("SELECT full_name FROM drivers WHERE telegram_id = ?", (driver_id,))
    driver = cursor.fetchone()
    driver_name = driver[0] if driver else "Неизвестный водитель"

    for admin_id in ROLES['main_driver']:
        bot.send_message(admin_id, f"⚠️ {driver_name} отказался от заявки №{ticket_id}")

@bot.message_handler(commands=['finish'])
def finish_ticket_by_admin(message):
    user_id = message.from_user.id

    # Проверка, что это админ
    if user_id not in ROLES['main_driver']:
        bot.send_message(message.chat.id, "❌ У вас нет прав использовать эту команду.")
        return

    # Извлекаем номер заявки из команды
    parts = message.text.strip().split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "❗ Использование: /finish <номер_заявки>")
        return

    ticket_id = int(parts[1])

    # Проверим, существует ли заявка
    cursor.execute("SELECT id, status FROM tickets WHERE id = ?", (ticket_id,))
    result = cursor.fetchone()
    if not result:
        bot.send_message(message.chat.id, f"❌ Заявка №{ticket_id} не найдена.")
        return

    # Обновим статус заявки
    cursor.execute("""
        UPDATE tickets 
        SET status = 'Завершенные', driver_status = NULL, driver_id = NULL, vehicle_id = NULL 
        WHERE id = ?
    """, (ticket_id,))
    conn.commit()

    bot.send_message(message.chat.id, f"✅ Заявка №{ticket_id} успешно завершена.")

#@bot.message_handler(commands=['clear_tickets'])
#def clear_tickets(message):
#    if message.from_user.id in ROLES['main_driver']:
#        cursor.execute("DELETE FROM tickets")
#        cursor.execute("DELETE FROM sqlite_sequence WHERE name='tickets'")
#        conn.commit()
#        bot.send_message(message.chat.id, "✅ Все заявки удалены.")
#    else:
#        bot.send_message(message.chat.id, "❌ У вас нет прав.")

@bot.message_handler(func=lambda m: m.text == "Мои заявки")
def user_my_tickets(message):
    telegram_id = message.from_user.id

    # Проверка: не водитель ли
    cursor.execute("SELECT 1 FROM drivers WHERE telegram_id = ?", (telegram_id,))
    if cursor.fetchone():
        return  # водитель уже обрабатывается другим хендлером

    # Получим все заявки пользователя
    cursor.execute("SELECT id, data, status, driver_id, vehicle_id, driver_status FROM tickets WHERE user_id = ? AND status != 'Завершенные'", (telegram_id,))
    rows = cursor.fetchall()

    if not rows:
        bot.send_message(message.chat.id, "У вас нет созданных заявок.")
        return

    for tid, raw_data, status, driver_id, vehicle_id, driver_status in rows:
        data = ast.literal_eval(raw_data)

        # Базовый текст заявки
        text = (
            f"📄 Заявка №{tid} \n\n"
            f"ФИО: {data.get('ФИО', '-')}\n"
            f"Должность: {data.get('Должность', '-')}\n"
            f"Телефон: {data.get('Телефон', '-')}\n"
            f"Куда и цель: {data.get('Куда и цель', '-')}\n"
            f"Откуда: {data.get('Откуда', '-')}\n"
            f"Время: {data.get('Время', '-')}\n"
            f"Грузовая: {data.get('Грузовая', '-')}\n"
        )

        # Добавим информацию по водителю, если заявка принята
        if driver_id and driver_status == 'принята':
            # Получаем водителя
            cursor.execute("SELECT full_name, phone FROM drivers WHERE id = ?", (driver_id,))
            driver = cursor.fetchone()
            driver_info = f"{driver[0]} (тел: {driver[1]})" if driver else "неизвестно"

            # Получаем машину
            cursor.execute("SELECT license_plate, description FROM vehicles WHERE id = ?", (vehicle_id,))
            vehicle = cursor.fetchone()
            vehicle_info = f"{vehicle[1]} {vehicle[0]}" if vehicle else "неизвестно"

            text += f"\n🚘 Заявка принята.\nВас повезет: {driver_info}\nМашина: {vehicle_info}"
        else:
            text += "\n⏳ Заявка *не принята*"  # Не назначена

        bot.send_message(message.chat.id, text, parse_mode="Markdown")

from telebot.types import ReplyKeyboardMarkup, KeyboardButton

@bot.message_handler(commands=['getphone'])
def ask_phone(message):
    markup = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    button = KeyboardButton("📱 Отправить номер телефона", request_contact=True)
    markup.add(button)

    bot.send_message(
        message.chat.id,
        "Пожалуйста, нажмите кнопку ниже, чтобы отправить ваш номер телефона:",
        reply_markup=markup)

bot.infinity_polling()



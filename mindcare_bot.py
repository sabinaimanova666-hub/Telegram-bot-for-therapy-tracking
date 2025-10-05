import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
import sqlite3
import datetime
import matplotlib.pyplot as plt
import io
import asyncio
import pytz
import csv
from datetime import timedelta

# 🔐 ТОКЕН БОТА
BOT_TOKEN = "8307564191:AAFSfC7UhmlTSoWRcSoJRJhm2RwHa_KtiDg"

print("🤖 Запускаю бота...")

# Настройка базы данных
def init_db():
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            registered_date TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS medications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            name TEXT,
            dosage_mg INTEGER,
            time TEXT,
            duration_days INTEGER,
            start_date TEXT
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS medication_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            medication_id INTEGER,
            taken_date TEXT,
            taken_time TEXT,
            status TEXT DEFAULT 'taken'
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sleep_mood_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            date TEXT,
            sleep_hours REAL,
            mood_score INTEGER,
            notes TEXT,
            last_updated TEXT
        )
    ''')
    
    conn.commit()
    conn.close()

# Функция для показа главного меню
async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("💊 Добавить лекарство", callback_data="add_med")],
        [InlineKeyboardButton("📋 Мои лекарства", callback_data="list_meds")],
        [InlineKeyboardButton("😴 Записать сон", callback_data="log_sleep")],
        [InlineKeyboardButton("😊 Записать настроение", callback_data="log_mood")],
        [InlineKeyboardButton("📊 Посмотреть прогресс", callback_data="progress")],
        [InlineKeyboardButton("📤 Выгрузить статистику", callback_data="export_data")],
        [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
        [InlineKeyboardButton("📓 Дневник эмоций", url="https://t.me/MyEmoDiary_bot")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if update.callback_query:
        await update.callback_query.message.reply_text(
            "Главное меню:",
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(
            "Главное меню:",
            reply_markup=reply_markup
        )

# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username
    full_name = update.effective_user.full_name
    
    # Регистрация пользователя
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username, full_name, registered_date) VALUES (?, ?, ?, ?)',
                  (user_id, username, full_name, datetime.datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    await show_main_menu(update, context)

# Добавление лекарства
async def add_medication(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    await query.message.reply_text(
        "💊 *Добавление лекарства*\n\n"
        "Введи данные в формате:\n"
        "`Название | дозировка в мг | время (ЧЧ:ММ) | продолжительность в днях`\n\n"
        "*Пример:*\n"
        "`Сертралин | 50 | 09:00 | 30`\n"
        "`Мелатонин | 3 | 22:00 | 14`\n\n"
        "Или нажми /menu чтобы вернуться в меню",
        parse_mode='Markdown'
    )
    
    context.user_data['waiting_for'] = 'medication'

# Обработка ввода лекарства
async def handle_medication_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('waiting_for') == 'medication':
        try:
            data = update.message.text.split('|')
            if len(data) != 4:
                raise ValueError
                
            name = data[0].strip()
            dosage = int(data[1].strip())
            time_str = data[2].strip()
            duration = int(data[3].strip())
            
            # Проверка времени
            datetime.datetime.strptime(time_str, '%H:%M')
            
            user_id = update.effective_user.id
            conn = sqlite3.connect('mindcare.db')
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO medications (user_id, name, dosage_mg, time, duration_days, start_date)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (user_id, name, dosage, time_str, duration, datetime.datetime.now().isoformat()))
            
            med_id = cursor.lastrowid
            conn.commit()
            conn.close()
            
            # Создаем напоминание
            await schedule_medication_reminder(context, user_id, med_id, name, time_str, dosage)
            
            keyboard = [
                [InlineKeyboardButton("📋 Мои лекарства", callback_data="list_meds")],
                [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await update.message.reply_text(
                f"✅ *{name}* добавлено!\n"
                f"Дозировка: {dosage} мг\n"
                f"Время приема: {time_str}\n"
                f"Курс: {duration} дней\n\n"
                f"Я буду напоминать тебе каждый день в {time_str}",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            
            context.user_data['waiting_for'] = None
            
        except Exception as e:
            await update.message.reply_text(
                "❌ Неправильный формат. Попробуй еще раз:\n\n"
                "`Название | дозировка в мг | время (ЧЧ:ММ) | продолжительность в днях`\n\n"
                "Или нажми /menu чтобы вернуться в меню",
                parse_mode='Markdown'
            )

# Напоминание о лекарствах
async def schedule_medication_reminder(context: ContextTypes.DEFAULT_TYPE, user_id: int, med_id: int, name: str, time_str: str, dosage: int):
    """Создает ежедневное напоминание о приеме лекарства"""
    try:
        hour, minute = map(int, time_str.split(':'))
        
        # Используем московский часовой пояс (UTC+3)
        moscow_tz = pytz.timezone('Europe/Moscow')
        
        # Создаем время с учетом часового пояса
        reminder_time = datetime.time(hour=hour, minute=minute, tzinfo=moscow_tz)
        
        # Создаем задание на каждый день
        job_name = f"med_reminder_{user_id}_{med_id}"
        
        # Удаляем старое задание если есть
        if context.job_queue:
            current_jobs = context.job_queue.get_jobs_by_name(job_name)
            for job in current_jobs:
                job.schedule_removal()
            
            # Создаем новое задание
            context.job_queue.run_daily(
                callback=send_medication_reminder,
                time=reminder_time,
                data={'user_id': user_id, 'name': name, 'dosage': dosage, 'med_id': med_id},
                name=job_name
            )
            print(f"✅ Напоминание создано: {name} в {time_str} для пользователя {user_id}")
        else:
            print("❌ JobQueue не доступен")
            
    except Exception as e:
        print(f"❌ Ошибка создания напоминания: {e}")

async def send_medication_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Отправляет напоминание о приеме лекарства"""
    job = context.job
    user_id = job.data['user_id']
    name = job.data['name']
    dosage = job.data['dosage']
    med_id = job.data['med_id']
    
    keyboard = [
        [InlineKeyboardButton("✅ Принял(а)", callback_data=f"taken_{med_id}")],
        [InlineKeyboardButton("⏰ Напомнить через 15 мин", callback_data=f"remind_later_{med_id}")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"💊 *Время принять {name}*\n\nДозировка: {dosage} мг\n\nПодтверди прием:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )
        print(f"📨 Напоминание отправлено пользователю {user_id} в {datetime.datetime.now()}")
    except Exception as e:
        print(f"❌ Не удалось отправить напоминание пользователю {user_id}: {e}")

# Обработка кнопки "Напомнить через 15 минут"
async def handle_remind_later(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Получаем ID лекарства из callback_data
    med_id = int(query.data.split('_')[2])
    user_id = update.effective_user.id
    
    # Находим лекарство в базе данных
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    cursor.execute('SELECT name, dosage_mg FROM medications WHERE id = ? AND user_id = ?', (med_id, user_id))
    medication = cursor.fetchone()
    conn.close()
    
    if medication:
        name, dosage = medication
        
        # Создаем одноразовое напоминание через 15 минут
        job_name = f"remind_later_{user_id}_{med_id}_{datetime.datetime.now().timestamp()}"
        
        context.job_queue.run_once(
            callback=send_medication_reminder,
            when=900,  # 15 минут в секундах
            data={'user_id': user_id, 'name': name, 'dosage': dosage, 'med_id': med_id},
            name=job_name
        )
        
        await query.edit_message_text(
            f"✅ Хорошо! Напомню о приеме *{name}* через 15 минут ⏰",
            parse_mode='Markdown'
        )
        print(f"⏰ Отложенное напоминание создано для {name} пользователя {user_id}")
    else:
        await query.edit_message_text("❌ Лекарство не найдено")

# Подтверждение приема лекарства
async def confirm_medication_taken(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data.startswith('taken_'):
        med_id = int(query.data.split('_')[1])
        user_id = update.effective_user.id
        
        conn = sqlite3.connect('mindcare.db')
        cursor = conn.cursor()
        
        # Находим название лекарства
        cursor.execute('SELECT name FROM medications WHERE id = ? AND user_id = ?', (med_id, user_id))
        result = cursor.fetchone()
        
        if result:
            medication_name = result[0]
            
            # Логируем прием
            cursor.execute('''
                INSERT INTO medication_log (user_id, medication_id, taken_date, taken_time)
                VALUES (?, ?, date('now'), time('now'))
            ''', (user_id, med_id))
            
            conn.commit()
            conn.close()
            
            await query.edit_message_text(f"✅ *{medication_name}* принято! Отличная работа! 💪", parse_mode='Markdown')
        else:
            conn.close()
            await query.edit_message_text("❌ Лекарство не найдено")

# Восстановление напоминаний при запуске бота
async def restore_reminders(application):
    """Восстанавливает все напоминания при запуске бота"""
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    cursor.execute('SELECT id, user_id, name, dosage_mg, time FROM medications')
    medications = cursor.fetchall()
    conn.close()
    
    for med in medications:
        med_id, user_id, name, dosage, time_str = med
        await schedule_medication_reminder(application, user_id, med_id, name, time_str, dosage)
    
    print(f"✅ Восстановлено напоминаний для {len(medications)} записей лекарств")

# Запись сна с проверкой на существующую запись за сегодня
async def log_sleep(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    
    # Проверяем, есть ли уже запись сна за сегодня
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    cursor.execute('SELECT sleep_hours FROM sleep_mood_log WHERE user_id = ? AND date = ?', (user_id, today))
    existing_sleep = cursor.fetchone()
    conn.close()
    
    if existing_sleep and existing_sleep[0] is not None:
        keyboard = [
            [InlineKeyboardButton("🔄 Обновить запись сна", callback_data="update_sleep")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.message.reply_text(
            f"😴 Вы уже записывали сон сегодня: {existing_sleep[0]} часов\n\n"
            "Хотите обновить запись?",
            reply_markup=reply_markup
        )
        return
    
    # Показываем кнопки для выбора часов сна
    keyboard = [
        [InlineKeyboardButton("0", callback_data="sleep_0"), 
         InlineKeyboardButton("1", callback_data="sleep_1"),
         InlineKeyboardButton("2", callback_data="sleep_2")],
        [InlineKeyboardButton("3", callback_data="sleep_3"),
         InlineKeyboardButton("4", callback_data="sleep_4"),
         InlineKeyboardButton("5", callback_data="sleep_5")],
        [InlineKeyboardButton("6", callback_data="sleep_6"),
         InlineKeyboardButton("7", callback_data="sleep_7"),
         InlineKeyboardButton("8", callback_data="sleep_8")],
        [InlineKeyboardButton("9", callback_data="sleep_9"),
         InlineKeyboardButton("10", callback_data="sleep_10"),
         InlineKeyboardButton(">10", callback_data="sleep_11")],
        [InlineKeyboardButton("Не спал более 24 часов", callback_data="sleep_0")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.message.reply_text(
        "😴 *Сколько часов ты спал прошлой ночью?*\n\n"
        "Выбери количество часов сна:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Обновление записи сна
async def update_sleep(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Показываем кнопки для выбора часов сна
    keyboard = [
        [InlineKeyboardButton("0", callback_data="sleep_0"), 
         InlineKeyboardButton("1", callback_data="sleep_1"),
         InlineKeyboardButton("2", callback_data="sleep_2")],
        [InlineKeyboardButton("3", callback_data="sleep_3"),
         InlineKeyboardButton("4", callback_data="sleep_4"),
         InlineKeyboardButton("5", callback_data="sleep_5")],
        [InlineKeyboardButton("6", callback_data="sleep_6"),
         InlineKeyboardButton("7", callback_data="sleep_7"),
         InlineKeyboardButton("8", callback_data="sleep_8")],
        [InlineKeyboardButton("9", callback_data="sleep_9"),
         InlineKeyboardButton("10", callback_data="sleep_10"),
         InlineKeyboardButton(">10", callback_data="sleep_11")],
        [InlineKeyboardButton("Не спал более 24 часов", callback_data="sleep_0")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.message.reply_text(
        "😴 *Обновление записи сна*\n\n"
        "Выбери новое количество часов сна:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Обработка выбора сна
async def handle_sleep_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    sleep_hours = float(query.data.split('_')[1])
    
    # Для ">10" устанавливаем 11 часов
    if sleep_hours == 11:
        sleep_hours = 11
    
    user_id = update.effective_user.id
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    now = datetime.datetime.now().isoformat()
    
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    # Проверяем, есть ли уже запись за сегодня
    cursor.execute('SELECT sleep_hours FROM sleep_mood_log WHERE user_id = ? AND date = ?', (user_id, today))
    existing_record = cursor.fetchone()
    
    if existing_record and existing_record[0] is not None:
        # Обновляем существующую запись
        cursor.execute('''
            UPDATE sleep_mood_log 
            SET sleep_hours = ?, last_updated = ?
            WHERE user_id = ? AND date = ?
        ''', (sleep_hours, now, user_id, today))
        action_text = "обновлен"
    else:
        # Создаем новую запись
        cursor.execute('''
            INSERT OR REPLACE INTO sleep_mood_log (user_id, date, sleep_hours, last_updated)
            VALUES (?, ?, ?, ?)
        ''', (user_id, today, sleep_hours, now))
        action_text = "записан"
    
    conn.commit()
    conn.close()
    
    # Обратная связь по сну
    feedback = ""
    if sleep_hours < 6:
        feedback += "💡 Сегодня ты спал меньше нормы. Постарайся выделить больше времени на сон."
    elif sleep_hours > 9:
        feedback += "💡 Длительный сон - возможно, организм восстанавливается."
    else:
        feedback += "💪 Отличная продолжительность сна!"
    
    keyboard = [
        [InlineKeyboardButton("😊 Записать настроение", callback_data="log_mood")],
        [InlineKeyboardButton("📊 Посмотреть прогресс", callback_data="progress")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    sleep_display = ">10" if sleep_hours == 11 else str(sleep_hours)
    if query.data == "sleep_0" and "Не спал" in query.message.text:
        sleep_display = "0 (не спал более 24 часов)"
    
    await query.message.reply_text(
        f"✅ Сон {action_text}!\n"
        f"💤 Сон: {sleep_display} часов\n\n"
        f"{feedback}",
        reply_markup=reply_markup
    )

# Запись настроения с проверкой на существующую запись за сегодня
async def log_mood(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    
    # Проверяем, есть ли уже запись настроения за сегодня
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    cursor.execute('SELECT mood_score FROM sleep_mood_log WHERE user_id = ? AND date = ?', (user_id, today))
    existing_mood = cursor.fetchone()
    conn.close()
    
    if existing_mood and existing_mood[0] is not None:
        mood_text = {
            1: "😢 Очень плохо",
            2: "😞 Плохо", 
            3: "😐 Нормально",
            4: "🙂 Хорошо",
            5: "😊 Отлично"
        }
        existing_mood_text = mood_text.get(existing_mood[0], f"{existing_mood[0]}/5")
        
        keyboard = [
            [InlineKeyboardButton("🔄 Обновить настроение", callback_data="update_mood")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.message.reply_text(
            f"😊 Вы уже записывали настроение сегодня: {existing_mood_text}\n\n"
            "Хотите обновить запись?",
            reply_markup=reply_markup
        )
        return
    
    keyboard = [
        [InlineKeyboardButton("😢 1 - Очень плохо", callback_data="mood_1"),
         InlineKeyboardButton("😞 2 - Плохо", callback_data="mood_2"),
         InlineKeyboardButton("😐 3 - Нормально", callback_data="mood_3")],
        [InlineKeyboardButton("🙂 4 - Хорошо", callback_data="mood_4"),
         InlineKeyboardButton("😊 5 - Отлично", callback_data="mood_5")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.message.reply_text(
        "😊 *Оцени свое настроение за сегодня:*\n\n"
        "1 - Очень плохо\n"
        "2 - Плохо\n" 
        "3 - Нормально\n"
        "4 - Хорошо\n"
        "5 - Отлично",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Обновление записи настроения
async def update_mood(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [InlineKeyboardButton("😢 1 - Очень плохо", callback_data="mood_1"),
         InlineKeyboardButton("😞 2 - Плохо", callback_data="mood_2"),
         InlineKeyboardButton("😐 3 - Нормально", callback_data="mood_3")],
        [InlineKeyboardButton("🙂 4 - Хорошо", callback_data="mood_4"),
         InlineKeyboardButton("😊 5 - Отлично", callback_data="mood_5")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.message.reply_text(
        "😊 *Обновление настроения*\n\n"
        "Выбери новую оценку настроения:",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

# Обработка выбора настроения
async def handle_mood_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    mood_score = int(query.data.split('_')[1])
    
    user_id = update.effective_user.id
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    now = datetime.datetime.now().isoformat()
    
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    # Проверяем, есть ли уже запись за сегодня
    cursor.execute('SELECT mood_score FROM sleep_mood_log WHERE user_id = ? AND date = ?', (user_id, today))
    existing_record = cursor.fetchone()
    
    if existing_record and existing_record[0] is not None:
        # Обновляем существующую запись
        cursor.execute('''
            UPDATE sleep_mood_log 
            SET mood_score = ?, last_updated = ?
            WHERE user_id = ? AND date = ?
        ''', (mood_score, now, user_id, today))
        action_text = "обновлено"
    else:
        # Создаем новую запись
        cursor.execute('''
            INSERT OR REPLACE INTO sleep_mood_log (user_id, date, mood_score, last_updated)
            VALUES (?, ?, ?, ?)
        ''', (user_id, today, mood_score, now))
        action_text = "записано"
    
    conn.commit()
    conn.close()
    
    # Анализ и обратная связь
    feedback = ""
    if mood_score <= 2:
        feedback += "\n\n⚠️ Если ты чувствуешь ухудшение состояния, обратитесь к КПТ-психологу Сабине Имановой 💛"
        feedback += "\n\nНажми кнопку '👩‍⚕️ Требуется психолог' в главном меню для связи"
    elif mood_score >= 4:
        feedback += "\n\nРад, что у тебя хороший день! 🌟"
    
    keyboard = [
        [InlineKeyboardButton("😴 Записать сон", callback_data="log_sleep")],
        [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
        [InlineKeyboardButton("📊 Посмотреть прогресс", callback_data="progress")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    mood_text = {
        1: "😢 Очень плохо",
        2: "😞 Плохо", 
        3: "😐 Нормально",
        4: "🙂 Хорошо",
        5: "😊 Отлично"
    }
    
    await query.message.reply_text(
        f"✅ Настроение {action_text}!\n"
        f"😊 Настроение: {mood_text[mood_score]}\n\n"
        f"{feedback}",
        reply_markup=reply_markup
    )

# Показ прогресса за 365 дней
async def show_progress(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    # Получаем данные за последние 365 дней
    cursor.execute('''
        SELECT date, sleep_hours, mood_score 
        FROM sleep_mood_log 
        WHERE user_id = ? 
        AND date >= date('now', '-365 days')
        ORDER BY date DESC
    ''', (user_id,))
    
    data = cursor.fetchall()
    
    # Получаем статистику по лекарствам за последние 30 дней
    cursor.execute('''
        SELECT COUNT(*) FROM medication_log 
        WHERE user_id = ? AND taken_date >= date('now', '-30 days')
    ''', (user_id,))
    meds_taken = cursor.fetchone()[0]
    
    # Получаем общее количество дней с данными
    cursor.execute('''
        SELECT COUNT(DISTINCT date) FROM sleep_mood_log 
        WHERE user_id = ? AND date >= date('now', '-365 days')
        AND (sleep_hours IS NOT NULL OR mood_score IS NOT NULL)
    ''', (user_id,))
    days_with_data = cursor.fetchone()[0]
    
    conn.close()
    
    if not data or days_with_data == 0:
        keyboard = [
            [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.message.reply_text(
            "📊 Пока нет данных для построения графика. Запиши несколько дней сна и настроения!\n\n"
            "💡 Совет: Регулярное отслеживание поможет увидеть динамику и при необходимости вовремя обратиться к специалисту.",
            reply_markup=reply_markup
        )
        return
    
    # Создаем график (показываем последние 90 дней для лучшей читаемости)
    recent_data = data[:90]  # Последние 90 дней
    dates = [row[0][5:10] for row in reversed(recent_data)]  # Формат "ММ-ДД"
    sleep_hours = [row[1] if row[1] is not None else 0 for row in reversed(recent_data)]
    mood_scores = [row[2] if row[2] is not None else 3 for row in reversed(recent_data)]
    
    # Используем шрифт, который поддерживает символы
    plt.rcParams['font.family'] = 'DejaVu Sans'
    
    plt.figure(figsize=(12, 8))
    
    # График сна
    plt.subplot(2, 1, 1)
    plt.plot(dates, sleep_hours, 'o-', color='#3498db', linewidth=2, markersize=4)
    plt.axhline(y=7, color='red', linestyle='--', alpha=0.7, label='Рекомендуемый сон (7ч)')
    plt.ylabel('Часы сна')
    plt.title(f'Прогресс за {days_with_data} дней (показаны последние 90 дней)')
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.xticks(rotation=45)
    
    # График настроения
    plt.subplot(2, 1, 2)
    plt.plot(dates, mood_scores, 'o-', color='#e74c3c', linewidth=2, markersize=4)
    plt.ylabel('Настроение (1-5)')
    plt.xlabel('Дата')
    plt.ylim(0.5, 5.5)
    plt.grid(True, alpha=0.3)
    plt.xticks(rotation=45)
    
    plt.tight_layout()
    
    # Сохраняем в буфер
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    buf.seek(0)
    plt.close()
    
    # Статистика за весь период (365 дней)
    all_sleep_hours = [row[1] for row in data if row[1] is not None]
    all_mood_scores = [row[2] for row in data if row[2] is not None]
    
    avg_sleep = sum(all_sleep_hours) / len(all_sleep_hours) if all_sleep_hours else 0
    avg_mood = sum(all_mood_scores) / len(all_mood_scores) if all_mood_scores else 0
    
    # Проверяем на ухудшение состояния
    warning = ""
    if avg_mood <= 2.5 and all_mood_scores:
        warning = "\n\n⚠️ Заметно ухудшение состояния. Рекомендуется обратиться к КПТ-психологу"
    
    keyboard = [
        [InlineKeyboardButton("📤 Выгрузить полную статистику", callback_data="export_data")],
        [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
        [InlineKeyboardButton("📓 Дневник эмоций", url="https://t.me/MyEmoDiary_bot")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await context.bot.send_photo(
        chat_id=query.message.chat_id,
        photo=buf,
        caption=f"📈 Статистика за {days_with_data} дней (из 365):\n\n"
               f"💤 Средний сон: {avg_sleep:.1f} ч/день\n"
               f"😊 Среднее настроение: {avg_mood:.1f}/5\n"
               f"💊 Принято лекарств: {meds_taken} за 30 дней\n\n"
               f"Тренды:\n"
               f"{'📈 Улучшение' if avg_mood > 3 else '📉 Нужна работа'} по настроению\n"
               f"{'✅ Достаточно сна' if avg_sleep >= 7 else '⚠️ Нужно больше спать'}"
               f"{warning}",
        reply_markup=reply_markup
    )

# Выгрузка статистики в CSV
async def export_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    # Получаем данные за последние 365 дней
    cursor.execute('''
        SELECT date, sleep_hours, mood_score 
        FROM sleep_mood_log 
        WHERE user_id = ? 
        AND date >= date('now', '-365 days')
        ORDER BY date
    ''', (user_id,))
    
    sleep_mood_data = cursor.fetchall()
    
    # Получаем данные о лекарствах
    cursor.execute('''
        SELECT m.name, ml.taken_date
        FROM medication_log ml
        JOIN medications m ON ml.medication_id = m.id
        WHERE ml.user_id = ? 
        AND ml.taken_date >= date('now', '-365 days')
        ORDER BY ml.taken_date
    ''', (user_id,))
    
    medication_data = cursor.fetchall()
    
    # Получаем информацию о пользователе
    cursor.execute('SELECT full_name FROM users WHERE user_id = ?', (user_id,))
    user_info = cursor.fetchone()
    user_name = user_info[0] if user_info else "Пользователь"
    
    conn.close()
    
    if not sleep_mood_data:
        await query.message.reply_text("❌ Нет данных для выгрузки за последний год.")
        return
    
    # Создаем CSV файл
    output = io.StringIO()
    writer = csv.writer(output, delimiter=',', quotechar='"', quoting=csv.QUOTE_MINIMAL)
    
    # Заголовок с информацией о пользователе
    writer.writerow([f"Статистика пользователя: {user_name}"])
    writer.writerow([f"Период: последние 365 дней"])
    writer.writerow([f"Дата выгрузки: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"])
    writer.writerow([])
    
    # Заголовки таблицы
    writer.writerow(['Дата', 'Сон (часы)', 'Настроение (1-5)', 'Принятые лекарства'])
    
    # Группируем лекарства по дате
    meds_by_date = {}
    for med_name, taken_date in medication_data:
        if taken_date not in meds_by_date:
            meds_by_date[taken_date] = []
        meds_by_date[taken_date].append(med_name)
    
    # Заполняем данные
    for date, sleep, mood in sleep_mood_data:
        meds = ", ".join(meds_by_date.get(date, []))
        writer.writerow([
            date,
            sleep if sleep is not None else "",
            mood if mood is not None else "",
            meds
        ])
    
    # Добавляем статистику
    writer.writerow([])
    writer.writerow(['Сводная статистика:'])
    
    # Рассчитываем статистику
    sleep_data = [row[1] for row in sleep_mood_data if row[1] is not None]
    mood_data = [row[2] for row in sleep_mood_data if row[2] is not None]
    
    if sleep_data:
        avg_sleep = sum(sleep_data) / len(sleep_data)
        min_sleep = min(sleep_data)
        max_sleep = max(sleep_data)
        writer.writerow([f"Средний сон: {avg_sleep:.1f} часов"])
        writer.writerow([f"Минимальный сон: {min_sleep} часов"])
        writer.writerow([f"Максимальный сон: {max_sleep} часов"])
    
    if mood_data:
        avg_mood = sum(mood_data) / len(mood_data)
        min_mood = min(mood_data)
        max_mood = max(mood_data)
        writer.writerow([f"Среднее настроение: {avg_mood:.1f}/5"])
        writer.writerow([f"Минимальное настроение: {min_mood}/5"])
        writer.writerow([f"Максимальное настроение: {max_mood}/5"])
    
    writer.writerow([f"Всего записей: {len(sleep_mood_data)}"])
    writer.writerow([f"Дней с принятыми лекарствами: {len(meds_by_date)}"])
    
    # Преобразуем в bytes и отправляем
    csv_data = output.getvalue().encode('utf-8')
    output.close()
    
    # Создаем файл для отправки
    bio = io.BytesIO(csv_data)
    bio.name = f'mindcare_statistics_{datetime.datetime.now().strftime("%Y%m%d")}.csv'
    
    keyboard = [[InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await context.bot.send_document(
        chat_id=query.message.chat_id,
        document=bio,
        caption=f"📊 Ваша статистика за 365 дней\n\n"
               f"Файл содержит все данные о сне, настроении и приеме лекарств.\n"
               f"Вы можете отправить этот файл вашему психотерапевту для анализа.",
        reply_markup=reply_markup
    )

# Список лекарств пользователя
async def list_medications(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT id, name, dosage_mg, time, duration_days, start_date
        FROM medications 
        WHERE user_id = ?
    ''', (user_id,))
    
    medications = cursor.fetchall()
    conn.close()
    
    if not medications:
        keyboard = [
            [InlineKeyboardButton("💊 Добавить лекарство", callback_data="add_med")],
            [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.message.reply_text(
            "💊 У тебя пока нет добавленных лекарств.\n\n"
            "💡 Важно: Если ты принимаешь лекарства по назначению врача, "
            "регулярный прием очень важен для результата.",
            reply_markup=reply_markup
        )
        return
    
    text = "💊 Твои лекарства:\n\n"
    for med in medications:
        med_id, name, dosage, time, duration, start_date = med
        text += f"• {name} - {dosage} мг\n"
        text += f"  ⏰ {time}, курс: {duration} дней\n\n"
    
    # Создаем кнопки для удаления каждого лекарства
    keyboard = []
    for med in medications:
        med_id, name, dosage, time, duration, start_date = med
        keyboard.append([InlineKeyboardButton(f"❌ Удалить {name}", callback_data=f"delete_med_{med_id}")])
    
    keyboard.extend([
        [InlineKeyboardButton("➕ Добавить еще", callback_data="add_med")],
        [InlineKeyboardButton("👩‍⚕️ Требуется психолог", url="https://t.me/PSImanova")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
    ])
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.message.reply_text(text, reply_markup=reply_markup)

# Удаление лекарства
async def delete_medication(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    med_id = int(query.data.split('_')[2])
    user_id = update.effective_user.id
    
    conn = sqlite3.connect('mindcare.db')
    cursor = conn.cursor()
    
    # Получаем название лекарства перед удалением
    cursor.execute('SELECT name FROM medications WHERE id = ? AND user_id = ?', (med_id, user_id))
    result = cursor.fetchone()
    
    if result:
        med_name = result[0]
        # Удаляем лекарство
        cursor.execute('DELETE FROM medications WHERE id = ? AND user_id = ?', (med_id, user_id))
        
        # Удаляем напоминание
        job_name = f"med_reminder_{user_id}_{med_id}"
        if context.job_queue:
            current_jobs = context.job_queue.get_jobs_by_name(job_name)
            for job in current_jobs:
                job.schedule_removal()
        
        conn.commit()
        
        keyboard = [
            [InlineKeyboardButton("📋 Мои лекарства", callback_data="list_meds")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="main_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.message.reply_text(
            f"✅ Лекарство '{med_name}' удалено!",
            reply_markup=reply_markup
        )
    else:
        await query.message.reply_text("❌ Лекарство не найдено.")
    
    conn.close()

# Основная функция
def main():
    # Инициализация базы данных
    init_db()
    
    print(f"✅ Токен загружен: {BOT_TOKEN[:10]}...")
    
    # Создание приложения с JobQueue
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Обработчики команд
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("menu", show_main_menu))
    
    # Обработчики callback
    application.add_handler(CallbackQueryHandler(show_main_menu, pattern="^main_menu$"))
    application.add_handler(CallbackQueryHandler(add_medication, pattern="^add_med$"))
    application.add_handler(CallbackQueryHandler(log_sleep, pattern="^log_sleep$"))
    application.add_handler(CallbackQueryHandler(log_mood, pattern="^log_mood$"))
    application.add_handler(CallbackQueryHandler(update_sleep, pattern="^update_sleep$"))
    application.add_handler(CallbackQueryHandler(update_mood, pattern="^update_mood$"))
    application.add_handler(CallbackQueryHandler(show_progress, pattern="^progress$"))
    application.add_handler(CallbackQueryHandler(export_data, pattern="^export_data$"))
    application.add_handler(CallbackQueryHandler(list_medications, pattern="^list_meds$"))
    application.add_handler(CallbackQueryHandler(delete_medication, pattern="^delete_med_"))
    application.add_handler(CallbackQueryHandler(handle_sleep_choice, pattern="^sleep_"))
    application.add_handler(CallbackQueryHandler(handle_mood_choice, pattern="^mood_"))
    application.add_handler(CallbackQueryHandler(confirm_medication_taken, pattern="^taken_"))
    application.add_handler(CallbackQueryHandler(handle_remind_later, pattern="^remind_later_"))
    
    # Обработчики сообщений
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_medication_input))
    
    # Восстановление напоминаний при запуске
    application.post_init = restore_reminders
    
    print("🚀 Бот запущен! Нажмите Ctrl+C для остановки")
    application.run_polling()

if __name__ == '__main__':
    main()

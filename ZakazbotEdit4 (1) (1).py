import asyncio
import logging
import os
import requests
import json
from datetime import datetime, timedelta
from dotenv import load_dotenv
import telebot
from telebot import types
from telebot.handler_backends import State, StatesGroup
from telebot.storage import StateMemoryStorage
from telebot.custom_filters import StateFilter
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Загрузка переменных окружения
load_dotenv()

# Конфигурация
BOT_TOKEN = os.getenv("BOT_TOKEN", "8188245261:AAETrdyZt4fweTNIUdVIo-mrrFmnjT-dQdE")
CRYPTO_BOT_TOKEN = os.getenv("CRYPTO_BOT_TOKEN", "525227:AAj0OLpGTsvikJr0lFFcSZVkkq5XhJQHFM1j")
ADMIN_ID = int(os.getenv("ADMIN_ID", "5631827288"))
STARS_USERNAME = "@Leozo_HOB"  # Username для оплаты звёздами
GROUP_LINK = "https://t.me/+Yfe-NVjmoUZmOWMy"  # Ссылка на приватную группу

# Цены по сложностям (USDT и звёзды)
PRICES = {
    "easy": {"usdt": 0.2, "stars": 15},
    "medium": {"usdt": 0.4, "stars": 25},
    "hard": {"usdt": 0.5, "stars": 50},
    "group": {"stars": 250}  # Цена за вход в группу
}

# Тексты сообщений
MESSAGES = {
    "start": "👋 Добро пожаловать! Нажмите кнопку 'Заказ'",
    "order_menu": "📋 Выберите опцию:",
    "order_history": "📜 Ваши предыдущие заказы:",
    "choose_difficulty": "🎚️ Выберите уровень сложности:",
    "choose_payment_method": "💳 Выберите способ оплаты:",
    "stars_payment": f"✨ Оплата звёздами\n\nПереведите указанное количество звёзд на аккаунт {STARS_USERNAME}\n\nПосле оплаты отправьте скриншот чека",
    "request_screenshot": "📸 После оплаты отправьте скриншот чека",
    "wait_admin": "⏳ Ваш заказ принят! Ожидайте обработки.",
    "video_sent": "✅ Вам отправлено видео!",
    "group_access_granted": "✅ Доступ к группе предоставлен! Проверьте ваши сообщения.",
    "payment_canceled": "❌ Оплата отменена",
    "payment_pending": "⏳ Ожидаем оплату...",
    "group_description": "🔒 Приватная группа от автора\n\nПолучите доступ к эксклюзивному контенту, общению с автором и другим участникам за 250 звёзд!",
}

# ========== БАЗА ДАННЫХ ==========
Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, unique=True)
    username = Column(String(100))
    full_name = Column(String(200))
    has_group_access = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class Order(Base):
    __tablename__ = 'orders'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    order_type = Column(String(20))
    difficulty = Column(String(20))
    amount = Column(Float)
    stars_amount = Column(Integer)
    payment_method = Column(String(20))
    invoice_id = Column(String(100))
    screenshot_path = Column(String(500))
    video_path = Column(String(500))
    group_link_sent = Column(Boolean, default=False)
    status = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)

engine = create_engine('sqlite:///database.db')
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)

# ========== СОСТОЯНИЯ ==========
class OrderStates:
    CHOOSING_DIFFICULTY = "choosing_difficulty"
    CHOOSING_PAYMENT = "choosing_payment"
    WAITING_PAYMENT = "waiting_payment"
    WAITING_SCREENSHOT = "waiting_screenshot"
    GROUP_PAYMENT = "group_payment"

class AdminStates:
    SENDING_VIDEO = "sending_video"
    SENDING_GROUP_LINK = "sending_group_link"

state_storage = StateMemoryStorage()
bot = telebot.TeleBot(BOT_TOKEN, state_storage=state_storage)
bot.add_custom_filter(StateFilter(bot))

# ========== КЛАВИАТУРЫ ==========
def get_main_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("📦 Заказ"))
    return markup

def get_order_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("📜 Что я заказывал"))
    markup.add(types.KeyboardButton("➕ Заказать видео"))
    markup.add(types.KeyboardButton("🔒 Войти в приват от автора"))
    markup.add(types.KeyboardButton("⬅️ Назад"))
    return markup

def get_difficulty_keyboard():
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton(f"🟢 Easy (${PRICES['easy']['usdt']} | {PRICES['easy']['stars']}⭐)", callback_data="difficulty_easy"),
        types.InlineKeyboardButton(f"🟡 Medium (${PRICES['medium']['usdt']} | {PRICES['medium']['stars']}⭐)", callback_data="difficulty_medium"),
        types.InlineKeyboardButton(f"🔴 Hard (${PRICES['hard']['usdt']} | {PRICES['hard']['stars']}⭐)", callback_data="difficulty_hard")
    )
    markup.add(types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_order"))
    return markup

def get_payment_method_keyboard():
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("💵 USDT (CryptoBot)", callback_data="payment_usdt"),
        types.InlineKeyboardButton("⭐ Звёзды (Telegram)", callback_data="payment_stars")
    )
    markup.add(types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_order"))
    return markup

def get_payment_keyboard(invoice_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("💳 Оплатить", url=f"https://t.me/CryptoBot?start={invoice_id}"))
    markup.add(types.InlineKeyboardButton("✅ Проверить оплату", callback_data=f"check_{invoice_id}"))
    markup.add(types.InlineKeyboardButton("❌ Отменить заказ", callback_data="cancel_payment"))
    return markup

def get_stars_payment_keyboard():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("✅ Отправил(а) звёзды", callback_data="stars_sent"))
    markup.add(types.InlineKeyboardButton("❌ Отменить заказ", callback_data="cancel_payment"))
    return markup

def get_group_payment_keyboard():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton(f"⭐ Оплатить {PRICES['group']['stars']} звёзд", callback_data="group_payment_confirm"))
    markup.add(types.InlineKeyboardButton("❌ Отмена", callback_data="cancel_group"))
    return markup

def get_group_stars_keyboard():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("✅ Отправил(а) звёзды", callback_data="group_stars_sent"))
    markup.add(types.InlineKeyboardButton("❌ Отменить", callback_data="cancel_group_payment"))
    return markup

# ========== CRYPTOBOT API ==========
class CryptoPayment:
    @staticmethod
    def create_invoice(amount: float, description: str = "Заказ видео"):
        url = "https://pay.crypt.bot/api/createInvoice"
        headers = {
            "Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN,
            "Content-Type": "application/json"
        }
        data = {
            "asset": "USDT",
            "amount": str(amount),
            "description": description,
            "hidden_message": f"Оплата заказа на сумму {amount} USDT",
            "paid_btn_name": "callback",
            "paid_btn_url": f"https://t.me/{(BOT_TOKEN.split(':')[0])}bot",
            "allow_comments": False,
            "allow_anonymous": False,
            "expires_in": 3600
        }
        
        try:
            response = requests.post(url, headers=headers, json=data)
            result = response.json()
            if result.get("ok"):
                return result["result"]
            else:
                logging.error(f"Error creating invoice: {result}")
                return None
        except Exception as e:
            logging.error(f"Exception in create_invoice: {e}")
            return None

    @staticmethod
    def check_invoice(invoice_id: str):
        url = f"https://pay.crypt.bot/api/getInvoices"
        headers = {
            "Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN
        }
        params = {
            "invoice_ids": invoice_id
        }
        
        try:
            response = requests.get(url, headers=headers, params=params)
            result = response.json()
            if result.get("ok"):
                invoices = result["result"]["items"]
                if invoices:
                    return invoices[0]
            return None
        except Exception as e:
            logging.error(f"Exception in check_invoice: {e}")
            return None

# ========== ОБРАБОТЧИКИ ==========
@bot.message_handler(commands=['start'])
def cmd_start(message):
    db = Session()
    user = db.query(User).filter(User.user_id == message.from_user.id).first()
    if not user:
        user = User(
            user_id=message.from_user.id,
            username=message.from_user.username,
            full_name=message.from_user.full_name
        )
        db.add(user)
        db.commit()
    db.close()
    
    bot.send_message(message.chat.id, MESSAGES["start"], reply_markup=get_main_keyboard())

@bot.message_handler(func=lambda message: message.text == "📦 Заказ")
def order_menu(message):
    bot.send_message(message.chat.id, MESSAGES["order_menu"], reply_markup=get_order_keyboard())

@bot.message_handler(func=lambda message: message.text == "⬅️ Назад")
def back_to_main(message):
    bot.send_message(message.chat.id, MESSAGES["start"], reply_markup=get_main_keyboard())

@bot.message_handler(func=lambda message: message.text == "📜 Что я заказывал")
def order_history(message):
    db = Session()
    orders = db.query(Order).filter(
        Order.user_id == message.from_user.id
    ).order_by(Order.created_at.desc()).limit(10).all()
    
    user = db.query(User).filter(User.user_id == message.from_user.id).first()
    has_group_access = user.has_group_access if user else False
    
    if orders or has_group_access:
        history_text = "📜 Ваши последние заказы:\n\n"
        
        if has_group_access:
            history_text += "✅ У вас есть доступ к приватной группе\n\n"
        
        for order in orders:
            status_emoji = {
                "pending": "⏳",
                "paid": "✅",
                "sent": "📦"
            }.get(order.status, "❓")
            
            order_type = "🎥 Видео" if order.order_type == "video" else "🔒 Группа"
            
            if order.order_type == "video":
                payment_method = "USDT" if order.payment_method == "usdt" else "Звёзды"
                amount_text = f"${order.amount}" if order.payment_method == "usdt" else f"{order.stars_amount}⭐"
                difficulty_text = f"\nУровень: {order.difficulty}" if order.difficulty else ""
            else:
                payment_method = "Звёзды"
                amount_text = f"{order.stars_amount}⭐"
                difficulty_text = ""
            
            history_text += (
                f"{status_emoji} {order_type} #{order.id}\n"
                f"Способ оплаты: {payment_method}\n"
                f"Сумма: {amount_text}{difficulty_text}\n"
                f"Дата: {order.created_at.strftime('%d.%m.%Y %H:%M')}\n"
                f"Статус: {order.status}\n"
                f"{'-'*20}\n"
            )
    else:
        history_text = "📭 У вас пока нет заказов"
    
    bot.send_message(message.chat.id, history_text)
    db.close()

@bot.message_handler(func=lambda message: message.text == "➕ Заказать видео")
def order_video(message):
    current_state = bot.get_state(message.from_user.id, message.chat.id)
    if current_state == OrderStates.GROUP_PAYMENT:
        bot.delete_state(message.from_user.id, message.chat.id)
    
    bot.set_state(message.from_user.id, OrderStates.CHOOSING_DIFFICULTY, message.chat.id)
    bot.send_message(
        message.chat.id,
        MESSAGES["choose_difficulty"],
        reply_markup=get_difficulty_keyboard()
    )

@bot.message_handler(func=lambda message: message.text == "🔒 Войти в приват от автора")
def order_group_access(message):
    db = Session()
    user = db.query(User).filter(User.user_id == message.from_user.id).first()
    
    if user and user.has_group_access:
        bot.send_message(
            message.chat.id,
            "✅ У вас уже есть доступ к приватной группе! Проверьте ваши сообщения."
        )
        db.close()
        return
    
    db.close()
    
    current_state = bot.get_state(message.from_user.id, message.chat.id)
    if current_state in [OrderStates.CHOOSING_DIFFICULTY, OrderStates.CHOOSING_PAYMENT, OrderStates.WAITING_PAYMENT]:
        bot.delete_state(message.from_user.id, message.chat.id)
    
    bot.set_state(message.from_user.id, OrderStates.GROUP_PAYMENT, message.chat.id)
    
    bot.send_message(
        message.chat.id,
        f"{MESSAGES['group_description']}\n\n"
        f"💰 Стоимость: {PRICES['group']['stars']} звёзд\n\n"
        f"Для оплаты нажмите кнопку ниже:",
        reply_markup=get_group_payment_keyboard()
    )

# ========== ОБРАБОТЧИКИ CALLBACK ==========
@bot.callback_query_handler(func=lambda call: call.data == "group_payment_confirm")
def confirm_group_payment(call):
    stars_amount = PRICES['group']['stars']
    
    db = Session()
    order = Order(
        user_id=call.from_user.id,
        order_type="group",
        difficulty="private",
        stars_amount=stars_amount,
        payment_method="stars",
        status="pending"
    )
    db.add(order)
    db.commit()
    order_id = order.id
    db.close()
    
    with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
        data["order_id"] = order_id
        data["order_type"] = "group"
    
    bot.edit_message_text(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        text=f"✨ Оплата доступа к приватной группе\n\n"
             f"Количество звёзд: {stars_amount}⭐\n\n"
             f"Переведите {stars_amount} звёзд на аккаунт {STARS_USERNAME}\n\n"
             f"После оплаты нажмите кнопку '✅ Отправил(а) звёзды' и отправьте скриншот чека",
        reply_markup=get_group_stars_keyboard()
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "group_stars_sent")
def group_stars_sent(call):
    bot.send_message(
        call.message.chat.id,
        "📸 Теперь отправьте скриншот чека об оплате звёздами"
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_group")
def cancel_group(call):
    bot.send_message(call.message.chat.id, "❌ Заказ группы отменен")
    bot.delete_state(call.from_user.id, call.message.chat.id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_group_payment")
def cancel_group_payment(call):
    bot.send_message(call.message.chat.id, "❌ Оплата группы отменена")
    bot.delete_state(call.from_user.id, call.message.chat.id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("difficulty_"))
def process_difficulty(call):
    difficulty = call.data.split("_")[1]
    
    if difficulty not in PRICES:
        bot.answer_callback_query(call.id, "❌ Неверная сложность")
        return
    
    with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
        data["difficulty"] = difficulty
    
    bot.set_state(call.from_user.id, OrderStates.CHOOSING_PAYMENT, call.message.chat.id)
    bot.send_message(
        call.message.chat.id,
        MESSAGES["choose_payment_method"],
        reply_markup=get_payment_method_keyboard()
    )
    
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("payment_"))
def process_payment_method(call):
    payment_method = call.data.split("_")[1]
    
    with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
        difficulty = data["difficulty"]
    
    if payment_method == "usdt":
        amount = PRICES[difficulty]["usdt"]
        
        invoice = CryptoPayment.create_invoice(
            amount=amount,
            description=f"Заказ видео ({difficulty} уровень)"
        )
        
        if invoice:
            db = Session()
            order = Order(
                user_id=call.from_user.id,
                order_type="video",
                difficulty=difficulty,
                amount=amount,
                payment_method="usdt",
                invoice_id=invoice["invoice_id"],
                status="pending"
            )
            db.add(order)
            db.commit()
            order_id = order.id
            db.close()
            
            with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
                data["order_id"] = order_id
                data["payment_method"] = "usdt"
                data["order_type"] = "video"
                data["invoice_id"] = invoice["invoice_id"]
            
            bot.set_state(call.from_user.id, OrderStates.WAITING_PAYMENT, call.message.chat.id)
            bot.send_message(
                call.message.chat.id,
                f"💳 Счет на {amount} USDT\n"
                f"Для оплаты нажмите кнопку ниже:",
                reply_markup=get_payment_keyboard(invoice["invoice_id"])
            )
        else:
            bot.send_message(call.message.chat.id, "❌ Ошибка при создании счета")
    
    elif payment_method == "stars":
        stars_amount = PRICES[difficulty]["stars"]
        
        db = Session()
        order = Order(
            user_id=call.from_user.id,
            order_type="video",
            difficulty=difficulty,
            stars_amount=stars_amount,
            payment_method="stars",
            status="pending"
        )
        db.add(order)
        db.commit()
        order_id = order.id
        db.close()
        
        with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
            data["order_id"] = order_id
            data["payment_method"] = "stars"
            data["order_type"] = "video"
        
        bot.set_state(call.from_user.id, OrderStates.WAITING_SCREENSHOT, call.message.chat.id)
        bot.send_message(
            call.message.chat.id,
            f"✨ Оплата звёздами\n\n"
            f"Уровень: {difficulty}\n"
            f"Количество звёзд: {stars_amount}⭐\n\n"
            f"Переведите {stars_amount} звёзд на аккаунт {STARS_USERNAME}\n\n"
            f"После оплаты нажмите кнопку '✅ Отправил(а) звёзды' и отправьте скриншот чека",
            reply_markup=get_stars_payment_keyboard()
        )
    
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "stars_sent")
def stars_sent(call):
    bot.send_message(
        call.message.chat.id,
        "📸 Теперь отправьте скриншот чека об оплате звёздами"
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("check_"))
def check_payment(call):
    invoice_id = call.data.replace("check_", "")
    
    invoice = CryptoPayment.check_invoice(invoice_id)
    
    if invoice and invoice.get("status") == "paid":
        db = Session()
        order = db.query(Order).filter(Order.invoice_id == invoice_id).first()
        if order:
            order.status = "paid"
            db.commit()
            
            # Уведомляем администратора
            notify_admin(order)
            
            bot.send_message(
                call.message.chat.id,
                "✅ Оплата подтверждена! Ожидайте отправки видео."
            )
            bot.delete_state(call.from_user.id, call.message.chat.id)
    else:
        bot.answer_callback_query(call.id, "⏳ Оплата еще не поступила", show_alert=True)
    
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_order")
def cancel_order(call):
    bot.send_message(call.message.chat.id, "❌ Заказ отменен")
    bot.delete_state(call.from_user.id, call.message.chat.id)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel_payment")
def cancel_payment(call):
    bot.send_message(call.message.chat.id, "❌ Оплата отменена")
    bot.delete_state(call.from_user.id, call.message.chat.id)
    bot.answer_callback_query(call.id)

# ========== ОБРАБОТЧИК СКРИНШОТОВ ==========
@bot.message_handler(content_types=['photo'], 
                     func=lambda message: bot.get_state(message.from_user.id, message.chat.id) in 
                     [OrderStates.WAITING_SCREENSHOT, OrderStates.GROUP_PAYMENT])
def handle_screenshot(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    with bot.retrieve_data(user_id, chat_id) as data:
        order_id = data.get("order_id")
        order_type = data.get("order_type", "video")
    
    if not order_id:
        bot.send_message(chat_id, "❌ Ошибка: не найден заказ")
        bot.delete_state(user_id, chat_id)
        return
    
    # Сохраняем скриншот
    file_id = message.photo[-1].file_id
    file_info = bot.get_file(file_id)
    downloaded_file = bot.download_file(file_info.file_path)
    
    screenshot_dir = "screenshots"
    os.makedirs(screenshot_dir, exist_ok=True)
    screenshot_path = os.path.join(screenshot_dir, f"{order_id}_{user_id}.jpg")
    
    with open(screenshot_path, 'wb') as f:
        f.write(downloaded_file)
    
    # Обновляем заказ в БД
    db = Session()
    order = db.query(Order).filter(Order.id == order_id).first()
    if order:
        order.screenshot_path = screenshot_path
        order.status = "pending"
        db.commit()
        
        # Уведомляем администратора
        notify_admin(order)
    
    db.close()
    
    bot.send_message(chat_id, "✅ Скриншот получен! Ожидайте подтверждения оплаты администратором.")
    bot.delete_state(user_id, chat_id)

# ========== УВЕДОМЛЕНИЕ АДМИНИСТРАТОРА ==========
def notify_admin(order):
    """Уведомление администратора о новом заказе"""
    try:
        db = Session()
        user = db.query(User).filter(User.user_id == order.user_id).first()
        
        if order.order_type == "video":
            message_text = (
                f"🎥 НОВЫЙ ЗАКАЗ ВИДЕО\n"
                f"ID заказа: #{order.id}\n"
                f"Пользователь: @{user.username or 'нет'} ({user.full_name})\n"
                f"ID пользователя: {order.user_id}\n"
                f"Уровень: {order.difficulty}\n"
                f"Способ оплаты: {order.payment_method}\n"
                f"Сумма: {order.amount if order.payment_method == 'usdt' else order.stars_amount} {'USDT' if order.payment_method == 'usdt' else 'звёзд'}\n"
                f"Статус: {order.status}"
            )
            
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton("✅ Отправить видео", callback_data=f"send_video_{order.id}"),
                types.InlineKeyboardButton("❌ Отклонить", callback_data=f"reject_order_{order.id}")
            )
            
        else:  # group
            message_text = (
                f"🔒 НОВЫЙ ЗАКАЗ ГРУППЫ\n"
                f"ID заказа: #{order.id}\n"
                f"Пользователь: @{user.username or 'нет'} ({user.full_name})\n"
                f"ID пользователя: {order.user_id}\n"
                f"Сумма: {order.stars_amount} звёзд\n"
                f"Статус: {order.status}"
            )
            
            markup = types.InlineKeyboardMarkup()
            markup.add(
                types.InlineKeyboardButton("✅ Дать доступ к группе", callback_data=f"send_group_{order.id}"),
                types.InlineKeyboardButton("❌ Отклонить", callback_data=f"reject_order_{order.id}")
            )
        
        # Отправляем скриншот если есть
        if order.screenshot_path and os.path.exists(order.screenshot_path):
            with open(order.screenshot_path, 'rb') as photo:
                bot.send_photo(ADMIN_ID, photo, caption=message_text, reply_markup=markup)
        else:
            bot.send_message(ADMIN_ID, message_text, reply_markup=markup)
        
        db.close()
    except Exception as e:
        logging.error(f"Ошибка при уведомлении администратора: {e}")

# ========== ОБРАБОТЧИКИ АДМИНИСТРАТОРА ==========
@bot.callback_query_handler(func=lambda call: call.data.startswith("send_video_"))
def send_video_handler(call):
    order_id = int(call.data.replace("send_video_", ""))
    
    db = Session()
    order = db.query(Order).filter(Order.id == order_id).first()
    if order:
        bot.set_state(call.from_user.id, AdminStates.SENDING_VIDEO, call.message.chat.id)
        with bot.retrieve_data(call.from_user.id, call.message.chat.id) as data:
            data["order_id"] = order_id
            data["user_id"] = order.user_id
        
        bot.send_message(
            call.message.chat.id,
            f"📤 Отправьте видео для заказа #{order_id}\n"
            f"Пользователь: {order.user_id}"
        )
    
    db.close()
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("send_group_"))
def send_group_handler(call):
    order_id = int(call.data.replace("send_group_", ""))
    
    db = Session()
    order = db.query(Order).filter(Order.id == order_id).first()
    if order:
        # Обновляем статус заказа
        order.status = "sent"
        order.group_link_sent = True
        
        # Даем доступ пользователю
        user = db.query(User).filter(User.user_id == order.user_id).first()
        if user:
            user.has_group_access = True
        
        db.commit()
        
        # Отправляем ссылку пользователю
        try:
            bot.send_message(
                order.user_id,
                f"✅ Ваш доступ к приватной группе подтвержден!\n\n"
                f"Ссылка для вступления: {GROUP_LINK}\n\n"
                f"Если у вас возникли проблемы со вступлением, свяжитесь с администратором."
            )
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение пользователю: {e}")
        
        # Уведомляем администратора
        bot.send_message(
            call.message.chat.id,
            f"✅ Пользователю {order.user_id} отправлена ссылка на группу"
        )
    
    db.close()
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("reject_order_"))
def reject_order_handler(call):
    order_id = int(call.data.replace("reject_order_", ""))
    
    db = Session()
    order = db.query(Order).filter(Order.id == order_id).first()
    if order:
        order.status = "rejected"
        db.commit()
        
        # Уведомляем пользователя
        try:
            bot.send_message(
                order.user_id,
                f"❌ Ваш заказ #{order_id} был отклонен администратором.\n"
                f"Если вы считаете это ошибкой, свяжитесь с администратором."
            )
        except Exception as e:
            logging.error(f"Не удалось уведомить пользователя: {e}")
        
        bot.send_message(call.message.chat.id, f"❌ Заказ #{order_id} отклонен")
    
    db.close()
    bot.answer_callback_query(call.id)

# ========== ОБРАБОТЧИК ВИДЕО ОТ АДМИНА ==========
@bot.message_handler(content_types=['video'], 
                     func=lambda message: bot.get_state(message.from_user.id, message.chat.id) == AdminStates.SENDING_VIDEO)
def handle_admin_video(message):
    with bot.retrieve_data(message.from_user.id, message.chat.id) as data:
        order_id = data.get("order_id")
        user_id = data.get("user_id")
    
    if order_id and user_id:
        db = Session()
        order = db.query(Order).filter(Order.id == order_id).first()
        if order:
            # Обновляем заказ
            order.status = "sent"
            order.video_path = message.video.file_id
            db.commit()
            
            # Пересылаем видео пользователю
            try:
                bot.send_video(user_id, message.video.file_id, caption="✅ Ваше видео готово!")
                bot.send_message(
                    user_id,
                    f"🎥 Ваше видео по заказу #{order_id} готово!\n"
                    f"Спасибо за заказ!"
                )
            except Exception as e:
                logging.error(f"Не удалось отправить видео пользователю: {e}")
            
            bot.send_message(message.chat.id, f"✅ Видео отправлено пользователю {user_id}")
    
    bot.delete_state(message.from_user.id, message.chat.id)

# ========== ДОПОЛНИТЕЛЬНЫЕ ФУНКЦИИ ==========
@bot.message_handler(func=lambda message: True)
def handle_unknown(message):
    if message.chat.type == 'private':
        bot.send_message(
            message.chat.id,
            "🤖 Я не понимаю эту команду. Используйте кнопки меню.",
            reply_markup=get_main_keyboard()
        )

# Фоновые задачи
async def scheduled_tasks():
    while True:
        try:
            # Очистка старых скриншотов (раз в день)
            if datetime.now().hour == 3:
                cleanup_old_screenshots()
            
            # Бэкап БД (раз в день)
            if datetime.now().hour == 4 and datetime.now().minute == 0:
                backup_database()
            
            # Проверка платежей (раз в минуту)
            check_pending_payments()
            
            await asyncio.sleep(60)
        except Exception as e:
            logging.error(f"Error in scheduled_tasks: {e}")
            await asyncio.sleep(60)

def cleanup_old_screenshots():
    try:
        screenshot_dir = "screenshots"
        if os.path.exists(screenshot_dir):
            now = datetime.now()
            for filename in os.listdir(screenshot_dir):
                filepath = os.path.join(screenshot_dir, filename)
                if os.path.isfile(filepath):
                    file_age = now - datetime.fromtimestamp(os.path.getmtime(filepath))
                    if file_age.days > 7:
                        os.remove(filepath)
    except Exception as e:
        logging.error(f"Error in cleanup_old_screenshots: {e}")

def backup_database():
    try:
        if os.path.exists("database.db"):
            backup_dir = "backup"
            os.makedirs(backup_dir, exist_ok=True)
            import shutil
            shutil.copy2("database.db", f"{backup_dir}/database_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    except Exception as e:
        logging.error(f"Error in backup_database: {e}")

def check_pending_payments():
    try:
        db = Session()
        pending_orders = db.query(Order).filter(
            Order.status == "pending",
            Order.invoice_id.isnot(None),
            Order.created_at < datetime.utcnow() - timedelta(hours=1)
        ).all()
        
        for order in pending_orders:
            invoice = CryptoPayment.check_invoice(order.invoice_id)
            if invoice and invoice.get("status") in ["expired", "cancelled"]:
                order.status = "expired"
                db.commit()
                
                try:
                    bot.send_message(
                        order.user_id,
                        f"⏰ Ваш заказ #{order.id} был отменен, так как оплата не поступила в течение часа."
                    )
                except:
                    pass
                
        db.close()
    except Exception as e:
        logging.error(f"Error in check_pending_payments: {e}")

def start_scheduler():
    import threading
    def run_scheduler():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(scheduled_tasks())
    
    scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()
    logging.info("Фоновые задачи запущены")

# ========== ЗАПУСК БОТА ==========
if __name__ == "__main__":
    os.makedirs("screenshots", exist_ok=True)
    os.makedirs("backup", exist_ok=True)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('bot.log', encoding='utf-8'),
            logging.StreamHandler()
        ]
    )
    
    logging.info("Бот запускается...")
    
    try:
        start_scheduler()
        bot.infinity_polling(timeout=60, long_polling_timeout=30)
    except Exception as e:
        logging.error(f"Критическая ошибка: {e}")
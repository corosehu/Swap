import telebot
import random
import time
import string
import requests
import json
import threading
from telebot.types import ReplyKeyboardMarkup, KeyboardButton
from datetime import datetime

# Bot configuration
BOT_TOKEN = "8204035305:AAGbQa77PLuyc7q9tx0RH0ixqTfX9cbZLuw"  # Replace with your token
DEFAULT_WEBHOOK_URL = "https://discord.com/api/webhooks/1448614555445100564/COO_oW_nmVMtoD6ASmC9_ZXtwjQRn7RABmIMeYMD-bU03H925RrTELE4mU58ULeXGcf7"  # Replace
TELEGRAM_CHANNEL_ID = "-1003246243747"  # Replace with your channel ID
ADMIN_ID = 5349091019  # Replace with your Telegram user ID

# Initialize bot
bot = telebot.TeleBot(BOT_TOKEN)

# Session data
session_data = {}
requests_count = 0
errors_count = 0
rate_limit_cooldowns = {}

# Global user cache
approved_users = {}

def load_users():
    global approved_users
    try:
        with open("users.json", "r") as f:
            approved_users = json.load(f)
    except FileNotFoundError:
        approved_users = {}

def save_users(users):
    global approved_users
    approved_users = users
    with open("users.json", "w") as f:
        json.dump(users, f, indent=2)

def is_approved(user_id):
    if str(user_id) == str(ADMIN_ID):
        return True
    str_id = str(user_id)
    if str_id in approved_users:
        expiry = approved_users[str_id]
        if expiry > time.time():
            return True
    return False

# Load users on startup
load_users()

def init_session_data(chat_id):
    if chat_id not in session_data:
        session_data[chat_id] = {
            "main": None, "main_username": None, "main_validated_at": None,
            "target": None, "target_username": None, "target_validated_at": None,
            "backup": None, "backup_username": None,
            "swap_webhook": None, "bio": None, "name": None,
            "swapper_threads": 1,
            "current_menu": "main",
            "previous_menu": None,
            "login_user": None,
            "login_pass": None,
            "login_cookies": None,
            "auto_claim_thread": None,
            "auto_claim_stop_event": None,
            "claim_session": None,
            "claim_target": None
        }

def clear_session_data(chat_id, session_type):
    if session_type == "main":
        session_data[chat_id]["main"] = None
        session_data[chat_id]["main_username"] = None
        session_data[chat_id]["main_validated_at"] = None
    elif session_type == "target":
        session_data[chat_id]["target"] = None
        session_data[chat_id]["target_username"] = None
        session_data[chat_id]["target_validated_at"] = None
    elif session_type == "backup":
        session_data[chat_id]["backup"] = None
        session_data[chat_id]["backup_username"] = None
    elif session_type == "close":
        session_data[chat_id]["main"] = None
        session_data[chat_id]["main_username"] = None
        session_data[chat_id]["main_validated_at"] = None
        session_data[chat_id]["target"] = None
        session_data[chat_id]["target_username"] = None
        session_data[chat_id]["target_validated_at"] = None

def check_cooldown(chat_id):
    if chat_id in rate_limit_cooldowns:
        cooldown_until = rate_limit_cooldowns[chat_id]
        if time.time() < cooldown_until:
            bot.send_message(chat_id, "<b> - Rate limit reached. Please wait 30 minutes.</b>", parse_mode='HTML')
            return False
    return True

def set_cooldown(chat_id):
    rate_limit_cooldowns[chat_id] = time.time() + 1800  # 30-minute cooldown

def create_reply_menu(buttons, row_width=2, add_back=True):
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=row_width)
    for i in range(0, len(buttons), row_width):
        row = [KeyboardButton(text) for text in buttons[i:i + row_width]]
        markup.add(*row)
    if add_back:
        markup.add(KeyboardButton("Back"))
    return markup

def validate_session(session_id, chat_id, session_type):
    print(f"Validating session for chat_id: {chat_id}, type: {session_type}, session_id: {session_id}")
    url = "https://i.instagram.com/api/v1/accounts/current_user/"
    headers = {
        "User-Agent": "Instagram 194.0.0.36.172 Android (28/9; 440dpi; 1080x1920; Google; Pixel 3; blueline; blueline; en_US)",
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "en-US",
        "X-IG-App-ID": "567067343352427",
        "X-IG-Capabilities": "3brTvw==",
        "X-IG-Connection-Type": "WIFI",
        "Cookie": f"sessionid={session_id}; csrftoken={''.join(random.choices(string.ascii_letters + string.digits, k=32))}",
        "Host": "i.instagram.com"
    }
    back_menu = "swapper" if session_type == "backup" else "main"
    try:
        response = requests.get(url, headers=headers, timeout=10)
        print(f"Validation response: {response.status_code}, {response.text[:100]}")
        if response.status_code == 200:
            data = response.json()
            if "user" in data and "username" in data["user"]:
                return data["user"]["username"]
            else:
                bot.send_message(chat_id, "<b> - Session valid but no username found</b>", parse_mode='HTML')
        elif response.status_code == 401:
            bot.send_message(chat_id, "<b> - Invalid or expired session ID</b>", parse_mode='HTML')
        elif response.status_code == 429:
            set_cooldown(chat_id)
            bot.send_message(chat_id, "<b> - Rate limit reached. Please wait 30 minutes.</b>", parse_mode='HTML')
        else:
            bot.send_message(chat_id, f"<b> - Unexpected response: {response.status_code}</b>", parse_mode='HTML')
    except requests.exceptions.Timeout:
        bot.send_message(chat_id, "<b> - Request timed out</b>", parse_mode='HTML')
    except Exception as e:
        bot.send_message(chat_id, f"<b> - Validation error: {str(e)}</b>", parse_mode='HTML')
    time.sleep(2)
    bot.send_message(chat_id, "<b> - Failed to log in</b>", parse_mode='HTML')
    clear_session_data(chat_id, session_type)
    session_data[chat_id]["current_menu"] = back_menu
    return None

def send_discord_webhook(webhook_url, username, action, footer=None):
    if not webhook_url or not webhook_url.startswith("https://"):
        return False
    thumbnail_url = "https://cdn.discordapp.com/attachments/1358386363401244865/1367477276568191038/1c7d9a77eb7655559feab2d7c04b64a5.gif"
    title = "Swapper" if action == "Swapped" else "Swapped"
    description = f"Have A Fun.. {username}"
    color = 0xf30404 if action == "Swapped" else 0xf8f5f5
    embed = {
        "title": title,
        "description": description,
        "color": color,
        "thumbnail": {"url": thumbnail_url},
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "footer": {"text": f"By : {footer or '@Druku | @Fenvo'}"}
    }
    payload = {"embeds": [embed]}
    try:
        response = requests.post(webhook_url, json=payload, timeout=5)
        return response.status_code == 204
    except:
        return False

def send_notifications(chat_id, username, action):
    footer = session_data[chat_id]["name"] or "@Druku | @Fenvo"
    webhook_url = session_data[chat_id]["swap_webhook"] or DEFAULT_WEBHOOK_URL
    success = send_discord_webhook(webhook_url, username, action, footer)
    if not success and webhook_url != DEFAULT_WEBHOOK_URL:
        send_discord_webhook(DEFAULT_WEBHOOK_URL, username, action, footer)

def send_channel_notification(username, action):
    username_clean = username.lstrip('@')
    message = f"<b> - [#] {username} {action}.!\n - [#] [{username}](https://instagram.com/{username_clean})</b>"
    try:
        bot.send_message(TELEGRAM_CHANNEL_ID, message, parse_mode="Markdown")
    except:
        pass

def generate_random_username():
    return ''.join(random.choices(string.ascii_lowercase + string.digits, k=16))

def change_username_account1(chat_id, session_id, csrf_token, random_username):
    global requests_count, errors_count
    url = 'https://www.instagram.com/api/v1/web/accounts/edit/'
    data = {
        'first_name': session_data[chat_id].get('name', 'Default Name'),
        'email': 'default@example.com',
        'username': random_username,
        'phone_number': '+0000000000',
        'biography': session_data[chat_id].get('bio', 'Default Bio'),
        'external_url': 'https://example.com',
        'chaining_enabled': 'on'
    }
    headers = {
        'accept': '*/*',
        'accept-encoding': 'gzip, deflate, br',
        'accept-language': 'en-US,en;q=0.9',
        'content-type': 'application/x-www-form-urlencoded',
        'cookie': f'mid=YQvmcwAEAAFVrBezgjwUhwEQuv3c; csrftoken={csrf_token}; sessionid={session_id};',
        'origin': 'https://www.instagram.com',
        'referer': 'https://www.instagram.com/accounts/edit/',
        'sec-ch-ua': '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"macOS"',
        'sec-fetch-dest': 'empty',
        'sec-fetch-mode': 'cors',
        'sec-fetch-site': 'same-origin',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
        'x-asbd-id': '129477',
        'x-csrftoken': csrf_token,
        'x-ig-app-id': '936619743392459',
        'x-ig-www-claim': 'hmac.AR0EWvjix_XsqAIjAt7fjL3qLwQKCRTB8UMXTGL5j7pkgSqj',
        'x-instagram-ajax': '1014730915',
        'x-requested-with': 'XMLHttpRequest'
    }
    print(f"Changing username to {random_username} for session {session_id}")
    try:
        response = requests.post(url, headers=headers, data=data, timeout=10)
        requests_count += 1
        response_text = response.text[:500]  # Log first 500 chars
        print(f"Response: {response.status_code}, {response_text}")
        if response.status_code == 200:
            try:
                data = response.json()
                if data.get("status") == "ok":
                    return random_username
                else:
                    error_message = data.get("message", "Unknown error")
                    bot.send_message(chat_id, f"<b> - Failed to change username: {error_message}</b>", parse_mode='HTML')
                    print(f"Error in response: {data}")
                    return None
            except json.JSONDecodeError:
                bot.send_message(chat_id, "<b> - Invalid JSON response from Instagram</b>", parse_mode='HTML')
                print(f"Invalid JSON: {response_text}")
                return None
        elif response.status_code == 429:
            errors_count += 1
            set_cooldown(chat_id)
            bot.send_message(chat_id, "<b> - Rate limit reached. Please wait 30 minutes.</b>", parse_mode='HTML')
            return None
        elif response.status_code == 400:
            errors_count += 1
            bot.send_message(chat_id, "<b> - Invalid request (bad session or username)</b>", parse_mode='HTML')
            return None
        else:
            errors_count += 1
            bot.send_message(chat_id, f"<b> - Failed to change username: {response.status_code}</b>", parse_mode='HTML')
            return None
    except Exception as e:
        errors_count += 1
        bot.send_message(chat_id, f"<b> - Error with KORN Swap Target Session: {str(e)}</b>", parse_mode='HTML')
        print(f"Exception: {str(e)}")
        return None

def revert_username(chat_id, session_id, csrf_token, original_username):
    url = 'https://www.instagram.com/api/v1/web/accounts/edit/'
    data = {
        'first_name': session_data[chat_id].get('name', 'Default Name'),
        'email': 'default@example.com',
        'username': original_username.lstrip('@'),
        'phone_number': '+0000000000',
        'biography': session_data[chat_id].get('bio', 'Default Bio'),
        'external_url': 'https://example.com',
        'chaining_enabled': 'on'
    }
    headers = {
        'accept': '*/*',
        'accept-encoding': 'gzip, deflate, br',
        'accept-language': 'en-US,en;q=0.9',
        'content-type': 'application/x-www-form-urlencoded',
        'cookie': f'mid=YQvmcwAEAAFVrBezgjwUhwEQuv3c; csrftoken={csrf_token}; sessionid={session_id};',
        'origin': 'https://www.instagram.com',
        'referer': 'https://www.instagram.com/accounts/edit/',
        'sec-ch-ua': '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"macOS"',
        'sec-fetch-dest': 'empty',
        'sec-fetch-mode': 'cors',
        'sec-fetch-site': 'same-origin',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
        'x-asbd-id': '129477',
        'x-csrftoken': csrf_token,
        'x-ig-app-id': '936619743392459',
        'x-ig-www-claim': 'hmac.AR0EWvjix_XsqAIjAt7fjL3qLwQKCRTB8UMXTGL5j7pkgSqj',
        'x-instagram-ajax': '1014730915',
        'x-requested-with': 'XMLHttpRequest'
    }
    try:
        response = requests.post(url, headers=headers, data=data, timeout=10)
        return response.status_code == 200 and response.json().get("status") == "ok"
    except:
        return False

def change_username_account2(chat_id, session_id, csrf_token, target_username):
    global requests_count, errors_count
    url = 'https://www.instagram.com/api/v1/web/accounts/edit/'
    data = {
        'first_name': session_data[chat_id].get('name', 'Default Name'),
        'email': 'default@example.com',
        'username': target_username.lstrip('@'),
        'phone_number': '+0000000000',
        'biography': session_data[chat_id].get('bio', 'Default Bio'),
        'external_url': 'https://example.com',
        'chaining_enabled': 'on'
    }
    headers = {
        'accept': '*/*',
        'accept-encoding': 'gzip, deflate, br',
        'accept-language': 'en-US,en;q=0.9',
        'content-type': 'application/x-www-form-urlencoded',
        'cookie': f'mid=YQvmcwAEAAFVrBezgjwUhwEQuv3c; csrftoken={csrf_token}; sessionid={session_id};',
        'origin': 'https://www.instagram.com',
        'referer': 'https://www.instagram.com/accounts/edit/',
        'sec-ch-ua': '"Chromium";v="130", "Google Chrome";v="130", "Not?A_Brand";v="99"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"macOS"',
        'sec-fetch-dest': 'empty',
        'sec-fetch-mode': 'cors',
        'sec-fetch-site': 'same-origin',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
        'x-asbd-id': '129477',
        'x-csrftoken': csrf_token,
        'x-ig-app-id': '936619743392459',
        'x-ig-www-claim': 'hmac.AR0EWvjix_XsqAIjAt7fjL3qLwQKCRTB8UMXTGL5j7pkgSqj',
        'x-instagram-ajax': '1014730915',
        'x-requested-with': 'XMLHttpRequest'
    }
    print(f"Changing username to {target_username} for session {session_id}")
    try:
        if not check_cooldown(chat_id):
            return False
        response = requests.post(url, headers=headers, data=data, timeout=10)
        requests_count += 1
        response_text = response.text[:500]
        print(f"Response: {response.status_code}, {response_text}")
        if response.status_code == 200:
            try:
                data = response.json()
                if data.get("status") == "ok":
                    return True
                else:
                    error_message = data.get("message", "Unknown error")
                    bot.send_message(chat_id, f"<b> - Failed to change username: {error_message}</b>", parse_mode='HTML')
                    print(f"Error in response: {data}")
                    return False
            except json.JSONDecodeError:
                bot.send_message(chat_id, "<b> - Invalid JSON response from Instagram</b>", parse_mode='HTML')
                print(f"Invalid JSON: {response_text}")
                return False
        elif response.status_code == 429:
            errors_count += 1
            set_cooldown(chat_id)
            bot.send_message(chat_id, "<b> - Rate limit reached. Please wait 30 minutes.</b>", parse_mode='HTML')
            return False
        elif response.status_code == 400:
            errors_count += 1
            bot.send_message(chat_id, "<b> - Invalid request (bad session or username)</b>", parse_mode='HTML')
            return False
        else:
            errors_count += 1
            bot.send_message(chat_id, f"<b> - Failed to change username: {response.status_code}</b>", parse_mode='HTML')
            return False
    except Exception as e:
        errors_count += 1
        bot.send_message(chat_id, f"<b> - Error changing username: {str(e)}</b>", parse_mode='HTML')
        print(f"Exception: {str(e)}")
        return False

def show_main_menu(chat_id):
    session_data[chat_id]["current_menu"] = "main"
    session_data[chat_id]["previous_menu"] = None
    buttons = [
        "Main Session", "Check Block", "Target Session",
        "Swapper", "Settings", "Close Bot",
        "Get Session", "Saved Session",
        "Auto Claimer", "Stop Auto Claimer"
    ]
    markup = create_reply_menu(buttons, row_width=2, add_back=False)
    bot.send_message(chat_id, "<b> - Choose A Mode</b>", parse_mode='HTML', reply_markup=markup)

def show_swapper_menu(chat_id):
    session_data[chat_id]["current_menu"] = "swapper"
    session_data[chat_id]["previous_menu"] = "main"
    buttons = ["Run Main Swap", "BackUp Mode", "Threads Swap"]
    markup = create_reply_menu(buttons, row_width=2)
    bot.send_message(chat_id, "<b> - Select Swapper Option</b>", parse_mode='HTML', reply_markup=markup)

def show_settings_menu(chat_id):
    session_data[chat_id]["current_menu"] = "settings"
    session_data[chat_id]["previous_menu"] = "main"
    buttons = ["Webhook", "Bio", "Name"]
    markup = create_reply_menu(buttons, row_width=2)
    bot.send_message(chat_id, "<b> - Select Settings Option</b>", parse_mode='HTML', reply_markup=markup)

@bot.message_handler(commands=["start"])
def start(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.reply_to(message, "<b> - User is not approved.</b>\nGet approval from @Druku | @Fenvo", parse_mode='HTML')
        return
    init_session_data(chat_id)
    show_main_menu(chat_id)

@bot.message_handler(func=lambda message: message.text in [
    "Main Session", "Check Block", "Target Session", "Swapper", "Settings", "Close Bot",
    "Run Main Swap", "BackUp Mode", "Threads Swap", "Webhook", "Bio", "Name", "Back", "Stop Bot",
    "Get Session", "Saved Session", "Auto Claimer", "Stop Auto Claimer"
])
def handle_menu_navigation(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.reply_to(message, "<b> - User is not approved.</b>\nGet approval from @Druku | @Fenvo", parse_mode='HTML')
        return
    init_session_data(chat_id)
    text = message.text
    print(f"Chat ID: {chat_id}, Current Menu: {session_data[chat_id]['current_menu']}, Text: {text}")

    if text == "Back":
        previous_menu = session_data[chat_id]["previous_menu"]
        if previous_menu == "main":
            show_main_menu(chat_id)
        elif previous_menu == "swapper":
            show_swapper_menu(chat_id)
        elif previous_menu == "settings":
            show_settings_menu(chat_id)
        return

    if text == "Stop Bot":
        bot.send_message(chat_id, "<b> - Bot Stopped</b>", parse_mode='HTML')
        show_swapper_menu(chat_id)
        return

    if session_data[chat_id]["current_menu"] == "main":
        if text == "Main Session":
            session_data[chat_id]["current_menu"] = "main_session_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Main Session</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_main_session)
        elif text == "Check Block":
            session_data[chat_id]["current_menu"] = "check_block_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Do You Want To Check Block (Y/N) :</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, process_check_block)
        elif text == "Target Session":
            session_data[chat_id]["current_menu"] = "target_session_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Target Session</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_target_session)
        elif text == "Swapper":
            show_swapper_menu(chat_id)
        elif text == "Settings":
            show_settings_menu(chat_id)
        elif text == "Close Bot":
            clear_session_data(chat_id, "close")
            bot.send_message(chat_id, "<b> - Main and Target Sessions Reset</b>", parse_mode='HTML')
            show_main_menu(chat_id)
        elif text == "Get Session":
            session_data[chat_id]["current_menu"] = "get_session_user"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Enter The Username :</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, get_session_username)
        elif text == "Saved Session":
            show_saved_sessions(chat_id)
        elif text == "Auto Claimer":
            session_data[chat_id]["current_menu"] = "auto_claim_session"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send the Session ID of the account you want to claim the username for</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, get_auto_claim_session)
        elif text == "Stop Auto Claimer":
            stop_auto_claimer(chat_id)

    elif session_data[chat_id]["current_menu"] == "swapper":
        if text == "Run Main Swap":
            run_main_swap(chat_id)
        elif text == "BackUp Mode":
            session_data[chat_id]["current_menu"] = "backup_session_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Backup Session</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_backup_session)
        elif text == "Threads Swap":
            session_data[chat_id]["current_menu"] = "threads_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Me Now The Threads, Recommended =30+</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_swapper_threads)

    elif session_data[chat_id]["current_menu"] == "settings":
        if text == "Webhook":
            session_data[chat_id]["current_menu"] = "webhook_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Swap Webhook URL</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_swap_webhook)
        elif text == "Bio":
            session_data[chat_id]["current_menu"] = "bio_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Bio Text</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_bio)
        elif text == "Name":
            session_data[chat_id]["current_menu"] = "name_input"
            markup = create_reply_menu([], add_back=True)
            bot.send_message(chat_id, "<b> - Send Webhook Footer Name</b>", parse_mode='HTML', reply_markup=markup)
            bot.register_next_step_handler_by_chat_id(chat_id, save_name)

def save_main_session(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    session_id = message.text.strip()
    username = validate_session(session_id, chat_id, "main")
    if username:
        session_data[chat_id]["main"] = session_id
        session_data[chat_id]["main_username"] = f"@{username}"
        session_data[chat_id]["main_validated_at"] = time.time()
        bot.send_message(chat_id, f"<b> - Main Session Logged @{username}</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "main"
    show_main_menu(chat_id)

def process_check_block(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    response = message.text.strip().lower()
    if response == 'y':
        bot.send_message(chat_id, "<b> - Your Account Is Swappable!</b>", parse_mode='HTML')
    elif response == 'n':
        bot.send_message(chat_id, "<b> - Your Account Doesn't Swappable!</b>", parse_mode='HTML')
    else:
        bot.send_message(chat_id, "<b> - Please send 'Y' or 'N'</b>", parse_mode='HTML')
        bot.register_next_step_handler_by_chat_id(chat_id, process_check_block)
        return
    session_data[chat_id]["current_menu"] = "main"
    show_main_menu(chat_id)

def save_target_session(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    session_id = message.text.strip()
    username = validate_session(session_id, chat_id, "target")
    if username:
        session_data[chat_id]["target"] = session_id
        session_data[chat_id]["target_username"] = f"@{username}"
        session_data[chat_id]["target_validated_at"] = time.time()
        bot.send_message(chat_id, f"<b> - Target Session Logged @{username}</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "main"
    show_main_menu(chat_id)

def save_backup_session(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    session_id = message.text.strip()
    username = validate_session(session_id, chat_id, "backup")
    if username:
        session_data[chat_id]["backup"] = session_id
        session_data[chat_id]["backup_username"] = f"@{username}"
        bot.send_message(chat_id, f"<b> - Backup Session Logged @{username}</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "swapper"
    show_swapper_menu(chat_id)

def save_swapper_threads(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    try:
        threads = int(message.text)
        if threads >= 1:
            session_data[chat_id]["swapper_threads"] = threads
            bot.send_message(chat_id, f"<b> - Threads Saved: {threads}</b>", parse_mode='HTML')
        else:
            bot.send_message(chat_id, "<b> - Enter a number greater than or equal to 1</b>", parse_mode='HTML')
            bot.register_next_step_handler_by_chat_id(chat_id, save_swapper_threads)
            return
    except ValueError:
        bot.send_message(chat_id, "<b> - Enter a valid number</b>", parse_mode='HTML')
        bot.register_next_step_handler_by_chat_id(chat_id, save_swapper_threads)
        return
    session_data[chat_id]["current_menu"] = "swapper"
    show_swapper_menu(chat_id)

def save_swap_webhook(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    webhook = message.text.strip()
    session_data[chat_id]["swap_webhook"] = webhook
    bot.send_message(chat_id, "<b> - Swap Webhook Set</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "settings"
    show_settings_menu(chat_id)

def save_bio(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    bio = message.text.strip()
    session_data[chat_id]["bio"] = bio
    bot.send_message(chat_id, "<b> - Bio Set</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "settings"
    show_settings_menu(chat_id)

def save_name(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    name = message.text.strip()
    session_data[chat_id]["name"] = name
    bot.send_message(chat_id, "<b> - Done Adding Name</b>", parse_mode='HTML')
    session_data[chat_id]["current_menu"] = "settings"
    show_settings_menu(chat_id)

def run_main_swap(chat_id):
    global requests_count, errors_count
    if not is_approved(chat_id):
        bot.send_message(chat_id, "<b> - Access restricted.</b>", parse_mode='HTML')
        return
    init_session_data(chat_id)
    print(f"Starting swap for chat_id: {chat_id}, main: {session_data[chat_id]['main']}, target: {session_data[chat_id]['target']}, requests_count: {requests_count}")
    if not session_data[chat_id]["main"] or not session_data[chat_id]["target"]:
        bot.send_message(
            chat_id, "<b> - Set Main and Target Sessions first.</b>", parse_mode='HTML',
            reply_markup=create_reply_menu([], add_back=True)
        )
        session_data[chat_id]["current_menu"] = "swapper"
        return
    main_valid = session_data[chat_id]["main_username"].lstrip('@') if session_data[chat_id]["main_validated_at"] and time.time() - session_data[chat_id]["main_validated_at"] < 3600 else validate_session(session_data[chat_id]["main"], chat_id, "main")
    target_valid = session_data[chat_id]["target_username"].lstrip('@') if session_data[chat_id]["target_validated_at"] and time.time() - session_data[chat_id]["target_validated_at"] < 3600 else validate_session(session_data[chat_id]["target"], chat_id, "target")
    print(f"Main valid: {main_valid}, Target valid: {target_valid}")
    if not main_valid or not target_valid:
        bot.send_message(
            chat_id, "<b> - Invalid Main or Target Session.</b>", parse_mode='HTML',
            reply_markup=create_reply_menu([], add_back=True)
        )
        session_data[chat_id]["current_menu"] = "swapper"
        return
    try:
        # Send initial message
        progress_message = bot.send_message(chat_id, "<b> - Starting swap...</b>", parse_mode='HTML')
        message_id = progress_message.message_id

        # Animation frames for progress
        animation_frames = [
            "<b> - Swapping username... █</b>",
            "<b> - Swapping username... ██</b>",
            "<b> - Swapping username... ███</b>",
            "<b> - Swapping username... ████</b>"
        ]
        
        csrf_token = ''.join(random.choices(string.ascii_letters + string.digits, k=32))
        target_session = session_data[chat_id]["target"]
        target_username = session_data[chat_id]["target_username"]
        random_username = generate_random_username()

        # Step 1: Change target to random username
        bot.edit_message_text(
            "<b> - Changing target to random username...</b>", chat_id, message_id, parse_mode='HTML'
        )
        for i in range(4):  # Animate for ~2 seconds
            bot.edit_message_text(animation_frames[i], chat_id, message_id, parse_mode='HTML')
            time.sleep(0.5)
        time.sleep(2)  # Existing delay
        random_username_full = change_username_account1(chat_id, target_session, csrf_token, random_username)
        if not random_username_full:
            bot.edit_message_text(
                f"<b> - Failed to update target {target_username}.</b>", chat_id, message_id, parse_mode='HTML'
            )
            clear_session_data(chat_id, "main")
            clear_session_data(chat_id, "target")
            show_swapper_menu(chat_id)
            return

        # Step 2: Change main to target username
        bot.edit_message_text(
            f"<b> - Setting main to {target_username}...</b>", chat_id, message_id, parse_mode='HTML'
        )
        for i in range(4):  # Animate for ~2 seconds
            bot.edit_message_text(animation_frames[i], chat_id, message_id, parse_mode='HTML')
            time.sleep(0.5)

        # Retry loop for claiming the username
        success = False
        max_retries = 6
        for attempt in range(max_retries):
            success = change_username_account2(chat_id, session_data[chat_id]["main"], csrf_token, target_username)
            if success:
                break

            # If we hit a rate limit (429) inside change_username_account2, it sets a cooldown.
            # We should check if we are on cooldown and abort if so.
            if not check_cooldown(chat_id):
                break

            if attempt < max_retries - 1:
                wait_time = 2 ** attempt
                bot.edit_message_text(
                    f"<b> - Retry {attempt + 1}/{max_retries} for {target_username}... (waiting {wait_time}s)</b>",
                    chat_id, message_id, parse_mode='HTML'
                )
                time.sleep(wait_time)

        if success:
            bot.edit_message_text(
                f"<b> - Main Swap\n - {target_username}\n - Success!</b>", chat_id, message_id, parse_mode='HTML'
            )
            release_time = datetime.now().strftime("%I:%M:%S %p")
            bot.send_message(
                chat_id, f"<b> - {target_username} Released [{release_time}]</b>", parse_mode='HTML'
            )
            send_notifications(chat_id, target_username, "Swapped")
            send_channel_notification(target_username, "Swapped")
        else:
            bot.edit_message_text(
                f"<b> - Swap failed for {target_username}.</b>", chat_id, message_id, parse_mode='HTML'
            )
            if revert_username(chat_id, target_session, csrf_token, target_username):
                bot.send_message(
                    chat_id, f"<b> - Successfully reverted to {target_username}.</b>", parse_mode='HTML'
                )
            else:
                bot.send_message(
                    chat_id, f"<b> - Warning: Could not revert to {target_username}.</b>", parse_mode='HTML'
                )
        clear_session_data(chat_id, "main")
        clear_session_data(chat_id, "target")
    except Exception as e:
        bot.edit_message_text(
            f"<b> - Error during swap: {str(e)}</b>", chat_id, message_id, parse_mode='HTML'
        )
    show_swapper_menu(chat_id)

# Admin Commands
@bot.message_handler(commands=["admin"])
def admin_panel(message):
    chat_id = message.chat.id
    if chat_id != ADMIN_ID:
        return
    init_session_data(chat_id)
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(KeyboardButton("User Management"))
    bot.send_message(chat_id, "<b>⌐ Admin Panel</b>", parse_mode='HTML', reply_markup=markup)

@bot.message_handler(func=lambda message: message.text == "User Management" and message.chat.id == ADMIN_ID)
def user_management(message):
    init_session_data(message.chat.id)
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(KeyboardButton("/list_users"))
    bot.send_message(message.chat.id, "<b>User Management Commands:\n• /approval <user_id>\n• /revoke <user_id>\n• /list_users</b>", parse_mode='HTML', reply_markup=markup)

@bot.message_handler(commands=["approval"])
def approval_command(message):
    if message.chat.id != ADMIN_ID:
        return
    init_session_data(message.chat.id)
    try:
        user_id = message.text.split()[1]
        session_data[message.chat.id]["approval_user_id"] = user_id
        markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
        markup.add("1min", "1D", "7D", "15D", "30D", "Lifetime")
        bot.send_message(message.chat.id, f"<b>Select duration for {user_id}:</b>", parse_mode='HTML', reply_markup=markup)
        bot.register_next_step_handler(message, process_approval_duration)
    except IndexError:
        bot.send_message(message.chat.id, "<b>Usage: /approval <user_id></b>", parse_mode='HTML')

def process_approval_duration(message):
    if message.chat.id != ADMIN_ID:
        return
    init_session_data(message.chat.id)
    duration_text = message.text
    user_id = session_data[message.chat.id].get("approval_user_id")
    if not user_id:
        bot.send_message(message.chat.id, "<b>Error: No user selected.</b>", parse_mode='HTML')
        return

    seconds = 0
    if duration_text == "1min":
        seconds = 60
    elif duration_text == "1D":
        seconds = 86400
    elif duration_text == "7D":
        seconds = 86400 * 7
    elif duration_text == "15D":
        seconds = 86400 * 15
    elif duration_text == "30D":
        seconds = 86400 * 30
    elif duration_text == "Lifetime":
        seconds = 31536000 * 10  # 10 years
    else:
        bot.send_message(message.chat.id, "<b>Invalid duration.</b>", parse_mode='HTML')
        return

    expiry = time.time() + seconds
    # Use global cache logic (via load_users if we wanted to refresh, but we have cache)
    # We clone current cache to avoid race conditions if any (simple bot here)
    users = approved_users.copy()
    users[str(user_id)] = expiry
    save_users(users)

    bot.send_message(message.chat.id, f"<b>User {user_id} approved for {duration_text}.</b>", parse_mode='HTML')
    # Return to admin panel
    admin_panel(message)

@bot.message_handler(commands=["revoke"])
def revoke_command(message):
    if message.chat.id != ADMIN_ID:
        return
    init_session_data(message.chat.id)
    try:
        user_id = message.text.split()[1]
        users = approved_users.copy()
        if str(user_id) in users:
            del users[str(user_id)]
            save_users(users)
            bot.send_message(message.chat.id, f"<b>User {user_id} revoked.</b>", parse_mode='HTML')
        else:
            bot.send_message(message.chat.id, f"<b>User {user_id} not found.</b>", parse_mode='HTML')
    except IndexError:
        bot.send_message(message.chat.id, "<b>Usage: /revoke <user_id></b>", parse_mode='HTML')

@bot.message_handler(commands=["list_users"])
def list_users_command(message):
    if message.chat.id != ADMIN_ID:
        return
    init_session_data(message.chat.id)
    users = approved_users
    if not users:
        bot.send_message(message.chat.id, "<b>No approved users.</b>", parse_mode='HTML')
        return

    msg = "<b>Approved Users:</b>\n"
    for uid, expiry in users.items():
        remaining = int(expiry - time.time())
        if remaining > 0:
            days = remaining // 86400
            hours = (remaining % 86400) // 3600
            minutes = (remaining % 3600) // 60
            time_left = f"{days}d {hours}h {minutes}m"
            msg += f"• {uid}: {time_left}\n"
        else:
             msg += f"• {uid}: Expired\n"

    bot.send_message(message.chat.id, msg, parse_mode='HTML')

def get_session_username(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        return
    username = message.text.strip()
    if username == "Back":
        show_main_menu(chat_id)
        return
    session_data[chat_id]["login_user"] = username
    session_data[chat_id]["current_menu"] = "get_session_password"
    markup = create_reply_menu([], add_back=True)
    bot.send_message(chat_id, "<b> - Enter The Password :</b>", parse_mode='HTML', reply_markup=markup)
    bot.register_next_step_handler_by_chat_id(chat_id, get_session_password)

def get_session_password(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        return
    password = message.text.strip()
    if password == "Back":
        # Go back to username input or main menu? Usually back to previous step, but let's go main menu for simplicity or username.
        # Let's go to username input
        session_data[chat_id]["current_menu"] = "get_session_user"
        markup = create_reply_menu([], add_back=True)
        bot.send_message(chat_id, "<b> - Enter The Username :</b>", parse_mode='HTML', reply_markup=markup)
        bot.register_next_step_handler_by_chat_id(chat_id, get_session_username)
        return

    session_data[chat_id]["login_pass"] = password

    bot.send_message(chat_id, "<b> - Logging in...</b>", parse_mode='HTML')
    perform_login(chat_id, session_data[chat_id]["login_user"], password)

def perform_login(chat_id, username, password, two_factor_code=None):
    base_url = "https://www.instagram.com/"
    login_url = "https://www.instagram.com/accounts/login/ajax/"

    session = requests.Session()
    session.headers.update({
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/101.0.4951.54 Safari/537.36",
        "accept": "*/*",
        "accept-encoding": "gzip, deflate, br",
        "accept-language": "en-US,en;q=0.9",
        "x-ig-app-id": "936619743392459",
        "x-requested-with": "XMLHttpRequest"
    })

    # Restore session cookies if available (for 2FA)
    if two_factor_code and session_data[chat_id].get("login_cookies"):
         requests.utils.add_dict_to_cookiejar(session.cookies, session_data[chat_id]["login_cookies"])
         # Ensure csrf token is set in headers from cookies
         csrftoken = session.cookies.get("csrftoken")
         if csrftoken:
             session.headers.update({"x-csrftoken": csrftoken})

    if not two_factor_code:
        # Only do pre-flight if not 2FA (fresh login)
        try:
            r_pre = session.get(base_url)
            csrftoken = r_pre.cookies.get("csrftoken") or "missing"
            session.headers.update({
                "x-csrftoken": csrftoken,
                "content-type": "application/x-www-form-urlencoded",
                "referer": "https://www.instagram.com/accounts/login/",
                "origin": "https://www.instagram.com"
            })
        except Exception as e:
            bot.send_message(chat_id, f"<b> - Pre-login check failed: {str(e)}</b>", parse_mode='HTML')
            return

    timestamp = int(time.time())
    data = {
        "enc_password": f"#PWD_INSTAGRAM_BROWSER:0:{timestamp}:{password}",
        "username": username,
        "queryParams": "{}",
        "optIntoOneTap": "false"
    }

    if two_factor_code:
        identifier = session_data[chat_id].get("two_factor_identifier")
        if not identifier:
             bot.send_message(chat_id, "<b> - Error: Missing 2FA identifier. Try logging in again.</b>", parse_mode='HTML')
             show_main_menu(chat_id)
             return

        url_2fa = "https://www.instagram.com/accounts/login/ajax/two_factor/"
        data_2fa = {
            "username": username,
            "verificationCode": two_factor_code,
            "identifier": identifier,
            "queryParams": "{}"
        }
        try:
            r = session.post(url_2fa, data=data_2fa)
            if '"authenticated":true' in r.text:
                session_id = r.cookies.get('sessionid')
                if session_id:
                     save_successful_session(chat_id, username, session_id)
                else:
                     bot.send_message(chat_id, "<b> - Login successful but no session ID found.</b>", parse_mode='HTML')
            else:
                bot.send_message(chat_id, f"<b> - 2FA Failed: {r.text[:100]}</b>", parse_mode='HTML')
                show_main_menu(chat_id)
        except Exception as e:
            bot.send_message(chat_id, f"<b> - Error: {str(e)}</b>", parse_mode='HTML')
        return

    # Normal Login
    try:
        r = session.post(login_url, data=data)

        if '"authenticated":true' in r.text:
            session_id = r.cookies.get('sessionid')
            if session_id:
                save_successful_session(chat_id, username, session_id)
            else:
                bot.send_message(chat_id, "<b> - Login successful but no session ID cookie found.</b>", parse_mode='HTML')

        elif '"authenticated":false' in r.text:
             if '"message":"checkpoint_required"' in r.text:
                  bot.send_message(chat_id, "<b> - Secure Checkpoint Required. (Challenge)</b>", parse_mode='HTML')
             elif '"two_factor_required":true' in r.text:
                  try:
                      resp_json = r.json()
                      identifier = resp_json.get("two_factor_info", {}).get("two_factor_identifier")
                      session_data[chat_id]["two_factor_identifier"] = identifier
                      # Save cookies for next step
                      session_data[chat_id]["login_cookies"] = session.cookies.get_dict()

                      session_data[chat_id]["current_menu"] = "get_session_2fa"
                      markup = create_reply_menu([], add_back=True)
                      bot.send_message(chat_id, "<b> - 2FA Required. Enter the code:</b>", parse_mode='HTML', reply_markup=markup)
                      bot.register_next_step_handler_by_chat_id(chat_id, get_session_2fa_code)
                  except:
                      bot.send_message(chat_id, "<b> - 2FA Required but failed to parse identifier.</b>", parse_mode='HTML')
             else:
                  bot.send_message(chat_id, "<b> - Wrong Password or Username.</b>", parse_mode='HTML')
                  show_main_menu(chat_id)
        else:
            bot.send_message(chat_id, f"<b> - Login Failed: {r.text[:100]}</b>", parse_mode='HTML')
            show_main_menu(chat_id)

    except Exception as e:
        bot.send_message(chat_id, f"<b> - Request Error: {str(e)}</b>", parse_mode='HTML')
        show_main_menu(chat_id)

def get_session_2fa_code(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        return
    code = message.text.strip()
    if code == "Back":
         show_main_menu(chat_id)
         return
    perform_login(chat_id, session_data[chat_id]["login_user"], session_data[chat_id]["login_pass"], two_factor_code=code)

def save_successful_session(chat_id, username, session_id):
    bot.send_message(chat_id, f"<b> - Login Successfully</b>\n@{username}: {session_id}", parse_mode='HTML')
    with open("saved_sessions.txt", "a") as f:
        f.write(f"@{username}: {session_id}\n")
    bot.send_message(chat_id, "<b> - Saved in Saved Session</b>", parse_mode='HTML')
    show_main_menu(chat_id)

def show_saved_sessions(chat_id):
    if not is_approved(chat_id):
        return
    try:
        with open("saved_sessions.txt", "r") as f:
            lines = f.readlines()

        if not lines:
            bot.send_message(chat_id, "<b>List of saved session</b>\nNo sessions found.", parse_mode='HTML')
            return

        msg = "<b>List of saved session</b>\n"
        for line in lines:
            if ":" in line:
                parts = line.split(":", 1)
                user = parts[0].strip()
                sess = parts[1].strip()
                msg += f"{user}: <tg-spoiler>{sess}</tg-spoiler>\n"
            else:
                msg += line

        bot.send_message(chat_id, msg, parse_mode='HTML')
    except FileNotFoundError:
        bot.send_message(chat_id, "<b>List of saved session</b>\nNo sessions found.", parse_mode='HTML')

# Auto Claimer Logic

def get_auto_claim_session(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        return
    text = message.text.strip()
    if text == "Back":
        show_main_menu(chat_id)
        return

    session_id = text
    username = validate_session(session_id, chat_id, "claim") # Use "claim" to avoid affecting main session data on failure

    if username:
        session_data[chat_id]["claim_session"] = session_id
        session_data[chat_id]["current_menu"] = "auto_claim_username"
        markup = create_reply_menu([], add_back=True)
        bot.send_message(chat_id, "<b> - Which username do you want to claim? (without @)</b>", parse_mode='HTML', reply_markup=markup)
        bot.register_next_step_handler_by_chat_id(chat_id, get_auto_claim_username)
    else:
        # validate_session already sends error message
        show_main_menu(chat_id)

def get_auto_claim_username(message):
    chat_id = message.chat.id
    if not is_approved(chat_id):
        return
    text = message.text.strip()
    if text == "Back":
        show_main_menu(chat_id)
        return

    target_username = text.lstrip('@')
    session_data[chat_id]["claim_target"] = target_username

    # Start thread
    stop_event = threading.Event()
    session_data[chat_id]["auto_claim_stop_event"] = stop_event
    session_data[chat_id]["auto_claim_thread"] = threading.Thread(target=auto_claim_worker, args=(chat_id, session_data[chat_id]["claim_session"], target_username, stop_event))
    session_data[chat_id]["auto_claim_thread"].start()

    bot.send_message(chat_id, f"<b> - Auto-Claimer started for '@{target_username}'. Checking...</b>", parse_mode='HTML')
    show_main_menu(chat_id)

def stop_auto_claimer(chat_id):
    if session_data[chat_id]["auto_claim_stop_event"]:
        session_data[chat_id]["auto_claim_stop_event"].set()
        session_data[chat_id]["auto_claim_stop_event"] = None
        session_data[chat_id]["auto_claim_thread"] = None
        bot.send_message(chat_id, "<b> - Auto-Claimer process stopped.</b>", parse_mode='HTML')
    else:
        bot.send_message(chat_id, "<b> - No Auto-Claimer process running.</b>", parse_mode='HTML')
    show_main_menu(chat_id)

def check_username_availability(username):
    # Check if username exists (404 = Available, 200 = Taken)
    url = f"https://www.instagram.com/{username}/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/101.0.4951.54 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.9"
    }
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 404:
            return True
        elif response.status_code == 200:
            return False
        else:
            return None # Rate limit or other error
    except:
        return None

def auto_claim_worker(chat_id, session_id, username, stop_event):
    errors = 0
    delay = 90 # 1m 30s

    while not stop_event.is_set():
        available = check_username_availability(username)

        if available is True:
            bot.send_message(chat_id, f"<b> - Username '@{username}' is available! Attempting to claim...</b>", parse_mode='HTML')
            # Attempt to claim
            # We need a csrf token for the claim. change_username_account2 generates one if we pass it,
            # wait, change_username_account2 takes csrf_token.
            # We need to generate a fresh one or use one from session.
            # Ideally we fetch it.
            # For simplicity using random string as in other parts of the code which seems to be the pattern here.
            csrf_token = ''.join(random.choices(string.ascii_letters + string.digits, k=32))

            success = change_username_account2(chat_id, session_id, csrf_token, username)
            if success:
                bot.send_message(chat_id, f"<b> - SUCCESS! Claimed username '@{username}'.</b>", parse_mode='HTML')
                send_notifications(chat_id, username, "Swapped") # Reusing swapped notification
                send_channel_notification(username, "Claimed")
                stop_event.set()
                return
            else:
                bot.send_message(chat_id, f"<b> - Failed to claim '@{username}'. Will retry.</b>", parse_mode='HTML')
                time.sleep(10) # Short retry delay
                continue

        elif available is False:
            # Taken, continue waiting
            pass
        elif available is None:
            errors += 1
            bot.send_message(chat_id, f"<b> - Encountered an issue checking '@{username}'. Slowing down checks.</b>", parse_mode='HTML')
            time.sleep(delay * (2 ** min(errors, 3))) # Exponential backoff
            continue

        # Standard wait
        stop_event.wait(delay)

# Start the bot
while True:
    try:
        # Increased timeout to reduce ReadTimeout errors
        bot.polling(none_stop=True, interval=0, timeout=60)
    except Exception as e:
        print(f"Polling error: {e}")
        time.sleep(5)

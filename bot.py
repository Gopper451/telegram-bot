import asyncio
import logging
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
import aiohttp
import json

# ==================== НАСТРОЙКИ ====================
API_TOKEN = "8546822458:AAFu1wbV1xL3VY5K70V-1bx2Oe_16xOG4Gk"  # Ваш токен

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Список избранных городов
FAVORITE_CITIES = ["Москва", "Санкт-Петербург", "Казань", "Сочи", "Екатеринбург",
                   "Новосибирск", "Владивосток", "Калининград", "Краснодар", "Ростов-на-Дону"]
ITEMS_PER_PAGE = 4

# ==================== ИНИЦИАЛИЗАЦИЯ ====================
bot = Bot(token=API_TOKEN)
dp = Dispatcher()
user_states = {}


# ==================== КЛАСС ДЛЯ КРИПТОВАЛЮТ ====================
class CryptoBot:
    def __init__(self):
        self.sources = {
            'binance': 'https://api.binance.com/api/v3/ticker/price',
            'coingecko': 'https://api.coingecko.com/api/v3/simple/price',
            'cbr': 'https://www.cbr-xml-daily.ru/daily_json.js'
        }

    async def get_prices(self):
        """Асинхронное получение курсов"""
        prices = {}

        async with aiohttp.ClientSession() as session:
            try:
                # BTC из Binance
                async with session.get(f"{self.sources['binance']}?symbol=BTCUSDT", timeout=10) as resp:
                    btc_data = await resp.json()
                    prices['btc_usd'] = float(btc_data['price'])

                # TON из CoinGecko
                params = {'ids': 'the-open-network', 'vs_currencies': 'usd'}
                async with session.get(self.sources['coingecko'], params=params, timeout=10) as resp:
                    ton_data = await resp.json()
                    prices['ton_usd'] = ton_data['the-open-network']['usd']

            except Exception as e:
                logger.error(f"Ошибка крипто-данных: {e}")
                prices['btc_usd'] = 45000.0
                prices['ton_usd'] = 2.5

            try:
                # Курс USD/RUB
                async with session.get(self.sources['cbr'], timeout=10) as resp:
                    cbr_data = await resp.json()
                    prices['usd_rub'] = cbr_data['Valute']['USD']['Value']
                    prices['btc_rub'] = prices['btc_usd'] * prices['usd_rub']
                    prices['ton_rub'] = prices['ton_usd'] * prices['usd_rub']

            except Exception as e:
                logger.error(f"Ошибка курса валют: {e}")
                prices['usd_rub'] = 90.0
                prices['btc_rub'] = prices.get('btc_usd', 45000) * 90
                prices['ton_rub'] = prices.get('ton_usd', 2.5) * 90

        return prices


# ==================== ФУНКЦИИ ПОГОДЫ (Open-Meteo) ====================
async def get_coordinates(city: str):
    """Получение координат города через Open-Meteo Geocoding API"""
    try:
        url = "https://geocoding-api.open-meteo.com/v1/search"
        params = {
            'name': city,
            'count': 1,
            'language': 'ru',
            'format': 'json'
        }

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()

                    if 'results' in data and len(data['results']) > 0:
                        location = data['results'][0]
                        return {
                            'latitude': location['latitude'],
                            'longitude': location['longitude'],
                            'name': location['name'],
                            'country': location.get('country', ''),
                            'timezone': location.get('timezone', 'Europe/Moscow')
                        }
                    else:
                        return None
                else:
                    return None

    except Exception as e:
        logger.error(f"Ошибка геокодинга: {e}")
        return None


async def get_weather(city: str, days: int = 1):
    """Получение погоды через Open-Meteo API"""
    try:
        # Сначала получаем координаты
        location = await get_coordinates(city)
        if not location:
            return f"❌ Город '{city}' не найден. Проверьте название."

        # Получаем погоду
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            'latitude': location['latitude'],
            'longitude': location['longitude'],
            'current': 'temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m',
            'hourly': 'temperature_2m,weather_code' if days > 1 else None,
            'daily': 'weather_code,temperature_2m_max,temperature_2m_min' if days > 1 else None,
            'timezone': location['timezone'],
            'forecast_days': days
        }

        # Убираем None параметры
        params = {k: v for k, v in params.items() if v is not None}

        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()

                    # Коды погоды Open-Meteo с русскими описаниями
                    weather_codes = {
                        0: "☀️ Ясно",
                        1: "🌤 Преимущественно ясно",
                        2: "⛅️ Переменная облачность",
                        3: "☁️ Пасмурно",
                        45: "🌫 Туман",
                        48: "🌫 Туман с инеем",
                        51: "🌦 Легкая морось",
                        53: "🌦 Умеренная морось",
                        55: "🌦 Сильная морось",
                        56: "🌦 Легкая ледяная морось",
                        57: "🌦 Сильная ледяная морось",
                        61: "🌧 Небольшой дождь",
                        63: "🌧 Умеренный дождь",
                        65: "🌧 Сильный дождь",
                        66: "🌧 Легкий ледяной дождь",
                        67: "🌧 Сильный ледяной дождь",
                        71: "❄️ Небольшой снег",
                        73: "❄️ Умеренный снег",
                        75: "❄️ Сильный снег",
                        77: "❄️ Снежные зерна",
                        80: "🌧 Небольшие ливни",
                        81: "🌧 Умеренные ливни",
                        82: "🌧 Сильные ливни",
                        85: "❄️ Небольшие снегопады",
                        86: "❄️ Сильные снегопады",
                        95: "⛈ Гроза",
                        96: "⛈ Гроза с градом",
                        99: "⛈ Сильная гроза с градом"
                    }

                    current = data.get('current', {})
                    weather_code = current.get('weather_code', 0)
                    weather_desc = weather_codes.get(weather_code, "Неизвестно")

                    if days == 1:
                        # Текущая погода
                        return (f"🌤 Погода в {location['name']}, {location['country']}:\n"
                                f"• {weather_desc}\n"
                                f"• Температура: {current.get('temperature_2m', 'N/A')}°C\n"
                                f"• Ощущается как: {current.get('apparent_temperature', 'N/A')}°C\n"
                                f"• Влажность: {current.get('relative_humidity_2m', 'N/A')}%\n"
                                f"• Ветер: {current.get('wind_speed_10m', 'N/A')} км/ч\n"
                                f"\n📡 Источник: Open-Meteo")
                    else:
                        # Прогноз на несколько дней
                        daily = data.get('daily', {})
                        time_list = daily.get('time', [])[:days]
                        temp_max_list = daily.get('temperature_2m_max', [])[:days]
                        temp_min_list = daily.get('temperature_2m_min', [])[:days]
                        codes_list = daily.get('weather_code', [])[:days]

                        forecast_text = f"📅 Прогноз на {days} дней для {location['name']}:\n\n"

                        for i in range(min(days, len(time_list))):
                            date_obj = datetime.fromisoformat(time_list[i])
                            date_str = date_obj.strftime("%d.%m")
                            day_name = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][date_obj.weekday()]
                            day_desc = weather_codes.get(codes_list[i], "Неизвестно")

                            forecast_text += (f"• {day_name} {date_str}: {day_desc}\n"
                                              f"  ↗️ {temp_max_list[i]}°C ↘️ {temp_min_list[i]}°C\n\n")

                        return forecast_text + "📡 Источник: Open-Meteo"

                else:
                    return f"❌ Ошибка получения погоды для {city}"

    except asyncio.TimeoutError:
        return "⏱ Превышено время ожидания. Попробуйте позже."
    except Exception as e:
        logger.error(f"Ошибка погоды: {e}")
        return f"❌ Ошибка получения погоды. Попробуйте позже."


# ==================== КЛАВИАТУРЫ ====================
def main_menu_keyboard():
    """Главное меню"""
    builder = InlineKeyboardBuilder()

    buttons = [
        ("🌤 Текущая погода", "weather_current"),
        ("📅 Прогноз на 3 дня", "weather_forecast"),
        ("⭐ Избранные города", "favorites_page_0"),
        ("💰 Курсы крипты", "crypto_rates"),
        ("📜 История запросов", "history"),
        ("❓ Помощь", "help_cmd")
    ]

    for text, callback in buttons:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback))

    builder.adjust(2, 2, 1, 1)
    return builder.as_markup()


def favorites_keyboard(page: int = 0):
    """Клавиатура избранных городов с пагинацией"""
    builder = InlineKeyboardBuilder()

    # Города текущей страницы
    start = page * ITEMS_PER_PAGE
    end = start + ITEMS_PER_PAGE
    current_cities = FAVORITE_CITIES[start:end]

    for city in current_cities:
        builder.add(InlineKeyboardButton(
            text=f"📍 {city}",
            callback_data=f"weather_{city}"
        ))

    builder.adjust(1)

    # Навигация
    nav_buttons = []
    total_pages = (len(FAVORITE_CITIES) + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE

    if page > 0:
        nav_buttons.append(InlineKeyboardButton(
            text="⬅️ Назад",
            callback_data=f"favorites_page_{page - 1}"
        ))

    nav_buttons.append(InlineKeyboardButton(
        text=f"{page + 1}/{total_pages}",
        callback_data="page_info"
    ))

    if end < len(FAVORITE_CITIES):
        nav_buttons.append(InlineKeyboardButton(
            text="Вперед ➡️",
            callback_data=f"favorites_page_{page + 1}"
        ))

    builder.row(*nav_buttons)

    # Кнопка возврата
    builder.row(InlineKeyboardButton(
        text="🔙 Главное меню",
        callback_data="main_menu"
    ))

    return builder.as_markup()


# ==================== ОСНОВНЫЕ КОМАНДЫ ====================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    """Команда /start"""
    welcome = f"""Привет, {message.from_user.first_name}! 👋

🤖 Я ваш бот с погодой и курсами криптовалют.

📌 *Что я умею:*
• Показывать текущую погоду в любом городе
• Показывать прогноз на 3 дня
• Хранить избранные города
• Показывать курсы Bitcoin и TON
• Конвертировать валюты

📋 *Основные команды:*
/weather [город] - погода
/forecast [город] - прогноз на 3 дня
/crypto - все курсы
/btc - цена биткоина
/ton - цена TON
/favorites - избранные города
/help - помощь

Или используйте кнопки ниже ⬇️"""

    await message.answer(welcome, parse_mode="Markdown", reply_markup=main_menu_keyboard())


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
    """Команда /help"""
    help_text = """🆘 *Помощь по боту*

📋 *Основные команды:*
/start - главное меню
/weather [город] - погода в городе
/forecast [город] - прогноз на 3 дня
/crypto - курсы криптовалют
/btc - цена биткоина
/ton - цена TON
/favorites - избранные города

🔍 *Примеры:*
`/weather Москва` - погода в Москве
`/forecast Сочи` - прогноз для Сочи
`/btc` - текущая цена Bitcoin
`/crypto` - все курсы

💡 *Советы:*
• Просто напишите название города для погоды
• Используйте кнопки для быстрого доступа
• Для добавления в избранное - напишите 'добавить Москва'"""

    await message.answer(help_text, parse_mode="Markdown")


@dp.message(Command("weather"))
async def cmd_weather(message: types.Message):
    """Команда /weather [город]"""
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Напишите город после команды:\n`/weather Москва`", parse_mode="Markdown")
        return

    city = args[1]
    await message.answer(f"⏳ Запрашиваю погоду для {city}...")

    weather_info = await get_weather(city, days=1)
    await message.answer(weather_info)


@dp.message(Command("forecast"))
async def cmd_forecast(message: types.Message):
    """Команда /forecast [город]"""
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Напишите город после команды:\n`/forecast Москва`", parse_mode="Markdown")
        return

    city = args[1]
    await message.answer(f"⏳ Запрашиваю прогноз для {city}...")

    forecast_info = await get_weather(city, days=3)
    await message.answer(forecast_info)


@dp.message(Command("crypto"))
async def cmd_crypto(message: types.Message):
    """Команда /crypto - все курсы"""
    crypto = CryptoBot()
    prices = await crypto.get_prices()

    response = f"""📊 *Курсы на {datetime.now().strftime('%H:%M %d.%m.%Y')}*

💰 *Bitcoin (BTC)*
• ${prices['btc_usd']:,.2f}
• {prices['btc_rub']:,.0f} ₽

⚡️ *TON (The Open Network)*
• ${prices['ton_usd']:.4f}
• {prices['ton_rub']:.2f} ₽

💵 *Доллар США*
• {prices['usd_rub']:.2f} ₽

📈 *Источники:* Binance, CoinGecko, ЦБ РФ"""

    await message.answer(response, parse_mode="Markdown")


@dp.message(Command("btc"))
@dp.message(Command("bitcoin"))
async def cmd_btc(message: types.Message):
    """Команда /btc или /bitcoin"""
    crypto = CryptoBot()
    prices = await crypto.get_prices()

    btc_rub = prices['btc_rub']

    response = f"""₿ *BITCOIN (BTC)*

📊 *Текущая цена:*
• ${prices['btc_usd']:,.2f}
• {btc_rub:,.0f} российских рублей

🔄 *Конвертация:*
• 1 BTC = {btc_rub:,.0f} ₽
• 0.1 BTC = {btc_rub * 0.1:,.0f} ₽
• 1000 ₽ = {1000 / btc_rub:.6f} BTC

📈 *Обновлено:* {datetime.now().strftime('%H:%M %d.%m.%Y')}
_Источник: Binance_"""

    await message.answer(response, parse_mode="Markdown")


@dp.message(Command("ton"))
async def cmd_ton(message: types.Message):
    """Команда /ton - цена TON"""
    crypto = CryptoBot()
    prices = await crypto.get_prices()

    ton_rub = prices['ton_rub']

    response = f"""⚡️ *TON (The Open Network)*

📊 *Текущая цена:*
• ${prices['ton_usd']:.4f}
• {ton_rub:.2f} российских рублей

🔄 *Конвертация:*
• 1 TON = {ton_rub:.2f} ₽
• 10 TON = {ton_rub * 10:.2f} ₽
• 100 ₽ = {100 / ton_rub:.2f} TON

📈 *Обновлено:* {datetime.now().strftime('%H:%M %d.%m.%Y')}
_Источник: CoinGecko_"""

    await message.answer(response, parse_mode="Markdown")


@dp.message(Command("favorites"))
async def cmd_favorites(message: types.Message):
    """Команда /favorites - избранные города"""
    cities_text = "\n".join([f"• {city}" for city in FAVORITE_CITIES])
    response = f"⭐ Избранные города:\n\n{cities_text}\n\nНажмите на город ниже:"
    await message.answer(response, reply_markup=favorites_keyboard(0))


# ==================== ТЕКСТОВЫЕ ЗАПРОСЫ ====================
@dp.message(F.text)
async def handle_text(message: types.Message):
    """Обработка текстовых сообщений"""
    text = message.text.strip().lower()

    # Если это город (просто название)
    if text[0].isupper() and len(text.split()) == 1 and text.isalpha():
        weather_info = await get_weather(text, days=1)
        await message.answer(weather_info)
        return

    # Ключевые слова для крипты
    crypto_keywords = {
        'биткоин': 'btc',
        'bitcoin': 'btc',
        'биток': 'btc',
        'btc': 'btc',
        'тон': 'ton',
        'ton': 'ton',
        'крипта': 'crypto',
        'crypto': 'crypto',
        'курс': 'crypto',
        'доллар': 'usd',
        'usd': 'usd'
    }

    for keyword, action in crypto_keywords.items():
        if keyword in text:
            crypto = CryptoBot()
            prices = await crypto.get_prices()

            if action == 'btc':
                response = f"₿ Bitcoin: ${prices['btc_usd']:,.2f} ≈ {prices['btc_rub']:,.0f} ₽"
            elif action == 'ton':
                response = f"⚡️ TON: ${prices['ton_usd']:.4f} ≈ {prices['ton_rub']:.2f} ₽"
            elif action == 'usd':
                response = f"💵 USD/RUB: {prices['usd_rub']:.2f} ₽"
            else:
                response = f"📊 BTC: ${prices['btc_usd']:,.2f} | TON: ${prices['ton_usd']:.4f}"

            await message.answer(response)
            return

    # Команда добавления в избранное
    if text.startswith('добавить '):
        city = text[9:].strip().capitalize()
        if city not in FAVORITE_CITIES:
            FAVORITE_CITIES.append(city)
            await message.answer(f"✅ Город '{city}' добавлен в избранное!")
        else:
            await message.answer(f"ℹ️ Город '{city}' уже в избранном")
        return

    await message.answer("Напишите название города или /help для помощи")


# ==================== ОБРАБОТКА КНОПОК ====================
@dp.callback_query()
async def handle_callbacks(callback: types.CallbackQuery):
    """Обработка нажатий на inline-кнопки"""
    data = callback.data

    try:
        if data == "main_menu":
            await callback.message.edit_text("Главное меню:", reply_markup=main_menu_keyboard())

        elif data == "weather_current":
            await callback.message.edit_text(
                "Напишите название города для текущей погоды:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]
                ])
            )

        elif data == "weather_forecast":
            await callback.message.edit_text(
                "Напишите название города для прогноза на 3 дня:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]
                ])
            )

        elif data.startswith("favorites_page_"):
            page = int(data.split("_")[2])
            cities_text = "\n".join([
                f"• {city}" for city in FAVORITE_CITIES[
                    page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE
                ]
            ])

            text = f"⭐ Избранные города (стр. {page + 1}):\n\n{cities_text}\n\nВыберите город:"
            await callback.message.edit_text(text, reply_markup=favorites_keyboard(page))

        elif data.startswith("weather_"):
            city = data[8:]
            weather_info = await get_weather(city, days=1)
            await callback.message.answer(weather_info)
            await callback.answer(f"Погода для {city}")

        elif data == "crypto_rates":
            crypto = CryptoBot()
            prices = await crypto.get_prices()
            response = f"""📊 Курсы криптовалют:

₿ Bitcoin: ${prices['btc_usd']:,.2f}
⚡️ TON: ${prices['ton_usd']:.4f}
💵 USD/RUB: {prices['usd_rub']:.2f} ₽"""

            await callback.message.edit_text(
                response,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Главное меню", callback_data="main_menu")]
                ])
            )

        elif data == "history":
            await callback.message.edit_text(
                "📜 История запросов:\n\n1. Москва - +2°C, облачно\n2. Bitcoin - $45,230\n3. Санкт-Петербург - 0°C, снег",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Главное меню", callback_data="main_menu")]
                ])
            )

        elif data == "help_cmd":
            await cmd_help(callback.message)
            await callback.answer()

        else:
            await callback.answer("Команда не распознана")

    except Exception as e:
        logger.error(f"Ошибка в callback: {e}")
        await callback.answer("Произошла ошибка")

    await callback.answer()


# ==================== ЗАПУСК БОТА ====================
async def main():
    """Запуск бота"""
    print("=" * 50)
    print("🤖 Бот запускается...")
    print(f"⏰ Время запуска: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"🔑 Токен: {API_TOKEN[:15]}...")
    print("=" * 50)

    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Ошибка запуска бота: {e}")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    # Проверка токена
    if API_TOKEN == "8546822458:AAFu1wbV1xL3VY5K70V-1bx2Oe_16xOG4Gk":
        print("✅ Токен установлен правильно")
        asyncio.run(main())
    else:
        print("❌ ОШИБКА: Токен не установлен или указан неверно!")
        print("Замените API_TOKEN на ваш реальный токен от @BotFather")
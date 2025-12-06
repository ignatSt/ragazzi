import re
import requests
import urllib.parse
import time
import asyncio
import os
from datetime import datetime
from geopy.distance import geodesic
from telethon import TelegramClient, events

# Импортируем конфигурацию
try:
    from config import (
        API_ID, API_HASH, TWO_GIS_API_KEY,
        SOURCE_GROUP_ID, PIZZERIAS, SESSION_NAME
    )
    print("✅ Конфигурация загружена")
except ImportError as e:
    print(f"❌ Ошибка загрузки конфигурации: {e}")
    print("Создайте файл config.py с настройками")
    exit(1)

# ============================================================================
# ОРИГИНАЛЬНЫЙ КЛАСС TwoGISSimpleOptimizer
# ============================================================================

class TwoGISSimpleOptimizer:
    def __init__(self, api_key):
        self.api_key = api_key
        self.geocode_url = "https://catalog.api.2gis.com/3.0/items/geocode"

    def geocode_address(self, address):
        """Геокодирование через 2GIS"""
        try:
            params = {
                'q': f"Владивосток, {address}",
                'key': self.api_key,
                'fields': 'items.point',
                'type': 'building'
            }
            
            response = requests.get(self.geocode_url, params=params)
            data = response.json()
            
            if response.status_code == 200 and 'result' in data:
                items = data['result']['items']
                if items:
                    point = items[0]['point']
                    print(f"✅ {address}")
                    return (point['lat'], point['lon'])
            print(f"❌ Не найден: {address}")
            return None
        except Exception as e:
            print(f"⚠️ Ошибка геокодирования: {e}")
            return None
    
    def estimate_route_time(self, from_coords, to_coords):
        """Оценка времени маршрута по прямой + коэффициент для города"""
        try:
            # Расчет расстояния по прямой
            distance_km = geodesic(from_coords, to_coords).kilometers
            
            # Коэффициенты для Владивостока
            urban_factor = 1.8  # городской трафик
            avg_speed_kmh = 25  # средняя скорость в городе
            
            estimated_time = (distance_km / avg_speed_kmh) * 60 * urban_factor
            estimated_time = max(estimated_time, 3)  # минимум 3 минуты
            
            print(f"    📏 {distance_km:.1f} км, ⏱️ ~{estimated_time:.1f} мин (оценка)")
            return estimated_time, distance_km
            
        except Exception as e:
            print(f"    ❌ Ошибка расчета: {e}")
            return None, None
    
    def get_route_map_url(self, from_coords, to_coords):
        """Генерирует ссылку на карту 2GIS с маршрутом"""
        from_lat, from_lon = from_coords
        to_lat, to_lon = to_coords
        
        points = f"{from_lon},{from_lat}~{to_lon},{to_lat}"
        encoded_points = urllib.parse.quote(points)
        
        url = f"https://2gis.ru/vladivostok/directions/points/{encoded_points}?m={from_lon}%2C{from_lat}%2F15"
        return url
    
    def find_fastest_route(self, pizzeria_addresses, destination_address, verbose=True):
        """Поиск самого быстрого маршрута от всех пиццерий"""
        if verbose:
            print("=" * 60)
            print("🚗 РАСЧЕТ МАРШРУТОВ ОТ ВСЕХ ПИЦЦЕРИЙ")
            print("=" * 60)
            print(f"🎯 Адрес доставки: {destination_address}")
        
        # Геокодируем адрес назначения
        dest_coords = self.geocode_address(destination_address)
        if not dest_coords:
            print("❌ Не найден адрес назначения")
            return None, None, {}
        
        if verbose:
            print(f"\n🔍 Геокодируем адреса пиццерий...")
        
        # Геокодируем все адреса пиццерий
        pizzeria_data = {}
        for pizzeria_name, address in pizzeria_addresses.items():
            coords = self.geocode_address(address)
            if coords:
                pizzeria_data[pizzeria_name] = {
                    'coords': coords,
                    'address': address
                }
                print(f"   ✅ {pizzeria_name}: {address}")
            time.sleep(0.5)
        
        if not pizzeria_data:
            print("❌ Не найдены адреса пиццерий")
            return None, None, {}
        
        if verbose:
            print(f"\n⏱️ Рассчитываем время доставки...")
        
        # Рассчитываем время от каждой пиццерии
        route_results = {}
        
        for pizzeria_name, data in pizzeria_data.items():
            if verbose:
                print(f"\n📊 {pizzeria_name} → {destination_address}")
            
            duration, distance = self.estimate_route_time(data['coords'], dest_coords)
            if duration:
                route_results[pizzeria_name] = {
                    'time': duration,
                    'distance': distance,
                    'address': data['address']
                }
            time.sleep(0.3)
        
        # Находим лучшую пиццерию
        if route_results:
            best_pizzeria = min(route_results.items(), key=lambda x: x[1]['time'])
            best_name, best_data = best_pizzeria
            
            if verbose:
                print("\n" + "=" * 60)
                print("🏆 РЕЗУЛЬТАТ ОПТИМИЗАЦИИ:")
                print("=" * 60)
                print(f"🚀 Оптимальная пиццерия: {best_name.upper()}")
                print(f"📍 Адрес: {best_data['address']}")
                print(f"📏 Расстояние: {best_data['distance']:.1f} км")
                print(f"⏱️ Время доставки: {best_data['time']:.1f} минут")
                print("=" * 60)
                
                print(f"\n📊 ВСЕ ВАРИАНТЫ (отсортировано по времени):")
                print("-" * 50)
                for name, data in sorted(route_results.items(), key=lambda x: x[1]['time']):
                    print(f"   🍕 {name:15} | 📏 {data['distance']:5.1f} км | ⏱️ {data['time']:5.1f} мин")
                print("=" * 60)
            
            return best_name, best_data['time'], route_results
        else:
            print("❌ Не удалось рассчитать маршруты")
            return None, None, {}

# ============================================================================
# ТЕЛЕГРАМ БОТ
# ============================================================================

class PizzaOrderBot:
    def __init__(self, api_id, api_hash, session_name, two_gis_key):
        self.client = TelegramClient(session_name, api_id, api_hash)
        self.optimizer = TwoGISSimpleOptimizer(two_gis_key)
        self.pizzerias = PIZZERIAS
        
        print(f"\n📋 ЗАГРУЖЕНО ПИЦЦЕРИЙ: {len(self.pizzerias)}")
        for name, info in self.pizzerias.items():
            print(f"   🍕 {name}: {info['address']}")
        
        self.setup_handlers()
    
    def setup_handlers(self):
        """Настройка обработчиков событий"""
        
        @self.client.on(events.NewMessage(chats=SOURCE_GROUP_ID))
        async def handle_new_order(event):
            """Обработка нового заказа"""
            print(f"\n{'='*60}")
            print(f"📨 ПОЛУЧЕН НОВЫЙ ЗАКАЗ")
            print(f"Время: {datetime.now().strftime('%H:%M:%S')}")
            print(f"{'='*60}")
            
            order_text = event.text
            
            if self.is_order_message(order_text):
                await self.process_order(order_text, event)
            else:
                print("📝 Это не заказ, пропускаем...")
    
    def is_order_message(self, text):
        """Проверяет, является ли сообщение заказом"""
        order_indicators = [
            'новый заказ',
            '№', 
            'состав заказа',
            'итого:',
            'приложение «pizza ragazzi»',
            'order #'
        ]
        
        text_lower = text.lower()
        matches = sum(1 for indicator in order_indicators if indicator in text_lower)
        return matches >= 2
    
    async def process_order(self, order_text, event):
        """Обрабатывает заказ и пересылает в нужную пиццерию"""
        try:
            print("🔄 Начинаю обработку заказа...")
            
            # Определяем тип заказа
            is_delivery = "доставка курьером" in order_text.lower()
            is_pickup = "самовывоз" in order_text.lower()
            
            print(f"📋 Тип заказа: {'ДОСТАВКА' if is_delivery else 'САМОВЫВОЗ' if is_pickup else 'НЕИЗВЕСТНО'}")
            
            # Парсим в единый формат
            formatted_order = parse_order_message(order_text)
            
            # ДЛЯ САМОВЫВОЗА: определяем пиццерию по строке ресторана
            if is_pickup:
                print("🏪 САМОВЫВОЗ - ищу строку с рестораном...")
                target_pizzeria = self.determine_pizzeria_by_restaurant(order_text)
                
                if not target_pizzeria:
                    print("⚠️ Не удалось определить пиццерию для самовывоза, использую поиск в тексте")
                    target_pizzeria = self.find_pizzeria_in_text(order_text)
            
            # ДЛЯ ДОСТАВКИ: находим оптимальную пиццерию
            elif is_delivery:
                print("🚚 ДОСТАВКА - ищу оптимальную пиццерию...")
                
                # Извлекаем адрес доставки
                address = self.extract_delivery_address(order_text)
                if not address or address == "Не указан":
                    print("❌ Не удалось извлечь адрес доставки")
                    # Используем поиск в тексте как запасной вариант
                    target_pizzeria = self.find_pizzeria_in_text(order_text)
                    if not target_pizzeria:
                        print("⚠️ Не удалось найти пиццерию в тексте, использую первую")
                        target_pizzeria = list(self.pizzerias.keys())[0]
                else:
                    print(f"📍 Адрес доставки: {address}")
                    
                    # Получаем адреса всех пиццерий из конфига
                    pizzeria_addresses = {
                        name: info['address'] 
                        for name, info in self.pizzerias.items()
                    }
                    
                    # Ищем оптимальную пиццерию (ТОЛЬКО ДЛЯ ЛОГОВ)
                    optimal_pizzeria, optimal_time, all_routes = self.optimizer.find_fastest_route(
                        pizzeria_addresses, 
                        address,
                        verbose=True
                    )
                    
                    if optimal_pizzeria:
                        target_pizzeria = optimal_pizzeria
                        print(f"🚀 ОПТИМАЛЬНАЯ ПИЦЦЕРИЯ: {target_pizzeria.upper()}")
                    else:
                        print("⚠️ Не удалось найти оптимальную пиццерию, использую первую")
                        target_pizzeria = list(self.pizzerias.keys())[0]
            
            # НЕИЗВЕСТНЫЙ ТИП (запасной вариант)
            else:
                print("❓ НЕИЗВЕСТНЫЙ ТИП ЗАКАЗА")
                # Пробуем найти пиццерию в тексте
                target_pizzeria = self.find_pizzeria_in_text(order_text)
            
            if not target_pizzeria:
                print("❌ Не удалось определить пиццерию!")
                return
            
            print(f"🎯 ФИНАЛЬНЫЙ ВЫБОР: отправляю в {target_pizzeria.upper()}")
            
            # Добавляем заголовок
            header = f"🏪 **ПИЦЦЕРИЯ: {target_pizzeria.upper()}**\n"
            header += f"⏰ Время получения: {datetime.now().strftime('%H:%M:%S')}\n"
            header += f"📅 Дата: {datetime.now().strftime('%d.%m.%Y')}\n"
            header += f"📦 Тип: {'🚚 ДОСТАВКА' if is_delivery else '🏪 САМОВЫВОЗ'}\n\n"
            
            full_message = header + formatted_order
            
            # Отправляем в группу пиццерии
            if target_pizzeria in self.pizzerias:
                await self.send_to_pizzeria(target_pizzeria, full_message, event)
                print(f"✅ ЗАКАЗ УСПЕШНО ОТПРАВЛЕН В ПИЦЦЕРИЮ '{target_pizzeria.upper()}'")
            else:
                print(f"⚠️ Пиццерия '{target_pizzeria}' не найдена в конфигурации")
                
        except Exception as e:
            print(f"❌ ОШИБКА ОБРАБОТКИ ЗАКАЗА: {e}")
            import traceback
            traceback.print_exc()
    
    def determine_pizzeria_by_restaurant(self, order_text):
        """Определяет пиццерию ТОЛЬКО по строке ресторана (для самовывоза)"""
        print("🔍 Ищу строку с рестораном...")
        
        # Ищем строку "Ресторан: ..." в любом регистре
        restaurant_match = re.search(r'Ресторан:\s*([^\n]+)', order_text, re.IGNORECASE)
        
        if not restaurant_match:
            print("   ❌ Строка 'Ресторан:' не найдена (это нормально для доставки)")
            return None
        
        restaurant_line = restaurant_match.group(1).strip()
        restaurant_lower = restaurant_line.lower()
        
        print(f"   Найдена строка ресторана: '{restaurant_line}'")
        
        # Проверяем каждую пиццерию по ключевым словам
        for pizzeria_name, info in self.pizzerias.items():
            for keyword in info['keywords']:
                if keyword.lower() in restaurant_lower:
                    print(f"   ✅ НАЙДЕНО СОВПАДЕНИЕ: '{keyword}' → {pizzeria_name}")
                    return pizzeria_name
        
        # Если не нашли по ключевым словам, ищем частичные совпадения
        print("   🔍 Ищу частичные совпадения...")
        
        if "набереж" in restaurant_lower:
            print(f"   ✅ Частичное совпадение 'набереж' → набережная")
            return "набережная"
        elif "сочинск" in restaurant_lower:
            print(f"   ✅ Частичное совпадение 'сочинск' → сочинская")
            return "сочинская"
        elif "шилкинск" in restaurant_lower:
            print(f"   ✅ Частичное совпадение 'шилкинск' → шилкинская")
            return "шилкинская"
        elif "восточн" in restaurant_lower or "pizza shop" in restaurant_lower:
            print(f"   ✅ Частичное совпадение 'восточный луч' или 'pizza shop' → восточный луч")
            return "восточный луч"
        
        print("   ❌ Не найдено совпадений в строке ресторана")
        return None
    
    def find_pizzeria_in_text(self, order_text):
        """Ищет пиццерию во всем тексте (запасной метод)"""
        print("🔍 Ищу пиццерию во всем тексте...")
        
        text_lower = order_text.lower()
        
        for pizzeria_name, info in self.pizzerias.items():
            for keyword in info['keywords']:
                if keyword.lower() in text_lower:
                    print(f"   ✅ Найдено в тексте: '{keyword}' → {pizzeria_name}")
                    return pizzeria_name
        
        return None
    
    def extract_delivery_address(self, order_text):
        """Извлекает адрес доставки из заказа"""
        try:
            if "Город:" in order_text:
                address_parts = []
                
                city_match = re.search(r'Город:\s*([^\n]+)', order_text)
                street_match = re.search(r'Улица:\s*([^\n]+)', order_text)
                house_match = re.search(r'Дом:\s*([^\n]+)', order_text)
                apartment_match = re.search(r'Квартира/офис:\s*([^\n]+)', order_text)
                
                if city_match:
                    city = city_match.group(1).strip()
                    if city and city.lower() != 'не указано':
                        address_parts.append(city)
                    else:
                        return "Не указан"
                
                if street_match:
                    street = street_match.group(1).strip()
                    if street and street.lower() != 'не указано':
                        address_parts.append(f"ул. {street}")
                    else:
                        return "Не указан"
                
                if house_match:
                    house = house_match.group(1).strip()
                    if house and house.lower() != 'не указано':
                        address_parts.append(f"д. {house}")
                    else:
                        return "Не указан"
                
                if apartment_match:
                    apartment = apartment_match.group(1).strip()
                    if apartment and apartment.lower() != 'не указано':
                        address_parts.append(f"кв. {apartment}")
                    # Квартиру оставляем пустой если не указана
                
                if address_parts:
                    full_address = ", ".join(address_parts)
                    print(f"📍 Извлечен адрес доставки: {full_address}")
                    return full_address
                else:
                    return "Не указан"
            
            return None
            
        except Exception as e:
            print(f"⚠️ Ошибка извлечения адреса: {e}")
            return "Не указан"
    
    async def send_to_pizzeria(self, pizzeria_name, message, original_event):
        """Отправляет заказ в группу пиццерии"""
        try:
            if pizzeria_name not in self.pizzerias:
                print(f"❌ Пиццерия '{pizzeria_name}' не найдена")
                return
            
            target_group_id = self.pizzerias[pizzeria_name]['telegram_id']
            
            print(f"📤 Отправляю заказ в группу '{pizzeria_name}'...")
            
            # Разбиваем длинное сообщение если нужно
            if len(message) > 4000:
                parts = self.split_message(message)
                for i, part in enumerate(parts, 1):
                    await self.client.send_message(target_group_id, part)
                    print(f"   Часть {i}/{len(parts)} отправлена")
                    await asyncio.sleep(0.5)
            else:
                await self.client.send_message(target_group_id, message)
                print(f"   Сообщение отправлено ({len(message)} символов)")
            
            # Отмечаем в исходной группе
            try:
                reply_text = f"✅ Заказ обработан и отправлен в пиццерию '{pizzeria_name}'"
                await original_event.reply(reply_text)
                print(f"   ✅ Ответ в исходной группе отправлен")
            except Exception as e:
                print(f"   ⚠️ Не удалось отправить ответ: {e}")
                
        except Exception as e:
            print(f"❌ Ошибка отправки в группу {pizzeria_name}: {e}")
    
    def split_message(self, text, max_length=4000):
        """Разбивает длинное сообщение на части"""
        parts = []
        while len(text) > max_length:
            split_at = text.rfind('\n', 0, max_length)
            if split_at == -1:
                split_at = max_length
            parts.append(text[:split_at])
            text = text[split_at:].lstrip()
        if text:
            parts.append(text)
        return parts
    
    async def start(self):
        """Запуск бота"""
        print("\n" + "="*60)
        print("🍕 PIZZA ORDER DISTRIBUTION BOT")
        print("="*60)
        print(f"Версия: 3.0 (Определение по строке ресторана)")
        print(f"Количество пиццерий: {len(self.pizzerias)}")
        print(f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
        print("="*60)
        
        if os.path.exists(f"{SESSION_NAME}.session"):
            print("✅ Найден файл сессии, пробуем авторизоваться...")
        else:
            print("🔐 Первый запуск, требуется авторизация в Telegram...")
            print("📱 На ваш телефон придет код подтверждения")
        
        # Запускаем клиент
        await self.client.start()
        
        # Информация о пользователе
        me = await self.client.get_me()
        print(f"✅ Авторизован как: {me.first_name} (@{me.username})")
        
        # Проверка доступов к группам
        print("\n🔍 Проверка доступов к группам пиццерий:")
        print("-" * 50)
        
        for pizzeria_name, info in self.pizzerias.items():
            try:
                entity = await self.client.get_entity(info['telegram_id'])
                title = getattr(entity, 'title', 'Без названия')
                print(f"   ✅ {pizzeria_name}: {title}")
            except Exception as e:
                print(f"   ❌ {pizzeria_name}: ошибка доступа - {str(e)[:50]}")
        
        print(f"\n👂 Ожидаю новые заказы в группе ID: {SOURCE_GROUP_ID}")
        print("="*60)
        print("Бот запущен и готов к работе! 🚀")
        print("="*60)
        
        # Бесконечное ожидание сообщений
        await self.client.run_until_disconnected()

# ============================================================================
# ФУНКЦИИ ПАРСИНГА
# ============================================================================

def parse_order_message(text):
    """Парсит сырое сообщение и преобразует в нужный формат"""
    if 'приложение' in text.lower():
        return parse_app_order(text)
    elif 'order #' in text.lower():
        return parse_website_order(text)
    else:
        return parse_generic_order(text)

def parse_app_order(text):
    """Парсит заказы из приложения (ВОЗВРАЩАЕМ ОРИГИНАЛЬНУЮ ЛОГИКУ)"""
    try:
        source = "Приложение"
        
        # Номер заказа - как в оригинале
        order_match = re.search(r'№(\d+)', text)
        order_number = order_match.group(1) if order_match else "Не указан"
        
        # Имя клиента - как в оригинале
        name_match = re.search(r'№\d+\s*\n([^\n]+)', text)
        customer_name = name_match.group(1).strip() if name_match else "Не указано"
        
        # Телефон - как в оригинале
        phone_match = re.search(r'(\+7\s?\(?\d{3}\)?\s?\d{3}[\s-]?\d{2}[\s-]?\d{2})', text)
        phone = phone_match.group(1) if phone_match else "Не указан"
        
        # Тип доставки - как в оригинале
        if 'платная доставка курьером' in text.lower():
            delivery_type = "Платная доставка курьером"
            address = extract_app_delivery_address(text)
        elif 'самовывоз' in text.lower():
            delivery_type = "Самовывоз из ресторана"
            restaurant_match = re.search(r'Ресторан:\s*([^\n]+)', text)
            address = restaurant_match.group(1).strip() if restaurant_match else ""
        else:
            delivery_type = "Не определен"
            address = ""
        
        # Время доставки - как в оригинале
        time_match = re.search(r'Время доставки:\s*([^\n]+)', text)
        delivery_time_type = time_match.group(1).strip() if time_match else "Ближайшее"
        
        if delivery_time_type == "К определенному времени":
            date_match = re.search(r'Время доставки \[ДАТА\]:\s*([^\n]+)', text)
            time_match = re.search(r'Время доставки \[ВРЕМЯ\]:\s*([^\n]+)', text)
            if date_match and time_match:
                date_str = date_match.group(1).strip()
                time_str = time_match.group(1).strip()
                try:
                    date_obj = datetime.strptime(date_str, '%Y-%m-%d')
                    formatted_date = date_obj.strftime('%d-%m')
                    delivery_time = f"Дата: {formatted_date} Время: {time_str}"
                except:
                    delivery_time = f"Дата: {date_str} Время: {time_str}"
            else:
                delivery_time = "К определенному времени"
        else:
            delivery_time = delivery_time_type
        
        # Способ оплаты
        payment = "Оплачено online"
        
        # Комментарий
        comment_match = re.search(r'Комментарий к заказу:\s*\n([^\n]*)', text)
        comment = comment_match.group(1).strip() if comment_match and comment_match.group(1).strip() else ""
        
        # СОСТАВ ЗАКАЗА - КАК В ОРИГИНАЛЕ
        items = []
        if "Состав заказа" in text:
            # Используем оригинальный паттерн
            items_section = re.search(r'Состав заказа\s*\n(.*?)\s*\n\s*\nИтого:', text, re.DOTALL)
            if items_section:
                items = re.findall(r'-([^\n]+)', items_section.group(1))
        
        items_text = "\n".join([f"-{item.strip()}" for item in items])
        
        # СУММА - УЛУЧШЕННЫЙ ПОИСК
        total = "Не указана"
        
        # Вариант 1: Оригинальный поиск
        total_match = re.search(r'Итого:\s*([\d.]+)', text)
        if total_match:
            total = total_match.group(1)
        else:
            # Вариант 2: Ищем "Итого:" и берем следующую строку
            lines = text.split('\n')
            for i, line in enumerate(lines):
                if 'итого:' in line.lower():
                    # Ищем число в этой строке после "Итого:"
                    match = re.search(r'итого:\s*([\d\.]+)', line, re.IGNORECASE)
                    if match:
                        total = match.group(1)
                        break
                    
                    # Если не нашли, берем следующую строку
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        # Ищем число в следующей строке
                        match = re.search(r'([\d\.]+)', next_line)
                        if match:
                            total = match.group(1)
                            break
        
        # Форматируем сообщение
        formatted_message = f"""{source} 
№{order_number}
{customer_name}
{phone}
{delivery_type}

{address}
Время доставки: {delivery_time}

{payment}
Комментарий к заказу:
{comment}

{items_text}

Итого: {total} р."""
        
        return formatted_message
        
    except Exception as e:
        print(f"⚠️ Ошибка парсинга заказа из приложения: {e}")
        return f"⚠️ Ошибка парсинга заказа\n\nОригинальный текст:\n{text}"

def extract_app_delivery_address(text):
    """Извлекает адрес доставки из заказа приложения"""
    try:
        address_parts = []
        city_match = re.search(r'Город:\s*([^\n]+)', text)
        street_match = re.search(r'Улица:\s*([^\n]+)', text)
        house_match = re.search(r'Дом:\s*([^\n]+)', text)
        apartment_match = re.search(r'Квартира/офис:\s*([^\n]+)', text)
        
        if city_match:
            city = city_match.group(1).strip()
            if city and city.lower() != 'не указано':
                address_parts.append(city)
            else:
                return "Не указан"
        
        if street_match:
            street = street_match.group(1).strip()
            if street and street.lower() != 'не указано':
                address_parts.append(f"ул. {street}")
            else:
                return "Не указан"
        
        if house_match:
            house = house_match.group(1).strip()
            if house and house.lower() != 'не указано':
                address_parts.append(f"д. {house}")
            else:
                return "Не указан"
        
        if apartment_match:
            apartment = apartment_match.group(1).strip()
            if apartment and apartment.lower() != 'не указано':
                address_parts.append(f"кв. {apartment}")
            # Квартиру оставляем пустой если не указана
        
        return ", ".join(address_parts) if address_parts else "Не указан"
        
    except Exception as e:
        print(f"⚠️ Ошибка извлечения адреса: {e}")
        return "Не указан"

def parse_website_order(text):
    """Парсит заказы с сайта"""
    source = "Сайт"
    
    order_match = re.search(r'Order #(\d+)', text)
    order_number = order_match.group(1) if order_match else "Не указан"
    
    name_match = re.search(r'Имя:\s*([^\n]+)', text)
    customer_name = name_match.group(1).strip() if name_match else "Не указано"
    
    phone_match = re.search(r'Телефон:\s*([^\n]+)', text)
    phone = phone_match.group(1).strip() if phone_match else "Не указан"
    
    delivery_type = "Самовывоз - бесплатно" if 'самовывоз' in text.lower() else "Доставка"
    
    address_match = re.search(r'Самовывоз:\s*([^\n]+)', text)
    address = address_match.group(1).strip() if address_match else "Не указан"
    
    time_match = re.search(r'Время_доставки:\s*([^\n]+)', text)
    delivery_time = time_match.group(1).strip() if time_match else "Ближайшее"
    
    payment = "Оплачено online"
    comment = ""
    
    items = []
    item_matches = re.findall(r'\d+\.\s*([^:\n]+?)\s*:\s*\d+', text)
    items = [item.strip() for item in item_matches]
    
    items_text = "\n".join([f"- {item}" for item in items]) if items else "Состав не указан"
    
    total_match = re.search(r'Payment Amount:\s*([\d.]+)', text)
    total = total_match.group(1) if total_match else "Не указана"
    
    formatted_message = f"""{source} 
№{order_number}
{customer_name}
{phone}
{delivery_type}

{address}
Время доставки: {delivery_time}

{payment}
Комментарий к заказу:
{comment}

{items_text}

Итого: {total} р."""
    
    return formatted_message

def parse_generic_order(text):
    """Парсит заказы в общем формате"""
    return f"Оригинальный текст заказа:\n\n{text}"

# ============================================================================
# ЗАПУСК БОТА
# ============================================================================

async def main():
    """Основная функция запуска"""
    print("="*60)
    print("🚀 ЗАПУСК СИСТЕМЫ РАСПРЕДЕЛЕНИЯ ЗАКАЗОВ")
    print("="*60)
    
    # Создаем бота
    bot = PizzaOrderBot(API_ID, API_HASH, SESSION_NAME, TWO_GIS_API_KEY)
    
    try:
        await bot.start()
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен пользователем")
    except Exception as e:
        print(f"\n❌ Критическая ошибка: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    asyncio.run(main())
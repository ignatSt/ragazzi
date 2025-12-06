import re
import requests
import urllib.parse
import time
from datetime import datetime
from geopy.distance import geodesic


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
    
    def find_fastest_route(self, start_addresses, destination_address):
        """Поиск самого быстрого маршрута"""
        print("=" * 60)
        print("🚗 2GIS ОПТИМИЗАТОР (ОЦЕНКА)")
        print("=" * 60)
        
        # Геокодируем назначение
        print(f"\n🎯 Назначение: {destination_address}")
        dest_coords = self.geocode_address(destination_address)
        if not dest_coords:
            print("❌ Не найден адрес назначения")
            return
        
        # Геокодируем стартовые адреса
        print(f"\n🔍 Стартовые адреса:")
        address_coords = {}
        for address in start_addresses:
            coords = self.geocode_address(address)
            if coords:
                address_coords[address] = coords
            time.sleep(0.5)
        
        if not address_coords:
            print("❌ Не найдены стартовые адреса")
            return
        
        # Оцениваем маршруты
        print(f"\n⏱️ Оценка маршрутов...")
        route_times = {}
        
        for address, coords in address_coords.items():
            print(f"\n📊 {address} → {destination_address}")
            duration, distance = self.estimate_route_time(coords, dest_coords)
            if duration:
                route_times[address] = duration
            time.sleep(0.3)
        
        # Результаты
        if route_times:
            best_address, best_time = min(route_times.items(), key=lambda x: x[1])
            
            # Ссылка на карту для лучшего маршрута
            best_coords = address_coords[best_address]
            map_url = self.get_route_map_url(best_coords, dest_coords)
            
            print("\n" + "=" * 60)
            print("🏆 РЕЗУЛЬТАТ:")
            print(f"🚀 Начинать с: {best_address}")
            print(f"⏱️ Примерное время: {best_time:.1f} минут")
            print(f"🗺️  Подробный маршрут: {map_url}")
            print("=" * 60)
            
            print(f"\n📊 Все варианты:")
            for addr, time_val in sorted(route_times.items(), key=lambda x: x[1]):
                print(f"   📍 {addr}: {time_val:.1f} мин")
                
            print(f"\n💡 Откройте ссылку выше для точного маршрута в 2GIS!")
        else:
            print("❌ Не удалось оценить маршруты")

def parse_order_message(text):
    """Парсит сырое сообщение и преобразует в нужный формат"""
    
    # Определяем источник
    if 'приложение' in text.lower():
        return parse_app_order(text)
    elif 'order #' in text.lower():
        return parse_website_order(text)
    else:
        return "Неизвестный формат заказа"

def parse_app_order(text):
    """ФИНАЛЬНАЯ РАБОЧАЯ ВЕРСИЯ — на основе твоего проверенного кода (декабрь 2025)"""
    source = "ПРИЛОЖЕНИЕ"

    # Номер заказа
    order_match = re.search(r'№\s*(\d+)', text)
    order_number = order_match.group(1) if order_match else "Не указан"

    # Имя клиента
    name_match = re.search(r'№\d+\s*\n([^\n]+)', text)
    customer_name = name_match.group(1).strip() if name_match else "Не указано"

    # Телефон
    phone_match = re.search(r'\+7\s*\(?\d{3}\)?[\s*-]?\d{3}[\s*-]?\d{2}[\s*-]?\d{2}', text)
    phone = phone_match.group(0) if phone_match else "Не указан"

    # Тип доставки и адрес
    if 'платная доставка курьером' in text.lower():
        delivery_type = "Платная доставка курьером"

        address_parts = ["Владивосток"]
        street = re.search(r'Улица:\s*([^\n]+)', text, re.I)
        house = re.search(r'Дом:\s*([^\n]+)', text, re.I)
        apt = re.search(r'Квартира/офис:\s*([^\n]+)', text, re.I)

        if street:
            address_parts.append(f"ул. {street.group(1).strip().capitalize()}")
        if house:
            address_parts.append(f"д. {house.group(1).strip()}")
        if apt and apt.group(1).strip() and apt.group(1).strip().lower() not in ['не указано', '']:
            address_parts.append(f"кв. {apt.group(1).strip()}")

        address = ", ".join(address_parts)
    else:
        delivery_type = "Самовывоз из ресторана"
        rest = re.search(r'Ресторан:\s*(.+)', text, re.I)
        address = rest.group(1).strip() if rest else "Не указан"

    # Время доставки
    delivery_time = "Ближайшее"
    if "к определенному времени" in text.lower():
        delivery_time = "К определенному времени"

    # Комментарий — берём всё до "Состав заказа"
    comment = "Нет"
    comment_match = re.search(r'Комментарий к заказу:[\s\n]*([^С\n].*?)(?=\nСостав заказа|$)', text, re.I | re.DOTALL)
    if comment_match:
        comment = comment_match.group(1).strip()
        comment = re.sub(r'^\*?\s*', '', comment, flags=re.MULTILINE).strip()
        if not comment or "промокод" in comment.lower():
            comment = comment if comment else "Нет"

    # Состав заказа — только между "Состав заказа" и "Итого:"
    items = []
    items_block = re.search(r'Состав заказа\s*\n(.*?)(?:\nИтого:|\nскидка:|$)', text, re.I | re.DOTALL)
    if items_block:
        raw_items = re.findall(r'[-*•]\s*(.+)', items_block.group(1))
        for item in raw_items:
            item = item.strip()
            if item and len(item) > 5 and not any(x in item.lower() for x in ["этаж", "подъезд", "позвонить", "домофон"]):
                items.append(item)

    items_text = "\n".join(f"- {item}" for item in items) if items else "- Состав не распознан"

    # ИТОГО — надёжно
    total = "Не указана"
    total_match = re.search(r'Итого:\s*([\d\s]+\.?\d*)', text, re.I)
    if total_match:
        total = total_match.group(1).strip().replace(" ", "")
    else:
        # Берём самое большое число с двумя знаками после точки
        prices = re.findall(r'([\d\s]+\.?\d{2})', text)
        candidates = [float(p.replace(" ", "").replace(",", ".")) for p in prices if 200 <= float(p.replace(" ", "").replace(",", ".")) <= 15000]
        if candidates:
            total = f"{max(candidates):.2f}".rstrip("0").rstrip(".") if "." in f"{max(candidates):.2f}" else str(int(max(candidates)))

    return f"""{source}
№{order_number}
{customer_name}
{phone}
{delivery_type}

Адрес: {address}
Время доставки: {delivery_time}

ОПЛАЧЕНО online
Комментарий: {comment}

{items_text}

ИТОГО: {total} ₽""".strip()

def parse_website_order(text):
    """Парсит заказы с сайта"""
    # Источник
    source = "Сайт"
    
    # Номер заказа
    order_match = re.search(r'Order #(\d+)', text)
    order_number = order_match.group(1) if order_match else "Не указан"
    
    # Имя клиента
    name_match = re.search(r'Имя:\s*([^\n]+)', text)
    customer_name = name_match.group(1).strip() if name_match else "Не указано"
    
    # Телефон (сохраняем оригинальный формат)
    phone_match = re.search(r'Телефон:\s*([^\n]+)', text)
    phone = phone_match.group(1).strip() if phone_match else "Не указан"
    
    # Тип доставки
    delivery_type = "Самовывоз - бесплатно" if 'самовывоз' in text.lower() else "Доставка"
    
    # Адрес самовывоза
    address_match = re.search(r'Самовывоз:\s*([^\n]+)', text)
    address = address_match.group(1).strip() if address_match else ""
    
    # Время доставки
    time_match = re.search(r'Время_доставки:\s*([^\n]+)', text)
    delivery_time = time_match.group(1).strip() if time_match else "Ближайшее"
    
    # Способ оплаты
    payment = "Оплачено online"
    
    # Комментарий (для сайта обычно нет комментария)
    comment = ""
    
    # Состав заказа
    items = []
    item_matches = re.findall(r'\d+\.\s*([^:\n]+?)\s*:\s*\d+', text)
    items = [item.strip() for item in item_matches]
    
    items_text = "\n".join([f"-{item}" for item in items])
    
    # Сумма
    total_match = re.search(r'Payment Amount:\s*([\d.]+)', text)
    total = total_match.group(1) if total_match else "Не указана"
    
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

def main():
    print("🔧 Тестирование парсера заказов из файла sms.txt")
    print("=" * 50)
    
    try:
        # Читаем файл
        with open('sms.txt', 'r', encoding='utf-8') as file:
            text = file.read()
        
        if not text.strip():
            print("Файл sms.txt пустой!")
            return
        
        print("📖 Содержимое файла:")
        print("=" * 30)
        print(text)
        print("=" * 30)
        
        # Парсим и выводим результат
        print("\n🎯 РЕЗУЛЬТАТ:")
        print("=" * 30)
        result = parse_order_message(text)
        print(result)
        print("=" * 30)
        
    except FileNotFoundError:
        print("❌ Файл sms.txt не найден!")
        print("Создайте файл sms.txt в той же папке, где находится этот скрипт")
    except Exception as e:
        print(f"❌ Ошибка при чтении файла: {e}")

if __name__ == '__main__':
    main()
import json
import os
from datetime import datetime
from pathlib import Path

import requests
from avito_sdk import AvitoClient
from jinja2 import Environment, FileSystemLoader

# ---------- Настройки ----------
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
SEEN_IDS_FILE = DATA_DIR / "seen_ids.json"
LISTINGS_FILE = DATA_DIR / "listings.json"
CONFIG_FILE = BASE_DIR / "config.json"
TEMPLATE_FILE = "template.html"

PROXY_LIST_URL = "https://raw.githubusercontent.com/komutan234/Proxy-List-Free/main/proxies/http.txt"
MAX_PROXY_ATTEMPTS = 15  # сколько прокси из списка пробовать за один запуск

DATA_DIR.mkdir(exist_ok=True)

# ---------- Загрузка конфигурации ----------
with open(CONFIG_FILE, "r", encoding="utf-8") as f:
    config = json.load(f)


# ---------- Получение рабочего клиента через перебор прокси ----------
def get_proxy_list():
    """Скачивает свежий список HTTP-прокси из публичного репозитория."""
    try:
        response = requests.get(PROXY_LIST_URL, timeout=15)
        response.raise_for_status()
        proxies = [line.strip() for line in response.text.splitlines() if line.strip()]
        return proxies
    except requests.RequestException as e:
        print(f"⚠️  Не удалось загрузить список прокси: {e}")
        return []


def get_working_client():
    """
    Перебирает прокси из списка и возвращает первый рабочий AvitoClient.
    Если ничего не сработало — возвращает None.
    """
    # Если в секретах задан AVITO_PROXY — сначала пробуем его (более надёжно)
    premium_proxy = os.environ.get("AVITO_PROXY")
    candidates = []
    if premium_proxy:
        candidates.append(premium_proxy)

    free_proxies = get_proxy_list()
    print(f"Загружено {len(free_proxies)} прокси из списка")
    for p in free_proxies[:MAX_PROXY_ATTEMPTS]:
        if not p.startswith("http"):
            candidates.append(f"http://{p}")
        else:
            candidates.append(p)

    if not candidates:
        print("❌ Нет ни одного прокси для попытки.")
        return None

    for proxy_url in candidates:
        print(f"🔎 Пробую прокси: {proxy_url}")
        try:
            client = AvitoClient(proxy=proxy_url)
            # Лёгкий тестовый запрос, чтобы проверить, что прокси не заблокирован
            next(iter(client.search(query="test", limit=1)))
            print(f"✅ Прокси работает: {proxy_url}")
            return client
        except StopIteration:
            # Запрос прошёл, но пустая выдача — считаем прокси рабочим
            print(f"✅ Прокси работает (пустая выдача): {proxy_url}")
            return client
        except Exception as e:
            print(f"❌ Прокси не сработал: {proxy_url} → {type(e).__name__}: {e}")
            continue

    print("❌ Ни один прокси не сработал.")
    return None


# ---------- Запуск ----------
client = get_working_client()

if client is None:
    print("Парсер не смог получить рабочий прокси. Завершаюсь с ошибкой.")
    raise SystemExit(1)

# ---------- Сбор объявлений ----------
items = list(client.search(
    query=config["query"],
    region=config.get("region"),
    min_price=config.get("min_price"),
    max_price=config.get("max_price"),
    delivery_only=config.get("delivery_only", False),
    limit=config.get("limit", 50),
))

# ---------- Загрузка ранее сохранённых ID ----------
if SEEN_IDS_FILE.exists():
    with open(SEEN_IDS_FILE, "r", encoding="utf-8") as f:
        seen_ids = set(json.load(f))
else:
    seen_ids = set()

# ---------- Формирование списков ----------
new_items = []
all_items = []

for item in items:
    record = {
        "id": item.id,
        "title": item.title,
        "price": item.price,
        "city": getattr(item, "city", None) or getattr(item, "location", None),
        "delivery": getattr(item, "delivery", False),
        "url": item.url,
        "published_at": getattr(item, "published_at", None) or getattr(item, "date", None),
        "is_new": item.id not in seen_ids,
    }
    all_items.append(record)
    if record["is_new"]:
        new_items.append(record)

# ---------- Сохранение ID для следующего запуска ----------
all_ids = {item["id"] for item in all_items}
seen_ids.update(all_ids)
with open(SEEN_IDS_FILE, "w", encoding="utf-8") as f:
    json.dump(list(seen_ids), f, ensure_ascii=False, indent=2)

# ---------- Сохранение данных для страницы ----------
with open(LISTINGS_FILE, "w", encoding="utf-8") as f:
    json.dump({
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "new_items": new_items,
        "all_items": all_items,
    }, f, ensure_ascii=False, indent=2)

# ---------- Генерация HTML ----------
env = Environment(loader=FileSystemLoader(str(BASE_DIR)))
template = env.get_template(TEMPLATE_FILE)

cities = sorted({item["city"] for item in all_items if item["city"]})

html = template.render(
    updated_at=datetime.now().strftime("%d.%m.%Y %H:%M"),
    new_items=new_items,
    all_items=all_items,
    cities=cities,
    query=config["query"],
)

output_path = BASE_DIR / "index.html"
with open(output_path, "w", encoding="utf-8") as f:
    f.write(html)

print(f"Готово: {len(all_items)} объявлений, из них новых — {len(new_items)}")

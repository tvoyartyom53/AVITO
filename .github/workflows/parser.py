import json
import os
from datetime import datetime
from pathlib import Path

from avito_sdk import AvitoClient
from jinja2 import Environment, FileSystemLoader

# ---------- Настройки ----------
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
SEEN_IDS_FILE = DATA_DIR / "seen_ids.json"
LISTINGS_FILE = DATA_DIR / "listings.json"
CONFIG_FILE = BASE_DIR / "config.json"
TEMPLATE_FILE = "template.html"

DATA_DIR.mkdir(exist_ok=True)

# ---------- Загрузка конфигурации ----------
with open(CONFIG_FILE, "r", encoding="utf-8") as f:
    config = json.load(f)

# ---------- Клиент Авито (с прокси, если задан в секретах) ----------
proxy = os.environ.get("AVITO_PROXY")  # например: http://user:pass@host:port
client = AvitoClient(proxy=proxy) if proxy else AvitoClient()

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
    # item.id — уникальный идентификатор объявления
    # item.title, item.price, item.city, item.delivery, item.url, item.published_at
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

# Города для выпадающего фильтра (уникальные из текущей выдачи)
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

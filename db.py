import pandas as pd, streamlit as st
from sqlalchemy import create_engine, text

DEFAULTS = dict(notify="9021724796", phone2="", address="", lat="", lon="", url="")
SEED = {
 "Laundry and ironing": "Wash & Fold|49|kg;Wash & Iron|99|kg;Steam Iron|15|piece;Iron Hand Press|12|piece;Dry Cleaning Starch|100|piece",
 "Dry clean, men": "Shirt / T-shirt|60;Trouser / Jeans|60;Blazer|179+;Suit 2 pcs|199+;Suit 3 pcs|249+;Jacket|169+;Sherwani|249+;Kurta ST|99+;Shirt ST|80+;Kurta DC|80+;Leather Jacket|300+",
 "Dry clean, women": "Saree Cotton|199+;Saree Work|250+;Saree Heavy|300+;Blouse / Dupatta|60+;Dress Cotton|149+;Dress Heavy|250+;Lehenga|300+;Pyjama / Palazzo|60+;Kurti|80+;Salwar|60+;T-shirt / Jeans (women)|60+",
 "Shoes": "Sport Shoes|199+|pair;Canvas Shoes|199+|pair;Leather Shoes|250+|pair",
 "Home": "Blanket|120|kg;Bed sheets|120+|kg;Quilt|140|kg;Curtains|120+|kg;Sofa cover|99|kg",
 "Sofa and helmet": "Sofa Cleaning|0|seat;Helmet Cleaning|0|helmet"}

@st.cache_resource
def engine():
    url = st.secrets.get("DATABASE_URL", "sqlite:///laundry.db")
    return create_engine(url.replace("postgres://", "postgresql://", 1), pool_pre_ping=True)

def run(sql, rows=None):
    with engine().begin() as c:
        c.execute(text(sql), rows or {})

def read(sql):
    with engine().connect() as c:
        return pd.read_sql(text(sql), c)

def init():
    run("CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT)")
    run("CREATE TABLE IF NOT EXISTS services (id INTEGER, category TEXT, name TEXT, price REAL, unit TEXT, starting BOOLEAN)")
    run("""CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, name TEXT, phone TEXT, address TEXT, pickup TEXT,
        slot TEXT, items TEXT, lat REAL, lon REAL, status TEXT, bill REAL, paid BOOLEAN)""")
    if read("SELECT * FROM services").empty:
        rows = []
        for cat, spec in SEED.items():
            for part in spec.split(";"):
                n, p, *u = part.split("|")
                rows.append(dict(category=cat, name=n, price=float(p.rstrip("+")), unit=u[0] if u else "piece", starting=p.endswith("+")))
        save_services(pd.DataFrame(rows))

def settings():
    return DEFAULTS | dict(read("SELECT k, v FROM settings").values.tolist())

def save_settings(values):
    for k, v in values.items():
        run("INSERT INTO settings VALUES (:k,:v) ON CONFLICT (k) DO UPDATE SET v=:v", dict(k=k, v=v))

def services():
    return read("SELECT * FROM services ORDER BY id")

def save_services(df):
    rows = [dict(id=i, category=str(r.category), name=str(r.name), price=float(r.price), unit=str(r.unit), starting=bool(r.starting))
            for i, r in enumerate(df.itertuples(index=False))]
    with engine().begin() as c:
        c.execute(text("DELETE FROM services"))
        if rows:
            c.execute(text("INSERT INTO services VALUES (:id,:category,:name,:price,:unit,:starting)"), rows)

def orders():
    return read("SELECT * FROM orders ORDER BY pickup DESC")

def add_order(o):
    run(f"INSERT INTO orders ({','.join(o)}) VALUES ({','.join(':'+k for k in o)})", o)
    return o

def update_order(oid, **f):
    run(f"UPDATE orders SET {','.join(k+'=:'+k for k in f)} WHERE id=:oid", f | {"oid": oid})

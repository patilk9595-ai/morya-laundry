import hmac, io, json, re, uuid, datetime as dt
from urllib.parse import quote, unquote, urlparse
import requests
import cv2, numpy as np
import folium, pandas as pd, qrcode, streamlit as st
from geopy.geocoders import Nominatim
from streamlit_folium import st_folium
import db, style

st.set_page_config(page_title="Morya Laundrylux", page_icon="🧺", layout="wide")
STATUS = ["Booking received", "Pickup assigned", "Clothes collected", "Washing", "Ironing",
          "Quality check", "Ready for delivery", "Out for delivery", "Delivered", "Cancelled"]
SLOTS = ["9 am - 12 pm", "12 - 4 pm", "4 - 8 pm"]
SHOP_ADDRESS = ("Flat B-17, Ground Floor, Aishwaryam Hamara Gaurav, Main Road, Chikhali, "
                "Pimpri-Chinchwad, District Pune 411062 (Survey No. 94)")
st.markdown("""<style>
.block-container{max-width:760px;padding-top:3.5rem}
.hero{background:linear-gradient(120deg,#0a3f99,#1673d1 60%,#2f9a2f);color:#fff;border-radius:18px;padding:16px 20px;margin:8px 0}
.hero b{font-size:1.4rem}
.stButton button,.stLinkButton a,.stDownloadButton button{border-radius:999px;border:2px solid #1673d1;font-weight:600}
.stButton button[kind="primary"]{background:linear-gradient(90deg,#0a4fb3,#2f8f1f);border:0;color:#fff}
[data-testid="stExpander"],[data-testid="stMetric"]{border:1px solid #1673d155;border-radius:14px;background:#1673d10d}
[data-testid="stMetric"]{padding:10px}
</style>""", unsafe_allow_html=True)
db.init()
cfg, services = db.settings(), db.services()
cfg["address"] = cfg["address"] or SHOP_ADDRESS

def valid(phone):
    return len(phone) == 10 and phone.isdigit() and phone[0] in "6789"

def wa(number, text):
    return f"https://wa.me/91{number}?text={quote(text)}"

def message(o):
    items = "\n".join(f"- {i['name']}: {i['qty']:g} {i['unit']}" for i in json.loads(o["items"]))
    bill = f"Bill: Rs {o['bill']:.0f} ({'paid' if o['paid'] else 'due'})" if o["bill"] is not None else f"Estimate: Rs {total(json.loads(o['items'])):.0f}"
    where = f"\nMap: https://maps.google.com/?q={o['lat']},{o['lon']}" if o["lat"] is not None else ""
    return (f"Morya Laundrylux\nOrder {o['id']}: {o['status']}\n{o['name']}, {o['phone']}\n"
            f"{o['address']}{where}\nPickup: {o['pickup']} ({o['slot']})\n{items}\n{bill}")

def total(items):
    return sum(i["qty"] * i["price"] for i in items)

def read_location(text):
    """Coordinates from '18.69, 73.81' or a Google Maps link; None if there are none."""
    url = re.search(r"https://\S+", text)
    if url:
        text = url.group()
        try:
            for _ in range(3):
                if urlparse(text).hostname not in ("maps.app.goo.gl", "goo.gl"):
                    break
                text = requests.get(text, allow_redirects=False, timeout=10).headers.get("location", "")
        except requests.RequestException:
            return None
        text = unquote(text)
    num = r"(-?\d{1,3}\.\d+)"
    for pattern in (f"!3d{num}!4d{num}", f"(?:[?&](?:q|query|destination)=|/search/){num},[ +]*{num}",
                    f"@{num},{num}", f"^\\s*{num}\\s*,\\s*{num}\\s*$"):
        if m := re.search(pattern, text):
            return float(m[1]), float(m[2])
    return None

@st.cache_data(ttl=86400, show_spinner=False)
def geocode(query):
    key = st.secrets.get("GOOGLE_MAPS_API_KEY", "")
    if key:
        reply = requests.post("https://places.googleapis.com/v1/places:searchText", timeout=10,
            headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "places.location"},
            json={"textQuery": query, "regionCode": "IN",
                  "locationBias": {"circle": {"center": {"latitude": 18.69, "longitude": 73.81}, "radius": 30000}}})
        reply.raise_for_status()
        places = reply.json().get("places")
        return (places[0]["location"]["latitude"], places[0]["location"]["longitude"]) if places else None
    finder = Nominatim(user_agent="morya-laundrylux")
    for q in (f"{query}, Pimpri-Chinchwad", f"{query}, Pune", query):
        if hit := finder.geocode(q, country_codes="in", timeout=10):
            return (hit.latitude, hit.longitude)
    return None

def show_map(key, spot):
    m = folium.Map(location=spot or [18.69, 73.81], zoom_start=16 if spot else 13)
    if spot:
        folium.Marker(spot).add_to(m)
    return st_folium(m, height=300, use_container_width=True, key=f"{key}{spot}", returned_objects=["last_clicked"])

def pick_location(key, saved=None):
    query = st.text_input("Search area or society, or paste a Google Maps link", key=f"{key}_q")
    if st.button("Search map", key=f"{key}_b") and query:
        try:
            found = read_location(query) or geocode(query)
            if found:
                st.session_state[key] = found
            else:
                st.warning("Not found. Search your area (for example, Chikhali) and tap your building, "
                           "or paste the location from Google Maps.")
        except Exception:
            st.warning("Map search is unavailable right now. Tap the map instead.")
    spot = st.session_state.get(key) or saved
    c = (show_map(key, spot) or {}).get("last_clicked")
    if c and (c["lat"], c["lng"]) != spot:
        st.session_state[key] = (c["lat"], c["lng"])
        st.rerun()
    return spot

def qr_png(data):
    buf = io.BytesIO()
    qrcode.make(data).save(buf, format="PNG")
    return buf.getvalue()

def order_link(oid):
    return f"{cfg['url'].rstrip('/')}/?order={oid}" if cfg["url"] else oid

def scan_qr(key):
    if not st.checkbox("Scan order QR code with camera", key=f"{key}_on"):
        return ""
    photo = st.camera_input("Point the camera at the QR code", key=key)
    if not photo:
        return ""
    image = cv2.imdecode(np.frombuffer(photo.getvalue(), np.uint8), cv2.IMREAD_COLOR)
    data = cv2.QRCodeDetector().detectAndDecode(image)[0]
    if not data:
        st.warning("Could not read the code. Hold it closer and retake.")
    return data.split("order=")[-1].strip().upper()

def clean_phone(text):
    return "".join(ch for ch in text if ch.isdigit())[-10:]

def row_dict(row):
    return {k: (None if pd.isna(v) else v) for k, v in row.to_dict().items()}

def book():
    st.subheader("Book a pickup")
    st.caption("Enter pieces, pairs, kg or seats. Prices marked + are starting prices.")
    items = []
    for cat, group in services.groupby("category", sort=False):
        label, pictures = style.category(cat)
        with st.expander(label):
            st.markdown(pictures, unsafe_allow_html=True)
            for r in group.itertuples():
                price = f"₹{r.price:g}{'+' if r.starting else ''}/{r.unit}" if r.price else "price on inspection"
                q = st.number_input(f"{r.name} ({price})", 0.0, 500.0, 0.0, 0.5 if r.unit == "kg" else 1.0, format="%g", key=f"q{r.id}")
                if q:
                    items.append(dict(name=r.name, unit=r.unit, price=r.price, qty=q))
    st.metric("Estimate", f"₹{total(items):.0f}")
    name = st.text_input("Name")
    phone = st.text_input("Mobile number (10 digits)", st.query_params.get("mobile", ""), max_chars=10)
    address = st.text_area("Pickup address with landmark and PIN code")
    day = st.date_input("Pickup date", min_value=dt.date.today())
    slot = st.selectbox("Time slot", SLOTS)
    st.write("Tap the map to mark your pickup location (optional).")
    spot = pick_location("customer_map")
    if spot:
        st.success("Location marked.")
    if st.button("Create booking", type="primary", width="stretch"):
        if not (items and name.strip() and valid(phone) and address.strip()):
            st.error("Add at least one item, your name, a valid mobile number and address.")
        else:
            st.session_state.last = db.add_order(dict(
                id="ML" + uuid.uuid4().hex[:6].upper(), name=name.strip(), phone=phone,
                address=address.strip(), pickup=str(day), slot=slot, items=json.dumps(items),
                lat=spot[0] if spot else None, lon=spot[1] if spot else None,
                status=STATUS[0], bill=None, paid=False))
    if o := st.session_state.get("last"):
        st.success(f"Booking saved. Your order ID is {o['id']}. Keep it for tracking.")
        st.link_button("1. Send booking to the shop", wa(cfg["notify"], message(o)), use_container_width=True)
        received = f"Order received. Thank you for choosing Morya Laundrylux.\n\n{message(o)}"
        st.link_button("2. Save 'Order received' to my WhatsApp", wa(o["phone"], received), use_container_width=True)
        code = qr_png(order_link(o["id"]))
        st.image(code, width=180, caption=f"Order QR: {o['id']}")
        st.download_button("Download order QR", code, f"{o['id']}.png")

def track():
    st.subheader("Track your order")
    admin_on = st.session_state.get("admin")
    scanned = scan_qr("track_scan")
    phone = clean_phone(st.text_input("Mobile number", key="tp"))
    oid = st.text_input("Order ID", scanned or st.query_params.get("order", "")).strip().upper()
    st.button("Search order", type="primary")
    if not (phone or oid):
        return
    if not admin_on and not (phone and oid):
        st.info("Enter both your mobile number and order ID.")
        return
    rows = db.orders()
    if phone:
        rows = rows[rows.phone == phone]
    if oid:
        rows = rows[rows.id == oid]
    if rows.empty:
        st.warning("No order found. Check the details.")
    for _, r in rows.iterrows():
        st.text(message(row_dict(r)))
        st.progress(0 if r.status == "Cancelled" else (STATUS.index(r.status) + 1) / (len(STATUS) - 1), text=r.status)

def price_list():
    st.subheader("Price list")
    st.caption("Prices marked + are starting prices. The final bill is confirmed after pickup.")
    for cat, group in services.groupby("category", sort=False):
        label, _ = style.category(cat)
        st.markdown(f"**{label}**")
        st.dataframe(pd.DataFrame({
            "Item": group.name,
            "Price": [f"₹{r.price:g}{'+' if r.starting else ''}" if r.price else "On inspection" for r in group.itertuples()],
            "Per": group.unit}), hide_index=True, width="stretch")

def how_it_works():
    st.subheader("How it works")
    st.markdown("""
1. **Choose items** under Book pickup and check the estimate.
2. **Schedule** a pickup date, time slot, address and map location.
3. **Confirm** and send the booking to us on WhatsApp.
4. **Track** it with your mobile number and order ID, or scan the order QR code.
5. **Receive** your clean clothes at your doorstep.
""")
    st.subheader("About Morya Laundrylux")
    st.write("Laundry, dry cleaning, press and steam press, plus helmet, shoe and sofa cleaning, with doorstep pickup.")

def contact():
    st.subheader("Visit or call us")
    st.write(cfg["address"] or "Shop address coming soon.")
    st.write("Phone: " + ", ".join(x for x in (cfg["notify"], cfg["phone2"]) if x))
    if cfg["lat"]:
        spot = [float(cfg["lat"]), float(cfg["lon"])]
        show_map("shop_view", tuple(spot))
        st.link_button("Get directions", f"https://maps.google.com/?q={spot[0]},{spot[1]}")

def admin():
    password = st.secrets.get("ADMIN_PASSWORD", "")
    if not password:
        return st.info("Set ADMIN_PASSWORD in Streamlit secrets to enable admin access.")
    if not st.session_state.get("admin"):
        entered = st.text_input("Admin password", type="password")
        if st.button("Log in"):
            if hmac.compare_digest(entered.encode(), password.encode()):
                st.session_state.admin = True
                st.rerun()
            st.error("Wrong password.")
        return
    if st.button("Log out"):
        st.session_state.admin = False
        st.rerun()
    section = st.radio("Section", ["Dashboard", "Orders", "Rates", "Shop and QR"], horizontal=True)
    df = db.orders()
    if section == "Dashboard":
        a, b, c, d = st.columns(4)
        a.metric("Orders", len(df))
        b.metric("Open", int((~df.status.isin(["Delivered", "Cancelled"])).sum()))
        live = df[df.status != "Cancelled"]
        c.metric("Collected ₹", f"{live[live.paid.astype(bool)].bill.fillna(0).sum():.0f}")
        d.metric("Due ₹", f"{live[~live.paid.astype(bool)].bill.fillna(0).sum():.0f}")
        if len(df):
            st.bar_chart(df.status.value_counts())
            st.download_button("Download orders (CSV)", df.to_csv(index=False), "orders.csv")
    elif section == "Orders":
        scanned = scan_qr("admin_scan")
        term = st.text_input("Search by order ID, name or mobile", scanned).strip().lower()
        found = df[(df.id + " " + df.name + " " + df.phone).str.lower().str.contains(term, regex=False)] if len(df) else df
        if found.empty:
            st.info("No matching orders.")
        else:
            labels = {r.id: f"{r.id} · {r.name} · {r.status}" for r in found.itertuples()}
            oid = st.selectbox("Order", list(labels), format_func=labels.get)
            o = row_dict(df[df.id == oid].iloc[0])
            st.text(message(o))
            status = st.selectbox("Status", STATUS, STATUS.index(o["status"]), key=f"s{oid}")
            st.write("Actual collected items (add or edit rows)")
            got = st.data_editor(pd.DataFrame(json.loads(o["items"])), num_rows="dynamic", key=f"i{oid}")
            got = got.dropna().to_dict("records")
            st.caption(f"Calculated from items: ₹{total(got):.0f}")
            bill = st.number_input("Final bill ₹ (0 = not billed)", 0.0, value=float(o["bill"] or 0), key=f"b{oid}")
            paid = st.checkbox("Payment received", bool(o["paid"]), key=f"p{oid}")
            if st.button("Save order"):
                db.update_order(oid, status=status, items=json.dumps(got), bill=bill or None, paid=paid)
                st.rerun()
            st.link_button("Send saved update to customer", wa(o["phone"], message(o)))
            goal = f"{o['lat']},{o['lon']}" if o["lat"] is not None else o["address"]
            start = f"{cfg['lat']},{cfg['lon']}" if cfg["lat"] else cfg["address"]
            st.link_button("Navigate from shop to pickup",
                           f"https://www.google.com/maps/dir/?api=1&origin={quote(start)}&destination={quote(goal)}")
    elif section == "Rates":
        edited = st.data_editor(services.drop(columns="id"), num_rows="dynamic", width="stretch")
        if st.button("Save rates"):
            clean = edited.dropna(subset=["category", "name", "price", "unit"]).fillna({"starting": False})
            db.save_services(clean)
            st.rerun()
    else:
        notify = st.text_input("WhatsApp number for bookings", cfg["notify"], max_chars=10)
        phone2 = st.text_input("Second mobile number", cfg["phone2"], max_chars=10)
        address = st.text_area("Shop address", cfg["address"])
        url = st.text_input("Public app link (for the QR code)", cfg["url"])
        st.write("Search or tap the map to set the shop location, then save.")
        saved = [float(cfg["lat"]), float(cfg["lon"])] if cfg["lat"] else None
        spot = pick_location("shop_map", saved)
        if st.button("Save shop details"):
            if not valid(notify) or (phone2 and not valid(phone2)):
                st.error("Enter valid 10-digit mobile numbers.")
            else:
                new = dict(notify=notify, phone2=phone2, address=address, url=url.strip())
                if spot:
                    new.update(lat=str(spot[0]), lon=str(spot[1]))
                db.save_settings(new)
                st.rerun()
        if cfg["url"]:
            st.image(qr_png(cfg["url"]), width=220, caption="Booking QR")
            st.download_button("Download QR code", qr_png(cfg["url"]), "booking-qr.png")

style.hero()
style.decorate()
pages = {"Book pickup": book, "Track order": track, "Price list": price_list, "How it works": how_it_works, "Contact": contact, "Admin": admin}
pages[st.radio("Menu", list(pages), index=1 if "order" in st.query_params else 0, horizontal=True, label_visibility="collapsed")]()
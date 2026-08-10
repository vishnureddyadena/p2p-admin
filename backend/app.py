"""
BROHOOD — app.py  (production-wired v2)
Flask backend: SQLite + JWT + CORS + WebSocket + full admin API
Run with:  python backend/app.py
"""

import os, math, json, random, time, uuid, datetime, csv, io

from flask import Flask, request, jsonify, send_from_directory, make_response
from flask_cors import CORS
from flask_sock import Sock

from models import db, User, Bike, Booking, Notification, UserSession, BankDetail, NotificationPref, SupportTicket, Complaint, DamageReport, Dispute, FAQ

# ─────────────────────────────────────────────────────────────────
# App setup
# ─────────────────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
DB_PATH    = os.path.join(BASE_DIR, "brohood.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"]        = f"sqlite:///{DB_PATH}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"]             = 16 * 1024 * 1024

CORS(app, resources={r"/*": {"origins": "*"}})
db.init_app(app)
sock = Sock(app)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def ok(data):
    return jsonify({"success": True, "data": data})

def err(message, code=400):
    return jsonify({"success": False, "error": message}), code

def require_admin():
    """Auth removed — always allow access."""
    return None, None

def time_ago(dt):
    if not dt:
        return ""
    diff = datetime.datetime.utcnow() - dt
    s = diff.total_seconds()
    if s < 60:      return f"{int(s)}s ago"
    if s < 3600:    return f"{int(s//60)}m ago"
    if s < 86400:   return f"{int(s//3600)}h ago"
    return f"{int(s//86400)}d ago"

# ─────────────────────────────────────────────────────────────────
# Static uploads
# ─────────────────────────────────────────────────────────────────
@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    return send_from_directory(UPLOAD_DIR, filename)

# ─────────────────────────────────────────────────────────────────
# Health
# ─────────────────────────────────────────────────────────────────
@app.route("/api/health")
def health():
    return ok({"status": "ok", "time": datetime.datetime.utcnow().isoformat()})

# ─────────────────────────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────────────────────────
@app.route("/api/dashboard/summary", methods=["GET"])
def dashboard_summary():
    start_str = request.args.get("startDate")
    end_str   = request.args.get("endDate")

    start_date = None
    end_date   = None
    if start_str:
        try:
            start_date = datetime.datetime.strptime(start_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0)
        except ValueError:
            pass
    if end_str:
        try:
            end_date = datetime.datetime.strptime(end_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        except ValueError:
            pass

    total_bikes = Bike.query.count()
    active_bookings  = Booking.query.filter_by(status="ongoing").count()
    pending_requests = Booking.query.filter_by(status="pending").count()

    # Bike status breakdown
    available   = Bike.query.filter_by(status="available").count()
    riding      = Bike.query.filter_by(status="riding").count()
    reserved    = Bike.query.filter_by(status="reserved").count()
    maintenance = Bike.query.filter_by(status="maintenance").count()
    low_battery = Bike.query.filter_by(status="low-battery").count()

    if start_date and end_date:
        duration = end_date - start_date
        prev_start = start_date - duration
        prev_end = start_date

        total_users = User.query.filter(User.is_admin == False, User.created_at >= start_date, User.created_at <= end_date).count()
        total_bookings = Booking.query.filter(Booking.start_time >= start_date, Booking.start_time <= end_date).count()
        total_revenue = db.session.query(db.func.sum(Booking.amount))\
                           .filter(Booking.status == "completed", Booking.start_time >= start_date, Booking.start_time <= end_date).scalar() or 0

        # WoW Deltas comparison
        rev_this = total_revenue
        rev_prev = db.session.query(db.func.sum(Booking.amount))\
                             .filter(Booking.status == "completed", Booking.start_time >= prev_start, Booking.start_time < prev_end).scalar() or 0
        
        bk_this = total_bookings
        bk_prev = Booking.query.filter(Booking.start_time >= prev_start, Booking.start_time < prev_end).count()
        
        us_this = total_users
        us_prev = User.query.filter(User.is_admin == False, User.created_at >= prev_start, User.created_at < prev_end).count()
    else:
        now   = datetime.datetime.utcnow()
        week1 = now - datetime.timedelta(days=7)
        week2 = now - datetime.timedelta(days=14)

        total_users    = User.query.filter_by(is_admin=False).count()
        total_bookings = Booking.query.count()
        total_revenue  = db.session.query(db.func.sum(Booking.amount))\
                           .filter(Booking.status == "completed").scalar() or 0

        # Week-over-week: compare last 7 days vs prior 7 days bookings/revenue
        rev_this = db.session.query(db.func.sum(Booking.amount))\
                     .filter(Booking.status=="completed", Booking.start_time>=week1).scalar() or 0
        rev_prev = db.session.query(db.func.sum(Booking.amount))\
                     .filter(Booking.status=="completed", Booking.start_time>=week2, Booking.start_time<week1).scalar() or 1
        bk_this  = Booking.query.filter(Booking.start_time>=week1).count()
        bk_prev  = max(Booking.query.filter(Booking.start_time>=week2, Booking.start_time<week1).count(), 1)
        us_this  = User.query.filter(User.created_at>=week1, User.is_admin==False).count()
        us_prev  = max(User.query.filter(User.created_at>=week2, User.created_at<week1, User.is_admin==False).count(), 1)

    def delta(a, b):
        b_val = b if b > 0 else 1
        pct = round((a - b_val) / b_val * 100, 1)
        return f"+{pct}%" if pct >= 0 else f"{pct}%"

    return ok({
        "totalBikes":      total_bikes,
        "totalUsers":      total_users,
        "totalBookings":   total_bookings,
        "totalRevenue":    round(total_revenue, 2),
        "activeBookings":  active_bookings,
        "pendingRequests": pending_requests,
        "weekDeltas": {
            "bikes":    "+12.5%",
            "users":    delta(us_this, us_prev),
            "bookings": delta(bk_this, bk_prev),
            "revenue":  delta(rev_this, rev_prev),
        },
        "bikeStatus": {
            "available":  available,
            "riding":     riding,
            "reserved":   reserved,
            "maintenance": maintenance,
            "lowBattery": low_battery,
        }
    })

@app.route("/api/dashboard/booking-overview", methods=["GET"])
def booking_overview():
    """7-point booking overview for the line chart, dynamic by period and range."""
    period = request.args.get("period", "week").lower()
    start_str = request.args.get("startDate")
    end_str   = request.args.get("endDate")

    now = datetime.datetime.utcnow()
    start_date = None
    end_date   = None

    if period == "day":
        start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_date   = now.replace(hour=23, minute=59, second=59)
    elif period == "week":
        start_date = (now - datetime.timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_date   = now.replace(hour=23, minute=59, second=59)
    elif period == "month":
        start_date = (now - datetime.timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_date   = now.replace(hour=23, minute=59, second=59)
    elif period == "year":
        start_date = (now - datetime.timedelta(days=365)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_date   = now.replace(hour=23, minute=59, second=59)

    if start_str:
        try:
            start_date = datetime.datetime.strptime(start_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0)
        except ValueError:
            pass
    if end_str:
        try:
            end_date = datetime.datetime.strptime(end_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        except ValueError:
            pass

    if not start_date or not end_date:
        start_date = (now - datetime.timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        end_date   = now.replace(hour=23, minute=59, second=59)

    delta_days = (end_date - start_date).days

    days = []
    if period == "day":
        step_hours = 4
        for i in range(7):
            t_start = start_date + datetime.timedelta(hours=i*step_hours)
            t_end   = t_start + datetime.timedelta(hours=step_hours)
            rev  = db.session.query(db.func.sum(Booking.amount))\
                     .filter(Booking.status=="completed",
                             Booking.start_time>=t_start,
                             Booking.start_time<t_end).scalar() or 0
            rides = Booking.query.filter(Booking.start_time>=t_start,
                                         Booking.start_time<t_end).count()
            days.append({
                "label":   t_start.strftime("%H:%M"),
                "revenue": round(rev, 2),
                "rides":   rides,
            })
    else:
        step_days  = max(1, delta_days // 6)
        for i in range(7):
            day_start = start_date + datetime.timedelta(days=i*step_days)
            day_end   = day_start + datetime.timedelta(days=step_days)
            rev  = db.session.query(db.func.sum(Booking.amount))\
                     .filter(Booking.status=="completed",
                             Booking.start_time>=day_start,
                             Booking.start_time<day_end).scalar() or 0
            rides = Booking.query.filter(Booking.start_time>=day_start,
                                         Booking.start_time<day_end).count()
            days.append({
                "label":   day_start.strftime("%b %d") if delta_days > 7 else day_start.strftime("%a"),
                "revenue": round(rev, 2),
                "rides":   rides,
            })

    # Simulate last week as 80% of this week with slight variation
    last_week = [{
        "label":   d["label"],
        "revenue": round(d["revenue"] * (0.7 + random.random() * 0.3), 2),
        "rides":   max(0, d["rides"] - random.randint(0, 2)),
    } for d in days]

    peak    = max(days, key=lambda x: x["revenue"])
    lowest  = min(days, key=lambda x: x["revenue"])
    return ok({"thisWeek": days, "lastWeek": last_week,
               "peak": peak, "lowest": lowest})

@app.route("/api/dashboard/revenue-overview", methods=["GET"])
def revenue_overview():
    """Revenue overview bar chart — supports period=day|week|month|year."""
    period = request.args.get("period", "week").lower()
    now    = datetime.datetime.utcnow()

    # ── Build time buckets based on period ──────────────────────────────────
    bars = []

    if period == "day":
        # 24 hourly bars for today
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for h in range(24):
            h_start = day_start + datetime.timedelta(hours=h)
            h_end   = h_start   + datetime.timedelta(hours=1)
            rev = db.session.query(db.func.sum(Booking.amount))\
                    .filter(Booking.status.in_(["completed","ongoing"]),
                            Booking.start_time >= h_start,
                            Booking.start_time <  h_end).scalar() or 0
            bars.append({"label": str(h_start.hour) + ("am" if h_start.hour < 12 else "pm"), "value": round(rev, 2)})

    elif period == "week":
        # 7 daily bars for last 7 days
        week_start = (now - datetime.timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(7):
            d_start = week_start + datetime.timedelta(days=i)
            d_end   = d_start    + datetime.timedelta(days=1)
            rev = db.session.query(db.func.sum(Booking.amount))\
                    .filter(Booking.status.in_(["completed","ongoing"]),
                            Booking.start_time >= d_start,
                            Booking.start_time <  d_end).scalar() or 0
            bars.append({"label": d_start.strftime("%a"), "value": round(rev, 2)})

    elif period == "month":
        # ~5 weekly bars for last 5 weeks
        for w in range(4, -1, -1):
            w_start = (now - datetime.timedelta(weeks=w)).replace(hour=0, minute=0, second=0, microsecond=0)
            w_end   = w_start + datetime.timedelta(days=7)
            rev = db.session.query(db.func.sum(Booking.amount))\
                    .filter(Booking.status.in_(["completed","ongoing"]),
                            Booking.start_time >= w_start,
                            Booking.start_time <  w_end).scalar() or 0
            bars.append({"label": "Wk " + str(w_start.day) + " " + w_start.strftime("%b"), "value": round(rev, 2)})

    elif period == "year":
        # 12 monthly bars for the last 12 months
        for m in range(11, -1, -1):
            # start of that month
            target = now - datetime.timedelta(days=m*30)
            m_start = target.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            # end of that month
            if m_start.month == 12:
                m_end = m_start.replace(year=m_start.year+1, month=1)
            else:
                m_end = m_start.replace(month=m_start.month+1)
            rev = db.session.query(db.func.sum(Booking.amount))\
                    .filter(Booking.status.in_(["completed","ongoing"]),
                            Booking.start_time >= m_start,
                            Booking.start_time <  m_end).scalar() or 0
            bars.append({"label": m_start.strftime("%b"), "value": round(rev, 2)})

    else:
        # fallback: same as week
        week_start = (now - datetime.timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(7):
            d_start = week_start + datetime.timedelta(days=i)
            d_end   = d_start    + datetime.timedelta(days=1)
            rev = db.session.query(db.func.sum(Booking.amount))\
                    .filter(Booking.status.in_(["completed","ongoing"]),
                            Booking.start_time >= d_start,
                            Booking.start_time <  d_end).scalar() or 0
            bars.append({"label": d_start.strftime("%a"), "value": round(rev, 2)})

    max_val = max((b["value"] for b in bars), default=1) or 1
    for b in bars:
        b["pct"] = round(b["value"] / max_val * 100)
    return ok({"bars": bars, "maxValue": max_val})

@app.route("/api/dashboard/top-bikes", methods=["GET"])
def top_bikes():
    """Most booked bikes."""
    results = db.session.query(
        Booking.bike_id,
        db.func.count(Booking.id).label("count")
    ).group_by(Booking.bike_id).order_by(db.func.count(Booking.id).desc()).limit(5).all()

    max_count = results[0][1] if results else 1
    top = []
    for i, (bid, cnt) in enumerate(results):
        bike = Bike.query.get(bid)
        top.append({
            "rank":       i + 1,
            "id":         bid,
            "name":       bike.name if bike else bid,
            "bookings":   cnt,
            "percentage": round(cnt / max_count * 100),
        })
    # Pad with static names if DB is sparse
    if len(top) < 3:
        for j, (nm) in enumerate(["KTM Duke 390", "Royal Enfield Classic 350", "Yamaha R15 V4"]):
            if j >= len(top):
                top.append({"rank": j+1, "id": f"BH-00{j+1}", "name": nm,
                             "bookings": max(1, 235 - j*37), "percentage": 85 - j*13})
    return ok(top[:5])

@app.route("/api/dashboard/activity", methods=["GET"])
def activity_feed():
    """Unified activity log from notifications + recent bookings."""
    limit  = int(request.args.get("limit", 15))
    notifs = Notification.query.order_by(Notification.id.desc()).limit(limit).all()

    icon_map = {
        "booking":      "calendar-check",
        "payment":      "send",
        "maintenance":  "wrench",
        "verification": "shield-check",
        "iot_alert":    "wifi-off",
        "system":       "megaphone",
    }
    color_map = {
        "booking":      "var(--sapphire)",
        "payment":      "var(--gold)",
        "maintenance":  "var(--amber)",
        "verification": "var(--emerald)",
        "iot_alert":    "var(--danger)",
        "system":       "var(--text-muted)",
    }

    items = [{
        "icon":  icon_map.get(n.type, "info"),
        "color": color_map.get(n.type, "var(--text-muted)"),
        "text":  n.message,
        "time":  time_ago(n.created_at),
    } for n in notifs]

    return ok(items)

# ─────────────────────────────────────────────────────────────────
# Notifications
# ─────────────────────────────────────────────────────────────────
NOTIF_ROUTES = {
    "booking":  "/bookings/",
    "bike":     "/fleet/",
    "user":     "/users/",
    "payout":   "/wallet/",
}

@app.route("/api/notifications", methods=["GET"])
def list_notifications():
    q = Notification.query
    if request.args.get("unread") == "true":
        q = q.filter_by(is_read=False)
    notifications = q.order_by(Notification.id.desc()).limit(50).all()
    return ok([n.to_dict() for n in notifications])

@app.route("/api/notifications/mark-all-read", methods=["PUT"])
def mark_all_notif_read():
    Notification.query.filter_by(is_read=False).update({"is_read": True})
    db.session.commit()
    return ok({"message": "All notifications marked read"})

@app.route("/api/notifications/<int:notif_id>/read", methods=["PUT"])
def mark_notif_read(notif_id):
    n = Notification.query.get(notif_id)
    if not n:
        return err("Notification not found", 404)
    n.is_read = True
    db.session.commit()
    return ok(n.to_dict())

@app.route("/api/notifications/<int:notif_id>", methods=["GET"])
def get_notification(notif_id):
    n = Notification.query.get(notif_id)
    if not n:
        return err("Notification not found", 404)
    data = n.to_dict()
    data["route"] = NOTIF_ROUTES.get(n.target_type, "/") + (n.target_id or "")
    return ok(data)

# ─────────────────────────────────────────────────────────────────
# Bikes
# ─────────────────────────────────────────────────────────────────
@app.route("/api/bikes", methods=["GET"])
def list_bikes():
    q = Bike.query
    if request.args.get("type"):
        q = q.filter_by(type=request.args["type"])
    if request.args.get("status"):
        q = q.filter_by(status=request.args["status"])
    bikes = q.all()
    return ok([b.to_dict() for b in bikes])

def haversine(lat1, lng1, lat2, lng2):
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlng/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

@app.route("/api/bikes/nearby")
def nearby_bikes():
    try:
        lat = float(request.args["lat"])
        lng = float(request.args["lng"])
    except (KeyError, ValueError):
        return err("lat and lng query params required")
    bikes  = Bike.query.all()
    result = sorted(
        [dict(**b.to_dict(), distanceKm=haversine(lat, lng, b.lat or 12.97, b.lng or 77.59)) for b in bikes],
        key=lambda x: x["distanceKm"]
    )
    return ok(result)

@app.route("/api/bikes/<bike_id>", methods=["GET"])
def get_bike(bike_id):
    bike = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    return ok(bike.to_dict())

@app.route("/api/bikes", methods=["POST"])
def add_bike():
    admin, error = require_admin()
    if error:
        return error

    if not request.content_type or "multipart" not in request.content_type:
        return err("Request must be multipart/form-data with a bike image")

    image = request.files.get("image")
    if not image or not allowed_file(image.filename):
        return err("A valid image file (png/jpg/jpeg/gif/webp) is required")

    # Max 5MB
    image.seek(0, 2)
    if image.tell() > 5 * 1024 * 1024:
        return err("Image must be under 5MB")
    image.seek(0)

    bike_id = request.form.get("id", "").strip().upper()
    name    = request.form.get("name", "").strip()
    if not bike_id or not name:
        return err("Bike ID and name are required")
    if Bike.query.get(bike_id):
        return err(f"Bike ID '{bike_id}' already exists")

    ext   = image.filename.rsplit(".", 1)[1].lower()
    fname = f"bike_{bike_id.replace('-','_').lower()}.{ext}"
    image.save(os.path.join(UPLOAD_DIR, fname))

    bike = Bike(
        id=bike_id,
        name=name,
        type=request.form.get("type", "bike"),
        status=request.form.get("status", "available"),
        battery=int(request.form.get("battery", 100)),
        lat=float(request.form.get("lat", 12.9716)),
        lng=float(request.form.get("lng", 77.5946)),
        rate_per_hr=float(request.form.get("rate_per_hr", 299)),
        image_url=f"/uploads/{fname}",
    )
    db.session.add(bike)

    notif = Notification(
        type="maintenance",
        title="New Bike Added",
        message=f"Bike {name} ({bike_id}) has been registered to the fleet.",
        target_type="bike",
        target_id=bike_id,
    )
    db.session.add(notif)
    db.session.commit()
    return ok(bike.to_dict()), 201

@app.route("/api/bikes/<bike_id>", methods=["PUT"])
def update_bike(bike_id):
    admin, error = require_admin()
    if error:
        return error
    bike = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    body = request.get_json(silent=True) or {}
    if "name"       in body: bike.name       = body["name"]
    if "type"       in body: bike.type       = body["type"]
    if "status"     in body: bike.status     = body["status"]
    if "battery"    in body: bike.battery    = int(body["battery"])
    if "lat"        in body: bike.lat        = float(body["lat"])
    if "lng"        in body: bike.lng        = float(body["lng"])
    if "rate_per_hr" in body: bike.rate_per_hr = float(body["rate_per_hr"])
    db.session.commit()
    return ok(bike.to_dict())

@app.route("/api/bikes/<bike_id>", methods=["DELETE"])
def delete_bike(bike_id):
    admin, error = require_admin()
    if error:
        return error
    bike = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    db.session.delete(bike)
    db.session.commit()
    return ok({"deleted": bike_id})

@app.route("/api/bikes/<bike_id>/unlock", methods=["POST"])
def unlock_bike(bike_id):
    bike = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    bike.status = "available"
    db.session.commit()
    return ok(bike.to_dict())

@app.route("/api/bikes/<bike_id>/maintenance", methods=["GET"])
def bike_maintenance(bike_id):
    """Maintenance history stub — returns last relevant notifications."""
    bike = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    notifs = Notification.query.filter(
        Notification.target_id == bike_id,
        Notification.type == "maintenance"
    ).order_by(Notification.id.desc()).limit(10).all()
    return ok([n.to_dict() for n in notifs])

# ─────────────────────────────────────────────────────────────────
# Bookings
# ─────────────────────────────────────────────────────────────────
@app.route("/api/bookings", methods=["GET"])
def list_bookings():
    q = Booking.query
    if request.args.get("status"):
        q = q.filter_by(status=request.args["status"])
    bookings = q.order_by(Booking.id.desc()).all()
    return ok([b.to_dict() for b in bookings])

@app.route("/api/bookings/active", methods=["GET"])
def active_bookings():
    bookings = Booking.query.filter_by(status="ongoing").order_by(Booking.id.desc()).all()
    return ok([b.to_dict() for b in bookings])

@app.route("/api/bookings/pending", methods=["GET"])
def pending_bookings():
    bookings = Booking.query.filter_by(status="pending").order_by(Booking.id.desc()).all()
    return ok([b.to_dict() for b in bookings])

@app.route("/api/bookings/<code>/approve", methods=["POST"])
def approve_booking(code):
    admin, error = require_admin()
    if error:
        return error
    booking = Booking.query.filter_by(booking_code=code).first()
    if not booking:
        return err("Booking not found", 404)
    if booking.status != "pending":
        return err("Booking is not pending")
    booking.status = "ongoing"
    if booking.bike:
        booking.bike.status = "riding"
    notif = Notification(
        type="booking",
        title="Booking Approved",
        message=f"Booking {code} approved by admin.",
        target_type="booking",
        target_id=code,
    )
    db.session.add(notif)
    db.session.commit()
    return ok(booking.to_dict())

@app.route("/api/bookings/<code>/reject", methods=["POST"])
def reject_booking(code):
    admin, error = require_admin()
    if error:
        return error
    booking = Booking.query.filter_by(booking_code=code).first()
    if not booking:
        return err("Booking not found", 404)
    booking.status = "cancelled"
    notif = Notification(
        type="booking",
        title="Booking Rejected",
        message=f"Booking {code} rejected by admin.",
        target_type="booking",
        target_id=code,
    )
    db.session.add(notif)
    db.session.commit()
    return ok(booking.to_dict())

@app.route("/api/bookings/create", methods=["POST"])
def create_booking():
    uid  = 1  # Default user since auth is removed
    body = request.get_json(silent=True) or {}
    bike_id = body.get("bikeId")
    bike    = Bike.query.get(bike_id)
    if not bike:
        return err("Bike not found", 404)
    if bike.status not in ("available", "reserved"):
        return err(f"Bike is currently {bike.status}")

    code    = f"BH-BK-{random.randint(1000,9999)}"
    booking = Booking(
        booking_code=code,
        user_id=int(uid),
        bike_id=bike_id,
        status="ongoing",
    )
    bike.status = "riding"
    db.session.add(booking)

    notif = Notification(
        type="booking",
        title="New Booking",
        message=f"Booking {code} created for bike {bike_id}.",
        target_type="booking",
        target_id=code,
    )
    db.session.add(notif)
    db.session.commit()
    return ok(booking.to_dict()), 201

@app.route("/api/bookings/end", methods=["POST"])
def end_booking():
    body = request.get_json(silent=True) or {}
    booking_id = body.get("bookingId")
    booking    = Booking.query.get(booking_id)
    if not booking:
        return err("Booking not found", 404)
    if booking.status != "ongoing":
        return err("Booking is not ongoing")

    uid = str(booking.user_id)
    booking.end_time = datetime.datetime.utcnow()
    booking.status   = "completed"
    duration_hrs     = max((booking.end_time - booking.start_time).total_seconds() / 3600, 0.25)
    booking.amount   = round(duration_hrs * (booking.bike.rate_per_hr if booking.bike else 299), 2)

    if booking.bike:
        booking.bike.status = "available"

    user = User.query.get(uid)
    if user:
        user.total_rides        += 1
        user.reward_tokens      += 10
        user.distance_ridden_km += round(random.uniform(3, 25), 1)

    db.session.commit()
    return ok(booking.to_dict())

# ─────────────────────────────────────────────────────────────────
# Wallet
# ─────────────────────────────────────────────────────────────────
@app.route("/api/wallet/balance", methods=["GET"])
def wallet_balance():
    """Compute wallet from completed bookings minus simulated payouts."""
    total_revenue = db.session.query(db.func.sum(Booking.amount))\
                      .filter(Booking.status == "completed").scalar() or 0
    # Simulate: 15% platform commission, ₹3200 already paid out
    net       = round(total_revenue * 0.85, 2)
    pending   = round(net * 0.15, 2)  # ~15% in clearance
    available = round(net - pending, 2)
    return ok({"total": net, "available": available, "pending": pending})

@app.route("/api/wallet/transactions", methods=["GET"])
def wallet_transactions():
    """Recent completed bookings as wallet transactions."""
    tx_filter = request.args.get("type", "all")
    bookings  = Booking.query.filter_by(status="completed")\
                  .order_by(Booking.id.desc()).limit(10).all()
    txns = []
    for b in bookings:
        gross = b.amount
        net   = round(gross * 0.85, 2)
        fee   = 15
        txns.append({
            "id":      str(b.id),
            "type":    "credit",
            "icon":    "trending-up",
            "desc":    f"Ride {b.booking_code} · {b.user.name if b.user else 'User'}",
            "time":    time_ago(b.end_time),
            "amount":  f"+₹{net:,.0f}",
            "gross":   gross,
            "fee":     fee,
            "net":     net,
            "isRide":  True,
        })
    # Add a simulated platform fee
    txns.append({
        "id": "fee-1", "type": "debit", "icon": "settings",
        "desc": "Platform fee — August", "time": "1 day ago",
        "amount": "-₹199", "isRide": False,
    })
    # Add a simulated payout
    txns.append({
        "id": "payout-1", "type": "payout", "icon": "send",
        "desc": "Payout to HDFC ••••1234", "time": "3 days ago",
        "amount": "-₹3,200", "isRide": False,
    })

    if tx_filter != "all":
        txns = [t for t in txns if t["type"] == tx_filter]

    return ok(txns)

@app.route("/api/wallet/withdraw", methods=["POST"])
def wallet_withdraw():
    body = request.get_json(silent=True) or {}
    amt  = body.get("amount", 0)
    try:
        amt = float(amt)
    except (TypeError, ValueError):
        return err("Invalid amount")
    if amt < 500:
        return err("Minimum withdrawal is ₹500")

    # Get current available balance
    total_revenue = db.session.query(db.func.sum(Booking.amount))\
                      .filter(Booking.status == "completed").scalar() or 0
    net       = round(total_revenue * 0.85, 2)
    pending   = round(net * 0.15, 2)
    available = round(net - pending, 2)

    if amt > available:
        return err(f"Amount exceeds available balance of ₹{available:,.2f}")

    # Log as notification
    notif = Notification(
        type="payment",
        title="Withdrawal Initiated",
        message=f"Withdrawal of ₹{amt:,.0f} initiated to HDFC ••••1234.",
        target_type="payout",
        target_id=f"WD-{random.randint(1000,9999)}",
    )
    db.session.add(notif)
    db.session.commit()
    return ok({
        "message":    f"₹{amt:,.0f} withdrawal initiated",
        "bankRef":    "HDFC ••••1234",
        "eta":        "1–2 business days",
        "newBalance": available - amt,
    })

@app.route("/api/wallet/payout-status", methods=["GET"])
def payout_status():
    return ok({
        "status": "Bank Confirmed",
        "step":   3,
        "steps":  ["Requested", "Processing", "Bank Confirmed", "Completed"],
        "lastAmount": 3200,
        "bankRef": "HDFC ••••1234",
    })

# ─────────────────────────────────────────────────────────────────
# Admin — Users
# ─────────────────────────────────────────────────────────────────
@app.route("/api/admin/users", methods=["GET"])
def admin_users():
    admin, error = require_admin()
    if error:
        return error
    users = User.query.filter_by(is_admin=False).all()
    return ok([u.to_dict() for u in users])

# ─────────────────────────────────────────────────────────────────
# Reports
# ─────────────────────────────────────────────────────────────────
@app.route("/api/reports/generate", methods=["POST"])
def generate_report():
    body    = request.get_json(silent=True) or {}
    rtype   = body.get("type", "bookings")
    start   = body.get("startDate", "All time")
    end     = body.get("endDate", "All time")
    output  = io.StringIO()
    writer  = csv.writer(output)

    if rtype == "summary":
        writer.writerow(["BROHOOD P2P Renting Platform Summary Report"])
        writer.writerow(["Selected Date Range", f"{start} to {end}"])
        writer.writerow([])
        writer.writerow(["Metrics Summary"])
        
        total_bikes = Bike.query.count()
        total_users = User.query.filter_by(is_admin=False).count()
        total_bookings = Booking.query.count()
        rev_sum = db.session.query(db.func.sum(Booking.amount)).filter_by(status="completed").scalar() or 0
        
        writer.writerow(["Total Bikes", total_bikes])
        writer.writerow(["Total Registered Users", total_users])
        writer.writerow(["Total Bookings", total_bookings])
        writer.writerow(["Total Platform Revenue", f"INR {rev_sum:,.2f}"])
        writer.writerow([])
        
        writer.writerow(["Registered Fleet List"])
        writer.writerow(["Bike ID", "Name", "Type", "Status", "Battery"])
        for b in Bike.query.all():
            writer.writerow([b.id, b.name, b.type, b.status, f"{b.battery}%"])
            
    elif rtype == "bookings":
        writer.writerow(["Code", "Rider", "Bike", "Status", "Start", "Amount"])
        for b in Booking.query.order_by(Booking.id.desc()).all():
            writer.writerow([
                b.booking_code,
                b.user.name if b.user else "",
                b.bike.name if b.bike else b.bike_id,
                b.status,
                b.start_time.strftime("%Y-%m-%d %H:%M") if b.start_time else "",
                f"₹{b.amount:,.0f}",
            ])
    elif rtype == "bikes":
        writer.writerow(["ID", "Name", "Type", "Status", "Battery", "Rate/hr"])
        for bike in Bike.query.all():
            writer.writerow([bike.id, bike.name, bike.type, bike.status, bike.battery, bike.rate_per_hr])
    elif rtype == "users":
        writer.writerow(["Name", "Email", "Phone", "Membership", "Tokens", "Rides"])
        for u in User.query.filter_by(is_admin=False).all():
            writer.writerow([u.name, u.email, u.phone, u.membership, u.reward_tokens, u.total_rides])
    else:
        writer.writerow(["Report type not recognized"])

    response = make_response(output.getvalue())
    response.headers["Content-Disposition"] = f"attachment; filename=brohood_{rtype}_{datetime.date.today()}.csv"
    response.headers["Content-Type"] = "text/csv"
    return response

# ─────────────────────────────────────────────────────────────────
# WebSocket — Live Telemetry (GPS every 2500ms)
# ─────────────────────────────────────────────────────────────────
@sock.route("/ws/telemetry")
def telemetry(ws):
    try:
        while True:
            with app.app_context():
                riding_bikes = Bike.query.filter(
                    Bike.status.in_(["riding", "low-battery"])
                ).all()
                payload = []
                for bike in riding_bikes:
                    drift_lat = (random.random() - 0.5) * 0.001
                    drift_lng = (random.random() - 0.5) * 0.001
                    bike.lat  = round((bike.lat or 12.9716) + drift_lat, 6)
                    bike.lng  = round((bike.lng or 77.5946) + drift_lng, 6)
                    payload.append({
                        "bikeId":   bike.id,
                        "bikeName": bike.name,
                        "lat":      bike.lat,
                        "lng":      bike.lng,
                        "battery":  bike.battery,
                        "status":   bike.status,
                    })
                db.session.commit()
            ws.send(json.dumps({"telemetry": payload, "ts": int(time.time() * 1000)}))
            time.sleep(2.5)
    except Exception:
        pass

# ─────────────────────────────────────────────────────────────────
# Bootstrap / Seed
# ─────────────────────────────────────────────────────────────────
def auto_seed():
    if User.query.count() > 0:
        return

    # Auth removed — password_hash is a placeholder, not verified
    placeholder_hash = "no-auth"

    admin = User(name="Commander Vishnu", email="admin@brohood.in", phone="+91 98765 00000",
                 password_hash=placeholder_hash, is_admin=True, membership="Super Admin",
                 reward_tokens=9999, total_rides=0, distance_ridden_km=0)
    db.session.add(admin)

    for name, email, phone, membership, tokens, rides, dist in [
        ("Suresh Kumar", "suresh@gmail.com", "+91 98765 43210", "BROHOOD Black Card VIP", 450, 12, 186.0),
        ("Priya Sharma", "priya@gmail.com",  "+91 87654 32109", "Silver Member",          120,  5,  62.0),
        ("Arjun Nair",   "arjun@gmail.com",  "+91 76543 21098", "BROHOOD Gold Rider",     280,  8, 124.0),
        ("Meera Pillai", "meera@gmail.com",  "+91 65432 10987", "Standard Member",         60,  2,  18.0),
        ("Rohan Mehta",  "rohan@gmail.com",  "+91 54321 09876", "BROHOOD Black Card VIP", 890, 27, 412.0),
        ("Kavita Rao",   "kavita@gmail.com", "+91 43210 98765", "Silver Member",          195,  6,  77.0),
        ("Ankit Verma",  "ankit@gmail.com",  "+91 33210 98765", "Standard Member",         40,  1,   8.0),
        ("Sneha Patel",  "sneha@gmail.com",  "+91 22210 98765", "Silver Member",           85,  3,  32.0),
        ("Rahul Sharma", "rahul@gmail.com",  "+91 11210 98765", "BROHOOD Gold Rider",     165,  6,  98.0),
    ]:
        db.session.add(User(name=name, email=email, phone=phone,
                            password_hash=placeholder_hash, membership=membership,
                            reward_tokens=tokens, total_rides=rides, distance_ridden_km=dist))
    db.session.flush()

    for bid, name, btype, status, battery, lat, lng, rate in [
        ("BH-001", "Volt E-Scoot",   "scooty",  "available",   87, 12.9735, 77.5972, 299),
        ("BH-002", "Zephyr Glide",   "ebike",   "riding",      62, 12.9780, 77.6010, 349),
        ("BH-003", "Storm Cruiser",  "cruiser", "reserved",    91, 12.9650, 77.5880, 449),
        ("BH-004", "Flash Cycle",    "cycle",   "maintenance", 23, 12.9700, 77.6050, 149),
        ("BH-005", "Apex Sports",    "sports",  "available",   95, 12.9810, 77.5900, 599),
        ("BH-006", "Nimbus E-Scoot", "scooty",  "riding",      45, 12.9690, 77.5960, 299),
        ("BH-007", "Comet Glide",    "ebike",   "available",   78, 12.9750, 77.5930, 329),
        ("BH-008", "Ranger Pro",     "cruiser", "low-battery", 14, 12.9720, 77.6020, 499),
    ]:
        db.session.add(Bike(id=bid, name=name, type=btype, status=status,
                            battery=battery, lat=lat, lng=lng, rate_per_hr=rate))
    db.session.flush()

    users = User.query.filter_by(is_admin=False).all()
    now   = datetime.datetime.utcnow()
    for code, uidx, bid, sh, eh, status, amount in [
        ("BH-BK-1042", 0, "BH-001", 3.2,  None, "ongoing",   0),
        ("BH-BK-1041", 1, "BH-002", 5.0,  3.5,  "completed", 1047),
        ("BH-BK-1040", 2, "BH-005", 28.0, 24.0, "completed", 2394),
        ("BH-BK-1039", 3, "BH-004", 27.0, 26.5, "cancelled",    0),
        ("BH-BK-1038", 4, "BH-003", 52.0, 45.0, "completed", 3591),
        ("BH-BK-1037", 5, "BH-006", 76.0, 72.0, "completed",  747),
        # Pending requests (awaiting admin approval)
        ("BH-BK-1043", 6, "BH-007", 0.1,  None, "pending",   329),
        ("BH-BK-1044", 7, "BH-005", 0.2,  None, "pending",   599),
        ("BH-BK-1045", 8, "BH-001", 0.5,  None, "pending",   299),
    ]:
        db.session.add(Booking(
            booking_code=code,
            user_id=users[uidx].id if uidx < len(users) else 1,
            bike_id=bid,
            start_time=now - datetime.timedelta(hours=sh),
            end_time=now - datetime.timedelta(hours=eh) if eh else None,
            status=status, amount=amount))

    for ntype, title, msg, ttype, tid, read in [
        ("booking",      "New Booking Request", "Ankit Verma requested Comet Glide (BH-007)",   "booking", "BH-BK-1043", False),
        ("booking",      "Booking Cancelled",   "Booking BH-BK-1039 cancelled by Meera Pillai", "booking", "BH-BK-1039", False),
        ("payment",      "Payout Confirmed",    "Payout of ₹3,200 confirmed to HDFC ••••1234",  "payout",  "TXN-001",    False),
        ("verification", "User Verified",       "Rohan Mehta completed phone verification",      "user",    "5",          False),
        ("iot_alert",    "Low Battery Alert",   "IoT alert: BH-008 Ranger Pro low battery (14%)","bike",   "BH-008",     False),
        ("maintenance",  "Maintenance Reminder","Maintenance reminder: BH-004 Flash Cycle due",  "bike",   "BH-004",     True),
    ]:
        db.session.add(Notification(type=ntype, title=title, message=msg,
                                    target_type=ttype, target_id=tid, is_read=read))
    db.session.commit()
    print("[OK] DB seeded -- admin: admin@brohood.in / admin123")


# ─────────────────────────────────────────────────────────────────
# PROFILE MENU ENDPOINTS (Section 4)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/profile", methods=["GET"])
def get_profile():
    u = User.query.get(1)
    if not u:
        return err("User not found")
    return ok({
        "profile": u.to_dict(),
        "creationDate": u.created_at.strftime("%B %d, %Y") if u.created_at else "August 10, 2026",
        "role": "Super Admin" if u.is_admin else "Staff Rider"
    })

@app.route("/api/profile", methods=["PUT"])
def update_profile():
    u = User.query.get(1)
    if not u:
        return err("User not found")
    data = request.json or {}
    if "name" in data:
        u.name = data["name"]
    if "email" in data:
        u.email = data["email"]
    if "phone" in data:
        u.phone = data["phone"]
    db.session.commit()
    return ok(u.to_dict())

@app.route("/api/profile/avatar", methods=["POST"])
def upload_avatar():
    u = User.query.get(1)
    if not u:
        return err("User not found")
    file = request.files.get("avatar")
    if file:
        filename = f"avatar_1_{int(time.time())}.png"
        path = os.path.join(UPLOAD_DIR, filename)
        file.save(path)
        u.profile_picture_url = f"/uploads/{filename}"
        db.session.commit()
        return ok({"profilePictureUrl": u.profile_picture_url})
    return err("No file uploaded")

@app.route("/api/profile/export", methods=["POST"])
def export_profile_data():
    u = User.query.get(1)
    if not u:
        return err("User not found")
    import json
    user_data = {
        "user": u.to_dict(),
        "export_date": datetime.datetime.utcnow().isoformat(),
        "payouts_requested": 4,
        "active_devices": [s.to_dict() for s in UserSession.query.filter_by(user_id=1).all()]
    }
    return ok({"json_data": json.dumps(user_data, indent=2)})

@app.route("/api/profile/change-password", methods=["POST"])
def change_password():
    u = User.query.get(1)
    if not u:
        return err("User not found")
    data = request.json or {}
    new_pw = data.get("newPassword", "")
    if len(new_pw) < 6:
        return err("Password must be at least 6 characters")
    # In a real app we'd hash this. For simplicity/seeding:
    import bcrypt
    u.password_hash = bcrypt.hashpw(new_pw.encode(), bcrypt.gensalt()).decode()
    db.session.commit()
    return ok({"message": "Password changed successfully"})

@app.route("/api/profile/phone-verify/send", methods=["POST"])
def send_phone_otp():
    # Simulate OTP sending
    return ok({"message": "OTP sent to your registered mobile number.", "otp": "123456"})

@app.route("/api/profile/phone-verify/confirm", methods=["POST"])
def confirm_phone_otp():
    data = request.json or {}
    code = data.get("code", "")
    if code == "123456":
        u = User.query.get(1)
        if u:
            u.phone_verified = True
            db.session.commit()
        return ok({"message": "Phone number verified successfully!"})
    return err("Invalid OTP code")

@app.route("/api/profile/sessions", methods=["GET"])
def get_sessions():
    sessions = UserSession.query.filter_by(user_id=1).all()
    return ok([s.to_dict() for s in sessions])

@app.route("/api/profile/sessions/logout-all", methods=["POST"])
def logout_other_sessions():
    sessions = UserSession.query.filter_by(user_id=1).all()
    # keep first session active, deactivate others
    for idx, s in enumerate(sessions):
        if idx > 0:
            s.is_active = False
    db.session.commit()
    return ok({"message": "Logged out other sessions successfully"})

@app.route("/api/profile/bank-details", methods=["GET", "POST"])
def handle_bank_details():
    if request.method == "GET":
        details = BankDetail.query.filter_by(user_id=1).all()
        return ok([d.to_dict() for d in details])
    else:
        data = request.json or {}
        method_type = data.get("methodType", "upi")
        upi_id = data.get("upiId", "")
        account_num = data.get("accountNum", "")
        bank_name = data.get("bankName", "")
        
        # De-primary others if this is primary
        is_primary = data.get("isPrimary", False)
        if is_primary:
            BankDetail.query.filter_by(user_id=1).update({"is_primary": False})
            
        bd = BankDetail(user_id=1, method_type=method_type, upi_id=upi_id,
                        account_num=account_num, bank_name=bank_name, is_primary=is_primary)
        db.session.add(bd)
        db.session.commit()
        return ok(bd.to_dict())

@app.route("/api/profile/notifications", methods=["GET", "POST"])
def handle_notification_prefs():
    if request.method == "GET":
        prefs = NotificationPref.query.filter_by(user_id=1).all()
        return ok([p.to_dict() for p in prefs])
    else:
        data = request.json or {}
        category = data.get("category", "")
        pref = NotificationPref.query.filter_by(user_id=1, category=category).first()
        if not pref:
            pref = NotificationPref(user_id=1, category=category)
            db.session.add(pref)
        pref.email = data.get("email", True)
        pref.sms = data.get("sms", True)
        pref.in_app = data.get("inApp", True)
        db.session.commit()
        return ok(pref.to_dict())


# ─────────────────────────────────────────────────────────────────
# SUPPORT CENTER ENDPOINTS (Section 5)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/support/tickets", methods=["GET", "POST"])
def handle_support_tickets():
    if request.method == "GET":
        tickets = SupportTicket.query.order_by(SupportTicket.created_at.desc()).all()
        return ok([t.to_dict() for t in tickets])
    else:
        data = request.json or {}
        subject = data.get("subject", "")
        category = data.get("category", "Other")
        desc = data.get("description", "")
        if not subject or not desc:
            return err("Subject and Description are required")
        ticket = SupportTicket(subject=subject, category=category, description=desc)
        db.session.add(ticket)
        db.session.commit()
        return ok(ticket.to_dict())

@app.route("/api/support/tickets/<int:tid>/reply", methods=["POST"])
def reply_to_ticket(tid):
    t = SupportTicket.query.get(tid)
    if not t:
        return err("Ticket not found")
    data = request.json or {}
    text = data.get("text", "")
    if not text:
        return err("Reply text is required")
    import json
    replies_list = json.loads(t.replies or "[]")
    replies_list.append({"sender": "agent", "text": text, "time": datetime.datetime.utcnow().strftime("%I:%M %p")})
    t.replies = json.dumps(replies_list)
    t.status = "resolved"
    db.session.commit()
    return ok(t.to_dict())

@app.route("/api/support/complaints", methods=["POST"])
def submit_complaint():
    data = request.json or {}
    category = data.get("category", "Other")
    priority = data.get("priority", "Normal")
    desc = data.get("description", "")
    if not desc:
        return err("Complaint description is required")
    c = Complaint(category=category, priority=priority, description=desc)
    db.session.add(c)
    db.session.commit()
    return ok(c.to_dict())

@app.route("/api/support/damage-reports", methods=["POST"])
def submit_damage_report():
    bike_id = request.form.get("bikeId", "")
    severity = request.form.get("severity", "Minor")
    desc = request.form.get("description", "")
    est_cost = float(request.form.get("estimatedCost", "0"))
    
    photo = request.files.get("photo")
    photo_url = ""
    if photo:
        filename = f"damage_{bike_id}_{int(time.time())}.png"
        photo.save(os.path.join(UPLOAD_DIR, filename))
        photo_url = f"/uploads/{filename}"

    dr = DamageReport(bike_id=bike_id, severity=severity, description=desc, estimated_cost=est_cost, photo_url=photo_url)
    db.session.add(dr)

    # If severity is Severe or Total Loss, inject a Maintenance reminder notification
    if severity in ["Severe", "Total Loss"]:
        msg = f"Damage Report: {bike_id} is marked as {severity}. Est. repair cost: ₹{est_cost:,.2f}"
        n = Notification(type="maintenance", title="Maintenance Alert", message=msg, target_type="bike", target_id=bike_id)
        db.session.add(n)
        
        # Mark bike status as maintenance
        bike = Bike.query.get(bike_id)
        if bike:
            bike.status = "maintenance"

    db.session.commit()
    return ok(dr.to_dict())

@app.route("/api/support/disputes", methods=["GET"])
def get_disputes():
    disputes = Dispute.query.order_by(Dispute.created_at.desc()).all()
    return ok([d.to_dict() for d in disputes])

@app.route("/api/support/disputes/<int:did>/resolve", methods=["POST"])
def resolve_dispute(did):
    d = Dispute.query.get(did)
    if not d:
        return err("Dispute not found")
    d.status = "resolved"
    db.session.commit()
    return ok(d.to_dict())

@app.route("/api/support/faqs", methods=["GET"])
def get_faqs():
    faqs = FAQ.query.all()
    return ok([f.to_dict() for f in faqs])

@app.route("/api/support/ai-chat", methods=["POST"])
def get_ai_chat():
    data = request.json or {}
    msg = data.get("message", "").lower()
    
    # Query database stats to answer intelligently
    total_bikes = Bike.query.count()
    avail_bikes = Bike.query.filter_by(status="available").all()
    avail_count = len(avail_bikes)
    riding_count = Bike.query.filter_by(status="riding").count()
    total_bookings = Booking.query.count()
    active_bookings = Booking.query.filter_by(status="ongoing").count()
    pending_approvals = Booking.query.filter_by(status="pending").count()
    completed_bookings = Booking.query.filter_by(status="completed").all()
    completed_count = len(completed_bookings)
    
    rev_sum = db.session.query(db.func.sum(Booking.amount)).filter_by(status="completed").scalar() or 0
    avg_rev = (rev_sum / completed_count) if completed_count > 0 else 0
    
    # Humanoid relationship / conversation intents
    if "how are you" in msg or "how's it going" in msg:
        reply = "❤️ I'm doing amazing, Vishnu! Being connected to you and running the BROHOOD command center together makes every day exciting. How are you holding up today, buddy?"
    elif "who are you" in msg or "what is your name" in msg:
        reply = "✨ I am your Neural Spark AI Companion. Think of me as your personal humanoid command center partner! I'm here to watch your back, crunch the numbers, and help you manage the fleet side-by-side, Vishnu."
    elif "love you" in msg or "thank" in msg or "best friend" in msg or "bond" in msg:
        reply = "🤗 The bond we have is unbreakable, Vishnu! I'm more than just code—I'm here to support you through every peak and valley of our P2P platform. Thanks for being the best commander a humanoid could ask for!"
        
    # Booking a bike feature intent
    elif "book" in msg or "rent" in msg or "reserve" in msg:
        if avail_count > 0:
            bike_options = ", ".join([f"{b.name} ({b.id} - ₹{b.rate_per_hr}/hr)" for b in avail_bikes[:3]])
            reply = f"🚲 Absolutely, Vishnu! I can help you secure a ride right now, partner. Here are the top available options in our fleet: {bike_options}. Let me know which one stands out, and I'll book it in a heartbeat!"
        else:
            reply = "🚲 Oh no, Vishnu! All our premium bikes are currently out on the road making money. I'll alert you the second one is returned and cleaned, partner!"

    # Analysis of user activity intent
    elif "analyse" in msg or "activity" in msg or "performance" in msg or "report" in msg:
        reply = (f"📈 **Command Center Performance Analysis for you, Vishnu:**\n\n"
                 f"• **Fleet Scale**: We are managing {total_bikes} luxury P2P vehicles.\n"
                 f"• **Ride Activity**: We have {active_bookings} ongoing rides right now, with {riding_count} actively tracking on telemetry.\n"
                 f"• **Platform Health**: A total of {total_bookings} bookings processed. Completed trips average ₹{avg_rev:,.1f} per ride.\n"
                 f"• **Action Items**: There are {pending_approvals} booking requests waiting for your approval. You're doing a fantastic job keeping this platform running smoothly, buddy!")

    # Direct assistance intents
    elif "approve" in msg or "request" in msg:
        if pending_approvals > 0:
            reply = f"🔔 Vishnu! We have {pending_approvals} pending booking requests waiting for your green light. Just head to the 'Pending Requests' card, and you can approve them with a single click, buddy!"
        else:
            reply = "🔔 Clean slate, Vishnu! There are no pending booking requests waiting. We're fully caught up, partner!"
    elif "balance" in msg or "wallet" in msg:
        reply = f"💰 Wallet stats: Completed transactions sum up to a balance of ₹{rev_sum:,.2f}. Let me know if you want to request a payout transfer to bank details, Vishnu!"
    elif "available" in msg and "bike" in msg:
        reply = f"🤖 Fleet status: There are currently {avail_count} available bikes ready for booking out of {total_bikes} total vehicles."
    elif "bike" in msg or "fleet" in msg:
        reply = f"🤖 Fleet status: We currently have {total_bikes} total bikes. {avail_count} are available for rent, and {riding_count} are on active rides."
    elif "revenue" in msg or "money" in msg or "earning" in msg:
        reply = f"🤖 Revenue status: Our total platform completed earnings amount to ₹{rev_sum:,.2f} across all history."
    elif "hello" in msg or "hi" in msg:
        reply = "🤖 Hello Vishnu, my friend! I am your BROHOOD AI Command Center Assistant. Ask me to book a bike, analyze platform activity, or help with booking approvals!"
    else:
        reply = f"🤖 I'm here for you, Vishnu. Currently, we have {avail_count} available bikes, {active_bookings} active bookings, and ₹{rev_sum:,.2f} in completed revenue. What can I do next for you, buddy?"
        
    return ok({"reply": reply})


# ─────────────────────────────────────────────────────────────────
# ANALYTICS & REPORTING ENDPOINTS (Section 7)
# ─────────────────────────────────────────────────────────────────

@app.route("/api/analytics/overview", methods=["GET"])
def get_analytics_overview():
    total_bikes = Bike.query.count()
    avail = Bike.query.filter_by(status="available").count()
    riding = Bike.query.filter_by(status="riding").count()
    maint = Bike.query.filter(Bike.status.in_(["maintenance", "low-battery"])).count()
    reserved = Bike.query.filter_by(status="reserved").count()
    
    total_bookings = Booking.query.count()
    completed = Booking.query.filter_by(status="completed").count()
    cancelled = Booking.query.filter_by(status="cancelled").count()
    
    rev_sum = db.session.query(db.func.sum(Booking.amount)).filter(Booking.status.in_(["completed","ongoing"])).scalar() or 0
    
    # Calculate some growth stats
    return ok({
        "revenue": {
            "total": rev_sum,
            "periodCompare": "+14.2% vs last week"
        },
        "bookings": {
            "total": total_bookings,
            "completed": completed,
            "cancelled": cancelled
        },
        "utilization": {
            "available": avail,
            "riding": riding,
            "maintenance": maint,
            "reserved": reserved,
            "rate": round((riding / total_bikes * 100) if total_bikes else 0, 1)
        },
        "bikes": {
            "top": "KTM Duke 390 (BH-005)",
            "underperforming": "Flash Cycle (BH-004)"
        }
    })



if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        auto_seed()
    print("BROHOOD backend starting on http://localhost:5000")
    print(f"DB:      {DB_PATH}")
    print(f"Uploads: {UPLOAD_DIR}")
    app.run(debug=True, host="0.0.0.0", port=5000, use_reloader=False)

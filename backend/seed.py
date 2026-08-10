"""
BROHOOD — seed.py
Populates the DB with demo bikes, users, bookings, and notifications.
Run standalone: python backend/seed.py
Or it runs automatically via app.py when DB is empty.
"""

import os
import sys
import datetime

# Allow running standalone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bcrypt
from app import app
from models import db, User, Bike, Booking, Notification, UserSession, BankDetail, NotificationPref, SupportTicket, Complaint, DamageReport, Dispute, FAQ


def seed():
    with app.app_context():
        db.create_all()

        if User.query.count() > 0:
            print("DB already seeded — skipping.")
            return

        print("Seeding BROHOOD database...")

        # ── Users ────────────────────────────────────────────────
        def make_hash(pw):
            return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

        admin = User(
            name="Commander Vishnu",
            email="admin@brohood.in",
            phone="+91 98765 00000",
            password_hash=make_hash("admin123"),
            is_admin=True,
            membership="Super Admin",
            reward_tokens=9999,
            total_rides=0,
            distance_ridden_km=0,
        )

        users_data = [
            ("Suresh Kumar",  "suresh@gmail.com",  "+91 98765 43210", "BROHOOD Black Card VIP", 450, 12, 186.0),
            ("Priya Sharma",  "priya@gmail.com",   "+91 87654 32109", "Silver Member",          120,  5,  62.0),
            ("Arjun Nair",    "arjun@gmail.com",   "+91 76543 21098", "BROHOOD Gold Rider",     280,  8, 124.0),
            ("Meera Pillai",  "meera@gmail.com",   "+91 65432 10987", "Standard Member",         60,  2,  18.0),
            ("Rohan Mehta",   "rohan@gmail.com",   "+91 54321 09876", "BROHOOD Black Card VIP", 890, 27, 412.0),
            ("Kavita Rao",    "kavita@gmail.com",  "+91 43210 98765", "Silver Member",          195,  6,  77.0),
        ]

        db.session.add(admin)
        db.session.flush()

        regular_users = []
        for name, email, phone, membership, tokens, rides, dist in users_data:
            u = User(
                name=name, email=email, phone=phone,
                password_hash=make_hash("password123"),
                membership=membership, reward_tokens=tokens,
                total_rides=rides, distance_ridden_km=dist,
            )
            db.session.add(u)
            regular_users.append(u)

        db.session.flush()

        # ── Bikes ─────────────────────────────────────────────────
        bikes_data = [
            ("BH-001", "Volt E-Scoot",   "scooty",  "available",   87, 12.9735, 77.5972, 299),
            ("BH-002", "Zephyr Glide",   "ebike",   "riding",      62, 12.9780, 77.6010, 349),
            ("BH-003", "Storm Cruiser",  "cruiser", "reserved",    91, 12.9650, 77.5880, 449),
            ("BH-004", "Flash Cycle",    "cycle",   "maintenance", 23, 12.9700, 77.6050, 149),
            ("BH-005", "Apex Sports",    "sports",  "available",   95, 12.9810, 77.5900, 599),
            ("BH-006", "Nimbus E-Scoot", "scooty",  "riding",      45, 12.9690, 77.5960, 299),
            ("BH-007", "Comet Glide",    "ebike",   "available",   78, 12.9750, 77.5930, 329),
            ("BH-008", "Ranger Pro",     "cruiser", "low-battery", 14, 12.9720, 77.6020, 499),
        ]

        for bid, name, btype, status, battery, lat, lng, rate in bikes_data:
            b = Bike(id=bid, name=name, type=btype, status=status,
                     battery=battery, lat=lat, lng=lng, rate_per_hr=rate)
            db.session.add(b)

        db.session.flush()

        # ── Bookings ──────────────────────────────────────────────
        now = datetime.datetime.utcnow()

        def past(hours):
            return now - datetime.timedelta(hours=hours)

        bookings_data = [
            # (code, user_idx, bike_id, start_offset_hrs, end_offset_hrs or None, status, amount)
            ("BH-BK-1042", 0, "BH-001", 3.2,   None, "ongoing",   0),
            ("BH-BK-1041", 1, "BH-002", 5.0,   3.5,  "completed", 1047),
            ("BH-BK-1040", 2, "BH-005", 28.0,  24.0, "completed", 2394),
            ("BH-BK-1039", 3, "BH-004", 27.0,  26.5, "cancelled",    0),
            ("BH-BK-1038", 4, "BH-003", 52.0,  45.0, "completed", 3591),
            ("BH-BK-1037", 5, "BH-006", 76.0,  72.0, "completed",  747),
        ]

        for code, uidx, bid, start_hrs, end_hrs, status, amount in bookings_data:
            bk = Booking(
                booking_code=code,
                user_id=regular_users[uidx].id,
                bike_id=bid,
                start_time=past(start_hrs),
                end_time=past(end_hrs) if end_hrs else None,
                status=status,
                amount=amount,
            )
            db.session.add(bk)

        # ── Notifications ─────────────────────────────────────────
        notifs = [
            ("booking",      "New Booking Request",       "Ankit Verma requested Comet Glide (BH-007)",               "booking", "BH-BK-1043", False),
            ("booking",      "Booking Cancelled",         "Booking BH-BK-1039 cancelled by Meera Pillai",            "booking", "BH-BK-1039", False),
            ("payment",      "Payout Confirmed",          "Payout of ₹3,200 confirmed to HDFC ••••1234",             "payout",  "TXN-001",    False),
            ("verification", "User Verified",             "Rohan Mehta completed phone verification",                 "user",    "5",          False),
            ("iot_alert",    "Low Battery Alert",         "IoT alert: BH-008 Ranger Pro low battery (14%)",          "bike",    "BH-008",     False),
            ("maintenance",  "Maintenance Reminder",      "Maintenance reminder: BH-004 Flash Cycle service due",    "bike",    "BH-004",     True),
            ("booking",      "Platform Update",           "Platform update v2.4 deployed successfully",              "user",    "all",        True),
        ]

        for ntype, title, message, ttype, tid, is_read in notifs:
            n = Notification(type=ntype, title=title, message=message,
                             target_type=ttype, target_id=tid, is_read=is_read)
            db.session.add(n)

        # Seed User Sessions
        db.session.add(UserSession(user_id=1, device="Chrome on Windows 11 (This Session)", ip_address="192.168.1.101", is_active=True))
        db.session.add(UserSession(user_id=1, device="Safari on iPhone 15 Pro", ip_address="10.0.0.45", is_active=True))
        db.session.add(UserSession(user_id=1, device="Firefox on macOS Ventura", ip_address="172.16.23.4", is_active=False))

        # Seed Bank Details
        db.session.add(BankDetail(user_id=1, method_type="upi", upi_id="vishnu@paytm", is_primary=True))
        db.session.add(BankDetail(user_id=1, method_type="bank", bank_name="HDFC Bank", account_num="5010048293021", is_primary=False))

        # Seed Notification Preferences
        for cat in ["booking", "payment", "security", "newsletter"]:
            db.session.add(NotificationPref(user_id=1, category=cat, email=True, sms=True, in_app=True))

        # Seed Support Tickets
        db.session.add(SupportTicket(subject="GPS Tracking Failure", category="Bike Condition", description="GPS unit is not sending telemetry updates.", status="open"))
        db.session.add(SupportTicket(subject="Double Payment Deduction", category="Payment Issue", description="Deducted twice for ride BK-2024-1253.", status="resolved", replies='[{"sender":"agent","text":"Refund initiated successfully."}]'))

        # Seed Complaints
        db.session.add(Complaint(category="Fleet Issue", priority="High", description="Ranger Pro has flat front tire.", status="open"))

        # Seed Damage Reports
        db.session.add(DamageReport(bike_id="BH-008", severity="Severe", description="Front suspension damaged after minor collision.", estimated_cost=4500, status="pending"))

        # Seed Disputes
        db.session.add(Dispute(booking_code="BH-BK-1039", claimer_name="Meera Pillai", claim_amount=449, claim_reason="Charged for duration when bike was locked.", status="open"))

        # Seed FAQs
        db.session.add(FAQ(question="How do I unlock a bike?", answer="Select a bike from the fleet table and click the 'Remote Unlock' button.", category="Fleet"))
        db.session.add(FAQ(question="What is the refund turnaround time?", answer="Refunds are typically processed back to the original payment method in 5-7 business days.", category="Payments"))

        db.session.commit()
        print("[OK] Seeding complete!")
        print("   Admin login: admin@brohood.in / admin123")
        print("   Regular users: suresh@gmail.com / password123 (and others)")


if __name__ == "__main__":
    seed()

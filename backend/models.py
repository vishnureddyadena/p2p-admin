"""
BROHOOD — models.py
SQLAlchemy models. db.create_all() on startup (SQLite dev mode).
"""
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    id                  = db.Column(db.Integer, primary_key=True)
    name                = db.Column(db.String, nullable=False)
    email               = db.Column(db.String, unique=True, nullable=False)
    phone               = db.Column(db.String)
    password_hash       = db.Column(db.String, nullable=False)
    is_admin            = db.Column(db.Boolean, default=False)
    telemetry_id        = db.Column(db.String)
    membership          = db.Column(db.String, default="Standard")
    reward_tokens       = db.Column(db.Integer, default=0)
    total_rides         = db.Column(db.Integer, default=0)
    distance_ridden_km  = db.Column(db.Float,   default=0.0)
    profile_picture_url = db.Column(db.String)
    phone_verified      = db.Column(db.Boolean, default=False)
    bank_details        = db.Column(db.String)          # masked, e.g. "HDFC ••••1234"
    created_at          = db.Column(db.DateTime, server_default=db.func.now())
    last_login          = db.Column(db.DateTime)

    def to_dict(self):
        return {
            "id":                self.id,
            "name":              self.name,
            "email":             self.email,
            "phone":             self.phone or "",
            "isAdmin":           self.is_admin,
            "telemetryId":       self.telemetry_id,
            "membership":        self.membership,
            "rewardTokens":      self.reward_tokens,
            "totalRides":        self.total_rides,
            "distanceRiddenKm":  self.distance_ridden_km,
            "distanceRidden":    f"{self.distance_ridden_km:.0f} km",
            "profilePictureUrl": self.profile_picture_url or "",
            "phoneVerified":     self.phone_verified,
            "bankDetails":       self.bank_details or "",
            "createdAt":         self.created_at.isoformat() if self.created_at else None,
            "lastLogin":         self.last_login.isoformat() if self.last_login else None,
        }


class Bike(db.Model):
    id          = db.Column(db.String, primary_key=True)   # e.g. "BH-001"
    name        = db.Column(db.String, nullable=False)
    type        = db.Column(db.String)    # scooty/bike/cruiser/ebike/sports/cycle
    status      = db.Column(db.String, default="available")
    battery     = db.Column(db.Integer, default=100)
    lat         = db.Column(db.Float,   default=12.9716)
    lng         = db.Column(db.Float,   default=77.5946)
    rate_per_hr = db.Column(db.Float,   default=299)
    image_url   = db.Column(db.String)
    created_at  = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            "id":          self.id,
            "name":        self.name,
            "type":        self.type or "",
            "status":      self.status,
            "battery":     self.battery,
            "lat":         self.lat,
            "lng":         self.lng,
            "rate_per_hr": self.rate_per_hr,
            "imageUrl":    self.image_url or "",
            "createdAt":   self.created_at.isoformat() if self.created_at else None,
        }


class Booking(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    booking_code = db.Column(db.String, unique=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("user.id"))
    bike_id      = db.Column(db.String,  db.ForeignKey("bike.id"))
    start_time   = db.Column(db.DateTime, server_default=db.func.now())
    end_time     = db.Column(db.DateTime, nullable=True)
    status       = db.Column(db.String, default="ongoing")  # pending/ongoing/completed/cancelled
    amount       = db.Column(db.Float, default=0.0)

    user = db.relationship("User", backref="bookings", lazy=True)
    bike = db.relationship("Bike", backref="bookings", lazy=True)

    def to_dict(self):
        elapsed = ""
        if self.status == "ongoing" and self.start_time:
            s = ((__import__("datetime").datetime.utcnow()) - self.start_time).total_seconds()
            h, m = int(s // 3600), int((s % 3600) // 60)
            elapsed = f"{h}h {m}m" if h else f"{m}m"
        return {
            "id":        self.id,
            "code":      self.booking_code,
            "userId":    self.user_id,
            "bikeId":    self.bike_id,
            "rider":     self.user.name if self.user else "Unknown",
            "bike":      f"{self.bike.name} ({self.bike.id})" if self.bike else self.bike_id,
            "startTime": self.start_time.strftime("%I:%M %p") if self.start_time else "",
            "startDate": (self.start_time.strftime("%b ") + str(self.start_time.day) + self.start_time.strftime(", %Y")) if self.start_time else "",
            "endTime":   self.end_time.isoformat() if self.end_time else None,
            "status":    self.status,
            "amount":    f"₹{self.amount:,.0f}",
            "amountRaw": self.amount,
            "elapsed":   elapsed,
        }


class Notification(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    type        = db.Column(db.String)        # booking/payment/maintenance/verification/iot_alert/system
    title       = db.Column(db.String)
    message     = db.Column(db.String)
    target_type = db.Column(db.String)        # booking/bike/user/payout
    target_id   = db.Column(db.String)
    is_read     = db.Column(db.Boolean, default=False)
    created_at  = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            "id":         self.id,
            "type":       self.type,
            "title":      self.title,
            "message":    self.message,
            "targetType": self.target_type,
            "targetId":   self.target_id,
            "isRead":     self.is_read,
            "createdAt":  self.created_at.isoformat() if self.created_at else None,
        }


class SupportTicket(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    subject     = db.Column(db.String, nullable=False)
    category    = db.Column(db.String, nullable=False)
    description = db.Column(db.Text, nullable=False)
    status      = db.Column(db.String, default="open") # open/pending/resolved
    replies     = db.Column(db.Text, default="[]") # JSON string list of replies
    created_at  = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        import json
        try:
            replies_list = json.loads(self.replies or "[]")
        except Exception:
            replies_list = []
        return {
            "id": self.id,
            "subject": self.subject,
            "category": self.category,
            "description": self.description,
            "status": self.status,
            "replies": replies_list,
            "createdAt": self.created_at.isoformat() if self.created_at else None
        }


class Complaint(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    category    = db.Column(db.String, nullable=False)
    priority    = db.Column(db.String, default="Normal")
    description = db.Column(db.Text, nullable=False)
    attachment  = db.Column(db.String)
    status      = db.Column(db.String, default="open")
    created_at  = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            "id": self.id,
            "category": self.category,
            "priority": self.priority,
            "description": self.description,
            "attachment": self.attachment or "",
            "status": self.status,
            "createdAt": self.created_at.isoformat() if self.created_at else None
        }


class DamageReport(db.Model):
    id             = db.Column(db.Integer, primary_key=True)
    bike_id        = db.Column(db.String, nullable=False)
    severity       = db.Column(db.String, default="Minor")
    description    = db.Column(db.Text, nullable=False)
    estimated_cost = db.Column(db.Float, default=0.0)
    photo_url      = db.Column(db.String)
    status         = db.Column(db.String, default="pending")
    created_at     = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            "id": self.id,
            "bikeId": self.bike_id,
            "severity": self.severity,
            "description": self.description,
            "estimatedCost": self.estimated_cost,
            "photoUrl": self.photo_url or "",
            "status": self.status,
            "createdAt": self.created_at.isoformat() if self.created_at else None
        }


class Dispute(db.Model):
    id           = db.Column(db.Integer, primary_key=True)
    booking_code = db.Column(db.String, nullable=False)
    claimer_name = db.Column(db.String, nullable=False)
    claim_amount = db.Column(db.Float, default=0.0)
    claim_reason = db.Column(db.Text, nullable=False)
    status       = db.Column(db.String, default="open") # open/resolved
    created_at   = db.Column(db.DateTime, server_default=db.func.now())

    def to_dict(self):
        return {
            "id": self.id,
            "bookingCode": self.booking_code,
            "claimerName": self.claimer_name,
            "claimAmount": self.claim_amount,
            "claimReason": self.claim_reason,
            "status": self.status,
            "createdAt": self.created_at.isoformat() if self.created_at else None
        }


class FAQ(db.Model):
    id       = db.Column(db.Integer, primary_key=True)
    question = db.Column(db.String, nullable=False)
    answer   = db.Column(db.Text, nullable=False)
    category = db.Column(db.String, default="General")

    def to_dict(self):
        return {
            "id": self.id,
            "question": self.question,
            "answer": self.answer,
            "category": self.category
        }


class UserSession(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("user.id"), default=1)
    device      = db.Column(db.String, default="Chrome on Windows 11")
    ip_address  = db.Column(db.String, default="192.168.1.101")
    last_active = db.Column(db.DateTime, server_default=db.func.now())
    is_active   = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "device": self.device,
            "ipAddress": self.ip_address,
            "lastActive": self.last_active.isoformat() if self.last_active else None,
            "isActive": self.is_active
        }


class BankDetail(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey("user.id"), default=1)
    method_type = db.Column(db.String, default="upi") # upi or bank
    upi_id      = db.Column(db.String)
    account_num = db.Column(db.String)
    bank_name   = db.Column(db.String)
    is_primary  = db.Column(db.Boolean, default=False)

    def to_dict(self):
        # Mask numbers for display security
        masked_acct = ""
        if self.account_num:
            masked_acct = f"••••{self.account_num[-4:]}" if len(self.account_num) >= 4 else "••••"
        masked_upi = ""
        if self.upi_id:
            parts = self.upi_id.split('@')
            if len(parts) == 2:
                masked_upi = f"{parts[0][:3]}•••@{parts[1]}"
            else:
                masked_upi = "•••@upi"
        return {
            "id": self.id,
            "methodType": self.method_type,
            "upiId": masked_upi,
            "accountNum": masked_acct,
            "bankName": self.bank_name or "",
            "isPrimary": self.is_primary
        }


class NotificationPref(db.Model):
    id       = db.Column(db.Integer, primary_key=True)
    user_id  = db.Column(db.Integer, db.ForeignKey("user.id"), default=1)
    category = db.Column(db.String, nullable=False) # booking, payment, security, newsletter
    email    = db.Column(db.Boolean, default=True)
    sms      = db.Column(db.Boolean, default=True)
    in_app   = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "category": self.category,
            "email": self.email,
            "sms": self.sms,
            "inApp": self.in_app
        }


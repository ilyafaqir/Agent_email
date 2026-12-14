from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Client(db.Model):
    __tablename__ = "clients"

    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    personal_email = db.Column(db.String(255), nullable=True)
    default_subject = db.Column(db.String(255), default="")
    default_body = db.Column(db.Text, default="")
    default_signature = db.Column(db.Text, default="")
    default_language = db.Column(db.String(20), default="de")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    # Relations avec suppression en cascade pour maintenir l'intégrité
    email_setting = db.relationship(
        "ClientEmailSetting",
        backref="client",
        uselist=False,
        cascade="all, delete-orphan",
    )
    documents = db.relationship(
        "ClientDocument",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    templates = db.relationship(
        "EmailTemplate",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    email_lists = db.relationship(
        "EmailList",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    employer_emails = db.relationship(
        "EmployerEmail",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    campaigns = db.relationship(
        "Campaign",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    applications = db.relationship(
        "Application",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    inbound_emails = db.relationship(
        "InboundEmail",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )
    positive_inbound_emails = db.relationship(
        "PositiveInboundEmail",
        backref="client",
        lazy=True,
        cascade="all, delete-orphan",
    )

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def smtp_status(self):
        if not self.email_setting or not self.email_setting.gmail_address:
            return "not_configured"
        return self.email_setting.smtp_status or "not_configured"


class ClientEmailSetting(db.Model):
    __tablename__ = "client_email_settings"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("clients.id"), unique=True, nullable=False
    )
    gmail_address = db.Column(db.String(255), nullable=True)
    encrypted_app_password = db.Column(db.Text, nullable=True)
    smtp_status = db.Column(db.String(50), default="not_configured", nullable=False)
    smtp_error = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)


class ClientDocument(db.Model):
    __tablename__ = "client_documents"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    category = db.Column(db.String(50), default="Autre", nullable=False)
    is_default = db.Column(db.Boolean, default=False, nullable=False)
    page_count = db.Column(db.Integer, default=0, nullable=False)
    file_size = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)


class EmailTemplate(db.Model):
    __tablename__ = "email_templates"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    body = db.Column(db.Text, nullable=False)
    signature = db.Column(db.Text, default="")
    language = db.Column(db.String(20), default="de", nullable=False)
    default_document_ids = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    def get_default_doc_id_list(self):
        if not self.default_document_ids:
            return []
        return [
            int(x) for x in self.default_document_ids.split(",") if x.strip().isdigit()
        ]


class EmailList(db.Model):
    __tablename__ = "email_lists"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    original_filename = db.Column(db.String(255), nullable=True)
    total_detected = db.Column(db.Integer, default=0, nullable=False)
    duplicates_removed = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    emails = db.relationship(
        "EmployerEmail",
        backref="email_list",
        lazy=True,
        cascade="all, delete-orphan",
    )


class EmployerEmail(db.Model):
    __tablename__ = "employer_emails"
    __table_args__ = (
        db.UniqueConstraint("list_id", "email", name="uq_employer_list_email"),
    )

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    list_id = db.Column(db.Integer, db.ForeignKey("email_lists.id"), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    company_name = db.Column(db.String(200), default="")
    recruiter_name = db.Column(db.String(200), default="")
    # valid, invalid, contacted
    status = db.Column(db.String(30), default="valid", nullable=False)
    is_selected = db.Column(db.Boolean, default=True, nullable=False)
    contacted_at = db.Column(db.DateTime, nullable=True)


class Campaign(db.Model):
    __tablename__ = "campaigns"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    list_id = db.Column(db.Integer, db.ForeignKey("email_lists.id"), nullable=True)
    template_id = db.Column(
        db.Integer, db.ForeignKey("email_templates.id"), nullable=True
    )
    name = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(255), default="")
    body = db.Column(db.Text, default="")
    signature = db.Column(db.Text, default="")
    language = db.Column(db.String(20), default="de")
    job_title = db.Column(db.String(200), default="")
    document_ids = db.Column(db.Text, default="")
    delay_seconds = db.Column(db.Integer, default=5, nullable=False)
    send_limit = db.Column(db.Integer, default=50, nullable=False)
    # draft, running, paused, stopped, completed, failed
    status = db.Column(db.String(30), default="draft", nullable=False)
    total_recipients = db.Column(db.Integer, default=0, nullable=False)
    sent_count = db.Column(db.Integer, default=0, nullable=False)
    failed_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    email_list = db.relationship("EmailList", foreign_keys=[list_id])
    template = db.relationship("EmailTemplate", foreign_keys=[template_id])
    applications = db.relationship(
        "Application",
        backref="campaign",
        lazy=True,
        cascade="all, delete-orphan",
    )


class Application(db.Model):
    __tablename__ = "applications"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey("clients.id"), nullable=False)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id"), nullable=True)
    sender_email = db.Column(db.String(255), default="")
    recipient_email = db.Column(db.String(255), nullable=False)
    company_name = db.Column(db.String(200), default="")
    subject = db.Column(db.String(255), default="")
    # pending, sent, failed, skipped
    status = db.Column(db.String(30), default="pending", nullable=False)
    error_message = db.Column(db.Text, nullable=True)
    sent_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    attachments = db.relationship(
        "ApplicationAttachment",
        backref="application",
        lazy=True,
        cascade="all, delete-orphan",
    )


class ApplicationAttachment(db.Model):
    __tablename__ = "application_attachments"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(
        db.Integer, db.ForeignKey("applications.id"), nullable=False
    )
    document_id = db.Column(
        db.Integer, db.ForeignKey("client_documents.id"), nullable=False
    )

    document = db.relationship("ClientDocument", foreign_keys=[document_id])


class GroqApiKey(db.Model):
    __tablename__ = "groq_api_keys"

    id = db.Column(db.Integer, primary_key=True)
    encrypted_key = db.Column(db.Text, nullable=False)
    label = db.Column(db.String(80), default="")
    position = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)


class GroqRotationState(db.Model):
    __tablename__ = "groq_rotation_state"

    id = db.Column(db.Integer, primary_key=True)
    next_index = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(
        db.DateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class InboundEmail(db.Model):
    """Historique permanent de tous les e-mails déjà traités (positifs et négatifs)."""

    __tablename__ = "inbound_emails"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("clients.id"), nullable=False, index=True
    )
    uid = db.Column(db.String(120), nullable=False)
    sender_email = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(500), default="")
    body_excerpt = db.Column(db.Text, default="")
    received_at = db.Column(db.DateTime, nullable=True)

    # Verdict binaire ("positif" ou "negatif") + catégorie détaillée
    verdict = db.Column(db.String(20), default="negatif", nullable=False, index=True)
    category = db.Column(db.String(50), default="autre", nullable=False)
    summary = db.Column(db.Text, default="")
    suggested_reply = db.Column(db.Text, default="")
    attachments_summary = db.Column(db.Text, default="")
    analysis_error = db.Column(db.Text, default="")

    analyzed_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    positive_entry = db.relationship(
        "PositiveInboundEmail",
        backref="inbound_email",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        db.UniqueConstraint("client_id", "uid", name="uq_client_inbound_uid"),
    )


class PositiveInboundEmail(db.Model):
    """Stockage dédié exclusivement aux e-mails classés comme POSITIFS."""

    __tablename__ = "positive_inbound_emails"

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(
        db.Integer, db.ForeignKey("clients.id"), nullable=False, index=True
    )
    inbound_email_id = db.Column(
        db.Integer,
        db.ForeignKey("inbound_emails.id"),
        nullable=False,
        unique=True,
    )
    uid = db.Column(db.String(120), nullable=False)
    sender_email = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(500), default="")
    received_at = db.Column(db.DateTime, nullable=True)
    category = db.Column(db.String(50), default="entretien", nullable=False)
    summary = db.Column(db.Text, default="")
    suggested_reply = db.Column(db.Text, default="")
    attachments_summary = db.Column(db.Text, default="")
    body_excerpt = db.Column(db.Text, default="")
    processed_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("client_id", "uid", name="uq_client_positive_uid"),
    )
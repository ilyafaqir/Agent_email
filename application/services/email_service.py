import mimetypes
import smtplib
import threading
import time
from email.message import EmailMessage
from pathlib import Path

from models import (
    Application,
    ApplicationAttachment,
    Campaign,
    Client,
    ClientDocument,
    EmployerEmail,
    db,
    utc_now,
)
from services.encryption import decrypt_password
from services.pdf_service import get_safe_document_path

# Contrôle d'état en mémoire pour les campagnes actives (pause / reprise / arrêt)
_campaign_controls = {}
_controls_lock = threading.Lock()


def render_template_text(template_text: str, context: dict) -> str:
    """Remplace les variables dynamiques dans un objet ou corps d'email."""
    if not template_text:
        return ""
    result = template_text
    replacements = {
        "{{client_name}}": context.get("client_name", ""),
        "{{company_name}}": context.get("company_name", ""),
        "{{recruiter_name}}": context.get("recruiter_name", ""),
        "{{job_title}}": context.get("job_title", ""),
        "{{recipient_email}}": context.get("recipient_email", ""),
    }
    for placeholder, value in replacements.items():
        result = result.replace(placeholder, str(value or ""))
    return result


def test_gmail_connection(
    gmail_address: str,
    app_password: str,
    smtp_server: str = "smtp.gmail.com",
    smtp_port: int = 587,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """
    Teste la connexion SMTP Gmail (STARTTLS port 587).
    Ne journalise jamais le mot de passe.
    """
    address = (gmail_address or "").strip()
    password = (app_password or "").strip()

    if not address or "@" not in address:
        return False, "Adresse Gmail invalide."
    if not password:
        return False, "Le mot de passe d'application Gmail est requis."

    if dry_run:
        return True, "Connexion réussie (mode simulation actif)."

    try:
        with smtplib.SMTP(smtp_server, smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(address, password)
        return True, "Connexion SMTP Gmail réussie."
    except smtplib.SMTPAuthenticationError:
        return (
            False,
            "Échec d'authentification Gmail. Vérifiez l'adresse et le mot de passe d'application (App Password).",
        )
    except smtplib.SMTPConnectError:
        return False, "Impossible de se connecter au serveur smtp.gmail.com:587."
    except TimeoutError:
        return False, "Délai d'attente dépassé lors de la connexion au serveur Gmail."
    except Exception as exc:
        return False, f"Erreur SMTP : {type(exc).__name__}"


def send_application_email(
    gmail_address: str,
    app_password: str,
    recipient_email: str,
    subject: str,
    body: str,
    signature: str = "",
    attachments: list = None,
    smtp_server: str = "smtp.gmail.com",
    smtp_port: int = 587,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """
    Construit et envoie un email de candidature avec pièces jointes PDF via smtplib.
    attachments: liste de tuples (Path, nom_affichage)
    """
    msg = EmailMessage()
    msg["From"] = gmail_address
    msg["To"] = recipient_email
    msg["Subject"] = subject

    full_body = body or ""
    if signature and signature.strip():
        full_body = f"{full_body.rstrip()}\n\n{signature.strip()}"
    msg.set_content(full_body)

    for file_path, display_name in attachments or []:
        path = Path(file_path)
        if not path.exists():
            continue
        mime_type, _ = mimetypes.guess_type(str(path))
        maintype, subtype = ("application", "pdf")
        if mime_type and "/" in mime_type:
            maintype, subtype = mime_type.split("/", 1)
        msg.add_attachment(
            path.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=display_name or path.name,
        )

    if dry_run:
        return True, "Envoyé (mode simulation)."

    try:
        with smtplib.SMTP(smtp_server, smtp_port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(gmail_address, app_password)
            server.send_message(msg)
        return True, ""
    except smtplib.SMTPAuthenticationError:
        return False, "Échec d'authentification SMTP Gmail."
    except smtplib.SMTPRecipientsRefused:
        return False, "Adresse destinataire refusée par le serveur."
    except Exception as exc:
        return False, f"Erreur d'envoi : {type(exc).__name__}"


def _set_control(campaign_id: int, state: str):
    with _controls_lock:
        _campaign_controls[campaign_id] = state


def _get_control(campaign_id: int) -> str:
    with _controls_lock:
        return _campaign_controls.get(campaign_id, "running")


def pause_campaign(campaign_id: int):
    _set_control(campaign_id, "paused")


def resume_campaign(campaign_id: int):
    _set_control(campaign_id, "running")


def stop_campaign(campaign_id: int):
    _set_control(campaign_id, "stopped")


def start_campaign_worker(app, campaign_id: int, recipient_ids: list[int]):
    """Démarre l'envoi d'une campagne dans un thread dédié avec contexte Flask."""
    _set_control(campaign_id, "running")
    worker = threading.Thread(
        target=_run_campaign,
        args=(app, campaign_id, recipient_ids),
        daemon=True,
    )
    worker.start()


def _run_campaign(app, campaign_id: int, recipient_ids: list[int]):
    with app.app_context():
        campaign = db.session.get(Campaign, campaign_id)
        if not campaign:
            return

        client = db.session.get(Client, campaign.client_id)
        if not client or not client.email_setting:
            campaign.status = "failed"
            db.session.commit()
            return

        gmail_address = client.email_setting.gmail_address or ""
        encrypted_pwd = client.email_setting.encrypted_app_password or ""
        try:
            app_password = decrypt_password(encrypted_pwd)
        except Exception:
            campaign.status = "failed"
            db.session.commit()
            return

        # Préparer les pièces jointes PDF autorisées pour ce client uniquement
        upload_root = Path(app.config["UPLOAD_FOLDER"])
        doc_ids = [
            int(x) for x in (campaign.document_ids or "").split(",") if x.strip().isdigit()
        ]
        selected_docs = []
        if doc_ids:
            docs = ClientDocument.query.filter(
                ClientDocument.client_id == client.id,
                ClientDocument.id.in_(doc_ids),
            ).all()
            for doc in docs:
                safe_path = get_safe_document_path(doc, client.id, upload_root)
                if safe_path:
                    selected_docs.append((doc, safe_path))

        attachments_payload = [(path, doc.filename) for doc, path in selected_docs]

        # Récupérer les destinataires de ce client en respectant la limite d'envoi
        recipients = (
            EmployerEmail.query.filter(
                EmployerEmail.client_id == client.id,
                EmployerEmail.id.in_(recipient_ids),
            )
            .limit(campaign.send_limit)
            .all()
        )

        campaign.status = "running"
        campaign.total_recipients = len(recipients)
        db.session.commit()

        # Prévention des envois en double dans la même campagne
        sent_in_campaign = set()
        smtp_server = app.config["SMTP_SERVER"]
        smtp_port = app.config["SMTP_PORT"]
        dry_run = app.config["SMTP_DRY_RUN"]

        for index, recipient in enumerate(recipients):
            # Gérer pause / arrêt
            while _get_control(campaign_id) == "paused":
                db.session.refresh(campaign)
                if campaign.status != "paused":
                    campaign.status = "paused"
                    db.session.commit()
                time.sleep(0.5)

            if _get_control(campaign_id) == "stopped":
                campaign.status = "stopped"
                db.session.commit()
                return

            if campaign.status == "paused":
                campaign.status = "running"
                db.session.commit()

            email_lower = recipient.email.strip().lower()
            if email_lower in sent_in_campaign:
                app_record = Application(
                    client_id=client.id,
                    campaign_id=campaign.id,
                    sender_email=gmail_address,
                    recipient_email=email_lower,
                    company_name=recipient.company_name or "",
                    subject=campaign.subject,
                    status="skipped",
                    error_message="Doublon évité dans la campagne.",
                )
                db.session.add(app_record)
                db.session.commit()
                continue

            sent_in_campaign.add(email_lower)

            context = {
                "client_name": client.full_name,
                "company_name": recipient.company_name or "",
                "recruiter_name": recipient.recruiter_name or "",
                "job_title": campaign.job_title or "",
                "recipient_email": email_lower,
            }
            rendered_subject = render_template_text(campaign.subject, context)
            rendered_body = render_template_text(campaign.body, context)
            rendered_signature = render_template_text(campaign.signature, context)

            ok, err_msg = send_application_email(
                gmail_address=gmail_address,
                app_password=app_password,
                recipient_email=email_lower,
                subject=rendered_subject,
                body=rendered_body,
                signature=rendered_signature,
                attachments=attachments_payload,
                smtp_server=smtp_server,
                smtp_port=smtp_port,
                dry_run=dry_run,
            )

            app_record = Application(
                client_id=client.id,
                campaign_id=campaign.id,
                sender_email=gmail_address,
                recipient_email=email_lower,
                company_name=recipient.company_name or "",
                subject=rendered_subject,
                status="sent" if ok else "failed",
                error_message=None if ok else err_msg,
                sent_at=utc_now() if ok else None,
            )
            db.session.add(app_record)
            db.session.flush()

            for doc, _ in selected_docs:
                db.session.add(
                    ApplicationAttachment(
                        application_id=app_record.id,
                        document_id=doc.id,
                    )
                )

            if ok:
                campaign.sent_count += 1
                recipient.status = "contacted"
                recipient.contacted_at = utc_now()
            else:
                campaign.failed_count += 1

            db.session.commit()

            # Respecter le délai configurable entre deux emails (sauf après le dernier)
            if index < len(recipients) - 1 and campaign.delay_seconds > 0:
                waited = 0.0
                while waited < campaign.delay_seconds:
                    if _get_control(campaign_id) == "stopped":
                        campaign.status = "stopped"
                        db.session.commit()
                        return
                    time.sleep(min(0.5, campaign.delay_seconds - waited))
                    waited += 0.5

        campaign.status = "completed"
        db.session.commit()
        with _controls_lock:
            _campaign_controls.pop(campaign_id, None)

from datetime import datetime
from pathlib import Path
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import case

from models import (
    Application,
    ApplicationAttachment,
    Campaign,
    Client,
    ClientDocument,
    EmailList,
    EmailTemplate,
    EmployerEmail,
    db,
    utc_now,
)
from routes import login_required
from services.email_service import (
    pause_campaign,
    render_template_text,
    resume_campaign,
    send_application_email,
    start_campaign_worker,
    stop_campaign,
)
from services.encryption import decrypt_password
from services.pdf_service import get_safe_document_path

campaigns_bp = Blueprint("campaigns", __name__)

SUPPORTED_LANGUAGES = [
    ("de", "Allemand"),
    ("fr", "Français"),
    ("en", "Anglais"),
]


# ---------------------------------------------------------------------------
# Modèles d'emails
# ---------------------------------------------------------------------------


@campaigns_bp.route("/templates")
@login_required
def list_templates():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    selected_client_id = request.args.get("client_id", type=int)
    if not selected_client_id and clients:
        selected_client_id = clients[0].id

    selected_client = (
        db.session.get(Client, selected_client_id) if selected_client_id else None
    )
    templates = []
    documents = []
    if selected_client:
        templates = (
            EmailTemplate.query.filter_by(client_id=selected_client.id)
            .order_by(EmailTemplate.created_at.desc())
            .all()
        )
        documents = (
            ClientDocument.query.filter_by(client_id=selected_client.id)
            .order_by(ClientDocument.created_at.desc())
            .all()
        )

    return render_template(
        "email_templates.html",
        clients=clients,
        selected_client=selected_client,
        templates=templates,
        documents=documents,
        languages=SUPPORTED_LANGUAGES,
    )


@campaigns_bp.route("/templates/create", methods=["POST"])
@login_required
def create_template():
    client_id = request.form.get("client_id", type=int)
    client = db.get_or_404(Client, client_id)

    name = request.form.get("name", "").strip()
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    signature = request.form.get("signature", "").strip()
    language = request.form.get("language", "de").strip()
    doc_ids = request.form.getlist("document_ids")

    if not name or not subject or not body:
        flash("Le nom, l'objet et le corps du modèle sont obligatoires.", "danger")
        return redirect(url_for("campaigns.list_templates", client_id=client.id))

    valid_doc_ids = [
        str(d.id)
        for d in ClientDocument.query.filter(
            ClientDocument.client_id == client.id,
            ClientDocument.id.in_([int(x) for x in doc_ids if x.isdigit()]),
        ).all()
    ]

    tpl = EmailTemplate(
        client_id=client.id,
        name=name,
        subject=subject,
        body=body,
        signature=signature,
        language=language,
        default_document_ids=",".join(valid_doc_ids),
    )
    db.session.add(tpl)
    db.session.commit()
    flash(f"Modèle « {name} » enregistré.", "success")
    return redirect(url_for("campaigns.list_templates", client_id=client.id))


@campaigns_bp.route("/templates/<int:template_id>/edit", methods=["POST"])
@login_required
def edit_template(template_id):
    tpl = db.get_or_404(EmailTemplate, template_id)
    tpl.name = request.form.get("name", tpl.name).strip()
    tpl.subject = request.form.get("subject", tpl.subject).strip()
    tpl.body = request.form.get("body", tpl.body).strip()
    tpl.signature = request.form.get("signature", "").strip()
    tpl.language = request.form.get("language", tpl.language).strip()

    doc_ids = request.form.getlist("document_ids")
    valid_doc_ids = [
        str(d.id)
        for d in ClientDocument.query.filter(
            ClientDocument.client_id == tpl.client_id,
            ClientDocument.id.in_([int(x) for x in doc_ids if x.isdigit()]),
        ).all()
    ]
    tpl.default_document_ids = ",".join(valid_doc_ids)

    db.session.commit()
    flash("Modèle d'email mis à jour.", "success")
    return redirect(url_for("campaigns.list_templates", client_id=tpl.client_id))


@campaigns_bp.route("/templates/<int:template_id>/delete", methods=["POST"])
@login_required
def delete_template(template_id):
    tpl = db.get_or_404(EmailTemplate, template_id)
    client_id = tpl.client_id
    db.session.delete(tpl)
    db.session.commit()
    flash("Modèle supprimé.", "info")
    return redirect(url_for("campaigns.list_templates", client_id=client_id))


# ---------------------------------------------------------------------------
# Campagnes d'envoi et envoi individuel
# ---------------------------------------------------------------------------


@campaigns_bp.route("/campaigns")
@login_required
def list_campaigns():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()

    page = request.args.get("page", 1, type=int)
    per_page = 10

    # Toujours afficher les campagnes en cours / en pause en haut, puis les autres par date décroissante
    active_priority = case(
        (Campaign.status.in_(["running", "paused"]), 0),
        else_=1,
    )
    pagination = (
        Campaign.query.order_by(active_priority.asc(), Campaign.created_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )

    return render_template(
        "campaigns.html",
        clients=clients,
        campaigns=pagination.items,
        pagination=pagination,
        languages=SUPPORTED_LANGUAGES,
        default_delay=current_app.config["DEFAULT_DELAY_SECONDS"],
        default_limit=current_app.config["DEFAULT_SEND_LIMIT"],
        dry_run=current_app.config["SMTP_DRY_RUN"],
    )


@campaigns_bp.route("/ajax/clients/<int:client_id>/campaign-data")
@login_required
def api_client_campaign_data(client_id):
    """Retourne les données d'un client pour l'assistant de campagne (sans jamais exposer le mot de passe)."""
    client = db.get_or_404(Client, client_id)

    gmail_address = (
        client.email_setting.gmail_address if client.email_setting else ""
    ) or ""
    has_password = bool(
        client.email_setting and client.email_setting.encrypted_app_password
    )
    smtp_status = client.smtp_status

    # Une seule requête pour tous les compteurs
    counts = {
        (list_id, status): n
        for list_id, status, n in db.session.query(
            EmployerEmail.list_id,
            EmployerEmail.status,
            db.func.count(EmployerEmail.id),
        )
        .filter(EmployerEmail.client_id == client.id)
        .group_by(EmployerEmail.list_id, EmployerEmail.status)
    }
    lists_data = [
        {
            "id": lst.id,
            "name": lst.name,
            "valid_count": counts.get((lst.id, "valid"), 0),
            "contacted_count": counts.get((lst.id, "contacted"), 0),
        }
        for lst in EmailList.query.filter_by(client_id=client.id).order_by(
            EmailList.created_at.desc()
        )
    ]

    templates_data = [
        {
            "id": t.id,
            "name": t.name,
            "subject": t.subject,
            "body": t.body,
            "signature": t.signature or "",
            "language": t.language,
            "default_document_ids": t.get_default_doc_id_list(),
        }
        for t in EmailTemplate.query.filter_by(client_id=client.id).order_by(
            EmailTemplate.created_at.desc()
        )
    ]

    docs_data = [
        {
            "id": d.id,
            "filename": d.filename,
            "category": d.category,
            "is_default": d.is_default,
            "page_count": d.page_count,
        }
        for d in ClientDocument.query.filter_by(client_id=client.id).order_by(
            ClientDocument.created_at.desc()
        )
    ]

    return jsonify(
        {
            "client": {
                "id": client.id,
                "full_name": client.full_name,
                "default_subject": client.default_subject or "",
                "default_body": client.default_body or "",
                "default_signature": client.default_signature or "",
                "default_language": client.default_language or "de",
            },
            "gmail": {
                "address": gmail_address,
                "configured": bool(gmail_address and has_password),
                "smtp_status": smtp_status,
            },
            "lists": lists_data,
            "templates": templates_data,
            "documents": docs_data,
        }
    )


def _recipients_query(list_id, include_contacted):
    q = EmployerEmail.query.filter(
        EmployerEmail.list_id == list_id, EmployerEmail.status != "invalid"
    )
    if not include_contacted:
        q = q.filter(EmployerEmail.status == "valid")
    return q


def _selected_recipient_ids(client_id, list_id, limit):
    """Retourne au maximum `limit` identifiants, filtrés directement en SQL."""
    email_list = db.session.get(EmailList, list_id) if list_id else None
    if not email_list or email_list.client_id != client_id:
        return []

    def ids(field):
        return [int(x) for x in request.form.get(field, "").split(",") if x.isdigit()]

    mode = request.form.get("selection_mode", "default")
    conditions = [EmployerEmail.id.in_(ids("included_ids"))]
    if mode == "all":
        conditions.append(db.true())
    elif mode == "default":
        conditions.append(
            db.and_(
                EmployerEmail.is_selected.is_(True), EmployerEmail.status == "valid"
            )
        )

    rows = (
        _recipients_query(list_id, request.form.get("include_contacted") == "1")
        .filter(db.or_(*conditions), EmployerEmail.id.notin_(ids("excluded_ids")))
        .with_entities(EmployerEmail.id)
        .order_by(EmployerEmail.id.asc())
        .limit(limit)
    )
    return [row.id for row in rows]


@campaigns_bp.route("/ajax/email-lists/<int:list_id>/recipients")
@login_required
def api_list_recipients(list_id):
    """Retourne les compteurs, et une page d'adresses seulement si demandée."""
    email_list = db.get_or_404(EmailList, list_id)
    base = _recipients_query(
        email_list.id, request.args.get("include_contacted") == "1"
    )

    counts = {
        "total": base.count(),
        "default_count": base.filter(
            EmployerEmail.is_selected.is_(True), EmployerEmail.status == "valid"
        ).count(),
    }
    if request.args.get("show") != "1":
        return jsonify(counts)

    q = base
    search = request.args.get("q", "").strip()
    if search:
        like = f"%{search}%"
        q = q.filter(
            db.or_(
                EmployerEmail.email.ilike(like),
                EmployerEmail.company_name.ilike(like),
            )
        )
    pagination = q.order_by(EmployerEmail.id.asc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=50, error_out=False
    )

    return jsonify(
        {
            **counts,
            "page": pagination.page,
            "pages": pagination.pages,
            "found": pagination.total,
            "recipients": [
                {
                    "id": r.id,
                    "email": r.email,
                    "company_name": r.company_name or "",
                    "status": r.status,
                    "is_selected": bool(r.is_selected and r.status == "valid"),
                }
                for r in pagination.items
            ],
        }
    )


@campaigns_bp.route("/campaigns/start", methods=["POST"])
@login_required
def start_campaign():
    client_id = request.form.get("client_id", type=int)
    list_id = request.form.get("list_id", type=int)
    template_id = request.form.get("template_id", type=int)
    name = request.form.get("campaign_name", "").strip()
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    signature = request.form.get("signature", "").strip()
    language = request.form.get("language", "de").strip()
    job_title = request.form.get("job_title", "").strip()
    delay_raw = request.form.get("delay_seconds", type=int)
    delay_seconds = max(0, delay_raw if delay_raw is not None else 5)
    limit_raw = request.form.get("send_limit", type=int)
    send_limit = max(1, limit_raw if limit_raw is not None else 50)
    confirmed = request.form.get("confirmed") == "yes"

    if not confirmed:
        flash("Veuillez confirmer explicitement le démarrage de la campagne.", "warning")
        return redirect(url_for("campaigns.list_campaigns"))

    client = db.get_or_404(Client, client_id)
    if (
        not client.email_setting
        or not client.email_setting.gmail_address
        or not client.email_setting.encrypted_app_password
    ):
        flash("Ce client ne dispose pas d'une configuration Gmail complète.", "danger")
        return redirect(url_for("campaigns.list_campaigns"))

    recipient_ids = _selected_recipient_ids(client.id, list_id, send_limit)
    if not recipient_ids:
        flash("Veuillez sélectionner au moins un destinataire.", "warning")
        return redirect(url_for("campaigns.list_campaigns"))

    if template_id:
        tpl = db.session.get(EmailTemplate, template_id)
        if tpl and tpl.client_id == client.id:
            subject = subject or tpl.subject
            body = body or tpl.body
            signature = signature or (tpl.signature or "")
            language = language or tpl.language

    subject = subject or (client.default_subject or "").strip()
    body = body or (client.default_body or "").strip()
    signature = signature or (client.default_signature or "").strip()

    if not subject or not body:
        flash(
            "Aucun objet ou corps de message configuré pour ce client. Renseignez-les dans le profil du client ou dans l'option de personnalisation.",
            "danger",
        )
        return redirect(url_for("campaigns.list_campaigns"))

    doc_ids = [int(x) for x in request.form.getlist("document_ids") if x.isdigit()]
    valid_doc_ids = [
        str(d.id)
        for d in ClientDocument.query.filter(
            ClientDocument.client_id == client.id,
            ClientDocument.id.in_(doc_ids),
        ).all()
    ]

    campaign = Campaign(
        client_id=client.id,
        list_id=list_id,
        template_id=template_id,
        name=name
        or f"Campagne {client.full_name} ({utc_now().strftime('%d/%m %H:%M')})",
        subject=subject,
        body=body,
        signature=signature,
        language=language,
        job_title=job_title,
        document_ids=",".join(valid_doc_ids),
        delay_seconds=delay_seconds,
        send_limit=send_limit,
        status="running",
        total_recipients=min(len(recipient_ids), send_limit),
    )
    db.session.add(campaign)
    db.session.commit()

    start_campaign_worker(
        current_app._get_current_object(),
        campaign.id,
        recipient_ids,
    )
    flash(f"Campagne « {campaign.name} » démarrée.", "success")
    return redirect(url_for("campaigns.list_campaigns"))


@campaigns_bp.route("/campaigns/send-single", methods=["POST"])
@login_required
def send_single_application():
    """Envoi individuel d'une candidature pour un client."""
    client_id = request.form.get("client_id", type=int)
    recipient_email = request.form.get("recipient_email", "").strip().lower()
    company_name = request.form.get("company_name", "").strip()
    recruiter_name = request.form.get("recruiter_name", "").strip()
    job_title = request.form.get("job_title", "").strip()
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    signature = request.form.get("signature", "").strip()
    doc_ids = [int(x) for x in request.form.getlist("document_ids") if x.isdigit()]

    client = db.get_or_404(Client, client_id)
    if (
        not client.email_setting
        or not client.email_setting.gmail_address
        or not client.email_setting.encrypted_app_password
    ):
        flash("Configuration Gmail manquante pour ce client.", "danger")
        return redirect(url_for("campaigns.list_campaigns"))

    subject = subject or (client.default_subject or "").strip()
    body = body or (client.default_body or "").strip()
    signature = signature or (client.default_signature or "").strip()

    if not recipient_email:
        flash("Veuillez sélectionner un destinataire.", "danger")
        return redirect(url_for("campaigns.list_campaigns"))

    if not subject or not body:
        flash(
            "Aucun objet ou message par défaut trouvé sur ce client. Configurez-les dans son profil.",
            "danger",
        )
        return redirect(url_for("campaigns.list_campaigns"))

    try:
        app_password = decrypt_password(client.email_setting.encrypted_app_password)
    except Exception:
        flash("Impossible de déchiffrer le mot de passe Gmail.", "danger")
        return redirect(url_for("campaigns.list_campaigns"))

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    selected_docs = []
    if doc_ids:
        for doc in ClientDocument.query.filter(
            ClientDocument.client_id == client.id,
            ClientDocument.id.in_(doc_ids),
        ).all():
            safe_path = get_safe_document_path(doc, client.id, upload_root)
            if safe_path:
                selected_docs.append((doc, safe_path))

    context = {
        "client_name": client.full_name,
        "company_name": company_name,
        "recruiter_name": recruiter_name,
        "job_title": job_title,
        "recipient_email": recipient_email,
    }
    rendered_subject = render_template_text(subject, context)
    rendered_body = render_template_text(body, context)
    rendered_signature = render_template_text(signature, context)

    ok, err_msg = send_application_email(
        gmail_address=client.email_setting.gmail_address,
        app_password=app_password,
        recipient_email=recipient_email,
        subject=rendered_subject,
        body=rendered_body,
        signature=rendered_signature,
        attachments=[(p, d.filename) for d, p in selected_docs],
        smtp_server=current_app.config["SMTP_SERVER"],
        smtp_port=current_app.config["SMTP_PORT"],
        dry_run=current_app.config["SMTP_DRY_RUN"],
    )

    app_record = Application(
        client_id=client.id,
        campaign_id=None,
        sender_email=client.email_setting.gmail_address,
        recipient_email=recipient_email,
        company_name=company_name,
        subject=rendered_subject,
        status="sent" if ok else "failed",
        error_message=None if ok else err_msg,
        sent_at=utc_now() if ok else None,
    )
    db.session.add(app_record)
    db.session.flush()
    for doc, _ in selected_docs:
        db.session.add(
            ApplicationAttachment(application_id=app_record.id, document_id=doc.id)
        )
    db.session.commit()

    if ok:
        flash(f"Candidature envoyée à {recipient_email}.", "success")
    else:
        flash(f"Échec de l'envoi à {recipient_email} : {err_msg}", "danger")
    return redirect(url_for("campaigns.history"))


@campaigns_bp.route("/campaigns/<int:campaign_id>/<action>", methods=["POST"])
@login_required
def control_campaign(campaign_id, action):
    campaign = db.get_or_404(Campaign, campaign_id)
    if action == "pause":
        pause_campaign(campaign.id)
        campaign.status = "paused"
        db.session.commit()
        flash("Campagne mise en pause.", "info")
    elif action == "resume":
        resume_campaign(campaign.id)
        campaign.status = "running"
        db.session.commit()
        flash("Campagne reprise.", "success")
    elif action == "stop":
        stop_campaign(campaign.id)
        campaign.status = "stopped"
        db.session.commit()
        flash("Campagne arrêtée.", "warning")
    else:
        abort(400)
    return redirect(url_for("campaigns.list_campaigns"))


@campaigns_bp.route("/campaigns/<int:campaign_id>/delete", methods=["POST"])
@login_required
def delete_campaign(campaign_id):
    campaign = db.get_or_404(Campaign, campaign_id)
    if campaign.status == "running":
        flash("Arrêtez d'abord la campagne avant de la supprimer.", "warning")
        return redirect(url_for("campaigns.list_campaigns"))

    Application.query.filter_by(campaign_id=campaign.id).update(
        {"campaign_id": None}
    )
    db.session.delete(campaign)
    db.session.commit()
    flash(f"Campagne « {campaign.name} » supprimée.", "info")
    return redirect(url_for("campaigns.list_campaigns"))


@campaigns_bp.route("/ajax/campaigns/<int:campaign_id>/status")
@login_required
def api_campaign_status(campaign_id):
    campaign = db.get_or_404(Campaign, campaign_id)
    return jsonify(
        {
            "id": campaign.id,
            "status": campaign.status,
            "total_recipients": campaign.total_recipients,
            "sent_count": campaign.sent_count,
            "failed_count": campaign.failed_count,
        }
    )


# ---------------------------------------------------------------------------
# Historique des candidatures
# ---------------------------------------------------------------------------


@campaigns_bp.route("/history")
@login_required
def history():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    campaigns = Campaign.query.order_by(Campaign.created_at.desc()).all()

    client_id = request.args.get("client_id", type=int)
    campaign_id = request.args.get("campaign_id", type=int)
    status = request.args.get("status", "").strip()
    email_q = request.args.get("email", "").strip()
    date_str = request.args.get("date", "").strip()

    q = Application.query
    if client_id:
        q = q.filter_by(client_id=client_id)
    if campaign_id:
        q = q.filter_by(campaign_id=campaign_id)
    if status in ("pending", "sent", "failed", "skipped"):
        q = q.filter_by(status=status)
    if email_q:
        like = f"%{email_q}%"
        q = q.filter(
            db.or_(
                Application.recipient_email.ilike(like),
                Application.company_name.ilike(like),
                Application.sender_email.ilike(like),
            )
        )
    if date_str:
        try:
            day = datetime.strptime(date_str, "%Y-%m-%d").date()
            q = q.filter(db.func.date(Application.created_at) == day.isoformat())
        except ValueError:
            pass

    applications = q.order_by(Application.created_at.desc()).limit(300).all()

    return render_template(
        "history.html",
        applications=applications,
        clients=clients,
        campaigns=campaigns,
        filters={
            "client_id": client_id,
            "campaign_id": campaign_id,
            "status": status,
            "email": email_q,
            "date": date_str,
        },
    )
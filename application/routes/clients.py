import shutil
from pathlib import Path
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from models import (
    Application,
    Campaign,
    Client,
    ClientEmailSetting,
    EmailTemplate,
    db,
)
from routes import login_required
from services.email_service import test_gmail_connection
from services.encryption import decrypt_password, encrypt_password

clients_bp = Blueprint("clients", __name__)


@clients_bp.route("/clients")
@login_required
def list_clients():
    query = request.args.get("q", "").strip()
    clients_q = Client.query
    if query:
        like = f"%{query}%"
        clients_q = clients_q.filter(
            db.or_(
                Client.first_name.ilike(like),
                Client.last_name.ilike(like),
                Client.personal_email.ilike(like),
            )
        )
    clients = clients_q.order_by(Client.created_at.desc()).all()
    return render_template("clients.html", clients=clients, query=query)


@clients_bp.route("/clients/create", methods=["POST"])
@login_required
def create_client():
    first_name = request.form.get("first_name", "").strip()
    last_name = request.form.get("last_name", "").strip()
    personal_email = request.form.get("personal_email", "").strip()
    gmail_address = request.form.get("gmail_address", "").strip()
    app_password = request.form.get("app_password", "").strip()
    default_subject = request.form.get("default_subject", "").strip()
    default_body = request.form.get("default_body", "").strip()
    default_signature = request.form.get("default_signature", "").strip()
    default_language = request.form.get("default_language", "de").strip() or "de"

    if not first_name or not last_name:
        flash("Le nom et le prénom du client sont obligatoires.", "danger")
        return redirect(url_for("clients.list_clients"))

    client = Client(
        first_name=first_name,
        last_name=last_name,
        personal_email=personal_email or None,
        default_subject=default_subject,
        default_body=default_body,
        default_signature=default_signature,
        default_language=default_language,
    )
    db.session.add(client)
    db.session.flush()

    # Configuration Gmail associée au client
    encrypted_pwd = encrypt_password(app_password) if app_password else None
    smtp_status = "not_configured"
    smtp_error = None

    if gmail_address and app_password:
        ok, msg = test_gmail_connection(
            gmail_address,
            app_password,
            smtp_server=current_app.config["SMTP_SERVER"],
            smtp_port=current_app.config["SMTP_PORT"],
            dry_run=current_app.config["SMTP_DRY_RUN"],
        )
        smtp_status = "connected" if ok else "failed"
        smtp_error = None if ok else msg

    email_setting = ClientEmailSetting(
        client_id=client.id,
        gmail_address=gmail_address or None,
        encrypted_app_password=encrypted_pwd,
        smtp_status=smtp_status,
        smtp_error=smtp_error,
    )
    db.session.add(email_setting)

    # Créer automatiquement un modèle d'email par défaut si un objet et un corps sont fournis
    if default_subject and default_body:
        tpl = EmailTemplate(
            client_id=client.id,
            name="Modèle principal",
            subject=default_subject,
            body=default_body,
            signature=default_signature,
            language=default_language,
        )
        db.session.add(tpl)

    db.session.commit()
    flash(f"Client {client.full_name} enregistré avec succès.", "success")
    return redirect(url_for("clients.client_profile", client_id=client.id))


@clients_bp.route("/clients/<int:client_id>")
@login_required
def client_profile(client_id):
    client = db.get_or_404(Client, client_id)
    recent_apps = (
        Application.query.filter_by(client_id=client.id)
        .order_by(Application.created_at.desc())
        .limit(20)
        .all()
    )
    campaigns = (
        Campaign.query.filter_by(client_id=client.id)
        .order_by(Campaign.created_at.desc())
        .all()
    )
    return render_template(
        "client_profile.html",
        client=client,
        recent_apps=recent_apps,
        campaigns=campaigns,
    )


@clients_bp.route("/clients/<int:client_id>/edit", methods=["POST"])
@login_required
def edit_client(client_id):
    client = db.get_or_404(Client, client_id)
    first_name = request.form.get("first_name", "").strip()
    last_name = request.form.get("last_name", "").strip()

    if not first_name or not last_name:
        flash("Le nom et le prénom sont obligatoires.", "danger")
        return redirect(url_for("clients.client_profile", client_id=client.id))

    client.first_name = first_name
    client.last_name = last_name
    client.personal_email = request.form.get("personal_email", "").strip() or None
    client.default_subject = request.form.get("default_subject", "").strip()
    client.default_body = request.form.get("default_body", "").strip()
    client.default_signature = request.form.get("default_signature", "").strip()
    client.default_language = request.form.get("default_language", "de").strip() or "de"

    db.session.commit()
    flash("Informations du client mises à jour.", "success")
    return redirect(url_for("clients.client_profile", client_id=client.id))


@clients_bp.route("/clients/<int:client_id>/gmail", methods=["POST"])
@login_required
def update_client_gmail(client_id):
    client = db.get_or_404(Client, client_id)
    gmail_address = request.form.get("gmail_address", "").strip()
    app_password = request.form.get("app_password", "").strip()
    action = request.form.get("action", "save")

    setting = client.email_setting
    if not setting:
        setting = ClientEmailSetting(client_id=client.id)
        db.session.add(setting)

    if gmail_address:
        setting.gmail_address = gmail_address

    if app_password:
        setting.encrypted_app_password = encrypt_password(app_password)

    # Tester la connexion si demandé ou lors de l'enregistrement avec identifiants présents
    password_to_test = app_password
    if not password_to_test and setting.encrypted_app_password:
        try:
            password_to_test = decrypt_password(setting.encrypted_app_password)
        except Exception:
            password_to_test = ""

    if not setting.gmail_address or not password_to_test:
        setting.smtp_status = "not_configured"
        setting.smtp_error = None
        db.session.commit()
        flash("Configuration Gmail incomplète (adresse ou App Password manquant).", "warning")
        return redirect(url_for("clients.client_profile", client_id=client.id))

    if action == "test" or app_password or gmail_address:
        ok, msg = test_gmail_connection(
            setting.gmail_address,
            password_to_test,
            smtp_server=current_app.config["SMTP_SERVER"],
            smtp_port=current_app.config["SMTP_PORT"],
            dry_run=current_app.config["SMTP_DRY_RUN"],
        )
        setting.smtp_status = "connected" if ok else "failed"
        setting.smtp_error = None if ok else msg
        db.session.commit()
        flash(msg, "success" if ok else "danger")
    else:
        db.session.commit()
        flash("Paramètres Gmail enregistrés.", "success")

    return redirect(url_for("clients.client_profile", client_id=client.id))


@clients_bp.route("/clients/test-gmail", methods=["POST"])
@login_required
def ajax_test_gmail():
    """Teste une connexion Gmail via AJAX (sans jamais renvoyer le mot de passe)."""
    data = request.get_json(silent=True) or {}
    gmail_address = (data.get("gmail_address") or "").strip()
    app_password = (data.get("app_password") or "").strip()
    client_id = data.get("client_id")

    # Si le mot de passe n'est pas resaisi pour un client existant, déchiffrer côté serveur
    if not app_password and client_id:
        client = db.session.get(Client, int(client_id))
        if client and client.email_setting and client.email_setting.encrypted_app_password:
            try:
                app_password = decrypt_password(
                    client.email_setting.encrypted_app_password
                )
            except Exception:
                return jsonify(
                    {"ok": False, "message": "Erreur de déchiffrement côté serveur."}
                ), 400
            if not gmail_address:
                gmail_address = client.email_setting.gmail_address or ""

    ok, msg = test_gmail_connection(
        gmail_address,
        app_password,
        smtp_server=current_app.config["SMTP_SERVER"],
        smtp_port=current_app.config["SMTP_PORT"],
        dry_run=current_app.config["SMTP_DRY_RUN"],
    )
    return jsonify({"ok": ok, "message": msg})


@clients_bp.route("/clients/<int:client_id>/delete", methods=["POST"])
@login_required
def delete_client(client_id):
    client = db.get_or_404(Client, client_id)
    name = client.full_name

    # Supprimer le dossier physique des PDF du client
    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    client_dir = upload_root / f"client_{client.id}"
    if client_dir.exists() and client_dir.is_dir():
        shutil.rmtree(client_dir, ignore_errors=True)

    db.session.delete(client)
    db.session.commit()
    flash(f"Client {name} et toutes ses données supprimés.", "info")
    return redirect(url_for("clients.list_clients"))

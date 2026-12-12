import os
from pathlib import Path
import secrets

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect

from config import BASE_DIR, Config
from models import (
    Application,
    Campaign,
    Client,
    EmployerEmail,
    db,
)
from routes import login_required
from routes.campaigns import campaigns_bp
from routes.clients import clients_bp
from routes.documents import documents_bp
from routes.email_lists import email_lists_bp
from routes.inbox import inbox_bp

csrf = CSRFProtect()


def ensure_env_file():
    """Crée application/.env avec des clés sécurisées si absent."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        fernet_key = Fernet.generate_key().decode("utf-8")
        secret_key = secrets.token_hex(32)
        content = (
            f"SECRET_KEY={secret_key}\n"
            f"FERNET_KEY={fernet_key}\n"
            f"ADMIN_USERNAME=admin\n"
            f"ADMIN_PASSWORD=admin123\n"
            f"SMTP_SERVER=smtp.gmail.com\n"
            f"SMTP_PORT=587\n"
            f"SMTP_DRY_RUN=false\n"
            f"DEFAULT_DELAY_SECONDS=5\n"
            f"DEFAULT_SEND_LIMIT=50\n"
            f"PORT=5000\n"
        )
        env_path.write_text(content, encoding="utf-8")
    load_dotenv(env_path, override=False)


def create_app(test_config=None):
    ensure_env_file()

    app = Flask(__name__)
    app.config.from_object(Config)

    # Permettre les cookies de session dans l'iframe HTTPS de prévisualisation Replit
    if os.environ.get("REPLIT_DEV_DOMAIN") or os.environ.get("REPLIT_DOMAINS"):
        app.config["SESSION_COOKIE_SAMESITE"] = "None"
        app.config["SESSION_COOKIE_SECURE"] = True

    # Recharger les variables d'environnement fraîchement chargées
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", app.config["SECRET_KEY"])
    app.config["ADMIN_USERNAME"] = os.environ.get("ADMIN_USERNAME", "admin")
    app.config["ADMIN_PASSWORD"] = os.environ.get("ADMIN_PASSWORD", "admin123")
    app.config["SMTP_DRY_RUN"] = (
        os.environ.get("SMTP_DRY_RUN", "false").lower() == "true"
    )
    app.config["DEFAULT_DELAY_SECONDS"] = int(
        os.environ.get("DEFAULT_DELAY_SECONDS", "5")
    )
    app.config["DEFAULT_SEND_LIMIT"] = int(os.environ.get("DEFAULT_SEND_LIMIT", "50"))

    if test_config:
        app.config.update(test_config)

    # Créer les dossiers de base de données et d'uploads
    Path(app.config["DATABASE_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    # Enregistrer les blueprints
    app.register_blueprint(clients_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(email_lists_bp)
    app.register_blueprint(campaigns_bp)
    app.register_blueprint(inbox_bp)

    # -----------------------------------------------------------------------
    # Authentification administrateur
    # -----------------------------------------------------------------------

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("admin_logged_in"):
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            expected_user = app.config["ADMIN_USERNAME"]
            expected_pwd = app.config["ADMIN_PASSWORD"]

            if secrets.compare_digest(username, expected_user) and secrets.compare_digest(
                password, expected_pwd
            ):
                session.clear()
                session["admin_logged_in"] = True
                session["admin_username"] = username
                flash("Connexion réussie.", "success")
                next_url = request.args.get("next")
                if next_url and next_url.startswith("/"):
                    return redirect(next_url)
                return redirect(url_for("dashboard"))

            flash("Identifiants administrateur incorrects.", "danger")

        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        session.clear()
        flash("Vous avez été déconnecté.", "info")
        return redirect(url_for("login"))

    # -----------------------------------------------------------------------
    # Dashboard principal
    # -----------------------------------------------------------------------

    @app.route("/")
    @login_required
    def dashboard():
        total_clients = Client.query.count()
        total_emails = EmployerEmail.query.count()
        remaining_emails = EmployerEmail.query.filter_by(status="valid").count()
        total_applications = Application.query.count()
        sent_applications = Application.query.filter_by(status="sent").count()
        failed_applications = Application.query.filter_by(status="failed").count()
        active_campaigns = Campaign.query.filter(
            Campaign.status.in_(["running", "paused"])
        ).count()

        recent_applications = (
            Application.query.order_by(Application.created_at.desc()).limit(10).all()
        )
        recent_campaigns = (
            Campaign.query.order_by(Campaign.created_at.desc()).limit(5).all()
        )

        # Statistiques simples par client pour le graphique du tableau de bord
        clients = Client.query.order_by(Client.created_at.desc()).limit(8).all()
        client_stats = []
        for c in clients:
            c_sent = Application.query.filter_by(client_id=c.id, status="sent").count()
            c_remaining = EmployerEmail.query.filter_by(
                client_id=c.id, status="valid"
            ).count()
            client_stats.append(
                {
                    "name": c.full_name,
                    "sent": c_sent,
                    "remaining": c_remaining,
                }
            )

        kpis = {
            "total_clients": total_clients,
            "total_emails": total_emails,
            "remaining_emails": remaining_emails,
            "total_applications": total_applications,
            "sent_applications": sent_applications,
            "failed_applications": failed_applications,
            "active_campaigns": active_campaigns,
        }

        return render_template(
            "dashboard.html",
            kpis=kpis,
            recent_applications=recent_applications,
            recent_campaigns=recent_campaigns,
            client_stats=client_stats,
        )

    # -----------------------------------------------------------------------
    # Paramètres globaux
    # -----------------------------------------------------------------------

    @app.route("/settings", methods=["GET", "POST"])
    @login_required
    def settings():
        if request.method == "POST":
            delay_raw = request.form.get("default_delay", type=int)
            limit_raw = request.form.get("default_limit", type=int)
            delay = max(0, delay_raw if delay_raw is not None else 5)
            limit = max(1, limit_raw if limit_raw is not None else 50)
            dry_run = request.form.get("smtp_dry_run") == "on"

            app.config["DEFAULT_DELAY_SECONDS"] = delay
            app.config["DEFAULT_SEND_LIMIT"] = limit
            app.config["SMTP_DRY_RUN"] = dry_run
            flash("Paramètres mis à jour pour la session en cours.", "success")
            return redirect(url_for("settings"))

        return render_template(
            "settings.html",
            smtp_server=app.config["SMTP_SERVER"],
            smtp_port=app.config["SMTP_PORT"],
            smtp_dry_run=app.config["SMTP_DRY_RUN"],
            default_delay=app.config["DEFAULT_DELAY_SECONDS"],
            default_limit=app.config["DEFAULT_SEND_LIMIT"],
            admin_username=app.config["ADMIN_USERNAME"],
            fernet_configured=bool(os.environ.get("FERNET_KEY")),
        )

    # Créer les tables SQLite au démarrage
    with app.app_context():
        db.create_all()

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
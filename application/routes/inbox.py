from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy.exc import IntegrityError

from models import Client, GroqRotationState, InboundEmail, db
from routes import login_required
from services.encryption import decrypt_password
from services.inbox_analyzer_service import (
    CATEGORY_LABELS,
    GroqAnalysisError,
    InboxSyncError,
    VALID_CATEGORIES,
    analyze_email_round_robin,
    clear_groq_keys,
    fetch_recent_gmail_messages,
    get_active_groq_keys_pool,
    get_rotation_status,
    replace_groq_keys_from_txt,
)

inbox_bp = Blueprint("inbox", __name__)


def _get_or_create_rotation_state() -> GroqRotationState:
    state = GroqRotationState.query.first()
    if state is None:
        state = GroqRotationState(next_index=0)
        db.session.add(state)
        db.session.flush()
    return state


@inbox_bp.route("/inbox")
@login_required
def list_inbox():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    selected_client_id = request.args.get("client_id", type=int)
    selected_category = request.args.get("category", "").strip().lower()

    if selected_category not in VALID_CATEGORIES:
        selected_category = ""

    query = InboundEmail.query
    if selected_client_id:
        query = query.filter(InboundEmail.client_id == selected_client_id)
    if selected_category:
        query = query.filter(InboundEmail.category == selected_category)

    emails = (
        query.order_by(
            InboundEmail.received_at.desc().nullslast(),
            InboundEmail.created_at.desc(),
        )
        .limit(100)
        .all()
    )

    counts_query = InboundEmail.query
    if selected_client_id:
        counts_query = counts_query.filter(InboundEmail.client_id == selected_client_id)

    category_counts: dict[str, int] = {cat: 0 for cat in VALID_CATEGORIES}
    for row in counts_query.all():
        cat = row.category if row.category in category_counts else "autre"
        category_counts[cat] += 1

    rotation_status = get_rotation_status()

    return render_template(
        "inbox.html",
        clients=clients,
        emails=emails,
        selected_client_id=selected_client_id,
        selected_category=selected_category,
        category_labels=CATEGORY_LABELS,
        category_counts=category_counts,
        rotation_status=rotation_status,
    )


@inbox_bp.route("/inbox/keys/upload", methods=["POST"])
@login_required
def upload_groq_keys_txt():
    client_id = request.form.get("client_id", type=int)
    file = request.files.get("api_keys_file")

    if not file or not file.filename:
        flash("Veuillez sélectionner un fichier .txt contenant vos clés API Groq.", "warning")
        return redirect(url_for("inbox.list_inbox", client_id=client_id))

    if not file.filename.lower().endswith(".txt"):
        flash("Seuls les fichiers .txt sont acceptés.", "danger")
        return redirect(url_for("inbox.list_inbox", client_id=client_id))

    try:
        count = replace_groq_keys_from_txt(file.read())
        flash(
            f"{count} clé(s) API Groq importée(s) avec rotation Round Robin activée.",
            "success",
        )
    except ValueError as exc:
        flash(str(exc), "danger")
    except Exception as exc:
        db.session.rollback()
        flash(f"Erreur lors de l'import des clés : {exc}", "danger")

    return redirect(url_for("inbox.list_inbox", client_id=client_id))


@inbox_bp.route("/inbox/keys/clear", methods=["POST"])
@login_required
def clear_groq_keys_route():
    client_id = request.form.get("client_id", type=int)
    clear_groq_keys()
    flash("Liste des clés API Groq réinitialisée.", "info")
    return redirect(url_for("inbox.list_inbox", client_id=client_id))


@inbox_bp.route("/inbox/sync", methods=["POST"])
@login_required
def sync_and_analyze():
    client_id = request.form.get("client_id", type=int)
    client = db.get_or_404(Client, client_id)

    email_setting = getattr(client, "email_setting", None)
    if (
        not email_setting
        or not email_setting.gmail_address
        or not email_setting.encrypted_app_password
    ):
        flash(
            f"Configuration Gmail incomplète pour {client.full_name}.",
            "danger",
        )
        return redirect(url_for("inbox.list_inbox", client_id=client.id))

    keys_pool = get_active_groq_keys_pool()
    if not keys_pool:
        flash(
            "Aucune clé API Groq disponible. Importez d'abord un fichier .txt.",
            "warning",
        )
        return redirect(url_for("inbox.list_inbox", client_id=client.id))

    try:
        app_password = decrypt_password(email_setting.encrypted_app_password)
    except Exception:
        flash(
            "Impossible de déchiffrer le mot de passe d'application Gmail.",
            "danger",
        )
        return redirect(url_for("inbox.list_inbox", client_id=client.id))

    fetch_limit = int(current_app.config.get("INBOX_FETCH_LIMIT", 10))
    groq_model = current_app.config.get("GROQ_MODEL")

    try:
        fetched_messages = fetch_recent_gmail_messages(
            gmail_address=email_setting.gmail_address,
            app_password=app_password,
            limit=fetch_limit,
        )
    except InboxSyncError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("inbox.list_inbox", client_id=client.id))

    state = _get_or_create_rotation_state()
    current_idx = int(state.next_index or 0)

    added_count = 0
    analysis_errors = 0

    for msg in fetched_messages:
        uid = msg["uid"]
        already_exists = InboundEmail.query.filter_by(
            client_id=client.id,
            uid=uid,
        ).first()
        if already_exists:
            continue

        body_text = msg.get("body_text") or ""
        try:
            analysis, current_idx, _ = analyze_email_round_robin(
                sender_email=msg["sender_email"],
                subject=msg["subject"],
                body_text=body_text,
                keys_pool=keys_pool,
                rotation_index=current_idx,
                model=groq_model,
            )
            error_note = ""
        except GroqAnalysisError as exc:
            analysis_errors += 1
            error_note = str(exc)
            current_idx = (current_idx + 1) % len(keys_pool)
            analysis = {
                "category": "autre",
                "summary": "Analyse Groq indisponible pour ce message.",
                "suggested_reply": "",
            }

        inbound = InboundEmail(
            client_id=client.id,
            uid=uid,
            sender_email=msg["sender_email"],
            subject=msg["subject"],
            body_excerpt=body_text[:700],
            received_at=msg.get("received_at"),
            category=analysis["category"],
            summary=analysis["summary"],
            suggested_reply=analysis["suggested_reply"],
            analysis_error=error_note,
        )
        db.session.add(inbound)
        try:
            db.session.flush()
            added_count += 1
        except IntegrityError:
            db.session.rollback()

    state.next_index = current_idx % len(keys_pool)
    db.session.commit()

    if added_count > 0:
        msg_flash = (
            f"{added_count} nouvel(aux) email(s) synchronisé(s) et analysé(s) "
            f"en Round Robin pour {client.full_name}."
        )
        if analysis_errors:
            msg_flash += f" ({analysis_errors} erreur(s) d'analyse Groq)"
        flash(msg_flash, "warning" if analysis_errors else "success")
    else:
        flash(
            f"Aucun nouvel email à analyser pour {client.full_name}.",
            "info",
        )

    return redirect(url_for("inbox.list_inbox", client_id=client.id))


@inbox_bp.route("/inbox/<int:email_id>/delete", methods=["POST"])
@login_required
def delete_inbound_email(email_id: int):
    inbound = db.get_or_404(InboundEmail, email_id)
    client_id = inbound.client_id
    db.session.delete(inbound)
    db.session.commit()
    flash("Message supprimé de la vue d'analyse.", "info")
    return redirect(url_for("inbox.list_inbox", client_id=client_id))
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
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
from sqlalchemy.exc import IntegrityError

from models import (
    Client,
    GroqRotationState,
    InboundEmail,
    PositiveInboundEmail,
    db,
)
from routes import login_required
from services.encryption import decrypt_password
from services.inbox_analyzer_service import (
    CATEGORY_LABELS,
    GroqAnalysisError,
    InboxSyncError,
    PERIOD_LABELS,
    VALID_CATEGORIES,
    VALID_PERIODS,
    analyze_email_round_robin,
    clear_groq_keys,
    fetch_inbox_messages_for_period,
    get_active_groq_keys_pool,
    get_rotation_status,
    replace_groq_keys_from_txt,
)

inbox_bp = Blueprint("inbox", __name__)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_or_create_rotation_state() -> GroqRotationState:
    state = GroqRotationState.query.first()
    if state is None:
        state = GroqRotationState(next_index=0)
        db.session.add(state)
        db.session.flush()
    return state


def _resolve_period_cutoff(period: str, custom_date_str: str | None) -> tuple[str, datetime | None, str]:
    """
    Calcule la borne temporelle (en UTC naive) selon la période choisie :
    - today : depuis 00:00:00 aujourd'hui
    - yesterday : depuis 00:00:00 hier
    - since_date : depuis 00:00:00 de la date choisie
    - all : aucune limite de date (tous les e-mails de la boîte de réception)
    """
    normalized_period = (period or "today").strip().lower()
    if normalized_period not in VALID_PERIODS:
        normalized_period = "today"

    today_utc: date = datetime.now(timezone.utc).date()

    if normalized_period == "today":
        cutoff = datetime.combine(today_utc, time.min)
        label = f"Depuis aujourd'hui ({today_utc.isoformat()})"
        return normalized_period, cutoff, label

    if normalized_period == "yesterday":
        yesterday_utc = today_utc - timedelta(days=1)
        cutoff = datetime.combine(yesterday_utc, time.min)
        label = f"Depuis hier ({yesterday_utc.isoformat()})"
        return normalized_period, cutoff, label

    if normalized_period == "since_date":
        parsed_date: date | None = None
        if custom_date_str:
            try:
                parsed_date = date.fromisoformat(custom_date_str.strip())
            except ValueError:
                parsed_date = None
        if parsed_date is None:
            parsed_date = today_utc
        cutoff = datetime.combine(parsed_date, time.min)
        label = f"Depuis le {parsed_date.isoformat()}"
        return normalized_period, cutoff, label

    return "all", None, PERIOD_LABELS["all"]


def _compute_inbox_stats(selected_client_id: int | None, selected_category: str = "") -> dict:
    positive_base_query = PositiveInboundEmail.query
    if selected_client_id:
        positive_base_query = positive_base_query.filter(
            PositiveInboundEmail.client_id == selected_client_id
        )

    positive_filtered_query = positive_base_query
    if selected_category:
        positive_filtered_query = positive_filtered_query.filter(
            PositiveInboundEmail.category == selected_category
        )

    positive_emails = (
        positive_filtered_query.order_by(
            PositiveInboundEmail.received_at.desc().nullslast(),
            PositiveInboundEmail.processed_at.desc(),
        )
        .limit(100)
        .all()
    )

    history_query = InboundEmail.query
    if selected_client_id:
        history_query = history_query.filter(InboundEmail.client_id == selected_client_id)

    all_processed = history_query.all()
    total_processed_count = len(all_processed)
    total_positive_count = sum(1 for r in all_processed if r.verdict == "positif")
    total_negative_count = sum(1 for r in all_processed if r.verdict == "negatif")

    category_counts: dict[str, int] = {cat: 0 for cat in VALID_CATEGORIES}
    for row in positive_base_query.all():
        cat = row.category if row.category in category_counts else "autre"
        category_counts[cat] += 1

    return {
        "positive_emails": positive_emails,
        "total_processed_count": total_processed_count,
        "total_positive_count": total_positive_count,
        "total_negative_count": total_negative_count,
        "category_counts": category_counts,
    }


@inbox_bp.route("/inbox")
@login_required
def list_inbox():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    selected_client_id = request.args.get("client_id", type=int)
    if not selected_client_id and clients:
        selected_client_id = clients[0].id

    selected_category = request.args.get("category", "").strip().lower()
    if selected_category not in VALID_CATEGORIES:
        selected_category = ""

    selected_period = request.args.get("period", "today").strip().lower()
    custom_start_date = request.args.get("start_date", "").strip()
    normalized_period, _, selected_period_label = _resolve_period_cutoff(
        selected_period, custom_start_date
    )

    stats = _compute_inbox_stats(selected_client_id, selected_category)
    positive_emails = stats["positive_emails"]
    rotation_status = get_rotation_status()

    return render_template(
        "inbox.html",
        clients=clients,
        emails=positive_emails,
        positive_emails=positive_emails,
        selected_client_id=selected_client_id,
        selected_category=selected_category,
        selected_period=normalized_period,
        selected_period_label=selected_period_label,
        custom_start_date=custom_start_date,
        period_labels=PERIOD_LABELS,
        category_labels=CATEGORY_LABELS,
        category_counts=stats["category_counts"],
        total_processed_count=stats["total_processed_count"],
        total_positive_count=stats["total_positive_count"],
        total_negative_count=stats["total_negative_count"],
        rotation_status=rotation_status,
    )


@inbox_bp.route("/inbox/stats")
@login_required
def inbox_stats_json():
    selected_client_id = request.args.get("client_id", type=int)
    selected_category = request.args.get("category", "").strip().lower()
    if selected_category not in VALID_CATEGORIES:
        selected_category = ""

    stats = _compute_inbox_stats(selected_client_id, selected_category)
    return jsonify(
        {
            "total_processed_count": stats["total_processed_count"],
            "total_positive_count": stats["total_positive_count"],
            "total_negative_count": stats["total_negative_count"],
            "category_counts": stats["category_counts"],
            "filtered_positive_count": len(stats["positive_emails"]),
        }
    )


@inbox_bp.route("/inbox/processed-feed")
@login_required
def inbox_processed_feed_json():
    selected_client_id = request.args.get("client_id", type=int)
    query = InboundEmail.query
    if selected_client_id:
        query = query.filter(InboundEmail.client_id == selected_client_id)

    recent_rows = (
        query.order_by(InboundEmail.id.desc())
        .limit(25)
        .all()
    )

    items = [
        {
            "id": r.id,
            "uid": r.uid,
            "sender_email": r.sender_email or "",
            "subject": r.subject or "(Sans objet)",
            "verdict": r.verdict or "negatif",
            "category": CATEGORY_LABELS.get(r.category or "", r.category or "autre"),
            "summary": r.summary or "",
            "analyzed_at": r.analyzed_at.strftime("%H:%M:%S") if r.analyzed_at else "",
        }
        for r in recent_rows
    ]
    return jsonify({"items": items})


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

    period_raw = request.form.get("period", "today")
    start_date_raw = request.form.get("start_date", "")
    normalized_period, cutoff_dt, period_label = _resolve_period_cutoff(
        period_raw, start_date_raw
    )

    email_setting = getattr(client, "email_setting", None)
    if (
        not email_setting
        or not email_setting.gmail_address
        or not email_setting.encrypted_app_password
    ):
        flash(
            f"Configuration Gmail incomplète pour {client.full_name} "
            f"(Période sélectionnée : {period_label}).",
            "danger",
        )
        return redirect(
            url_for(
                "inbox.list_inbox",
                client_id=client.id,
                period=normalized_period,
                start_date=start_date_raw,
            )
        )

    keys_pool = get_active_groq_keys_pool()
    if not keys_pool:
        flash(
            f"Aucune clé API Groq disponible. Importez d'abord un fichier .txt "
            f"(Période sélectionnée : {period_label}).",
            "warning",
        )
        return redirect(
            url_for(
                "inbox.list_inbox",
                client_id=client.id,
                period=normalized_period,
                start_date=start_date_raw,
            )
        )

    try:
        app_password = decrypt_password(email_setting.encrypted_app_password)
    except Exception:
        flash(
            "Impossible de déchiffrer le mot de passe d'application Gmail.",
            "danger",
        )
        return redirect(
            url_for(
                "inbox.list_inbox",
                client_id=client.id,
                period=normalized_period,
                start_date=start_date_raw,
            )
        )

    max_messages = int(current_app.config.get("INBOX_FETCH_LIMIT", 200))
    groq_model = current_app.config.get("GROQ_MODEL")

    try:
        fetched_messages = fetch_inbox_messages_for_period(
            gmail_address=email_setting.gmail_address,
            app_password=app_password,
            period=normalized_period,
            cutoff_utc=cutoff_dt,
            max_messages=max_messages,
        )
    except InboxSyncError as exc:
        flash(f"[{period_label}] {exc}", "danger")
        return redirect(
            url_for(
                "inbox.list_inbox",
                client_id=client.id,
                period=normalized_period,
                start_date=start_date_raw,
            )
        )

    # Identifiants uniques déjà mémorisés pour ce client (toutes périodes confondues)
    existing_uids = {
        row[0]
        for row in db.session.query(InboundEmail.uid)
        .filter(InboundEmail.client_id == client.id)
        .all()
        if row and row[0]
    }

    state = _get_or_create_rotation_state()
    current_idx = int(state.next_index or 0)

    fetched_count = len(fetched_messages)
    already_processed_count = 0
    newly_analyzed_count = 0
    positive_count = 0
    negative_count = 0
    analysis_errors = 0

    for msg in fetched_messages:
        uid = str(msg.get("uid") or "").strip()
        if not uid:
            continue

        # Ne jamais analyser une deuxième fois un e-mail déjà traité
        if uid in existing_uids:
            already_processed_count += 1
            continue

        body_text = msg.get("body_text") or ""
        attachments_summary = msg.get("attachments_summary") or ""
        received_at = msg.get("received_at")
        now_proc = _utc_now_naive()

        try:
            analysis, current_idx, _ = analyze_email_round_robin(
                sender_email=msg["sender_email"],
                subject=msg["subject"],
                body_text=body_text,
                attachments_summary=attachments_summary,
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
                "verdict": "negatif",
                "category": "autre",
                "summary": "Analyse indisponible — classé négatif par précaution.",
                "suggested_reply": "",
            }

        verdict = analysis["verdict"]
        inbound = InboundEmail(
            client_id=client.id,
            uid=uid,
            sender_email=msg["sender_email"],
            subject=msg["subject"],
            body_excerpt=body_text[:700],
            received_at=received_at,
            verdict=verdict,
            category=analysis["category"],
            summary=analysis["summary"],
            suggested_reply=analysis["suggested_reply"],
            attachments_summary=attachments_summary[:1000],
            analysis_error=error_note,
            analyzed_at=now_proc,
        )
        db.session.add(inbound)

        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            existing_uids.add(uid)
            already_processed_count += 1
            continue

        existing_uids.add(uid)
        newly_analyzed_count += 1

        if verdict == "positif":
            positive_count += 1
            positive_row = PositiveInboundEmail(
                client_id=client.id,
                inbound_email_id=inbound.id,
                uid=uid,
                sender_email=msg["sender_email"],
                subject=msg["subject"],
                received_at=received_at,
                category=analysis["category"],
                summary=analysis["summary"],
                suggested_reply=analysis["suggested_reply"],
                attachments_summary=attachments_summary[:1000],
                body_excerpt=body_text[:700],
                processed_at=now_proc,
            )
            db.session.add(positive_row)
        else:
            negative_count += 1

        state.next_index = current_idx % len(keys_pool)
        db.session.commit()

    db.session.commit()

    summary_msg = (
        f"Période : {period_label} | "
        f"Récupérés : {fetched_count} | "
        f"Déjà traités : {already_processed_count} | "
        f"Nouveaux analysés : {newly_analyzed_count} | "
        f"Positifs : {positive_count} | "
        f"Négatifs : {negative_count}"
    )
    if analysis_errors:
        summary_msg += f" | Erreurs d'analyse : {analysis_errors}"

    flash(
        summary_msg,
        "warning" if analysis_errors else ("success" if newly_analyzed_count > 0 else "info"),
    )
    return redirect(
        url_for(
            "inbox.list_inbox",
            client_id=client.id,
            period=normalized_period,
            start_date=start_date_raw,
        )
    )


@inbox_bp.route("/inbox/positive/<int:positive_id>/delete", methods=["POST"])
@login_required
def delete_positive_email(positive_id: int):
    """
    Supprime uniquement l'entrée de la vue/liste des résultats positifs,
    tout en conservant l'historique permanent dans InboundEmail afin de ne jamais réanalyser l'e-mail.
    """
    pos_entry = db.get_or_404(PositiveInboundEmail, positive_id)
    client_id = pos_entry.client_id
    db.session.delete(pos_entry)
    db.session.commit()
    flash(
        "E-mail retiré des résultats positifs (l'historique de traitement est conservé).",
        "info",
    )
    return redirect(url_for("inbox.list_inbox", client_id=client_id))
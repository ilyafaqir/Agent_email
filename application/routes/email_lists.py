from io import BytesIO
from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from models import Client, EmailList, EmployerEmail, db
from routes import login_required
from services.txt_parser import (
    infer_company_name,
    is_valid_email_format,
    parse_txt_content,
)

email_lists_bp = Blueprint("email_lists", __name__)


def _compute_list_stats(email_list: EmailList) -> dict:
    total = EmployerEmail.query.filter_by(list_id=email_list.id).count()
    valid = EmployerEmail.query.filter_by(list_id=email_list.id, status="valid").count()
    contacted = EmployerEmail.query.filter_by(
        list_id=email_list.id, status="contacted"
    ).count()
    invalid = EmployerEmail.query.filter_by(
        list_id=email_list.id, status="invalid"
    ).count()
    selected = EmployerEmail.query.filter_by(
        list_id=email_list.id, is_selected=True
    ).count()
    return {
        "total": total,
        "valid_total": valid + contacted,
        "valid_remaining": valid,
        "contacted": contacted,
        "invalid": invalid,
        "selected": selected,
        "total_detected": email_list.total_detected or total,
        "duplicates_removed": email_list.duplicates_removed or 0,
    }


@email_lists_bp.route("/email-lists")
@login_required
def list_email_lists():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    selected_client_id = request.args.get("client_id", type=int)
    if not selected_client_id and clients:
        selected_client_id = clients[0].id

    selected_client = (
        db.session.get(Client, selected_client_id) if selected_client_id else None
    )

    lists_with_stats = []
    if selected_client:
        lists = (
            EmailList.query.filter_by(client_id=selected_client.id)
            .order_by(EmailList.created_at.desc())
            .all()
        )
        for lst in lists:
            lists_with_stats.append({"list": lst, "stats": _compute_list_stats(lst)})

    # Si une liste précise est sélectionnée, afficher son contenu détaillé
    active_list_id = request.args.get("list_id", type=int)
    active_list = None
    active_stats = None
    emails = []
    search_q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "all").strip()

    if active_list_id and selected_client:
        candidate = db.session.get(EmailList, active_list_id)
        if candidate and candidate.client_id == selected_client.id:
            active_list = candidate
    elif lists_with_stats:
        active_list = lists_with_stats[0]["list"]

    if active_list:
        active_stats = _compute_list_stats(active_list)
        q = EmployerEmail.query.filter_by(
            list_id=active_list.id, client_id=active_list.client_id
        )
        if search_q:
            like = f"%{search_q}%"
            q = q.filter(
                db.or_(
                    EmployerEmail.email.ilike(like),
                    EmployerEmail.company_name.ilike(like),
                )
            )
        if status_filter in ("valid", "invalid", "contacted"):
            q = q.filter_by(status=status_filter)
        elif status_filter == "selected":
            q = q.filter_by(is_selected=True)

        emails = q.order_by(EmployerEmail.id.asc()).all()

    return render_template(
        "email_lists.html",
        clients=clients,
        selected_client=selected_client,
        lists_with_stats=lists_with_stats,
        active_list=active_list,
        active_stats=active_stats,
        emails=emails,
        search_q=search_q,
        status_filter=status_filter,
    )


@email_lists_bp.route("/email-lists/import", methods=["POST"])
@login_required
def import_txt_list():
    client_id = request.form.get("client_id", type=int)
    client = db.get_or_404(Client, client_id)
    list_name = request.form.get("list_name", "").strip()
    txt_file = request.files.get("txt_file")

    if not txt_file or not txt_file.filename:
        flash("Veuillez sélectionner un fichier .txt à importer.", "warning")
        return redirect(url_for("email_lists.list_email_lists", client_id=client.id))

    if not txt_file.filename.lower().endswith(".txt"):
        flash("Seuls les fichiers texte (.txt) sont acceptés.", "danger")
        return redirect(url_for("email_lists.list_email_lists", client_id=client.id))

    raw_bytes = txt_file.read()
    try:
        raw_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw_text = raw_bytes.decode("latin-1", errors="ignore")

    parsed = parse_txt_content(raw_text)

    if not list_name:
        list_name = txt_file.filename.rsplit(".", 1)[0]

    email_list = EmailList(
        client_id=client.id,
        name=list_name,
        original_filename=txt_file.filename,
        total_detected=parsed["total_detected"],
        duplicates_removed=parsed["duplicates_removed"],
    )
    db.session.add(email_list)
    db.session.flush()

    # Insertion en masse rapide pour supporter plusieurs centaines ou milliers d'adresses
    rows = [
        EmployerEmail(
            client_id=client.id,
            list_id=email_list.id,
            email=entry["email"],
            company_name=entry["company_name"],
            status=entry["status"],
            is_selected=entry["is_selected"],
        )
        for entry in parsed["entries"]
    ]
    if rows:
        db.session.bulk_save_objects(rows)
    db.session.commit()

    flash(
        f"Importation terminée : {parsed['valid_count']} valide(s), "
        f"{parsed['invalid_count']} invalide(s), "
        f"{parsed['duplicates_removed']} doublon(s) supprimé(s).",
        "success",
    )
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=client.id,
            list_id=email_list.id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/select-all", methods=["POST"])
@login_required
def select_all_emails(list_id):
    email_list = db.get_or_404(EmailList, list_id)
    action = request.form.get("action", "select_all")
    if action == "select_all":
        EmployerEmail.query.filter_by(list_id=email_list.id, status="valid").update(
            {"is_selected": True}
        )
    elif action == "deselect_all":
        EmployerEmail.query.filter_by(list_id=email_list.id).update(
            {"is_selected": False}
        )
    db.session.commit()
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=email_list.client_id,
            list_id=email_list.id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/emails/add", methods=["POST"])
@login_required
def add_manual_email(list_id):
    email_list = db.get_or_404(EmailList, list_id)
    email_addr = request.form.get("email", "").strip().lower()
    company_name = request.form.get("company_name", "").strip()

    if not email_addr:
        flash("Veuillez saisir une adresse email.", "warning")
        return redirect(
            url_for(
                "email_lists.list_email_lists",
                client_id=email_list.client_id,
                list_id=email_list.id,
            )
        )

    existing = EmployerEmail.query.filter_by(
        list_id=email_list.id, email=email_addr
    ).first()
    if existing:
        flash("Cette adresse existe déjà dans cette liste.", "warning")
        return redirect(
            url_for(
                "email_lists.list_email_lists",
                client_id=email_list.client_id,
                list_id=email_list.id,
            )
        )

    valid = is_valid_email_format(email_addr)
    entry = EmployerEmail(
        client_id=email_list.client_id,
        list_id=email_list.id,
        email=email_addr,
        company_name=company_name or (infer_company_name(email_addr) if valid else ""),
        status="valid" if valid else "invalid",
        is_selected=valid,
    )
    db.session.add(entry)
    db.session.commit()
    flash("Adresse ajoutée à la liste.", "success")
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=email_list.client_id,
            list_id=email_list.id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/emails/<int:email_id>/toggle", methods=["POST"])
@login_required
def toggle_email_selection(list_id, email_id):
    entry = db.get_or_404(EmployerEmail, email_id)
    if entry.list_id != list_id:
        abort(403)
    entry.is_selected = not entry.is_selected
    db.session.commit()
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=entry.client_id,
            list_id=entry.list_id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/emails/<int:email_id>/edit", methods=["POST"])
@login_required
def edit_email_entry(list_id, email_id):
    entry = db.get_or_404(EmployerEmail, email_id)
    if entry.list_id != list_id:
        abort(403)

    new_email = request.form.get("email", "").strip().lower()
    new_company = request.form.get("company_name", "").strip()
    if not new_email:
        flash("L'adresse email ne peut pas être vide.", "danger")
        return redirect(
            url_for(
                "email_lists.list_email_lists",
                client_id=entry.client_id,
                list_id=entry.list_id,
            )
        )

    duplicate = EmployerEmail.query.filter(
        EmployerEmail.list_id == list_id,
        EmployerEmail.email == new_email,
        EmployerEmail.id != entry.id,
    ).first()
    if duplicate:
        flash("Cette adresse existe déjà dans la liste.", "warning")
        return redirect(
            url_for(
                "email_lists.list_email_lists",
                client_id=entry.client_id,
                list_id=entry.list_id,
            )
        )

    valid = is_valid_email_format(new_email)
    entry.email = new_email
    entry.company_name = new_company or (infer_company_name(new_email) if valid else "")
    if entry.status != "contacted":
        entry.status = "valid" if valid else "invalid"
        entry.is_selected = valid
    db.session.commit()
    flash("Adresse modifiée.", "success")
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=entry.client_id,
            list_id=entry.list_id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/emails/<int:email_id>/delete", methods=["POST"])
@login_required
def delete_email_entry(list_id, email_id):
    entry = db.get_or_404(EmployerEmail, email_id)
    if entry.list_id != list_id:
        abort(403)
    client_id = entry.client_id
    db.session.delete(entry)
    db.session.commit()
    flash("Adresse supprimée.", "info")
    return redirect(
        url_for(
            "email_lists.list_email_lists",
            client_id=client_id,
            list_id=list_id,
        )
    )


@email_lists_bp.route("/email-lists/<int:list_id>/export")
@login_required
def export_email_list(list_id):
    email_list = db.get_or_404(EmailList, list_id)
    only_selected = request.args.get("selected") == "1"
    q = EmployerEmail.query.filter_by(list_id=email_list.id)
    if only_selected:
        q = q.filter_by(is_selected=True)
    else:
        q = q.filter(EmployerEmail.status != "invalid")

    lines = [e.email for e in q.order_by(EmployerEmail.id.asc()).all()]
    content = "\n".join(lines) + ("\n" if lines else "")
    buffer = BytesIO(content.encode("utf-8"))
    safe_filename = f"{email_list.name.replace(' ', '_')}.txt"
    return send_file(
        buffer,
        mimetype="text/plain; charset=utf-8",
        as_attachment=True,
        download_name=safe_filename,
    )


@email_lists_bp.route("/email-lists/<int:list_id>/delete", methods=["POST"])
@login_required
def delete_email_list(list_id):
    email_list = db.get_or_404(EmailList, list_id)
    client_id = email_list.client_id
    db.session.delete(email_list)
    db.session.commit()
    flash("Liste d'emails supprimée.", "info")
    return redirect(url_for("email_lists.list_email_lists", client_id=client_id))

from pathlib import Path
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from models import Client, ClientDocument, db
from routes import login_required
from services.pdf_service import (
    ALLOWED_PDF_CATEGORIES,
    delete_document_file,
    get_safe_document_path,
    save_client_pdf,
)

documents_bp = Blueprint("documents", __name__)


@documents_bp.route("/documents")
@login_required
def list_documents():
    clients = Client.query.order_by(Client.first_name.asc(), Client.last_name.asc()).all()
    selected_client_id = request.args.get("client_id", type=int)

    if not selected_client_id and clients:
        selected_client_id = clients[0].id

    selected_client = (
        db.session.get(Client, selected_client_id) if selected_client_id else None
    )
    documents = []
    if selected_client:
        documents = (
            ClientDocument.query.filter_by(client_id=selected_client.id)
            .order_by(ClientDocument.created_at.desc())
            .all()
        )

    return render_template(
        "documents.html",
        clients=clients,
        selected_client=selected_client,
        documents=documents,
        categories=ALLOWED_PDF_CATEGORIES,
    )


@documents_bp.route("/clients/<int:client_id>/documents/upload", methods=["POST"])
@login_required
def upload_documents(client_id):
    client = db.get_or_404(Client, client_id)
    files = request.files.getlist("files")
    category = request.form.get("category", "Autre").strip()
    if category not in ALLOWED_PDF_CATEGORIES:
        category = "Autre"
    is_default = request.form.get("is_default") == "on"

    if not files or all(not f.filename for f in files):
        flash("Veuillez sélectionner au moins un fichier PDF.", "warning")
        return redirect(url_for("documents.list_documents", client_id=client.id))

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    uploaded_count = 0
    errors = []

    for file_storage in files:
        if not file_storage.filename:
            continue
        res = save_client_pdf(file_storage, client.id, upload_root)
        if res["success"]:
            doc = ClientDocument(
                client_id=client.id,
                filename=res["filename"],
                file_path=res["file_path"],
                category=category,
                is_default=is_default,
                page_count=res["page_count"],
                file_size=res["file_size"],
            )
            db.session.add(doc)
            uploaded_count += 1
        else:
            errors.append(f"{file_storage.filename} : {res['error']}")

    db.session.commit()

    if uploaded_count:
        flash(f"{uploaded_count} document(s) PDF importé(s) pour {client.full_name}.", "success")
    for err in errors:
        flash(err, "danger")

    next_url = request.form.get("next") or url_for(
        "documents.list_documents", client_id=client.id
    )
    return redirect(next_url)


@documents_bp.route("/clients/<int:client_id>/documents/<int:doc_id>/view")
@login_required
def view_document(client_id, doc_id):
    doc = db.get_or_404(ClientDocument, doc_id)
    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    safe_path = get_safe_document_path(doc, client_id, upload_root)
    if safe_path is None:
        abort(403)
    return send_file(
        safe_path,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=doc.filename,
    )


@documents_bp.route("/clients/<int:client_id>/documents/<int:doc_id>/rename", methods=["POST"])
@login_required
def rename_document(client_id, doc_id):
    doc = db.get_or_404(ClientDocument, doc_id)
    if doc.client_id != client_id:
        abort(403)

    new_name = request.form.get("filename", "").strip()
    category = request.form.get("category", doc.category).strip()
    if new_name:
        if not new_name.lower().endswith(".pdf"):
            new_name += ".pdf"
        doc.filename = new_name
    if category in ALLOWED_PDF_CATEGORIES:
        doc.category = category
    db.session.commit()
    flash("Document mis à jour.", "success")
    return redirect(url_for("documents.list_documents", client_id=client_id))


@documents_bp.route("/clients/<int:client_id>/documents/<int:doc_id>/replace", methods=["POST"])
@login_required
def replace_document(client_id, doc_id):
    doc = db.get_or_404(ClientDocument, doc_id)
    if doc.client_id != client_id:
        abort(403)

    file_storage = request.files.get("file")
    if not file_storage or not file_storage.filename:
        flash("Veuillez choisir un fichier PDF de remplacement.", "warning")
        return redirect(url_for("documents.list_documents", client_id=client_id))

    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    res = save_client_pdf(file_storage, client_id, upload_root)
    if not res["success"]:
        flash(res["error"], "danger")
        return redirect(url_for("documents.list_documents", client_id=client_id))

    # Supprimer l'ancien fichier puis mettre à jour la fiche
    delete_document_file(doc, client_id, upload_root)
    doc.file_path = res["file_path"]
    doc.filename = res["filename"]
    doc.page_count = res["page_count"]
    doc.file_size = res["file_size"]
    db.session.commit()
    flash("Document PDF remplacé avec succès.", "success")
    return redirect(url_for("documents.list_documents", client_id=client_id))


@documents_bp.route("/clients/<int:client_id>/documents/<int:doc_id>/toggle-default", methods=["POST"])
@login_required
def toggle_default_document(client_id, doc_id):
    doc = db.get_or_404(ClientDocument, doc_id)
    if doc.client_id != client_id:
        abort(403)
    doc.is_default = not doc.is_default
    db.session.commit()
    flash(
        f"Pièce jointe par défaut {'activée' if doc.is_default else 'désactivée'} pour {doc.filename}.",
        "success",
    )
    return redirect(url_for("documents.list_documents", client_id=client_id))


@documents_bp.route("/clients/<int:client_id>/documents/<int:doc_id>/delete", methods=["POST"])
@login_required
def delete_document(client_id, doc_id):
    doc = db.get_or_404(ClientDocument, doc_id)
    if doc.client_id != client_id:
        abort(403)
    upload_root = Path(current_app.config["UPLOAD_FOLDER"])
    delete_document_file(doc, client_id, upload_root)
    db.session.delete(doc)
    db.session.commit()
    flash("Document supprimé.", "info")
    return redirect(url_for("documents.list_documents", client_id=client_id))

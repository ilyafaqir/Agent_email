import uuid
from pathlib import Path
from werkzeug.utils import secure_filename

try:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
except ImportError:  # Repli de sécurité si pypdf est absent dans un environnement
    PdfReader = None

    class PdfReadError(Exception):
        pass


ALLOWED_PDF_CATEGORIES = [
    "CV",
    "Lettre de motivation",
    "Diplômes",
    "Attestations",
    "Certificats",
    "Autre",
]


def get_client_upload_dir(upload_root: Path, client_id: int) -> Path:
    """Retourne et crée le dossier isolé d'un client."""
    client_dir = Path(upload_root).resolve() / f"client_{client_id}"
    client_dir.mkdir(parents=True, exist_ok=True)
    return client_dir


def validate_and_inspect_pdf(file_path: Path) -> dict:
    """Vérifie qu'un fichier est un PDF valide avec pypdf et retourne ses métadonnées."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return {"is_valid": False, "error": "Fichier introuvable."}

    file_size = path.stat().st_size
    if file_size == 0:
        return {"is_valid": False, "error": "Le fichier PDF est vide."}

    try:
        with path.open("rb") as f:
            header = f.read(5)
            if header != b"%PDF-":
                return {"is_valid": False, "error": "Le fichier n'est pas un PDF valide."}

            if PdfReader is not None:
                reader = PdfReader(f)
                if getattr(reader, "is_encrypted", False):
                    try:
                        reader.decrypt("")
                    except Exception:
                        pass
                page_count = len(reader.pages)
            else:
                # Repli minimal si pypdf n'est pas disponible
                f.seek(0)
                content = f.read()
                page_count = max(1, content.count(b"/Page"))

        if page_count < 1:
            return {"is_valid": False, "error": "Le document PDF ne contient aucune page."}

        return {
            "is_valid": True,
            "page_count": page_count,
            "file_size": file_size,
        }
    except (PdfReadError, OSError, ValueError):
        return {
            "is_valid": False,
            "error": "Fichier PDF corrompu ou illisible.",
        }
    except Exception:
        return {
            "is_valid": False,
            "error": "Fichier PDF corrompu ou illisible.",
        }


def save_client_pdf(file_storage, client_id: int, upload_root: Path) -> dict:
    """Enregistre un PDF dans le dossier isolé du client après validation."""
    original_name = (file_storage.filename or "").strip()
    if not original_name or not original_name.lower().endswith(".pdf"):
        return {
            "success": False,
            "error": "Seuls les fichiers au format .pdf sont autorisés.",
        }

    safe_name = secure_filename(original_name)
    if not safe_name.lower().endswith(".pdf"):
        safe_name = f"{safe_name or 'document'}.pdf"

    client_dir = get_client_upload_dir(upload_root, client_id)
    stored_filename = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    target_path = client_dir / stored_filename

    file_storage.save(str(target_path))

    inspection = validate_and_inspect_pdf(target_path)
    if not inspection["is_valid"]:
        target_path.unlink(missing_ok=True)
        return {"success": False, "error": inspection["error"]}

    relative_path = f"client_{client_id}/{stored_filename}"
    return {
        "success": True,
        "filename": original_name,
        "file_path": relative_path,
        "page_count": inspection["page_count"],
        "file_size": inspection["file_size"],
    }


def get_safe_document_path(document, client_id: int, upload_root: Path):
    """
    Vérifie l'isolation stricte par client et empêche toute traversée de répertoire.
    Retourne un objet Path si autorisé, sinon None.
    """
    if document is None or document.client_id != client_id:
        return None

    client_dir = (Path(upload_root).resolve() / f"client_{client_id}").resolve()
    full_path = (Path(upload_root).resolve() / document.file_path).resolve()

    try:
        full_path.relative_to(client_dir)
    except ValueError:
        return None

    if not full_path.exists() or not full_path.is_file():
        return None
    return full_path


def delete_document_file(document, client_id: int, upload_root: Path):
    """Supprime le fichier physique d'un document client de manière sécurisée."""
    safe_path = get_safe_document_path(document, client_id, upload_root)
    if safe_path is not None:
        safe_path.unlink(missing_ok=True)
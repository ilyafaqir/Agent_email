from __future__ import annotations

from datetime import datetime, timezone
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
from html import unescape
import imaplib
import json
import os
import re
from typing import Any
import urllib.error
import urllib.request

from models import GroqApiKey, GroqRotationState, db
from services.encryption import decrypt_password, encrypt_password

VALID_CATEGORIES = (
    "entretien",
    "info_demandee",
    "accuse_reception",
    "refus",
    "autre",
)

CATEGORY_LABELS: dict[str, str] = {
    "entretien": "Entretien / Positif",
    "info_demandee": "Demande d'infos",
    "accuse_reception": "Accusé de réception",
    "refus": "Refus",
    "autre": "Autre",
}

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


class InboxSyncError(Exception):
    """Erreur levée lors de la connexion ou de la lecture de la boîte IMAP."""


class GroqAnalysisError(Exception):
    """Erreur levée lors de l'analyse d'un message par l'API Groq."""


def parse_api_keys_txt(raw_content: bytes | str) -> list[str]:
    """Extrait les clés API (une par ligne) depuis un fichier .txt."""
    if isinstance(raw_content, bytes):
        text = raw_content.decode("utf-8-sig", errors="replace")
    else:
        text = raw_content

    keys: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            keys.append(cleaned)
    return keys


def replace_groq_keys_from_txt(raw_content: bytes | str) -> int:
    """Remplace le pool de clés Groq en base par celles issues du fichier .txt."""
    keys = parse_api_keys_txt(raw_content)
    if not keys:
        raise ValueError("Aucune clé API valide trouvée dans le fichier .txt.")

    GroqApiKey.query.delete()
    for idx, key_val in enumerate(keys):
        masked_tail = key_val[-4:] if len(key_val) >= 4 else key_val
        entry = GroqApiKey(
            encrypted_key=encrypt_password(key_val),
            label=f"Clé #{idx + 1} (•••{masked_tail})",
            position=idx,
            is_active=True,
        )
        db.session.add(entry)

    state = GroqRotationState.query.first()
    if state is None:
        state = GroqRotationState(next_index=0)
        db.session.add(state)
    else:
        state.next_index = 0

    db.session.commit()
    return len(keys)


def clear_groq_keys() -> None:
    """Supprime toutes les clés Groq importées et réinitialise l'index Round Robin."""
    GroqApiKey.query.delete()
    state = GroqRotationState.query.first()
    if state is not None:
        state.next_index = 0
    db.session.commit()


def get_active_groq_keys_pool() -> list[str]:
    """Retourne la liste ordonnée des clés API disponibles (fichier .txt importé ou fallback env)."""
    stored_rows = (
        GroqApiKey.query.filter_by(is_active=True)
        .order_by(GroqApiKey.position.asc(), GroqApiKey.id.asc())
        .all()
    )
    keys: list[str] = []
    for row in stored_rows:
        try:
            decrypted = decrypt_password(row.encrypted_key).strip()
            if decrypted:
                keys.append(decrypted)
        except Exception:
            continue

    if keys:
        return keys

    fallback_env = (os.environ.get("GROQ_API_KEY") or "").strip()
    return [fallback_env] if fallback_env else []


def get_rotation_status() -> dict[str, Any]:
    """Retourne l'état actuel du pool de clés et de l'index Round Robin."""
    rows = (
        GroqApiKey.query.filter_by(is_active=True)
        .order_by(GroqApiKey.position.asc(), GroqApiKey.id.asc())
        .all()
    )
    state = GroqRotationState.query.first()
    count = len(rows)
    next_idx = (state.next_index % count) if (state and count > 0) else 0
    next_label = rows[next_idx].label if count > 0 else None

    env_fallback = bool((os.environ.get("GROQ_API_KEY") or "").strip())
    return {
        "imported_count": count,
        "next_index": next_idx,
        "next_label": next_label,
        "has_any_key": count > 0 or env_fallback,
        "using_env_fallback": count == 0 and env_fallback,
    }


def _decode_mime_words(raw_value: str | None) -> str:
    if not raw_value:
        return ""
    decoded_parts: list[str] = []
    for part, charset in decode_header(raw_value):
        if isinstance(part, bytes):
            encoding = charset or "utf-8"
            try:
                decoded_parts.append(part.decode(encoding, errors="replace"))
            except LookupError:
                decoded_parts.append(part.decode("utf-8", errors="replace"))
        else:
            decoded_parts.append(str(part))
    return "".join(decoded_parts).strip()


def _html_to_text(html_content: str) -> str:
    cleaned = re.sub(
        r"<(script|style)[^>]*>.*?</\1>",
        " ",
        html_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(r"<br\s*/?>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"</(p|div|tr|li|h[1-6])>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = unescape(cleaned)
    cleaned = re.sub(r"[ \t\r\f\v]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _extract_message_body(msg: email.message.Message) -> str:
    plain_chunks: list[str] = []
    html_chunks: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            disposition = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disposition:
                continue
            content_type = part.get_content_type()
            payload = part.get_payload(decode=True)
            if not isinstance(payload, bytes):
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")

            if content_type == "text/plain":
                plain_chunks.append(text)
            elif content_type == "text/html":
                html_chunks.append(text)
    else:
        payload = msg.get_payload(decode=True)
        if isinstance(payload, bytes):
            charset = msg.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")
            if msg.get_content_type() == "text/html":
                html_chunks.append(text)
            else:
                plain_chunks.append(text)

    if plain_chunks:
        body = "\n\n".join(chunk.strip() for chunk in plain_chunks if chunk.strip())
    elif html_chunks:
        body = _html_to_text("\n\n".join(html_chunks))
    else:
        body = ""

    body = re.sub(r"\r\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body


def _parse_received_at(date_header: str | None) -> datetime | None:
    if not date_header:
        return None
    try:
        dt = parsedate_to_datetime(date_header)
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except (TypeError, ValueError):
        return None


def fetch_recent_gmail_messages(
    gmail_address: str,
    app_password: str,
    limit: int = 10,
    imap_host: str = "imap.gmail.com",
    imap_port: int = 993,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    """Récupère les derniers messages de la boîte de réception via IMAP SSL."""
    safe_limit = max(1, min(limit, 50))
    messages: list[dict[str, Any]] = []
    client: imaplib.IMAP4_SSL | None = None

    try:
        client = imaplib.IMAP4_SSL(imap_host, imap_port, timeout=timeout)
        client.login(gmail_address.strip(), app_password)
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise InboxSyncError("Impossible d'ouvrir le dossier INBOX.")

        status, search_data = client.search(None, "ALL")
        if status != "OK" or not search_data or not search_data[0]:
            return []

        msg_ids = search_data[0].split()
        recent_ids = msg_ids[-safe_limit:] if len(msg_ids) > safe_limit else msg_ids

        for raw_id in reversed(recent_ids):
            uid = raw_id.decode("utf-8", errors="ignore").strip()
            if not uid:
                continue

            status, msg_data = client.fetch(raw_id, "(RFC822)")
            if status != "OK" or not msg_data:
                continue

            raw_bytes: bytes | None = None
            for item in msg_data:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                    raw_bytes = item[1]
                    break

            if not raw_bytes:
                continue

            parsed_msg = email.message_from_bytes(raw_bytes)
            sender = _decode_mime_words(parsed_msg.get("From"))[:255]
            subject = _decode_mime_words(parsed_msg.get("Subject"))[:500]
            received_at = _parse_received_at(parsed_msg.get("Date"))
            body_text = _extract_message_body(parsed_msg)

            messages.append(
                {
                    "uid": uid,
                    "sender_email": sender or "Expéditeur inconnu",
                    "subject": subject or "(Sans objet)",
                    "received_at": received_at,
                    "body_text": body_text[:4000],
                }
            )
    except InboxSyncError:
        raise
    except imaplib.IMAP4.error as exc:
        raise InboxSyncError(f"Échec d'authentification ou de commande IMAP : {exc}") from exc
    except OSError as exc:
        raise InboxSyncError(f"Erreur réseau lors de la connexion IMAP : {exc}") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass

    return messages


def _normalize_category(raw_category: Any) -> str:
    if not isinstance(raw_category, str):
        return "autre"
    normalized = raw_category.strip().lower()
    aliases = {
        "interview": "entretien",
        "entretien_embauche": "entretien",
        "positive": "entretien",
        "info": "info_demandee",
        "information": "info_demandee",
        "question": "info_demandee",
        "accusé_reception": "accuse_reception",
        "accuse": "accuse_reception",
        "auto_reply": "accuse_reception",
        "rejection": "refus",
        "rejected": "refus",
    }
    normalized = aliases.get(normalized, normalized)
    return normalized if normalized in VALID_CATEGORIES else "autre"


def _call_groq_single_key(
    api_key: str,
    model: str,
    sender_email: str,
    subject: str,
    body_text: str,
    timeout: int = 30,
) -> dict[str, str]:
    system_prompt = (
        "Tu es un assistant professionnel spécialisé dans le suivi de candidatures "
        "(notamment vers des employeurs en Allemagne, en France ou à l'international). "
        "Analyse l'email reçu et réponds UNIQUEMENT avec un objet JSON valide contenant "
        "exactement ces trois clés :\n"
        '- "category": une valeur parmi "entretien", "info_demandee", "accuse_reception", "refus", "autre".\n'
        '- "summary": un résumé clair, objectif et concis en français (1 à 2 phrases maximum).\n'
        '- "suggested_reply": une proposition de réponse polie et professionnelle rédigée dans la même langue '
        "que l'email reçu (ou vide si aucune réponse n'est pertinente, par exemple pour un refus)."
    )

    user_prompt = (
        f"Expéditeur : {sender_email}\n"
        f"Objet : {subject}\n"
        f"Contenu de l'email :\n{body_text[:2800] if body_text else '(Contenu vide)'}"
    )

    request_body = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 600,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    req = urllib.request.Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "BewerbungHub/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_response = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_msg = exc.read().decode("utf-8", errors="replace")[:300]
        raise GroqAnalysisError(f"Erreur HTTP Groq ({exc.code}) : {err_msg}") from exc
    except urllib.error.URLError as exc:
        raise GroqAnalysisError(f"Erreur réseau lors de l'appel à l'API Groq : {exc.reason}") from exc
    except Exception as exc:
        raise GroqAnalysisError(f"Erreur lors de l'appel à l'API Groq : {exc}") from exc

    try:
        api_data = json.loads(raw_response)
        content = (api_data["choices"][0]["message"].get("content") or "").strip()
        payload = json.loads(content)
        if not isinstance(payload, dict):
            raise GroqAnalysisError("La réponse JSON de Groq n'est pas un objet.")
    except GroqAnalysisError:
        raise
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise GroqAnalysisError(f"Réponse JSON invalide retournée par Groq : {exc}") from exc

    category = _normalize_category(payload.get("category"))
    summary = str(payload.get("summary") or "").strip()
    suggested_reply = str(payload.get("suggested_reply") or "").strip()

    if not summary:
        summary = "Email analysé sans résumé détaillé fourni."

    return {
        "category": category,
        "summary": summary,
        "suggested_reply": suggested_reply,
    }


def analyze_email_round_robin(
    sender_email: str,
    subject: str,
    body_text: str,
    keys_pool: list[str],
    rotation_index: int,
    model: str | None = None,
) -> tuple[dict[str, str], int, str]:
    """
    Analyse UN email avec la clé suivante selon l'ordre Round Robin.
    Retourne : (résultat, nouvel_index_persistant, étiquette_clé_utilisée).
    """
    if not keys_pool:
        raise GroqAnalysisError("Aucune clé API Groq disponible (importez un fichier .txt).")

    resolved_model = (
        model or os.environ.get("GROQ_MODEL") or "llama-3.3-70b-versatile"
    ).strip()

    pool_len = len(keys_pool)
    start_idx = rotation_index % pool_len
    last_error: Exception | None = None

    for offset in range(pool_len):
        idx = (start_idx + offset) % pool_len
        key = keys_pool[idx]
        key_label = f"Clé #{idx + 1}"
        try:
            result = _call_groq_single_key(
                api_key=key,
                model=resolved_model,
                sender_email=sender_email,
                subject=subject,
                body_text=body_text,
            )
            next_idx = (idx + 1) % pool_len
            return result, next_idx, key_label
        except GroqAnalysisError as exc:
            last_error = exc
            continue

    next_idx = (start_idx + 1) % pool_len
    raise GroqAnalysisError(str(last_error) if last_error else "Échec d'analyse Groq.")
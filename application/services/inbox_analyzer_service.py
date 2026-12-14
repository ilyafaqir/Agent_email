from __future__ import annotations

from datetime import datetime, timezone
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime
from html import unescape
import imaplib
from io import BytesIO
import json
import os
import re
from typing import Any

from groq import Groq

from models import GroqApiKey, GroqRotationState, db
from services.encryption import decrypt_password, encrypt_password

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
FALLBACK_GROQ_MODELS = (
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
)

VALID_CATEGORIES = (
    "entretien",
    "info_demandee",
    "accuse_reception",
    "refus",
    "autre",
)

CATEGORY_LABELS: dict[str, str] = {
    "entretien": "Vorstellungsgespräch / Positiv",
    "info_demandee": "Rückfrage / Infos",
    "accuse_reception": "Eingangsbestätigung",
    "refus": "Absage",
    "autre": "Sonstiges",
}

VALID_PERIODS = ("today", "yesterday", "since_date", "all")

PERIOD_LABELS: dict[str, str] = {
    "today": "Seit heute",
    "yesterday": "Seit gestern",
    "since_date": "Ab einem bestimmten Datum",
    "all": "Alle E-Mails",
}


class InboxSyncError(Exception):
    """Fehler bei der IMAP-Verbindung oder beim Lesen des Posteingangs."""


class GroqAnalysisError(Exception):
    """Fehler bei der Nachrichtenanalyse über die Groq-API."""


def parse_api_keys_txt(raw_content: bytes | str) -> list[str]:
    """Extrahiert API-Schlüssel (einen pro Zeile) aus einer .txt-Datei."""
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
    """Ersetzt den Groq-Schlüsselpool in der Datenbank durch die Einträge aus der .txt-Datei."""
    keys = parse_api_keys_txt(raw_content)
    if not keys:
        raise ValueError("Kein gültiger API-Schlüssel in der .txt-Datei gefunden.")

    GroqApiKey.query.delete()
    for idx, key_val in enumerate(keys):
        masked_tail = key_val[-4:] if len(key_val) >= 4 else key_val
        entry = GroqApiKey(
            encrypted_key=encrypt_password(key_val),
            label=f"Schlüssel #{idx + 1} (•••{masked_tail})",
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
    """Löscht alle importierten Groq-Schlüssel und setzt den Round-Robin-Index zurück."""
    GroqApiKey.query.delete()
    state = GroqRotationState.query.first()
    if state is not None:
        state.next_index = 0
    db.session.commit()


def get_active_groq_keys_pool() -> list[str]:
    """Gibt die geordnete Liste verfügbarer API-Schlüssel zurück (importierte .txt oder Env-Fallback)."""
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
    """Gibt den aktuellen Status des Schlüsselpools und des Round-Robin-Index zurück."""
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


def _extract_pdf_text(pdf_bytes: bytes, max_chars: int = 1200) -> str:
    if PdfReader is None or not pdf_bytes:
        return ""
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        chunks: list[str] = []
        for page in reader.pages[:5]:
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append(txt)
            if sum(len(c) for c in chunks) >= max_chars:
                break
        return " ".join(chunks)[:max_chars].strip()
    except Exception:
        return ""


def _extract_body_and_attachments(msg: email.message.Message) -> tuple[str, str]:
    plain_chunks: list[str] = []
    html_chunks: list[str] = []
    attachment_notes: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disposition = str(part.get("Content-Disposition") or "").lower()
            filename = _decode_mime_words(part.get_filename())
            content_type = (part.get_content_type() or "").lower()
            payload = part.get_payload(decode=True)

            is_attachment = "attachment" in disposition or bool(filename)
            if is_attachment:
                size_kb = round(len(payload) / 1024, 1) if isinstance(payload, bytes) else 0.0
                note = f"{filename or 'anhang'} ({content_type}, {size_kb} KB)"
                if (content_type == "application/pdf" or filename.lower().endswith(".pdf")) and isinstance(
                    payload, bytes
                ):
                    extracted = _extract_pdf_text(payload)
                    if extracted:
                        note += f" — Auszug: {extracted}"
                attachment_notes.append(note)
                continue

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
    return body, " | ".join(attachment_notes)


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


def _build_imap_search_criteria(period: str, cutoff_utc: datetime | None) -> list[str]:
    if period == "all" or cutoff_utc is None:
        return ["ALL"]
    imap_date = cutoff_utc.strftime("%d-%b-%Y")
    return ["SINCE", imap_date]


def fetch_inbox_messages_for_period(
    gmail_address: str,
    app_password: str,
    period: str = "today",
    cutoff_utc: datetime | None = None,
    max_messages: int = 200,
    imap_host: str = "imap.gmail.com",
    imap_port: int = 993,
    timeout: int = 25,
) -> list[dict[str, Any]]:
    """
    Ruft E-Mails ausschließlich aus INBOX (niemals Spam) für den gewählten Zeitraum ab,
    ohne Originalnachrichten zu verändern oder zu löschen.
    """
    safe_limit = max(1, min(max_messages, 500))
    messages: list[dict[str, Any]] = []
    client: imaplib.IMAP4_SSL | None = None

    try:
        client = imaplib.IMAP4_SSL(imap_host, imap_port, timeout=timeout)
        client.login(gmail_address.strip(), app_password)

        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise InboxSyncError("Der Ordner INBOX konnte nicht geöffnet werden.")

        criteria = _build_imap_search_criteria(period, cutoff_utc)
        status, search_data = client.search(None, *criteria)
        if status != "OK" or not search_data or not search_data[0]:
            return []

        msg_ids = search_data[0].split()
        candidate_ids = msg_ids[-safe_limit:] if len(msg_ids) > safe_limit else msg_ids

        for raw_id in reversed(candidate_ids):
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
            received_at = _parse_received_at(parsed_msg.get("Date"))

            if period != "all" and cutoff_utc is not None and received_at is not None:
                if received_at < cutoff_utc:
                    continue

            sender = _decode_mime_words(parsed_msg.get("From"))[:255]
            subject = _decode_mime_words(parsed_msg.get("Subject"))[:500]
            body_text, attachments_summary = _extract_body_and_attachments(parsed_msg)

            messages.append(
                {
                    "uid": uid,
                    "sender_email": sender or "Unbekannter Absender",
                    "subject": subject or "(Kein Betreff)",
                    "received_at": received_at,
                    "body_text": body_text[:4000],
                    "attachments_summary": attachments_summary[:1000],
                }
            )
    except InboxSyncError:
        raise
    except imaplib.IMAP4.error as exc:
        raise InboxSyncError(f"IMAP-Authentifizierungs- oder Befehlsfehler: {exc}") from exc
    except OSError as exc:
        raise InboxSyncError(f"Netzwerkfehler bei der IMAP-Verbindung: {exc}") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass

    return messages


def _normalize_search_text(text: str) -> str:
    cleaned = (text or "").lower()
    cleaned = cleaned.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _is_auto_reply_or_ack(
    subject: str,
    body_text: str,
    attachments_summary: str = "",
) -> bool:
    haystack = _normalize_search_text(f"{subject}\n{body_text}\n{attachments_summary}")
    patterns = (
        r"automatische antwort",
        r"automatische eingangsbestaetigung",
        r"eingangsbestaetigung",
        r"empfangsbestaetigung",
        r"haben wir erhalten",
        r"unterlagen sind eingegangen",
        r"abwesenheitsbenachrichtigung",
        r"\babwesenheit\b",
        r"\babwesend\b",
        r"out of office",
        r"auto[- ]?reply",
        r"accuse de reception",
        r"bien recu",
        r"pruefung der unterlagen",
        r"durchsicht aller eingehenden bewerbungen",
        r"noch einige zeit in anspruch nehmen",
        r"ueber das weitere vorgehen informieren",
        r"zu gegebener zeit",
        r"meldung machen",
    )
    return any(re.search(pat, haystack) for pat in patterns)


def _is_rejection_message(
    subject: str,
    body_text: str,
    attachments_summary: str = "",
) -> bool:
    haystack = _normalize_search_text(f"{subject}\n{body_text}\n{attachments_summary}")
    patterns = (
        r"\babsage\b",
        r"muessen ihnen deshalb absagen",
        r"nicht in die engere auswahl",
        r"nicht in engere auswahl",
        r"nicht beruecksichtigen",
        r"nicht besetzen",
        r"keinen ausbildungsplatz anbieten",
        r"leider muessen wir",
        r"leider koennen wir",
        r"leider nicht",
        r"plaetze (sind )?(bereits )?(voll|belegt|besetzt|vergeben)",
        r"ausbildungsplaetze (sind )?(bereits )?(voll|belegt|besetzt)",
        r"alle ausbildungsplaetze .* vergeben",
        r"uns fuer andere .* entschieden haben",
        r"andere interessenten",
        r"bereits (abgeschlossen|beendet|besetzt|vergeben)",
        r"keine (freie )?stelle",
        r"\brefus\b",
        r"nous ne pouvons malheureusement pas",
    )
    return any(re.search(pat, haystack) for pat in patterns)


def _is_portal_redirect_or_info_only(
    subject: str,
    body_text: str,
    attachments_summary: str = "",
) -> bool:
    haystack = _normalize_search_text(f"{subject}\n{body_text}\n{attachments_summary}")
    portal_patterns = (
        r"bewerbungsportal",
        r"online[- ]?portal",
        r"karriereportal",
        r"\bd\.vinci\b",
        r"bitte (ausschliesslich )?(ueber|auf) (unser )?(online-)?portal",
        r"bewerbung (nur )?(ueber|auf) (das )?portal",
        r"system eingereicht werden",
    )
    return any(re.search(pat, haystack) for pat in portal_patterns)


def _detect_interview_intent(
    subject: str,
    body_text: str,
    attachments_summary: str = "",
) -> bool:
    if _is_rejection_message(subject, body_text, attachments_summary):
        return False
    if _is_auto_reply_or_ack(subject, body_text, attachments_summary):
        return False
    if _is_portal_redirect_or_info_only(subject, body_text, attachments_summary):
        return False

    haystack = _normalize_search_text(f"{subject}\n{body_text}\n{attachments_summary}")
    patterns = (
        r"vorstellungsgespraech",
        r"bewerbungsgespraech",
        r"einladung zum",
        r"einladung zu einem",
        r"einladung zur",
        r"einladung zu ihrem",
        r"teams-besprechung",
        r"teams\.microsoft\.com/meet",
        r"\bentretien\b",
        r"\binterview\b",
    )
    return any(re.search(pat, haystack) for pat in patterns)


def _normalize_category(
    raw_category: Any,
    subject: str = "",
    body_text: str = "",
    attachments_summary: str = "",
) -> str:
    if _is_rejection_message(subject, body_text, attachments_summary):
        return "refus"

    if _is_auto_reply_or_ack(subject, body_text, attachments_summary):
        return "accuse_reception"

    if _is_portal_redirect_or_info_only(subject, body_text, attachments_summary):
        return "autre"

    if _detect_interview_intent(subject, body_text, attachments_summary):
        return "entretien"

    if isinstance(raw_category, str):
        normalized = raw_category.strip().lower()
        aliases = {
            "interview": "entretien",
            "entretien_embauche": "entretien",
            "vorstellungsgesprach": "entretien",
            "vorstellungsgespräch": "entretien",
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
        if normalized in VALID_CATEGORIES:
            return normalized

    return "autre"


def _normalize_verdict(
    raw_verdict: Any,
    category: str,
    subject: str = "",
    body_text: str = "",
    attachments_summary: str = "",
) -> str:
    if _is_rejection_message(subject, body_text, attachments_summary) or category == "refus":
        return "negatif"

    if _is_auto_reply_or_ack(subject, body_text, attachments_summary) or category == "accuse_reception":
        return "negatif"

    if _is_portal_redirect_or_info_only(subject, body_text, attachments_summary):
        return "negatif"

    if _detect_interview_intent(subject, body_text, attachments_summary):
        return "positif"

    if category == "entretien" and isinstance(raw_verdict, str):
        val = raw_verdict.strip().lower()
        if val in ("positif", "positive", "oui", "yes", "ja"):
            return "positif"

    return "negatif"


def _build_candidate_models(preferred_model: str) -> list[str]:
    candidates: list[str] = []
    for m in (preferred_model, *FALLBACK_GROQ_MODELS):
        cleaned = (m or "").strip()
        if cleaned and cleaned not in candidates:
            candidates.append(cleaned)
    return candidates


def _is_model_not_found_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "404" in msg or "model_not_found" in msg or "does not exist" in msg


def _call_groq_single_key(
    api_key: str,
    model: str,
    sender_email: str,
    subject: str,
    body_text: str,
    attachments_summary: str = "",
) -> dict[str, str]:
    system_prompt = (
        "Tu es un assistant strict de tri des réponses aux candidatures, "
        "Ausbildungen et offres d'emploi (Allemagne, France, international). "
        "Analyse l'e-mail (en allemand, français, anglais, etc.) ainsi que les éventuelles pièces jointes "
        "et réponds EXCLUSIVEMENT avec un objet JSON valide contenant exactement ces 3 clés :\n"
        '- "verdict" : écris OBLIGATOIREMENT "positif" ou "negatif" en français. '
        'Utilise "positif" UNIQUEMENT pour une convocation ou invitation explicite à un entretien '
        '("Einladung zum Vorstellungsgespräch", "Vorstellungsgespräch", "Bewerbungsgespräch", "entretien", '
        '"interview"). '
        'Utilise "negatif" pour tout refus ("Absage", "nicht in die engere Auswahl", places complètes/pourvues, '
        'recrutement déjà terminé/clos, "leider"), '
        'tout accusé de réception ("Eingangsbestätigung", confirmation de réception, examen ultérieur), '
        'toute réponse automatique ou absence ("Automatische Antwort", "Abwesenheit", "out of office"), '
        'toute simple redirection vers un portail / liste de documents '
        'ou toute information générale / publicité / newsletter.\n'
        '- "category" : une valeur parmi "entretien", "info_demandee", "accuse_reception", "refus", "autre". '
        'Utilise "entretien" UNIQUEMENT s\'il y a une invitation ou mention explicite d\'entretien / Vorstellungsgespräch / interview '
        'sans refus ; utilise "refus" pour les refus ; utilise "accuse_reception" pour les accusés de réception et réponses automatiques.\n'
        '- "summary" : résumé clair et concis en français (1 à 2 phrases maximum). '
        'Ne génère aucune proposition ou suggestion de réponse.'
    )

    attachment_block = (
        f"\nPièces jointes : {attachments_summary[:800]}" if attachments_summary else ""
    )
    user_prompt = (
        f"Expéditeur : {sender_email}\n"
        f"Objet : {subject}{attachment_block}\n"
        f"Contenu :\n{body_text[:2600] if body_text else '(Aucun contenu)'}"
    )

    client = Groq(api_key=api_key)
    last_exc: Exception | None = None
    payload: dict[str, Any] | None = None

    for candidate_model in _build_candidate_models(model):
        try:
            response = client.chat.completions.create(
                model=candidate_model,
                temperature=0.1,
                max_tokens=400,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            content = (response.choices[0].message.content or "").strip()
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise GroqAnalysisError("La réponse JSON de Groq n'est pas un objet.")
            payload = parsed
            break
        except json.JSONDecodeError as exc:
            raise GroqAnalysisError(f"Réponse JSON invalide de Groq : {exc}") from exc
        except GroqAnalysisError:
            raise
        except Exception as exc:
            last_exc = exc
            if _is_model_not_found_error(exc):
                continue
            raise GroqAnalysisError(f"Erreur lors de l'appel à l'API Groq : {exc}") from exc

    if payload is None:
        raise GroqAnalysisError(
            f"Erreur lors de l'appel à l'API Groq : {last_exc or 'Aucun modèle disponible.'}"
        )

    category = _normalize_category(
        payload.get("category"),
        subject=subject,
        body_text=body_text,
        attachments_summary=attachments_summary,
    )
    verdict = _normalize_verdict(
        payload.get("verdict"),
        category=category,
        subject=subject,
        body_text=body_text,
        attachments_summary=attachments_summary,
    )
    summary = str(payload.get("summary") or "").strip() or "E-mail analysé."

    return {
        "verdict": verdict,
        "category": category,
        "summary": summary,
        "suggested_reply": "",
    }


def analyze_email_round_robin(
    sender_email: str,
    subject: str,
    body_text: str,
    keys_pool: list[str],
    rotation_index: int,
    attachments_summary: str = "",
    model: str | None = None,
) -> tuple[dict[str, str], int, str]:
    """
    Analysiert EINE E-Mail mit dem nächsten Schlüssel gemäß Round-Robin-Reihenfolge.
    Gibt zurück: (Ergebnis, neuer_persistenter_Index, Bezeichnung_des_verwendeten_Schlüssels).
    """
    if not keys_pool:
        raise GroqAnalysisError("Kein Groq-API-Schlüssel verfügbar (bitte eine .txt-Datei importieren).")

    resolved_model = (
        model or os.environ.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL
    ).strip()

    pool_len = len(keys_pool)
    start_idx = rotation_index % pool_len
    last_error: Exception | None = None

    for offset in range(pool_len):
        idx = (start_idx + offset) % pool_len
        key = keys_pool[idx]
        key_label = f"Schlüssel #{idx + 1}"
        try:
            result = _call_groq_single_key(
                api_key=key,
                model=resolved_model,
                sender_email=sender_email,
                subject=subject,
                body_text=body_text,
                attachments_summary=attachments_summary,
            )
            next_idx = (idx + 1) % pool_len
            return result, next_idx, key_label
        except GroqAnalysisError as exc:
            last_error = exc
            continue

    next_idx = (start_idx + 1) % pool_len
    raise GroqAnalysisError(str(last_error) if last_error else "Groq-Analyse fehlgeschlagen.")

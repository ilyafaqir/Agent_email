import re
from pathlib import Path

# Expression régulière pour extraire des adresses email entourées de texte
EMAIL_EXTRACT_REGEX = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)

# Validation syntaxique stricte (partie locale, domaine, TLD >= 2 lettres, sans points consécutifs)
EMAIL_SYNTAX_REGEX = re.compile(
    r"^(?!\.)(?!.*\.\.)[A-Za-z0-9._%+\-]{1,64}(?<!\.)@"
    r"(?!-)[A-Za-z0-9\-]{1,63}(?<!-)(\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,63}$"
)

# Motifs susceptibles d'être des adresses invalides saisies dans le fichier
CANDIDATE_TOKEN_REGEX = re.compile(r"[^\s,;<>()\[\]\"']+")

GENERIC_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "yahoo.de",
    "hotmail.com",
    "outlook.com",
    "gmx.de",
    "web.de",
    "t-online.de",
    "icloud.com",
}


def infer_company_name(email_address: str) -> str:
    """Déduit un nom d'entreprise lisible à partir du domaine d'un email."""
    if "@" not in email_address:
        return ""
    domain = email_address.split("@", 1)[1].lower().strip()
    if domain in GENERIC_DOMAINS:
        return ""
    # Prendre le segment principal avant l'extension (.de, .com, etc.)
    parts = domain.split(".")
    if len(parts) >= 2:
        base = parts[-2]
    else:
        base = parts[0]
    cleaned = re.sub(r"[-_]+", " ", base).strip()
    return cleaned.title() if cleaned else ""


def is_valid_email_format(email_address: str) -> bool:
    """Vérifie uniquement la validité syntaxique d'une adresse email (sans vérifier DNS)."""
    if not email_address:
        return False
    cleaned = email_address.strip()
    if len(cleaned) > 254 or "@" not in cleaned:
        return False
    local_part, domain_part = cleaned.rsplit("@", 1)
    if not local_part or len(local_part) > 64 or not domain_part or len(domain_part) > 253:
        return False
    return bool(EMAIL_SYNTAX_REGEX.match(cleaned))


def _clean_candidate(token: str) -> str:
    return token.strip().strip(".,;:<>()[]\"'`")


def parse_txt_content(raw_text: str) -> dict:
    """
    Extrait les adresses email d'un texte TXT, supprime les doublons,
    et identifie les adresses valides et invalides.
    """
    seen = set()
    entries = []
    total_detected = 0
    duplicates_removed = 0
    valid_count = 0
    invalid_count = 0

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # 1. Extraire toutes les adresses email au format standard dans la ligne
        found_emails = EMAIL_EXTRACT_REGEX.findall(line)
        matched_spans = [m.span() for m in EMAIL_EXTRACT_REGEX.finditer(line)]

        for match in found_emails:
            normalized = match.strip().lower()
            total_detected += 1
            if normalized in seen:
                duplicates_removed += 1
                continue
            seen.add(normalized)

            if is_valid_email_format(normalized):
                valid_count += 1
                entries.append(
                    {
                        "email": normalized,
                        "status": "valid",
                        "is_selected": True,
                        "already_contacted": False,
                        "company_name": infer_company_name(normalized),
                    }
                )
            else:
                invalid_count += 1
                entries.append(
                    {
                        "email": normalized,
                        "status": "invalid",
                        "is_selected": False,
                        "already_contacted": False,
                        "company_name": "",
                    }
                )

        # 2. Si la ligne ne contenait aucune adresse valide, détecter si c'est une entrée invalide
        #    (par ex. "test-invalide", "user@@domain", "contact@firma")
        if not matched_spans:
            # Ignorer les préfixes purement descriptifs suivis de rien
            cleaned_line = re.sub(
                r"^(email|e-mail|mail|kontakt|contact)\s*:\s*",
                "",
                line,
                flags=re.IGNORECASE,
            ).strip()
            if not cleaned_line:
                continue

            # Découper par séparateurs courants (;, ,)
            parts = [p.strip() for p in re.split(r"[;,]+", cleaned_line) if p.strip()]
            for part in parts:
                candidate = _clean_candidate(part)
                # Considérer comme tentative d'email si contient @ ou un seul token sans espace
                if not candidate:
                    continue
                if "@" in candidate or " " not in candidate:
                    normalized = candidate.lower()
                    total_detected += 1
                    if normalized in seen:
                        duplicates_removed += 1
                        continue
                    seen.add(normalized)
                    invalid_count += 1
                    entries.append(
                        {
                            "email": normalized,
                            "status": "invalid",
                            "is_selected": False,
                            "already_contacted": False,
                            "company_name": "",
                        }
                    )
        else:
            # Vérifier s'il y a aussi des tokens contenant '@' mais malformés sur la même ligne
            for token_match in CANDIDATE_TOKEN_REGEX.finditer(line):
                start, end = token_match.span()
                overlaps = any(not (end <= s or start >= e) for s, e in matched_spans)
                if overlaps:
                    continue
                candidate = _clean_candidate(token_match.group(0))
                if "@" in candidate:
                    normalized = candidate.lower()
                    total_detected += 1
                    if normalized in seen:
                        duplicates_removed += 1
                        continue
                    seen.add(normalized)
                    invalid_count += 1
                    entries.append(
                        {
                            "email": normalized,
                            "status": "invalid",
                            "is_selected": False,
                            "already_contacted": False,
                            "company_name": "",
                        }
                    )
    return {
        "entries": entries,
        "total_detected": total_detected,
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "duplicates_removed": duplicates_removed,
        "already_contacted_count": 0,
        "selected_count": valid_count,
    }


def mark_already_contacted(entries: list[dict], contacted_emails: set[str] | list[str]) -> dict:
    """
    Marque les entrées déjà présentes dans l'historique des emails contactés.
    Désélectionne par défaut les emails déjà contactés pour éviter les doublons d'envoi.
    """
    normalized_contacted = {
        (addr or "").strip().lower() for addr in contacted_emails if (addr or "").strip()
    }
    already_contacted_count = 0

    for entry in entries:
        addr = (entry.get("email") or "").strip().lower()
        is_contacted = bool(addr and addr in normalized_contacted)
        entry["already_contacted"] = is_contacted
        if is_contacted:
            already_contacted_count += 1
            entry["is_selected"] = False

    selected_count = sum(1 for item in entries if item.get("is_selected"))
    return {
        "entries": entries,
        "already_contacted_count": already_contacted_count,
        "selected_count": selected_count,
    }


def parse_txt_file(file_path: Path) -> dict:
    """Lit un fichier TXT (UTF-8 ou Latin-1) et extrait les adresses email."""
    path = Path(file_path)
    try:
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        content = path.read_text(encoding="latin-1", errors="ignore")
    return parse_txt_content(content)
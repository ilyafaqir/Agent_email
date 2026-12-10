import os
from cryptography.fernet import Fernet, InvalidToken


def get_fernet():
    """Retourne une instance Fernet initialisée depuis la variable FERNET_KEY (.env)."""
    key = os.environ.get("FERNET_KEY", "").strip()
    if not key:
        raise ValueError(
            "La clé de chiffrement FERNET_KEY est manquante dans le fichier .env."
        )
    return Fernet(key.encode("utf-8"))


def encrypt_password(plain_password: str) -> str:
    """Chiffre un mot de passe d'application Gmail avec Fernet."""
    if not plain_password:
        return ""
    fernet = get_fernet()
    return fernet.encrypt(plain_password.strip().encode("utf-8")).decode("utf-8")


def decrypt_password(encrypted_token: str) -> str:
    """Déchiffre un mot de passe d'application uniquement côté serveur."""
    if not encrypted_token:
        return ""
    fernet = get_fernet()
    try:
        return fernet.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError(
            "Impossible de déchiffrer le mot de passe. Vérifiez la clé FERNET_KEY."
        ) from exc

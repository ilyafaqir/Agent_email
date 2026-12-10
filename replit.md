# BewerbungHub — Plateforme de gestion et d'envoi de candidatures multi-clients

Application web Python/Flask permettant à un administrateur de gérer plusieurs clients, leurs comptes Gmail SMTP chiffrés (Fernet), leurs documents PDF, leurs listes d'adresses d'employeurs importées depuis des fichiers TXT, leurs modèles d'emails personnalisés, leurs campagnes d'envoi et leur historique complet.

## Lancer l'application

- Workflow Replit : `Start application` (`uv run python application/app.py`, port 5000)
- Installation locale : `pip install -r application/requirements.txt`
- Configuration : copier `application/.env.example` vers `application/.env` et renseigner `SECRET_KEY`, `FERNET_KEY`, `ADMIN_USERNAME` et `ADMIN_PASSWORD`.

## Stack technique

- Python 3.13, Flask, Flask-SQLAlchemy (SQLite), Flask-WTF (CSRF)
- Bootstrap 5, HTML5, CSS3, JavaScript vanilla
- `smtplib` + `email.message.EmailMessage` (Gmail STARTTLS port 587)
- `cryptography` (Fernet), `PyMuPDF`, `email-validator`, `python-dotenv`

## Structure

- `application/app.py`, `application/config.py`, `application/models.py`
- `application/routes/` : `clients.py`, `documents.py`, `email_lists.py`, `campaigns.py`
- `application/services/` : `encryption.py`, `txt_parser.py`, `pdf_service.py`, `email_service.py`
- `application/templates/` : gabarits Jinja2 Bootstrap 5
- `application/static/` : `css/style.css`, `js/main.js`
- `application/database/application.db` et `application/uploads/clients/` (isolés par client)

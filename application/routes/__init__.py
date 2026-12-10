from functools import wraps
from flask import redirect, request, session, url_for


def login_required(view_func):
    """Protège une route afin qu'elle soit accessible uniquement à l'administrateur connecté."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped

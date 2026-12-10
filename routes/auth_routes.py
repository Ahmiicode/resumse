from __future__ import annotations

from functools import wraps

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from services.auth_service import (
    AuthError,
    EmailNotVerifiedError,
    authenticate_user,
    create_email_verification_token,
    create_password_reset_token,
    create_user,
    get_user_by_id,
    reset_password_with_token,
    verify_email_with_token,
    verify_password_reset_token,
)
from services.email_service import (
    EmailError,
    is_email_configured,
    send_password_reset_email,
    send_verification_email,
)

auth_bp = Blueprint("auth", __name__)


def login_required(view_func):
    """Redirect anonymous visitors to /login (or return 401 for JSON/API calls)."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Please log in to use SkillAlign."}), 401
            return redirect(url_for("auth.login_form", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped


@auth_bp.before_app_request
def load_logged_in_user():
    """Make the current user available as g.user on every request."""
    user_id = session.get("user_id")
    g.user = get_user_by_id(user_id) if user_id else None


@auth_bp.get("/signup")
def signup_form():
    if session.get("user_id"):
        return redirect(url_for("web.profile"))
    return render_template("signup.html")


@auth_bp.post("/signup")
def signup_submit():
    name = request.form.get("name", "")
    email = request.form.get("email", "")
    password = request.form.get("password", "")

    try:
        user = create_user(name=name, email=email, password=password)
    except AuthError as exc:
        return render_template("signup.html", error=str(exc), name=name, email=email), 400
    except Exception:
        return (
            render_template(
                "signup.html",
                error="Could not reach the database. Please check MONGO_URI and try again.",
                name=name,
                email=email,
            ),
            500,
        )

    # Never log the user in until the email address has been verified.
    # Never expose the verification token/link in the browser, even if SMTP fails.
    email_sent = False
    email_error = None
    try:
        token = create_email_verification_token(user["email"])
        if token and is_email_configured():
            verify_url = url_for("auth.verify_email", token=token, _external=True)
            send_verification_email(user["email"], verify_url)
            email_sent = True
        elif not is_email_configured():
            email_error = "Email delivery is not configured. Please contact the administrator."
            current_app.logger.error("Verification email not sent: SMTP configuration is incomplete.")
    except EmailError as exc:
        email_error = "We could not send the verification email. Please try again in a moment or use Resend verification."
        current_app.logger.exception("Verification email delivery failed for %s: %s", user["email"], exc)
    except Exception:
        email_error = "Your account was created, but the verification email could not be sent. Please use Resend verification."
        current_app.logger.exception("Unexpected error while creating verification email for %s", user["email"])

    return render_template(
        "verify_notice.html",
        email=user["email"],
        email_sent=email_sent,
        email_error=email_error,
        verify_url=None,
    )


@auth_bp.get("/login")
def login_form():
    if session.get("user_id"):
        return redirect(url_for("web.profile"))
    return render_template("login.html")


@auth_bp.post("/login")
def login_submit():
    email = request.form.get("email", "")
    password = request.form.get("password", "")

    try:
        user = authenticate_user(email=email, password=password)
    except EmailNotVerifiedError as exc:
        return render_template("login.html", error=str(exc), email=email, show_resend=True), 403
    except AuthError as exc:
        return render_template("login.html", error=str(exc), email=email), 400
    except Exception:
        return (
            render_template(
                "login.html",
                error="Could not reach the database. Please check MONGO_URI and try again.",
                email=email,
            ),
            500,
        )

    session.clear()
    session["user_id"] = user["id"]
    next_path = request.args.get("next") or request.form.get("next")
    return redirect(next_path if next_path else url_for("web.profile"))


@auth_bp.get("/verify-email/<token>")
def verify_email(token):
    try:
        user = verify_email_with_token(token)
    except AuthError as exc:
        return render_template("verify_email_result.html", success=False, error=str(exc))
    except Exception:
        return (
            render_template(
                "verify_email_result.html",
                success=False,
                error="Something went wrong verifying your email. Please try again.",
            ),
            500,
        )

    # Do NOT auto-login here -- verifying email is a separate step from
    # logging in. Clear any stale session so the user lands on /login fresh.
    session.clear()
    return render_template("verify_email_result.html", success=True)


@auth_bp.get("/resend-verification")
def resend_verification_form():
    return render_template("verify_notice.html", resend_form=True)


@auth_bp.post("/resend-verification")
def resend_verification_submit():
    email = request.form.get("email", "")
    email_sent = False
    email_error = None
    already_verified = False

    try:
        token = create_email_verification_token(email)
        if token and is_email_configured():
            verify_url = url_for("auth.verify_email", token=token, _external=True)
            send_verification_email(email, verify_url)
            email_sent = True
        elif not is_email_configured():
            email_error = "Email delivery is not configured. Please contact the administrator."
    except AuthError:
        already_verified = True
    except EmailError as exc:
        email_error = "We could not send the verification email. Please try again later."
        current_app.logger.exception("Resent verification email failed for %s: %s", email, exc)
    except Exception:
        email_error = "Something went wrong. Please try again later."
        current_app.logger.exception("Unexpected verification resend error for %s", email)

    return render_template(
        "verify_notice.html",
        email=email,
        email_sent=email_sent,
        email_error=email_error,
        verify_url=None,
        already_verified=already_verified,
    )


@auth_bp.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.landing"))


@auth_bp.get("/forgot-password")
def forgot_password_form():
    if session.get("user_id"):
        return redirect(url_for("web.dashboard"))
    return render_template("forgot_password.html")


@auth_bp.post("/forgot-password")
def forgot_password_submit():
    email = (request.form.get("email", "") or "").strip().lower()
    email_sent = False
    email_error = False

    try:
        token = create_password_reset_token(email)
        if token:
            reset_url = url_for("auth.reset_password_form", token=token, _external=True)
            if is_email_configured():
                send_password_reset_email(email, reset_url)
                email_sent = True
            else:
                email_error = True
                current_app.logger.error(
                    "Password reset email not sent: SMTP configuration is incomplete."
                )
        # Do not reveal reset links in the browser, even if SMTP is unavailable.
    except EmailError as exc:
        email_error = True
        current_app.logger.exception(
            "Password reset email delivery failed for %s: %s", email, exc
        )
    except Exception:
        email_error = True
        # Keep the response generic so account existence is not disclosed.
        current_app.logger.exception("Password reset request failed.")

    return render_template(
        "forgot_password.html",
        submitted=True,
        email_sent=email_sent,
        email_error=email_error,
        reset_url=None,
        email=email,
    )


@auth_bp.get("/reset-password/<token>")
def reset_password_form(token):
    try:
        user = verify_password_reset_token(token)
    except Exception:
        user = None
    return render_template("reset_password.html", token=token, invalid=user is None)


@auth_bp.post("/reset-password/<token>")
def reset_password_submit(token):
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if password != confirm_password:
        return (
            render_template("reset_password.html", token=token, invalid=False, error="Passwords do not match."),
            400,
        )

    try:
        reset_password_with_token(token, password)
    except AuthError as exc:
        return render_template("reset_password.html", token=token, invalid=False, error=str(exc)), 400
    except Exception:
        return render_template("reset_password.html", invalid=True), 500

    return redirect(url_for("auth.login_form"))

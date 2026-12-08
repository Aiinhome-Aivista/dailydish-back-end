import jwt
import datetime
import re
import os
import random
import time
import uuid
import requests
from werkzeug.security import generate_password_hash, check_password_hash
from database.db import get_db_connection  
from services.captcha_service import verify_captcha
from services.email_service import send_password_reset_otp_email, send_password_changed_email

_PASSWORD_RESET_OTPS = {}
OTP_EXPIRY_SECONDS = 600  # 10 minutes


def _issue_user_jwt(user):
    secret_key = os.getenv("JWT_SECRET")
    expire_hours = int(os.getenv("JWT_EXPIRATION_HOURS", 24))
    algo = os.getenv("JWT_ALGO", "HS256").strip().replace('"', '').replace("'", "")

    token_payload = {
        'user_id': user['user_id'],
        'email': user['email'],
        'username': user['username'],
        'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=expire_hours)
    }
    return jwt.encode(token_payload, secret_key, algorithm=algo)


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "your registered email"
    user_part, domain = email.split("@", 1)
    if len(user_part) <= 2:
        masked_user = user_part[0] + "***"
    else:
        masked_user = user_part[:2] + "***" + user_part[-1]
    return f"{masked_user}@{domain}"

def register_controller(data):
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')
    confirm_password = data.get('confirm_password')
    if not all([username, email, password, confirm_password]):
        return {"status": "error", "message": "All field required."}, 400

    email = email.strip().lower()
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return {"status": "error", "message": "Please enter a valid email address."}, 400

    if len(str(password)) < 6:
        return {"status": "error", "message": "Password must be at least 6 characters."}, 400

    if password != confirm_password:
        return {"status": "error", "message": "Password and Confirm password not match"}, 400
    clean_name = re.sub(r'\s+', '_', username.strip().lower())
    timestamp = datetime.datetime.now().strftime("%f")[:4]
    generated_user_id = f"{clean_name}_{timestamp}"
    hashed_password = generate_password_hash(password)

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
        if cursor.fetchone():
            return {"status": "error", "message": "Email already existed"}, 400
        sql = "INSERT INTO users (user_id, username, email, password) VALUES (%s, %s, %s, %s)"
        cursor.execute(sql, (generated_user_id, username, email, hashed_password))
        conn.commit()

        return {
            "status": "success",
            "message": "Registration successful!",
            "user_id": generated_user_id
        }, 201

    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()


def login_controller(data):
    email = data.get('email')
    password = data.get('password')
    captcha = data.get('captcha')
    captcha_id = data.get('captcha_id')

    if not all([email, password, captcha, captcha_id]):
        return {"status": "error", "message": "All fields including captcha are required."}, 400


    if not verify_captcha(captcha_id, captcha):
        return {"status": "error", "message": "Invalid or expired captcha."}, 400

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user and check_password_hash(user['password'], password):
            secret_key = os.getenv("JWT_SECRET")
            expire_hours = int(os.getenv("JWT_EXPIRATION_HOURS"))
            algo = os.getenv("JWT_ALGO", "HS256").strip().replace('"', '').replace("'", "")

            token_payload = {
                'user_id': user['user_id'],
                'email': user['email'],
                'username': user['username'],
                'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=expire_hours)
            }

            token = jwt.encode(token_payload, secret_key, algorithm=algo)

            return {
                "status": "success",
                "message": "Login successful",
                "token": token,
                "user_id": user['user_id'],
                "username": user['username']
            }, 200
        else:
            return {"status": "error", "message": "Invalid email or password."}, 401

    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()



def google_auth_controller(data):
    token = (
        data.get("token")
        or data.get("credential")
        or data.get("accessToken")
        or data.get("idToken")
    )
    if not token:
        return {"status": "error", "message": "Google token is required."}, 400

    token_str = str(token).strip()
    email = None
    name = None
    google_id = None

    try:
        if token_str.count(".") == 2:
            # Google ID Token verification via Google tokeninfo endpoint
            res = requests.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": token_str},
                timeout=10,
            )
            if res.status_code != 200:
                return {"status": "error", "message": "Invalid Google ID token."}, 401
            info = res.json()
            client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
            if client_id and info.get("aud") != client_id:
                return {"status": "error", "message": "Google token audience mismatch."}, 401
            email = info.get("email")
            name = info.get("name")
            google_id = info.get("sub")
        else:
            # OAuth2 Access Token flow (used by @react-oauth/google useGoogleLogin)
            res = requests.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token_str}"},
                timeout=10,
            )
            if res.status_code != 200:
                return {"status": "error", "message": "Failed to verify Google access token."}, 401
            info = res.json()
            email = info.get("email")
            name = info.get("name")
            google_id = info.get("sub")
    except Exception as e:
        return {"status": "error", "message": f"Google verification failed: {str(e)}"}, 401

    if not email:
        return {"status": "error", "message": "Google account did not provide an email."}, 400

    email = email.strip().lower()
    display_name = (name or email.split("@")[0]).strip()

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE LOWER(email) = %s", (email,))
        user = cursor.fetchone()

        if not user:
            clean_name = re.sub(r'\s+', '_', display_name.lower())
            clean_name = re.sub(r'[^a-z0-9_]', '', clean_name) or "chef"
            timestamp = datetime.datetime.now().strftime("%f")[:4]
            generated_user_id = f"{clean_name[:20]}_{timestamp}"
            random_password_hash = generate_password_hash(uuid.uuid4().hex)

            try:
                sql = """
                    INSERT INTO users (user_id, username, email, password, auth_provider, google_id)
                    VALUES (%s, %s, %s, %s, 'GOOGLE', %s)
                """
                cursor.execute(sql, (generated_user_id, display_name, email, random_password_hash, google_id))
            except Exception:
                # Fallback if auth_provider/google_id columns are not yet migrated
                sql = "INSERT INTO users (user_id, username, email, password) VALUES (%s, %s, %s, %s)"
                cursor.execute(sql, (generated_user_id, display_name, email, random_password_hash))
            conn.commit()

            cursor.execute("SELECT * FROM users WHERE user_id = %s", (generated_user_id,))
            user = cursor.fetchone()
        else:
            # Link google_id if column exists and is empty
            try:
                if not user.get("google_id") and google_id:
                    cursor.execute(
                        "UPDATE users SET google_id = %s WHERE id = %s",
                        (google_id, user["id"]),
                    )
                    conn.commit()
            except Exception:
                pass

        jwt_token = _issue_user_jwt(user)
        return {
            "status": "success",
            "message": "Google login successful",
            "token": jwt_token,
            "user_id": user["user_id"],
            "username": user["username"],
        }, 200

    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()



def send_password_reset_otp_controller(data):
    email = (data.get("email") or data.get("identifier") or "").strip().lower()
    if not email:
        return {"status": "error", "message": "Email address is required."}, 400

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id, user_id, username, email FROM users WHERE LOWER(email) = %s", (email,))
        user = cursor.fetchone()

        if not user:
            return {"status": "error", "message": "No account found with this email address."}, 404

        otp_code = f"{random.randint(100000, 999999)}"
        _PASSWORD_RESET_OTPS[email] = {
            "otp": otp_code,
            "user_id": user["user_id"],
            "email": user["email"],
            "expires_at": time.time() + OTP_EXPIRY_SECONDS,
            "attempts": 0,
        }

        send_password_reset_otp_email(
            to_email=user["email"],
            name=user["username"],
            otp_code=otp_code,
        )

        masked_email = _mask_email(user["email"])
        return {
            "status": "success",
            "message": f"A 6-digit verification code has been sent to {masked_email}.",
            "masked_email": masked_email,
            "expires_in_seconds": OTP_EXPIRY_SECONDS,
        }, 200

    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()



def reset_password_controller(data):
    email = (data.get("email") or data.get("identifier") or "").strip().lower()
    otp_input = str(data.get("otp") or "").strip()
    new_password = str(data.get("new_password") or data.get("newPassword") or "")
    confirm_password = data.get("confirm_password") or data.get("confirmPassword")

    if not all([email, otp_input, new_password]):
        return {"status": "error", "message": "Email, OTP, and new password are required."}, 400

    if confirm_password is not None and new_password != str(confirm_password):
        return {"status": "error", "message": "Password and Confirm password do not match."}, 400

    if len(new_password) < 6:
        return {"status": "error", "message": "Password must be at least 6 characters."}, 400

    record = _PASSWORD_RESET_OTPS.get(email)
    if not record:
        return {"status": "error", "message": "Please request an OTP before resetting your password."}, 400

    if time.time() > record["expires_at"]:
        _PASSWORD_RESET_OTPS.pop(email, None)
        return {"status": "error", "message": "OTP has expired. Please request a new one."}, 400

    if record["attempts"] >= 5:
        _PASSWORD_RESET_OTPS.pop(email, None)
        return {"status": "error", "message": "Too many invalid attempts. Please request a new OTP."}, 400

    if record["otp"] != otp_input:
        record["attempts"] += 1
        return {"status": "error", "message": "Invalid OTP. Please check your email and try again."}, 400

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id, username, email FROM users WHERE LOWER(email) = %s", (email,))
        user = cursor.fetchone()
        if not user:
            return {"status": "error", "message": "Account not found."}, 404

        hashed_password = generate_password_hash(new_password)
        cursor.execute("UPDATE users SET password = %s WHERE id = %s", (hashed_password, user["id"]))
        conn.commit()

        _PASSWORD_RESET_OTPS.pop(email, None)
        send_password_changed_email(to_email=user["email"], name=user["username"])

        return {
            "status": "success",
            "message": "Password updated successfully! You can now log in with your new password.",
        }, 200

    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()


def check_email_controller(email):
    email = (email or "").strip().lower()
    if not email:
        return {"status": "error", "available": False, "message": "Email is required."}, 400
    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return {"status": "error", "available": False, "message": "Invalid email format."}, 400

    conn = get_db_connection()
    if conn is None:
        return {"status": "error", "available": False, "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
        exists = cursor.fetchone() is not None
        if exists:
            return {"status": "success", "available": False, "message": "This email is already registered."}, 200
        return {"status": "success", "available": True, "message": "Email is available."}, 200
    except Exception as e:
        return {"status": "error", "available": False, "message": str(e)}, 500
    finally:
        cursor.close()
        conn.close()


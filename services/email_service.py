import os
import smtplib
import ssl
import threading
from datetime import datetime
from email.message import EmailMessage


def _render_email_template(title: str, content_html: str) -> str:
    """Create a responsive HTML email template for DailyDish."""
    year = datetime.now().year
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
</head>
<body style="margin:0;padding:0;background-color:#FFFBF5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#231915;">
  <div style="max-width:560px;margin:32px auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #F3DFCE;box-shadow:0 8px 24px rgba(35,25,21,0.06);">
    <div style="padding:28px 32px 20px;text-align:center;background:#FFF0E5;border-bottom:2px solid #FDBA74;">
      <div style="font-size:26px;font-weight:800;color:#231915;letter-spacing:-0.5px;">
        <span style="color:#E85D04;">Daily</span>Dish
      </div>
      <p style="margin:6px 0 0;font-size:12px;color:#6B5344;font-weight:500;">Everyday ingredients. Everyday magic.</p>
    </div>
    <div style="padding:32px;font-size:15px;line-height:1.6;color:#231915;">
      {content_html}
    </div>
    <div style="padding:20px 32px;text-align:center;font-size:12px;color:#6B5344;background:#FFFBF5;border-top:1px solid #F3DFCE;">
      <p style="margin:0;">&copy; {year} DailyDish. All rights reserved.</p>
    </div>
  </div>
</body>
</html>"""


def _send_email_sync(to_email: str, subject: str, html_body: str, text_body: str) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()

    if not smtp_user or not smtp_password:
        print(f"[EmailService] SMTP_USER or SMTP_PASSWORD not set. Skipping email to {to_email}.")
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"DailyDish <{smtp_from}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context, timeout=20) as server:
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                server.starttls(context=context)
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        print(f"[EmailService] Email sent to {to_email} ({subject})")
        return True
    except Exception as exc:
        print(f"[EmailService] Failed to send email to {to_email}: {exc}")
        return False


def send_email_async(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    threading.Thread(
        target=_send_email_sync,
        args=(to_email, subject, html_body, text_body),
        daemon=True,
    ).start()


def send_password_reset_otp_email(to_email: str, name: str, otp_code: str) -> None:
    display_name = name or "Chef"
    content_html = f"""
      <p style="margin-top:0;">Hi <strong>{display_name}</strong>,</p>
      <p>We received a request to reset your DailyDish password. Use the 6-digit verification code below to set a new password:</p>
      <div style="margin:24px 0;padding:18px;background:#FFF0E5;border-left:4px solid #E85D04;border-radius:10px;text-align:center;">
        <span style="font-size:30px;font-weight:800;letter-spacing:8px;color:#E85D04;">{otp_code}</span>
      </div>
      <p style="font-size:13px;color:#6B5344;">This code expires in <strong>10 minutes</strong>. If you did not request a password reset, you can safely ignore this email.</p>
    """
    html_body = _render_email_template("DailyDish Password Reset OTP", content_html)
    text_body = (
        f"Hi {display_name},\n\n"
        f"Your DailyDish password reset OTP is: {otp_code}\n"
        f"This code expires in 10 minutes.\n"
    )
    send_email_async(to_email, "Your DailyDish Password Reset Code", html_body, text_body)


def send_password_changed_email(to_email: str, name: str) -> None:
    display_name = name or "Chef"
    content_html = f"""
      <p style="margin-top:0;">Hi <strong>{display_name}</strong>,</p>
      <p>Your DailyDish account password has been updated successfully.</p>
      <p style="font-size:13px;color:#6B5344;">If you did not make this change, please contact support immediately.</p>
    """
    html_body = _render_email_template("DailyDish Password Updated", content_html)
    text_body = f"Hi {display_name},\n\nYour DailyDish password has been updated successfully.\n"
    send_email_async(to_email, "DailyDish Password Changed", html_body, text_body)

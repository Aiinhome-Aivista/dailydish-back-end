"""Create an admin account (replaces the removed public /admin/register route).

Usage (run from the backend root, with the same .env as the API):
    python scripts/create_admin.py
"""
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from controller.admin_register_login_controller import admin_register_controller  # noqa: E402


def main() -> int:
    username = input("Admin username: ").strip()
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Password (min 12 chars): ")
    confirm = getpass.getpass("Confirm password: ")

    if len(password) < 12:
        print("Password must be at least 12 characters.")
        return 1

    response, status = admin_register_controller(
        {"username": username, "email": email, "password": password, "confirm_password": confirm}
    )
    print(response.get("message"), f"(HTTP {status})")
    if status == 201:
        print("Admin ID:", response.get("admin_id"))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

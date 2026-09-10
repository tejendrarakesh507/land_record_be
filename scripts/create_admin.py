"""Create the initial admin user. Run: python -m scripts.create_admin"""
import getpass
import os
import sys

from app.core import security
from app.db.session import SessionLocal
from app.models import User

def main() -> int:
    email = (os.getenv("ADMIN_EMAIL") or input("Admin email: ")).strip().lower()
    name = os.getenv("ADMIN_NAME") or "Administrator"
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        password = getpass.getpass("Admin password (min 10 chars): ")
    if len(password) < 10:
        print("Password must be at least 10 characters."); return 1
    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == email).one_or_none():
            print(f"User already exists: {email}"); return 1
        db.add(User(email=email, full_name=name, role="admin",
                    hashed_password=security.hash_password(password)))
        db.commit()
        print(f"Admin ready: {email}")
        return 0
    finally:
        db.close()

if __name__ == "__main__":
    sys.exit(main())

import argparse
from getpass import getpass

from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import User
from app.schemas import RegisterRequest
from app.security import password_hash


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create an admin account; no default admin is created at startup."
    )
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass("Admin password (12–128 characters): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match")
    try:
        payload = RegisterRequest(email=args.email, password=password)
    except ValueError:
        raise SystemExit("Invalid email or password length; account was not created")
    with SessionLocal() as session:
        session.add(
            User(
                email=str(payload.email),
                password_hash=password_hash.hash(password),
                role="admin",
                is_email_verified=True,
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise SystemExit("Email already exists; an existing account was not changed")
    print("Admin account created")


if __name__ == "__main__":
    main()

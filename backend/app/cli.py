"""python -m app.cli create-admin --email you@company.com --name "Your Name"
python -m app.cli seed-demo [--force]"""

import argparse
import sys
from getpass import getpass

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models.load import Load
from app.models.user import User
from app.schemas.auth import Email, Name
from app.security import hash_password, log_audit, password_problem


def create_admin(email: str, name: str) -> None:
    try:
        email = TypeAdapter(Email).validate_python(email)
        name = TypeAdapter(Name).validate_python(name)
    except ValidationError:
        sys.exit("Give a valid --email and a non-empty --name.")

    password = getpass("Password (12+ characters): ")
    if problem := password_problem(password):
        sys.exit(problem)
    if getpass("Repeat password: ") != password:
        sys.exit("Passwords do not match.")

    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            sys.exit(f"A user with email {email} already exists.")
        user = User(
            email=email,
            full_name=name,
            role="admin",
            password_hash=hash_password(password),
            must_change_password=False,  # they just chose it themselves
        )
        db.add(user)
        db.flush()
        log_audit(db, None, "user_created", actor_id=None, entity_id=user.id,
                  details={"email": email, "role": "admin", "via": "cli"})  # fmt: skip
        db.commit()
    print(f"Admin {email} created. Sign in at the web app.")


def seed_demo(force: bool) -> None:
    from app.seed.demo_data import seed

    if settings.app_env not in ("demo", "development"):
        sys.exit("seed-demo only runs when APP_ENV is demo or development.")
    with SessionLocal() as db:
        if db.scalar(select(Load.id).limit(1)) and not force:
            sys.exit("This database already has loads. Use --force to add demo data anyway.")
        passwords = seed(db, force=force)
    print("Demo data created.")
    for email, password in passwords.items():
        print(f"  {email}  password: {password}")
    if passwords:
        print("These passwords are shown once. Save them now.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="create an admin user (prompts for password)")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    demo = commands.add_parser("seed-demo", help="add fake demo data (demo/development only)")
    demo.add_argument("--force", action="store_true", help="add data even if loads exist")
    args = parser.parse_args(argv)
    if args.command == "create-admin":
        create_admin(args.email, args.name)
    elif args.command == "seed-demo":
        seed_demo(args.force)


if __name__ == "__main__":
    main()

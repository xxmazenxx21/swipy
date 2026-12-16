"""Create an admin account. Admins cannot sign up through the API.

uv run python -m scripts.create_admin --email admin@example.com --password ...
"""

import argparse
import asyncio
import getpass
import sys

from fastapi import HTTPException
from pydantic import ValidationError

from app import models  # noqa: F401  (relationships need every model loaded)
from app.core.database import SessionLocal, engine
from app.modules.users import service as users_service
from app.modules.users.models import Role
from app.modules.users.schemas import UserCreate


async def create_admin(data: UserCreate) -> None:
    try:
        async with SessionLocal() as db:
            user = await users_service.create_user(db, data, role=Role.ADMIN)
            await db.commit()
            print(f"Admin created: {user.email} ({user.id})")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an admin account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", help="prompted for if omitted (keeps it out of history)")
    parser.add_argument("--name", default="Admin")
    parser.add_argument("--phone", help="optional Egyptian mobile number")
    args = parser.parse_args()

    try:
        data = UserCreate(
            email=args.email,
            password=args.password or getpass.getpass("Password: "),
            name=args.name,
            phone=args.phone,
        )
        asyncio.run(create_admin(data))
    except ValidationError as exc:
        sys.exit("\n".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors()))
    except HTTPException as exc:
        sys.exit(exc.detail)


if __name__ == "__main__":
    main()

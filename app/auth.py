
import os
from dotenv import load_dotenv

load_dotenv()

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError

security = HTTPBearer()

JWT_SECRET = os.getenv("JWT_SECRET_KEY", "tomato-live-dev-secret")
JWT_ALGORITHM = "HS256"


def get_current_actor(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    token = credentials.credentials

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )

        actor_id = payload.get("sub")
        role = payload.get("role")

        if not actor_id or not role:
            raise HTTPException(
                status_code=401,
                detail="Invalid token"
            )

        return {
            "id": int(actor_id),
            "role": role
        }

    except (JWTError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )


def require_roles(*allowed_roles):
    def role_checker(
        actor=Depends(get_current_actor)
    ):
        if actor["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission"
            )

        return actor

    return role_checker

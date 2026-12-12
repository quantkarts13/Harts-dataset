"""Role-based access control (RBAC) and strict tenant isolation dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.security import decode_access_token
from ..db.session import get_db
from ..models.entities import Membership, Organization, User


ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "org:read",
        "org:write",
        "team:manage",
        "billing:manage",
        "campaign:read",
        "campaign:write",
        "campaign:delete",
        "agent:run",
        "agent:approve",
        "creative:upload",
        "report:export",
        "integration:manage",
    },
    "admin": {
        "org:read",
        "org:write",
        "team:manage",
        "billing:manage",
        "campaign:read",
        "campaign:write",
        "campaign:delete",
        "agent:run",
        "agent:approve",
        "creative:upload",
        "report:export",
        "integration:manage",
    },
    "manager": {
        "org:read",
        "campaign:read",
        "campaign:write",
        "agent:run",
        "agent:approve",
        "creative:upload",
        "report:export",
    },
    "analyst": {
        "org:read",
        "campaign:read",
        "agent:run",
        "creative:upload",
        "report:export",
    },
    "viewer": {
        "org:read",
        "campaign:read",
        "report:export",
    },
}

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    user: User
    organization: Organization
    membership: Membership
    role: str

    def has_permission(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, set())


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    x_org_id: str | None = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
) -> AuthContext:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.") from exc

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")

    # Never trust client org_id blindly: verify active membership in DB
    requested_org_id = x_org_id or payload.get("org_id")
    query = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.status == "active",
    )
    if requested_org_id:
        membership = query.filter(Membership.organization_id == requested_org_id).first()
    else:
        membership = query.order_by(Membership.created_at.asc()).first()

    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have active access to the requested organization.",
        )

    org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    return AuthContext(
        user=user,
        organization=org,
        membership=membership,
        role=membership.role,
    )


def require_permission(permission: str) -> Callable[[AuthContext], AuthContext]:
    def _checker(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if not ctx.has_permission(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{ctx.role}' lacks required permission '{permission}'.",
            )
        return ctx

    return _checker


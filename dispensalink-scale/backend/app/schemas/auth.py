"""Pydantic schemas for auth API."""
from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(BaseModel):
    refresh_token: str


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    role: str = "dispensary_assistant"
    facility_id: str | None = None


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    facility_id: str | None
    model_config = {"from_attributes": True}

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=20, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def senha_com_letras_e_numeros(cls, valor: str) -> str:
        if not (re.search(r"[A-Za-z]", valor) and re.search(r"\d", valor)):
            raise ValueError("A senha precisa ter letras e números.")
        return valor


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    username: str
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_name: str
    category: str
    stored_path: str
    size: int
    file_hash: str | None = None
    tags: str = ""
    status: str
    created_at: datetime


class FileRename(BaseModel):
    original_name: str = Field(min_length=1, max_length=255)


class FileTagsUpdate(BaseModel):
    tags: str = Field(default="", max_length=255)


class TagRuleCreate(BaseModel):
    keyword: str = Field(min_length=1, max_length=60)
    tag: str = Field(min_length=1, max_length=40)


class TagRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    keyword: str
    tag: str
    created_at: datetime


class ShareLinkCreate(BaseModel):
    expires_in_hours: int = Field(default=24, ge=1, le=720)
    max_downloads: int | None = Field(default=None, ge=1, le=100)


class ShareLinkOut(BaseModel):
    id: int
    token: str
    url: str
    expires_at: datetime
    max_downloads: int | None = None
    download_count: int
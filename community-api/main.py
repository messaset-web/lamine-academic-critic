"""Isolated backend foundation for the literary community API."""
from __future__ import annotations
import os
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Generator
from urllib.parse import urlsplit
import jwt
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, EmailStr, Field, field_validator
from pwdlib import PasswordHash
from sqlalchemy import text as sql_text, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, case, create_engine, select, func, or_, and_, delete, update
from sqlalchemy.sql.elements import Grouping
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.pool import StaticPool
from account_token_lifecycle import issue_account_token, consume_account_token
from mail_delivery import configured_mail_sender, MailConfigurationError

DATABASE_URL=os.environ.get("DATABASE_URL","")
JWT_SECRET=os.environ.get("COMMUNITY_JWT_SECRET","")
if not DATABASE_URL or not JWT_SECRET:
    engine=None; SessionLocal=None
else:
    if DATABASE_URL.startswith("postgres://"): DATABASE_URL=DATABASE_URL.replace("postgres://","postgresql+psycopg://",1)
    elif DATABASE_URL.startswith("postgresql://"): DATABASE_URL=DATABASE_URL.replace("postgresql://","postgresql+psycopg://",1)
    engine=create_engine(DATABASE_URL,connect_args={"check_same_thread":False},poolclass=StaticPool) if DATABASE_URL.startswith("sqlite") else create_engine(DATABASE_URL,pool_pre_ping=True,pool_size=3,max_overflow=2)
    SessionLocal=sessionmaker(bind=engine,expire_on_commit=False)
password_hash=PasswordHash.recommended()
# Verify unknown-account login attempts against a dummy hash to reduce timing-based
# account enumeration. This is not a substitute for persistent rate limiting.
DUMMY_PASSWORD_HASH=password_hash.hash("community-dummy-password-never-used")
oauth2=OAuth2PasswordBearer(tokenUrl="/v1/auth/login")
def is_production_environment()->bool:
    """Normalize deployment environment labels before applying production safeguards."""
    return os.getenv("COMMUNITY_ENV","").strip().lower()=="production"

app=FastAPI(title="Literary Community API",version="0.1.0",docs_url=None if is_production_environment() else "/docs",redoc_url=None if is_production_environment() else "/redoc",openapi_url=None if is_production_environment() else "/openapi.json")

API_RATE_WINDOW_MINUTES=15
API_RATE_LIMIT_ALL=int(os.getenv("COMMUNITY_API_RATE_LIMIT_ALL","600"))
API_RATE_LIMIT_WRITES=int(os.getenv("COMMUNITY_API_RATE_LIMIT_WRITES","180"))


def api_rate_limit_keys(remote_host:str,write_request:bool)->list[str]:
    ip_key=hmac.new(JWT_SECRET.encode(),("api-rate-ip:"+remote_host).encode(),hashlib.sha256).hexdigest()
    keys=[hmac.new(JWT_SECRET.encode(),("api-rate:all:"+ip_key).encode(),hashlib.sha256).hexdigest()]
    if write_request:
        keys.append(hmac.new(JWT_SECRET.encode(),("api-rate:write:"+ip_key).encode(),hashlib.sha256).hexdigest())
    return keys


def enforce_api_rate_limit(db:Session,remote_host:str,write_request:bool)->bool:
    """Atomically enforce per-IP rolling windows; return False when the request is over quota."""
    now=datetime.now(timezone.utc)
    keys=api_rate_limit_keys(remote_host,write_request)
    if db.get_bind().dialect.name=="postgresql":
        locks={
            int.from_bytes(hmac.new(JWT_SECRET.encode(),("api-rate-lock:"+key).encode(),hashlib.sha256).digest()[:8],"big",signed=True)
            for key in keys
        }
        for lock_key in sorted(locks):
            db.execute(sql_text("SELECT pg_advisory_xact_lock(:lock_key)"),{"lock_key":lock_key})
    cutoff=now-timedelta(minutes=API_RATE_WINDOW_MINUTES)
    for index,key in enumerate(keys):
        count=db.scalar(select(func.count()).select_from(ApiRateLimit).where(
            ApiRateLimit.bucket_key==key,ApiRateLimit.created_at>=cutoff
        )) or 0
        limit=API_RATE_LIMIT_ALL if index==0 else API_RATE_LIMIT_WRITES
        if count>=limit:
            db.rollback()
            return False
    db.add_all(ApiRateLimit(bucket_key=key,created_at=now) for key in keys)
    db.execute(delete(ApiRateLimit).where(ApiRateLimit.created_at<now-timedelta(days=1)))
    db.commit()
    return True


@app.middleware("http")
async def protect_api_responses_from_caching(request, call_next):
    """Apply persistent API abuse limits and prevent caching of private responses."""
    if request.url.path.startswith("/v1/") and request.method.upper()!="OPTIONS" and SessionLocal is not None and len(JWT_SECRET)>=32:
        remote_host=request.client.host if request.client else "unknown"
        write_request=request.method.upper() in {"POST","PATCH","PUT","DELETE"}
        try:
            with SessionLocal() as rate_db:
                allowed=enforce_api_rate_limit(rate_db,remote_host,write_request)
        except SQLAlchemyError:
            return JSONResponse(status_code=503,content={"detail":"API protection service is unavailable"})
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail":"Too many API requests. Try again later."},
                headers={"Retry-After":str(API_RATE_WINDOW_MINUTES*60)},
            )
    response = await call_next(request)
    if request.url.path.startswith("/v1/"):
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response
def parse_cors_origins(raw:str)->list[str]:
    """Accept explicit browser origins only; never combine wildcard origins with credentials."""
    origins=[item.strip() for item in raw.split(",") if item.strip()]
    for origin in origins:
        parsed=urlsplit(origin)
        try:
            port=parsed.port
        except ValueError as exc:
            raise RuntimeError("COMMUNITY_CORS_ORIGINS must contain valid browser origins with valid ports") from exc
        if (origin=="*" or parsed.scheme not in ("http","https") or not parsed.hostname
            or parsed.path != "" or parsed.query or parsed.fragment
            or parsed.username is not None or parsed.password is not None
            or any(ord(char)<33 or ord(char)==127 for char in origin)
            or (port is not None and not 1 <= port <= 65535)):
            raise RuntimeError("COMMUNITY_CORS_ORIGINS must contain explicit http(s) origins without paths, credentials, query strings, fragments, whitespace, or wildcards")
    return origins

origins=parse_cors_origins(os.getenv("COMMUNITY_CORS_ORIGINS",""))
if origins: app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=["GET","POST","PATCH","DELETE"],allow_headers=["Authorization","Content-Type"])
class Base(DeclarativeBase): pass
class LoginAttempt(Base):
    __tablename__="community_login_attempts"
    __table_args__=(
        Index("ix_community_login_attempts_email_created","email_key","created_at"),
        Index("ix_community_login_attempts_ip_created","ip_key","created_at"),
        Index("ix_community_login_attempts_created_at","created_at"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    email_key:Mapped[str]=mapped_column(String(64),nullable=False)
    ip_key:Mapped[str]=mapped_column(String(64),nullable=False)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),nullable=False)

class ApiRateLimit(Base):
    """Persistent per-IP API request windows; stores only a keyed HMAC, never raw IPs."""
    __tablename__="community_api_rate_limits"
    __table_args__=(
        Index("ix_community_api_rate_limits_bucket_created","bucket_key","created_at"),
        Index("ix_community_api_rate_limits_created","created_at"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    bucket_key:Mapped[str]=mapped_column(String(64),nullable=False)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),nullable=False)

class User(Base):
    __tablename__="community_users"
    __table_args__=(CheckConstraint("profile_visibility IN ('public','followers','friends','private')",name="ck_community_users_profile_visibility"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    email:Mapped[str]=mapped_column(String(320),unique=True,index=True)
    username:Mapped[str]=mapped_column(String(32),unique=True,index=True)
    display_name:Mapped[str]=mapped_column(String(80))
    password_hash:Mapped[str]=mapped_column(String(255))
    bio:Mapped[str]=mapped_column(String(500),default="")
    profile_visibility:Mapped[str]=mapped_column(String(16),default="public")
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    token_version:Mapped[int]=mapped_column(Integer,default=0,nullable=False)
    email_verified:Mapped[bool]=mapped_column(Boolean,default=False,server_default="false",nullable=False)
    deleted_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

class AccountToken(Base):
    """Digest-only, purpose-scoped one-time account token storage."""
    __tablename__="community_account_tokens"
    __table_args__=(
        CheckConstraint("purpose IN ('verify_email','reset_password')",name="ck_community_account_tokens_purpose"),
        Index("ix_community_account_tokens_user_purpose_created","user_id","purpose","created_at"),
        Index("ix_community_account_tokens_expiry","expires_at"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),nullable=False,index=True)
    purpose:Mapped[str]=mapped_column(String(24),nullable=False)
    token_digest:Mapped[str]=mapped_column(String(64),nullable=False,unique=True,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),nullable=False)
    expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),nullable=False)
    consumed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
class AccountTokenRequest(Base):
    """Hashed identifiers for account-token request throttling; never stores raw email/IP."""
    __tablename__="community_account_token_requests"
    __table_args__=(
        Index("ix_community_account_token_requests_email_purpose_created","email_key","purpose","created_at"),
        Index("ix_community_account_token_requests_ip_created","ip_key","created_at"),
        Index("ix_community_account_token_requests_created","created_at"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    email_key:Mapped[str]=mapped_column(String(64),nullable=False)
    ip_key:Mapped[str]=mapped_column(String(64),nullable=False)
    purpose:Mapped[str]=mapped_column(String(24),nullable=False)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),nullable=False)

class Post(Base):
    __tablename__="community_posts"
    __table_args__=(CheckConstraint("category IN ('poetry','criticism','prose','thought','other')",name="ck_community_posts_category"),CheckConstraint("visibility IN ('public','followers','friends','private')",name="ck_community_posts_visibility"),Index("ix_community_posts_created_id","created_at","id"))
    id:Mapped[int]=mapped_column(primary_key=True)
    author_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    title:Mapped[str]=mapped_column(String(180),default="")
    body:Mapped[str]=mapped_column(Text)
    category:Mapped[str]=mapped_column(String(24),default="other")
    visibility:Mapped[str]=mapped_column(String(16),default="public",index=True)
    moderation_hidden:Mapped[bool]=mapped_column(Boolean,default=False,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class Follow(Base):
    __tablename__="community_follows"
    __table_args__=(UniqueConstraint("follower_id","followed_id"),CheckConstraint("follower_id<>followed_id",name="ck_community_follows_not_self"))
    id:Mapped[int]=mapped_column(primary_key=True)
    follower_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    followed_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
class Block(Base):
    __tablename__="community_blocks"
    __table_args__=(UniqueConstraint("blocker_id","blocked_id"),CheckConstraint("blocker_id<>blocked_id",name="ck_community_blocks_not_self"))
    id:Mapped[int]=mapped_column(primary_key=True)
    blocker_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    blocked_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class Comment(Base):
    __tablename__="community_comments"
    __table_args__=(Index("ix_community_comments_post_created_id","post_id","created_at","id"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    post_id:Mapped[int]=mapped_column(ForeignKey("community_posts.id",ondelete="CASCADE"),index=True)
    author_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    body:Mapped[str]=mapped_column(String(1000))
    moderation_hidden:Mapped[bool]=mapped_column(Boolean,default=False,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))
class Reaction(Base):
    __tablename__="community_reactions"
    __table_args__=(UniqueConstraint("post_id","user_id"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    post_id:Mapped[int]=mapped_column(ForeignKey("community_posts.id",ondelete="CASCADE"),index=True)
    user_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
class FriendRequest(Base):
    __tablename__="community_friend_requests"
    __table_args__=(CheckConstraint("sender_id<>recipient_id",name="ck_community_friend_requests_not_self"),CheckConstraint("status IN ('pending','accepted','rejected')",name="ck_community_friend_requests_status"))
    id:Mapped[int]=mapped_column(primary_key=True)
    sender_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    recipient_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    status:Mapped[str]=mapped_column(String(12),default="pending",index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc))

# Only one pending request may exist for an unordered pair. Rejected/accepted
# history remains intact, so a new request can be sent after rejection.
Index(
    "uq_community_friend_requests_pending_pair",
    Grouping(case((FriendRequest.sender_id < FriendRequest.recipient_id, FriendRequest.sender_id), else_=FriendRequest.recipient_id)),
    Grouping(case((FriendRequest.sender_id < FriendRequest.recipient_id, FriendRequest.recipient_id), else_=FriendRequest.sender_id)),
    unique=True,
    sqlite_where=FriendRequest.status == "pending",
    postgresql_where=FriendRequest.status == "pending",
)
class DirectMessage(Base):
    __tablename__="community_messages"
    __table_args__=(
        CheckConstraint("sender_id<>recipient_id",name="ck_community_messages_not_self"),
        Index("ix_community_messages_sender_recipient_created_id","sender_id","recipient_id","created_at","id"),
        Index("ix_community_messages_recipient_sender_created_id","recipient_id","sender_id","created_at","id"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    sender_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    recipient_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    body:Mapped[str]=mapped_column(String(4000))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),index=True)
class Notification(Base):
    __tablename__="community_notifications"
    __table_args__=(
        CheckConstraint("kind IN ('follow','comment','like','friend_request','friend_accept','message')",name="ck_community_notifications_kind"),
        Index("ix_community_notifications_recipient_unread","recipient_id","is_read"),
        Index("ix_community_notifications_related","kind","related_id"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    recipient_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    actor_id:Mapped[int|None]=mapped_column(ForeignKey("community_users.id",ondelete="SET NULL"),nullable=True)
    kind:Mapped[str]=mapped_column(String(24),index=True)
    object_id:Mapped[int|None]=mapped_column(nullable=True)
    related_id:Mapped[int|None]=mapped_column(nullable=True)
    is_read:Mapped[bool]=mapped_column(Boolean,default=False,index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),index=True)
# Match the PostgreSQL schema's descending notification timeline index.
Index(
    "ix_community_notifications_recipient_created",
    Notification.recipient_id,
    Notification.created_at.desc(),
    Notification.id.desc(),
)

class Report(Base):
    __tablename__="community_reports"
    __table_args__=(
        CheckConstraint("target_type IN ('user','post','comment')",name="ck_community_reports_target_type"),
        CheckConstraint("reason IN ('harassment','hate','spam','privacy','impersonation','other')",name="ck_community_reports_reason"),
        CheckConstraint("status IN ('pending','reviewed','dismissed','actioned')",name="ck_community_reports_status"),
        Index("ix_community_reports_status_created_id","status","created_at","id"),
    )
    id:Mapped[int]=mapped_column(primary_key=True)
    reporter_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="CASCADE"),index=True)
    target_type:Mapped[str]=mapped_column(String(12))
    target_id:Mapped[int]=mapped_column(index=True)
    reason:Mapped[str]=mapped_column(String(24))
    details:Mapped[str]=mapped_column(String(1000),default="")
    status:Mapped[str]=mapped_column(String(12),default="pending",index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),index=True)

Index(
    "uq_community_reports_pending_target",
    Report.reporter_id,Report.target_type,Report.target_id,
    unique=True,
    sqlite_where=Report.status=="pending",
    postgresql_where=Report.status=="pending",
)

class ReportAudit(Base):
    __tablename__="community_report_audit"
    __table_args__=(Index("ix_community_report_audit_report_created_id","report_id","created_at","id"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    report_id:Mapped[int]=mapped_column(ForeignKey("community_reports.id",ondelete="CASCADE"),index=True)
    moderator_id:Mapped[int]=mapped_column(ForeignKey("community_users.id",ondelete="RESTRICT"),index=True)
    previous_status:Mapped[str]=mapped_column(String(12))
    new_status:Mapped[str]=mapped_column(String(12))
    note:Mapped[str]=mapped_column(String(1000),default="")
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=lambda:datetime.now(timezone.utc),index=True)

class ReportReviewIn(BaseModel):
    status:str=Field(pattern=r"^(reviewed|dismissed|actioned)$")
    note:str=Field(default="",max_length=1000)

def require_moderator(user:User)->None:
    """Closed by default; IDs must be provisioned by a trusted operator via server env."""
    raw=os.getenv("COMMUNITY_MODERATOR_USER_IDS","")
    allowed={part.strip() for part in raw.split(",") if part.strip().isdigit()}
    if str(user.id) not in allowed:
        raise HTTPException(403,"Moderator access is not configured for this account")

class ReportIn(BaseModel):
    target_type:str=Field(pattern=r"^(user|post|comment)$")
    target_id:int=Field(gt=0)
    reason:str=Field(pattern=r"^(harassment|hate|spam|privacy|impersonation|other)$")
    details:str=Field(default="",max_length=1000)

class RegisterIn(BaseModel):
    email:EmailStr
    username:str=Field(min_length=3,max_length=32,pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name:str=Field(min_length=2,max_length=80)
    password:str=Field(min_length=12,max_length=128)

    @field_validator("display_name")
    @classmethod
    def display_name_must_contain_text(cls,value:str)->str:
        value=value.strip()
        if len(value)<2:
            raise ValueError("Display name must contain at least two non-whitespace characters")
        return value
class OneTimeTokenIn(BaseModel):
    token:str=Field(min_length=20,max_length=512)

class PasswordResetIn(BaseModel):
    token:str=Field(min_length=20,max_length=512)
    new_password:str=Field(min_length=12,max_length=128)

class PasswordResetRequestIn(BaseModel):
    email:EmailStr

class LoginIn(BaseModel):
    email:EmailStr
    password:str=Field(min_length=1,max_length=128)
class PostIn(BaseModel):
    title:str=Field(default="",max_length=180)
    body:str=Field(min_length=1,max_length=20000)
    category:str=Field(default="other",pattern=r"^(poetry|criticism|prose|thought|other)$")
    visibility:str=Field(default="public",pattern=r"^(public|followers|friends|private)$")

    @field_validator("title")
    @classmethod
    def normalize_title(cls,value:str)->str:
        return value.strip()

    @field_validator("body")
    @classmethod
    def post_body_must_contain_text(cls,value:str)->str:
        value=value.strip()
        if not value:
            raise ValueError("Post body cannot be empty")
        return value

class PostUpdateIn(BaseModel):
    title:str|None=Field(default=None,max_length=180)
    body:str|None=Field(default=None,min_length=1,max_length=20000)
    category:str|None=Field(default=None,pattern=r"^(poetry|criticism|prose|thought|other)$")
    visibility:str|None=Field(default=None,pattern=r"^(public|followers|friends|private)$")

    @field_validator("title")
    @classmethod
    def normalize_optional_title(cls,value:str|None)->str|None:
        return value.strip() if value is not None else None

    @field_validator("body")
    @classmethod
    def updated_post_body_must_contain_text(cls,value:str|None)->str|None:
        if value is None:
            return None
        value=value.strip()
        if not value:
            raise ValueError("Post body cannot be empty")
        return value

class CommentIn(BaseModel):
    body:str=Field(min_length=1,max_length=1000)

    @field_validator("body")
    @classmethod
    def comment_body_must_contain_text(cls,value:str)->str:
        value=value.strip()
        if not value:
            raise ValueError("Comment cannot be empty")
        return value
class MessageIn(BaseModel):
    body:str=Field(min_length=1,max_length=4000)

    @field_validator("body")
    @classmethod
    def message_body_must_contain_text(cls,value:str)->str:
        value=value.strip()
        if not value:
            raise ValueError("Message cannot be empty")
        return value
class DeleteAccountIn(BaseModel):
    current_password:str=Field(min_length=1,max_length=128)

class ChangePasswordIn(BaseModel):
    current_password:str=Field(min_length=1,max_length=128)
    new_password:str=Field(min_length=12,max_length=128)

class ProfileUpdateIn(BaseModel):
    display_name:str=Field(min_length=2,max_length=80)
    bio:str=Field(default="",max_length=500)
    profile_visibility:str=Field(default="public",pattern=r"^(public|followers|friends|private)$")

    @field_validator("display_name")
    @classmethod
    def display_name_must_contain_text(cls,value:str)->str:
        value=value.strip()
        if len(value)<2:
            raise ValueError("Display name must contain at least two non-whitespace characters")
        return value
def db_session()->Generator[Session,None,None]:
    if len(JWT_SECRET)<32: raise HTTPException(503,"Authentication secret is not configured safely")
    if SessionLocal is None: raise HTTPException(503,"Backend database is not configured")
    db=SessionLocal()
    try: yield db
    finally: db.close()
def token_for(uid:int,version:int=0)->str:
    if len(JWT_SECRET) < 32: raise HTTPException(503,"Authentication secret must contain at least 32 characters")
    now=datetime.now(timezone.utc)
    return jwt.encode({"sub":str(uid),"ver":version,"iat":now,"exp":now+timedelta(hours=2)},JWT_SECRET,algorithm="HS256")
def account_is_active(user:User|None)->bool:
    """A deleted tombstone is terminally unavailable even if is_active is accidentally true."""
    return bool(user is not None and user.is_active and user.deleted_at is None)

def current_user(token:str=Depends(oauth2),db:Session=Depends(db_session))->User:
    try:
        # Require the complete claim set emitted by token_for. In particular,
        # never treat a token without a version as a current version-0 session.
        claims=jwt.decode(
            token,
            JWT_SECRET,
            algorithms=["HS256"],
            options={"require":["sub","ver","iat","exp"]},
        )
        subject=claims["sub"]
        token_version=claims["ver"]
        issued_at=claims["iat"]
        expires_at=claims["exp"]
        if (
            not isinstance(subject,str)
            or not subject.isascii()
            or not subject.isdecimal()
            or str(int(subject)) != subject
            or not isinstance(token_version,int)
            or isinstance(token_version,bool)
            or token_version < 0
            or not isinstance(issued_at,int)
            or isinstance(issued_at,bool)
            or not isinstance(expires_at,int)
            or isinstance(expires_at,bool)
            or expires_at <= issued_at
            or expires_at - issued_at > 7200
        ):
            raise ValueError("Invalid session claims")
        uid=int(subject)
        if uid <= 0:
            raise ValueError("Invalid user identifier")
    except (jwt.PyJWTError,KeyError,ValueError,TypeError,OverflowError):
        raise HTTPException(401,"Invalid or expired session",headers={"WWW-Authenticate":"Bearer"})
    user=db.get(User,uid)
    if not account_is_active(user): raise HTTPException(401,"Account unavailable")
    if token_version != user.token_version: raise HTTPException(401,"Session has been revoked",headers={"WWW-Authenticate":"Bearer"})
    return user
def notify(db:Session,recipient_id:int,actor_id:int|None,kind:str,object_id:int|None=None,related_id:int|None=None)->None:
    if recipient_id!=actor_id:
        db.add(Notification(recipient_id=recipient_id,actor_id=actor_id,kind=kind,object_id=object_id,related_id=related_id))
def commit_unique_or_conflict(db:Session,detail:str)->None:
    """Convert concurrent duplicate writes into a stable conflict response."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,detail)

def public_user(u:User)->dict:
    if u.deleted_at is not None:
        return {"id":u.id,"username":f"deleted-{u.id}","display_name":"حساب محذوف","bio":"","profile_visibility":"private"}
    return {"id":u.id,"username":u.username,"display_name":u.display_name,"bio":u.bio,"profile_visibility":u.profile_visibility}
def is_blocked(a:int,b:int,db:Session)->bool:
    if a==b: return False
    return db.scalar(select(Block.id).where(((Block.blocker_id==a)&(Block.blocked_id==b))|((Block.blocker_id==b)&(Block.blocked_id==a)))) is not None
def lock_user_pair(db:Session,a:int,b:int)->None:
    """Serialize pair operations and refresh both account states after waiting for row locks."""
    db.scalars(select(User).where(User.id.in_((a,b))).order_by(User.id)
        .with_for_update().execution_options(populate_existing=True)).all()

def lock_user(db:Session,user_id:int)->None:
    """Serialize per-account quota checks and refresh account state after waiting."""
    db.scalar(select(User).where(User.id==user_id).with_for_update()
        .execution_options(populate_existing=True))

def notification_actor_visible(recipient_id:int):
    """Shared visibility predicate for listing and acknowledging notifications."""
    return and_(
        or_(Notification.actor_id.is_(None),select(User.id).where(
            User.id==Notification.actor_id,User.is_active==True,User.deleted_at.is_(None)).exists()),
        or_(Notification.actor_id.is_(None),~select(Block.id).where(
            ((Block.blocker_id==Notification.actor_id)&(Block.blocked_id==recipient_id))|
            ((Block.blocker_id==recipient_id)&(Block.blocked_id==Notification.actor_id))
        ).exists())
    )
def visible(p:Post,u:User,db:Session)->bool:
    author=db.get(User,p.author_id)
    if not account_is_active(author): return False
    if p.moderation_hidden and p.author_id!=u.id: return False
    if p.author_id!=u.id and is_blocked(p.author_id,u.id,db): return False
    if p.visibility=="public" or p.author_id==u.id: return True
    if p.visibility=="followers": return db.scalar(select(Follow.id).where(Follow.follower_id==u.id,Follow.followed_id==p.author_id)) is not None
    if p.visibility=="friends": return are_friends(u.id,p.author_id,db)
    return False
@app.get("/healthz")
def healthz(): return {"status":"ok","service":"literary-community-api","version":"0.1.0"}
@app.get("/readyz")
def readyz(db:Session=Depends(db_session)):
    """Readiness probe: confirm the configured database can execute a trivial query."""
    try:
        db.execute(select(1))
    except SQLAlchemyError:
        raise HTTPException(503,"Backend dependencies are not ready")
    return {"status":"ready","service":"literary-community-api"}
def account_request_keys(email:str,remote_host:str)->tuple[str,str]:
    normalized=email.strip().lower()
    email_key=hmac.new(JWT_SECRET.encode(),("account-email:"+normalized).encode(),hashlib.sha256).hexdigest()
    ip_key=hmac.new(JWT_SECRET.encode(),("account-ip:"+remote_host).encode(),hashlib.sha256).hexdigest()
    return email_key,ip_key

def enforce_account_request_limit(db:Session,email_key:str,ip_key:str,purpose:str)->None:
    now=datetime.now(timezone.utc)
    if db.get_bind().dialect.name=="postgresql":
        lock_keys={
            int.from_bytes(hmac.new(JWT_SECRET.encode(),("account-request-lock:"+key).encode(),hashlib.sha256).digest()[:8],"big",signed=True)
            for key in (email_key,ip_key)
        }
        for lock_key in sorted(lock_keys):
            db.execute(sql_text("SELECT pg_advisory_xact_lock(:lock_key)"),{"lock_key":lock_key})
    cutoff=now-timedelta(minutes=15)
    by_email=db.scalar(select(func.count()).select_from(AccountTokenRequest).where(
        AccountTokenRequest.email_key==email_key,
        AccountTokenRequest.purpose==purpose,
        AccountTokenRequest.created_at>=cutoff,
    )) or 0
    by_ip=db.scalar(select(func.count()).select_from(AccountTokenRequest).where(
        AccountTokenRequest.ip_key==ip_key,
        AccountTokenRequest.created_at>=cutoff,
    )) or 0
    if by_email>=5 or by_ip>=20:
        raise HTTPException(429,"Too many account requests. Try again later.",headers={"Retry-After":"900"})
    db.add(AccountTokenRequest(email_key=email_key,ip_key=ip_key,purpose=purpose,created_at=now))
    db.execute(delete(AccountTokenRequest).where(AccountTokenRequest.created_at<now-timedelta(days=1)))

@app.post("/v1/auth/register",status_code=201)
def register(data:RegisterIn,request:Request,db:Session=Depends(db_session)):
    production=is_production_environment()
    verified_signup=os.getenv("COMMUNITY_ALLOW_VERIFIED_SIGNUP","false").strip().lower()=="true"
    legacy_test_signup=(not production and os.getenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP","false").strip().lower()=="true")
    if production and not verified_signup:
        raise HTTPException(503,"Registration is disabled until email verification is configured")
    if not production and not verified_signup and not legacy_test_signup:
        raise HTTPException(503,"Registration is disabled until email verification is configured")
    sender=None
    if verified_signup:
        try:
            sender=configured_mail_sender()
        except MailConfigurationError:
            raise HTTPException(503,"Account email delivery is not configured")
        if sender is None:
            raise HTTPException(503,"Account email delivery is not enabled")
    email=str(data.email).lower(); username=data.username.lower()
    if username.startswith("deleted-"):
        raise HTTPException(422,"This username prefix is reserved")
    email_key,ip_key=account_request_keys(email,request.client.host if request.client else "unknown")
    if verified_signup:
        enforce_account_request_limit(db,email_key,ip_key,"register")
    if db.scalar(select(User.id).where((User.email==email)|(User.username==username))):
        db.rollback()
        raise HTTPException(409,"Email or username is already registered")
    user=User(email=email,username=username,display_name=data.display_name.strip(),password_hash=password_hash.hash(data.password))
    db.add(user)
    try:
        db.flush()
        if verified_signup:
            raw=issue_account_token(db,user,AccountToken,"verify_email")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Email or username is already registered")
    if verified_signup:
        try:
            sender.send_account_link(user.email,"verify_email",raw)
        except Exception:
            # Remove the unverified account and its token if delivery failed.
            db.delete(user)
            db.commit()
            raise HTTPException(503,"Unable to deliver verification email. Please try again.")
        return {"message":"Account created. Check your email to verify the address before signing in."}
    return {"user":public_user(user),"access_token":token_for(user.id,user.token_version),"token_type":"bearer","expires_in":7200,"notice":"Testing only: email verification and password recovery are not implemented."}

@app.post("/v1/auth/verify-email")
def verify_email(data:OneTimeTokenIn,db:Session=Depends(db_session)):
    user=consume_account_token(db,data.token,AccountToken,User,"verify_email")
    if user is None:
        db.rollback()
        raise HTTPException(400,"Verification link is invalid, expired, or already used")
    db.commit()
    return {"message":"Email verified. You can now sign in."}

@app.post("/v1/auth/verify-email/request",status_code=202)
def request_email_verification(data:PasswordResetRequestIn,request:Request,db:Session=Depends(db_session)):
    email=str(data.email).lower()
    email_key,ip_key=account_request_keys(email,request.client.host if request.client else "unknown")
    enforce_account_request_limit(db,email_key,ip_key,"verify_email")
    # Resolve mail configuration before account lookup to avoid account enumeration.
    try:
        sender=configured_mail_sender()
    except MailConfigurationError:
        db.rollback()
        raise HTTPException(503,"Account email delivery is not configured")
    if sender is None:
        db.rollback()
        raise HTTPException(503,"Account email delivery is not enabled")
    user=db.scalar(select(User).where(User.email==email,User.is_active==True,User.deleted_at.is_(None),User.email_verified==False))
    if user is None:
        db.commit()
        return {"message":"If the account is eligible, a verification link will be sent."}
    raw=issue_account_token(db,user,AccountToken,"verify_email")
    db.commit()
    try:
        sender.send_account_link(user.email,"verify_email",raw)
    except Exception:
        db.execute(delete(AccountToken).where(AccountToken.user_id==user.id,AccountToken.purpose=="verify_email",AccountToken.consumed_at.is_(None)))
        db.commit()
    return {"message":"If the account is eligible, a verification link will be sent."}

@app.post("/v1/auth/password-reset/request",status_code=202)
def request_password_reset(data:PasswordResetRequestIn,request:Request,db:Session=Depends(db_session)):
    email=str(data.email).lower()
    email_key,ip_key=account_request_keys(email,request.client.host if request.client else "unknown")
    enforce_account_request_limit(db,email_key,ip_key,"reset_password")
    # Resolve delivery configuration before looking up the account. Otherwise
    # a configured/unconfigured mail state could produce different responses
    # for known and unknown addresses.
    try:
        sender=configured_mail_sender()
    except MailConfigurationError:
        db.rollback()
        raise HTTPException(503,"Account email delivery is not configured")
    if sender is None:
        db.rollback()
        raise HTTPException(503,"Account email delivery is not enabled")
    user=db.scalar(select(User).where(User.email==email,User.is_active==True,User.deleted_at.is_(None),User.email_verified==True))
    if not user:
        db.commit()
        return {"message":"If the account is eligible, password reset instructions will be sent."}
    raw=issue_account_token(db,user,AccountToken,"reset_password")
    db.commit()
    try:
        sender.send_account_link(user.email,"reset_password",raw)
    except Exception:
        db.execute(delete(AccountToken).where(
            AccountToken.user_id==user.id,
            AccountToken.purpose=="reset_password",
            AccountToken.consumed_at.is_(None),
        ))
        db.commit()
    return {"message":"If the account is eligible, password reset instructions will be sent."}

@app.post("/v1/auth/password-reset/confirm")
def confirm_password_reset(data:PasswordResetIn,db:Session=Depends(db_session)):
    encoded=password_hash.hash(data.new_password)
    user=consume_account_token(
        db,data.token,AccountToken,User,"reset_password",
        new_password_hash=encoded,
    )
    if user is None:
        db.rollback()
        raise HTTPException(400,"Password reset link is invalid, expired, or already used")
    db.commit()
    return {"message":"Password reset. Please sign in with your new password."}

@app.post("/v1/auth/login")
def login(data:LoginIn,request:Request,db:Session=Depends(db_session)):
    # HMAC identifiers so raw email addresses and client IPs are never stored
    # in the persistent abuse-control table.
    normalized_email=str(data.email).lower()
    remote_host=request.client.host if request.client else "unknown"
    email_key=hmac.new(JWT_SECRET.encode(),("email:"+normalized_email).encode(),hashlib.sha256).hexdigest()
    ip_key=hmac.new(JWT_SECRET.encode(),("ip:"+remote_host).encode(),hashlib.sha256).hexdigest()
    now=datetime.now(timezone.utc)
    # Serialize attempts sharing either identifier on PostgreSQL. Acquiring
    # deterministic transaction-scoped advisory locks before counting prevents
    # concurrent requests from all observing the same stale count and crossing
    # the threshold together. SQLite remains a local/test backend, not a
    # multi-worker abuse-control guarantee.
    if db.get_bind().dialect.name=="postgresql":
        lock_keys={
            int.from_bytes(hmac.new(JWT_SECRET.encode(),("login-lock:"+key).encode(),hashlib.sha256).digest()[:8],"big",signed=True)
            for key in (email_key,ip_key)
        }
        for lock_key in sorted(lock_keys):
            db.execute(sql_text("SELECT pg_advisory_xact_lock(:lock_key)"),{"lock_key":lock_key})
    window_start=now-timedelta(minutes=15)
    email_attempts=db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.email_key==email_key,LoginAttempt.created_at>=window_start
    )) or 0
    ip_attempts=db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.ip_key==ip_key,LoginAttempt.created_at>=window_start
    )) or 0
    if email_attempts>=10 or ip_attempts>=30:
        raise HTTPException(429,"Too many login attempts. Try again later.",headers={"Retry-After":"900"})
    user=db.scalar(select(User).where(User.email==normalized_email))
    # Always perform one password-hash verification, even when the account is
    # absent, so the response path does not immediately reveal account existence.
    stored_hash=user.password_hash if user else DUMMY_PASSWORD_HASH
    try:
        password_valid=password_hash.verify(data.password,stored_hash)
    except Exception:
        # A corrupted/unsupported stored hash must not turn login into a 500.
        # Still perform a dummy verification before returning the generic denial.
        password_hash.verify(data.password,DUMMY_PASSWORD_HASH)
        password_valid=False
    allow_unverified_test=(not is_production_environment() and os.getenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP","false").strip().lower()=="true")
    if not account_is_active(user) or not password_valid or (not user.email_verified and not allow_unverified_test):
        db.add(LoginAttempt(email_key=email_key,ip_key=ip_key,created_at=now))
        # Bound table growth while retaining enough history for the 15-minute window.
        db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<now-timedelta(days=1)))
        db.commit()
        raise HTTPException(401,"Incorrect email or password")
    # A successful login clears only this email/IP pair's failed-attempt history.
    db.execute(delete(LoginAttempt).where(
        LoginAttempt.email_key==email_key,LoginAttempt.ip_key==ip_key
    ))
    db.commit()
    return {"user":public_user(user),"access_token":token_for(user.id,user.token_version),"token_type":"bearer","expires_in":7200}
@app.post("/v1/auth/logout",status_code=204)
def logout(db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Revoke every active bearer token for this account; the client must discard its token."""
    user.token_version += 1
    db.commit()
    return Response(status_code=204)
@app.get("/v1/me")
def me(user:User=Depends(current_user)): return public_user(user)
@app.post("/v1/me/password")
def change_my_password(data:ChangePasswordIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Change the authenticated account password and revoke every existing session."""
    locked=db.scalar(select(User).where(User.id==user.id).with_for_update()
        .execution_options(populate_existing=True))
    if not account_is_active(locked):
        raise HTTPException(401,"Account unavailable")
    try:
        valid=password_hash.verify(data.current_password,locked.password_hash)
    except Exception:
        valid=False
    if not valid:
        raise HTTPException(400,"Current password is incorrect")
    if data.current_password==data.new_password:
        raise HTTPException(400,"New password must be different from the current password")
    locked.password_hash=password_hash.hash(data.new_password)
    locked.token_version += 1
    db.commit()
    return {"message":"Password changed. Please sign in again."}
def apply_account_deletion(db:Session,user:User)->None:
    """Anonymize one account and remove its personal activity inside the caller's transaction."""
    uid=user.id
    original_email=user.email.strip().lower()
    post_ids=select(Post.id).where(Post.author_id==uid)
    comment_ids=select(Comment.id).where(Comment.author_id==uid)

    # Remove notifications that disclose the deleted actor, recipient, or deleted content.
    db.execute(delete(Notification).where(or_(
        Notification.recipient_id==uid,
        Notification.actor_id==uid,
        and_(Notification.kind.in_(["like","comment"]),Notification.object_id.in_(post_ids)),
        and_(Notification.kind=="comment",Notification.related_id.in_(comment_ids)),
    )))
    db.execute(delete(Comment).where(Comment.author_id==uid))
    db.execute(delete(Post).where(Post.author_id==uid))
    db.execute(delete(Reaction).where(Reaction.user_id==uid))
    db.execute(delete(Follow).where(or_(Follow.follower_id==uid,Follow.followed_id==uid)))
    db.execute(delete(Block).where(or_(Block.blocker_id==uid,Block.blocked_id==uid)))
    db.execute(delete(FriendRequest).where(or_(
        FriendRequest.sender_id==uid,FriendRequest.recipient_id==uid
    )))
    db.execute(delete(AccountToken).where(AccountToken.user_id==uid))
    # Preserve the other participant's conversation rows while erasing authored text.
    db.execute(update(DirectMessage).where(DirectMessage.sender_id==uid).values(body="[تم حذف محتوى الرسالة]"))

    account_email_key=hmac.new(JWT_SECRET.encode(),("account-email:"+original_email).encode(),hashlib.sha256).hexdigest()
    login_email_key=hmac.new(JWT_SECRET.encode(),("email:"+original_email).encode(),hashlib.sha256).hexdigest()
    db.execute(delete(AccountTokenRequest).where(AccountTokenRequest.email_key==account_email_key))
    db.execute(delete(LoginAttempt).where(LoginAttempt.email_key==login_email_key))

    # Keep the user row as a tombstone so reports and moderator audit foreign keys survive.
    # Older accounts may already occupy the deterministic placeholder before the
    # reserved namespace was introduced; allocate a short random fallback only then.
    placeholder_username=f"deleted-{uid}"
    if placeholder_username==user.username or db.scalar(select(User.id).where(
        User.username==placeholder_username,User.id!=uid
    )) is not None:
        for _ in range(8):
            candidate=f"deleted-{uid}-{secrets.token_hex(2)}"
            if len(candidate)<=32 and db.scalar(select(User.id).where(
                User.username==candidate,User.id!=uid
            )) is None:
                placeholder_username=candidate
                break
        else:
            raise RuntimeError("Unable to allocate a non-identifying tombstone username")

    placeholder_email=f"deleted-{uid}@deleted.invalid"
    if placeholder_email==original_email or db.scalar(select(User.id).where(
        User.email==placeholder_email,User.id!=uid
    )) is not None:
        for _ in range(8):
            candidate=f"deleted-{uid}-{secrets.token_hex(8)}@deleted.invalid"
            if db.scalar(select(User.id).where(
                User.email==candidate,User.id!=uid
            )) is None:
                placeholder_email=candidate
                break
        else:
            raise RuntimeError("Unable to allocate a non-identifying tombstone email")

    user.email=placeholder_email
    user.username=placeholder_username
    user.display_name="حساب محذوف"
    user.bio=""
    user.profile_visibility="private"
    user.password_hash=password_hash.hash(secrets.token_urlsafe(48))
    user.is_active=False
    user.email_verified=False
    user.token_version+=1
    user.deleted_at=datetime.now(timezone.utc)


@app.delete("/v1/me",status_code=204)
def delete_my_account(data:DeleteAccountIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Require password re-authentication and commit the complete tombstone atomically."""
    locked=db.scalar(select(User).where(User.id==user.id).with_for_update()
        .execution_options(populate_existing=True))
    if locked is None:
        raise HTTPException(401,"Account unavailable")
    # Two requests that authenticated before the first commit converge on one result.
    if locked.deleted_at is not None:
        return Response(status_code=204)
    try:
        valid=password_hash.verify(data.current_password,locked.password_hash)
    except Exception:
        valid=False
    if not valid:
        raise HTTPException(400,"Current password is incorrect")
    try:
        apply_account_deletion(db,locked)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(500,"Account deletion could not be completed")
    return Response(status_code=204)


MAX_ACCOUNT_EXPORT_RECORDS=500
MAX_ACCOUNT_EXPORT_TEXT_CHARS=2*1024*1024
MAX_ACCOUNT_EXPORT_BYTES=8*1024*1024


def export_count(db:Session,model,condition)->int:
    return int(db.scalar(select(func.count()).select_from(model).where(condition)) or 0)


def load_export_rows(db:Session,statement,expected_count:int):
    # Read one extra row so inserts racing the preflight count cannot be silently omitted.
    rows=db.scalars(statement.limit(expected_count+1)).all()
    if len(rows)>expected_count:
        raise HTTPException(409,"Account data changed while the export was being prepared. Please retry.")
    return rows


@app.get("/v1/me/export")
def export_my_data(db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Return a complete account export only when it fits explicit resource bounds."""
    uid=user.id
    conditions={
        "posts":(Post,Post.author_id==uid),
        "comments":(Comment,Comment.author_id==uid),
        "reactions":(Reaction,Reaction.user_id==uid),
        "following":(Follow,Follow.follower_id==uid),
        "followers":(Follow,Follow.followed_id==uid),
        "friend_requests":(FriendRequest,or_(FriendRequest.sender_id==uid,FriendRequest.recipient_id==uid)),
        "messages":(DirectMessage,or_(DirectMessage.sender_id==uid,DirectMessage.recipient_id==uid)),
        "notifications":(Notification,Notification.recipient_id==uid),
        "reports":(Report,Report.reporter_id==uid),
        "blocks":(Block,or_(Block.blocker_id==uid,Block.blocked_id==uid)),
    }
    counts={key:export_count(db,model,condition) for key,(model,condition) in conditions.items()}
    total_records=sum(counts.values())
    if total_records>MAX_ACCOUNT_EXPORT_RECORDS:
        raise HTTPException(
            413,
            f"Account export exceeds the {MAX_ACCOUNT_EXPORT_RECORDS}-record limit. Contact support for an assisted export; no records were omitted.",
        )

    # Bound text before ORM materialization/JSON encoding, including legacy rows
    # inserted before API-level field lengths were enforced.
    text_sizes=[
        db.scalar(select(func.coalesce(func.sum(func.length(Post.title)+func.length(Post.body)),0)).where(Post.author_id==uid)),
        db.scalar(select(func.coalesce(func.sum(func.length(Comment.body)),0)).where(Comment.author_id==uid)),
        db.scalar(select(func.coalesce(func.sum(func.length(DirectMessage.body)),0)).where(
            or_(DirectMessage.sender_id==uid,DirectMessage.recipient_id==uid))),
        db.scalar(select(func.coalesce(func.sum(func.length(Report.details)),0)).where(Report.reporter_id==uid)),
    ]
    profile_text_size=sum(len(value or "") for value in (
        user.email,user.username,user.display_name,user.bio
    ))
    total_text_chars=sum(int(value or 0) for value in text_sizes)+profile_text_size
    if total_text_chars>MAX_ACCOUNT_EXPORT_TEXT_CHARS:
        raise HTTPException(
            413,
            f"Account export text exceeds the {MAX_ACCOUNT_EXPORT_TEXT_CHARS}-character safety limit. Contact support for an assisted export; no records were omitted.",
        )

    posts=load_export_rows(db,select(Post).where(Post.author_id==uid).order_by(Post.created_at.asc(),Post.id.asc()),counts["posts"])
    comments=load_export_rows(db,select(Comment).where(Comment.author_id==uid).order_by(Comment.created_at.asc(),Comment.id.asc()),counts["comments"])
    reactions=load_export_rows(db,select(Reaction).where(Reaction.user_id==uid).order_by(Reaction.id.asc()),counts["reactions"])
    follows_out=load_export_rows(db,select(Follow).where(Follow.follower_id==uid).order_by(Follow.id.asc()),counts["following"])
    follows_in=load_export_rows(db,select(Follow).where(Follow.followed_id==uid).order_by(Follow.id.asc()),counts["followers"])
    friendships=load_export_rows(db,select(FriendRequest).where(
        or_(FriendRequest.sender_id==uid,FriendRequest.recipient_id==uid)
    ).order_by(FriendRequest.created_at.asc(),FriendRequest.id.asc()),counts["friend_requests"])
    messages=load_export_rows(db,select(DirectMessage).where(
        or_(DirectMessage.sender_id==uid,DirectMessage.recipient_id==uid)
    ).order_by(DirectMessage.created_at.asc(),DirectMessage.id.asc()),counts["messages"])
    notifications=load_export_rows(db,select(Notification).where(Notification.recipient_id==uid).order_by(
        Notification.created_at.asc(),Notification.id.asc()),counts["notifications"])
    reports=load_export_rows(db,select(Report).where(Report.reporter_id==uid).order_by(
        Report.created_at.asc(),Report.id.asc()),counts["reports"])
    blocks=load_export_rows(db,select(Block).where(
        or_(Block.blocker_id==uid,Block.blocked_id==uid)
    ).order_by(Block.created_at.asc(),Block.id.asc()),counts["blocks"])

    data={
        "format":"literary-community-account-export-v1",
        "exported_at":datetime.now(timezone.utc),
        "profile":{"id":user.id,"email":user.email,"username":user.username,
            "display_name":user.display_name,"bio":user.bio,
            "profile_visibility":user.profile_visibility,"email_verified":user.email_verified,
            "created_at":user.created_at},
        "posts":[{"id":x.id,"title":x.title,"body":x.body,"category":x.category,
            "visibility":x.visibility,"created_at":x.created_at} for x in posts],
        "comments":[{"id":x.id,"post_id":x.post_id,"body":x.body,"created_at":x.created_at} for x in comments],
        "reactions":[{"id":x.id,"post_id":x.post_id} for x in reactions],
        "follows":{"following":[{"user_id":x.followed_id} for x in follows_out],
            "followers":[{"user_id":x.follower_id} for x in follows_in]},
        "friend_requests":[{"id":x.id,"sender_id":x.sender_id,"recipient_id":x.recipient_id,
            "status":x.status,"created_at":x.created_at} for x in friendships],
        "messages":[{"id":x.id,"sender_id":x.sender_id,"recipient_id":x.recipient_id,
            "body":x.body,"created_at":x.created_at} for x in messages],
        "notifications":[{"id":x.id,"actor_id":x.actor_id,"kind":x.kind,
            "object_id":x.object_id,"related_id":x.related_id,"is_read":x.is_read,
            "created_at":x.created_at} for x in notifications],
        "reports_filed":[{"id":x.id,"target_type":x.target_type,"target_id":x.target_id,
            "reason":x.reason,"details":x.details,"status":x.status,"created_at":x.created_at} for x in reports],
        "blocks":[{"blocker_id":x.blocker_id,"blocked_id":x.blocked_id,"created_at":x.created_at} for x in blocks],
        "exclusions":["Moderator-only audit notes and internal security logs are not included.",
            "Messages are shared conversation records and may contain another participant's content."]
    }
    result=JSONResponse(content=jsonable_encoder(data),headers={
        "Cache-Control":"private, no-store, max-age=0",
        "Pragma":"no-cache",
        "X-Content-Type-Options":"nosniff",
    })
    if len(result.body)>MAX_ACCOUNT_EXPORT_BYTES:
        raise HTTPException(
            413,
            f"Account export exceeds the {MAX_ACCOUNT_EXPORT_BYTES//(1024*1024)} MiB response limit. Contact support for an assisted export; no records were omitted.",
        )
    return result

@app.patch("/v1/me")
def update_me(data:ProfileUpdateIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    user.display_name=data.display_name.strip()
    user.bio=data.bio.strip()
    user.profile_visibility=data.profile_visibility
    db.commit()
    return public_user(user)
@app.get("/v1/users/{username}")
def get_profile(username:str,db:Session=Depends(db_session),viewer:User=Depends(current_user)):
    owner=db.scalar(select(User).where(User.username==username.lower(),User.is_active==True,User.deleted_at.is_(None)))
    if not owner or not can_view_profile(owner,viewer,db):
        raise HTTPException(404,"Profile not found")
    return public_user(owner)
@app.post("/v1/posts",status_code=201)
def create_post(data:PostIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    body=data.body.strip()
    if not body: raise HTTPException(422,"Post body cannot be empty")
    p=Post(author_id=user.id,title=data.title.strip(),body=body,category=data.category,visibility=data.visibility)
    db.add(p); db.commit(); db.refresh(p)
    return {"id":p.id,"title":p.title,"body":p.body,"category":p.category,"visibility":p.visibility,"author":public_user(user),"created_at":p.created_at}
@app.patch("/v1/posts/{post_id}")
def update_post(post_id:int,data:PostUpdateIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    post=db.scalar(select(Post).where(Post.id==post_id).with_for_update().execution_options(populate_existing=True))
    if not post: raise HTTPException(404,"Post not found")
    if post.author_id!=user.id: raise HTTPException(403,"Only the author can edit this post")
    changes=data.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(400,"No changes supplied")
    for key,value in changes.items():
        if isinstance(value,str):
            value=value.strip()
            if key=="body" and not value: raise HTTPException(422,"Post body cannot be empty")
        setattr(post,key,value)
    db.commit(); db.refresh(post)
    return {"id":post.id,"title":post.title,"body":post.body,"category":post.category,"visibility":post.visibility,"author":public_user(user),"created_at":post.created_at}
@app.delete("/v1/posts/{post_id}",status_code=204)
def delete_post(post_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    post=db.scalar(select(Post).where(Post.id==post_id).with_for_update().execution_options(populate_existing=True))
    if not post: raise HTTPException(404,"Post not found")
    if post.author_id!=user.id: raise HTTPException(403,"Only the author can delete this post")
    # Both like and comment notifications point to the parent post ID.
    stale_activity=and_(
        Notification.kind.in_(["like","comment"]),
        Notification.object_id==post_id
    )
    db.execute(delete(Notification).where(stale_activity))
    db.delete(post); db.commit()
    return None
@app.get("/v1/feed")
def feed(limit:int=30,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    # Pagination is over visible posts, not raw rows. Otherwise private, blocked,
    # inactive, or moderated posts can consume a page and hide eligible content.
    limit=max(1,min(limit,50)); offset=max(0,min(offset,10000))
    items=[]; visible_seen=0; scan_offset=0; batch_size=100
    while len(items)<limit:
        posts=db.scalars(select(Post).order_by(Post.created_at.desc(),Post.id.desc()).offset(scan_offset).limit(batch_size)).all()
        if not posts: break
        scan_offset+=len(posts)
        for post in posts:
            if not visible(post,user,db): continue
            if visible_seen<offset:
                visible_seen+=1
                continue
            author=db.get(User,post.author_id)
            if author:
                items.append({"id":post.id,"title":post.title,"body":post.body,"category":post.category,"visibility":post.visibility,"author":profile_user_for_viewer(author,user,db),"created_at":post.created_at})
                if len(items)>=limit: break
        if len(posts)<batch_size: break
    return {"items":items,"limit":limit,"offset":offset}
def profile_user_for_viewer(owner:User,viewer:User,db:Session)->dict:
    """Apply one shared profile-visibility decision to every social response payload."""
    if can_view_profile(owner,viewer,db):
        return public_user(owner)
    return {"id":owner.id,"username":owner.username,"display_name":"كاتب خاص",
        "bio":"","profile_visibility":owner.profile_visibility}

def can_view_profile(owner:User,viewer:User,db:Session)->bool:
    if owner.id!=viewer.id and is_blocked(owner.id,viewer.id,db): return False
    if owner.id==viewer.id or owner.profile_visibility=="public": return True
    if owner.profile_visibility=="private": return False
    if owner.profile_visibility=="followers":
        return db.scalar(select(Follow.id).where(Follow.follower_id==viewer.id,Follow.followed_id==owner.id)) is not None
    return are_friends(viewer.id,owner.id,db)

@app.get("/v1/graph/me")
def my_social_graph(limit:int=100,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Return a bounded, privacy-filtered slice of the authenticated user's social graph."""
    limit=max(1,min(limit,100))
    nodes={user.id:public_user(user)}
    edges=[]
    outgoing=db.scalars(select(Follow).where(Follow.follower_id==user.id).order_by(Follow.id.desc()).limit(limit)).all()
    incoming=db.scalars(select(Follow).where(Follow.followed_id==user.id).order_by(Follow.id.desc()).limit(limit)).all()
    accepted=db.scalars(select(FriendRequest).where(FriendRequest.status=="accepted",(
        (FriendRequest.sender_id==user.id)|(FriendRequest.recipient_id==user.id)
    )).order_by(FriendRequest.id.desc()).limit(limit)).all()
    def add_edge(source_id:int,target_id:int,kind:str)->None:
        other_id=target_id if source_id==user.id else source_id
        other=db.get(User,other_id)
        if account_is_active(other) and can_view_profile(other,user,db):
            nodes[other.id]=public_user(other)
            edges.append({"source":source_id,"target":target_id,"type":kind})
    for relation in outgoing: add_edge(user.id,relation.followed_id,"following")
    for relation in incoming: add_edge(relation.follower_id,user.id,"follower")
    for relation in accepted:
        friend_id=relation.recipient_id if relation.sender_id==user.id else relation.sender_id
        add_edge(user.id,friend_id,"friend")
    return {"nodes":list(nodes.values()),"edges":edges,"bounded":True,"limit":limit}

@app.get("/v1/discover/writers")
def discover_writers(limit:int=20,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Suggest visible writers using mutual follows and recent public literary activity."""
    limit=max(1,min(limit,50))
    followed_ids=set(db.scalars(select(Follow.followed_id).where(Follow.follower_id==user.id)).all())
    friend_rows=db.scalars(select(FriendRequest).where(FriendRequest.status=="accepted",(
        (FriendRequest.sender_id==user.id)|(FriendRequest.recipient_id==user.id)
    )).limit(500)).all()
    friend_ids={r.recipient_id if r.sender_id==user.id else r.sender_id for r in friend_rows}
    # Hidden or unavailable accounts must not influence "mutual connection"
    # counts, since those counts are exposed as recommendation metadata.
    viewer_blocks=db.scalars(select(Block).where(
        (Block.blocker_id==user.id)|(Block.blocked_id==user.id)
    )).all()
    hidden_ids={row.blocked_id if row.blocker_id==user.id else row.blocker_id
        for row in viewer_blocks}
    my_followed_ids=set(db.scalars(
        select(Follow.followed_id).join(User,User.id==Follow.followed_id).where(
            Follow.follower_id==user.id,User.is_active==True,User.deleted_at.is_(None)
        )
    ).all())-hidden_ids
    mutual_counts={}
    if my_followed_ids:
        mutual_query=select(Follow.follower_id,func.count(Follow.id)).join(
            User,User.id==Follow.follower_id
        ).where(
            Follow.followed_id.in_(my_followed_ids),Follow.follower_id!=user.id,
            User.is_active==True,User.deleted_at.is_(None)
        )
        if hidden_ids:
            mutual_query=mutual_query.where(Follow.follower_id.not_in(hidden_ids))
        mutual_rows=db.execute(mutual_query.group_by(Follow.follower_id)).all()
        mutual_counts={int(uid):int(count) for uid,count in mutual_rows}
    candidates=db.scalars(select(User).where(User.is_active==True,User.deleted_at.is_(None)).order_by(User.created_at.desc(),User.id.desc()).limit(500)).all()
    candidate_ids=[u.id for u in candidates if u.id!=user.id and u.id not in followed_ids and u.id not in friend_ids]
    public_activity={}
    if candidate_ids:
        activity_rows=db.execute(
            select(Post.author_id,func.count(Post.id))
            .where(Post.author_id.in_(candidate_ids),Post.visibility=="public",
                Post.moderation_hidden==False)
            .group_by(Post.author_id)
        ).all()
        public_activity={int(uid):int(count) for uid,count in activity_rows}
    ranked=[]
    for candidate in candidates:
        if candidate.id not in candidate_ids or not can_view_profile(candidate,user,db):
            continue
        mutual=mutual_counts.get(candidate.id,0)
        activity=public_activity.get(candidate.id,0)
        if mutual==0 and activity==0:
            continue
        score=mutual*2.0+min(activity,5)*0.5
        ranked.append((score,mutual,activity,candidate))
    ranked.sort(key=lambda item:(item[0],item[3].created_at,item[3].id),reverse=True)
    return {"items":[{"user":public_user(candidate),"mutual_connections":mutual,
        "public_posts":activity,"reason":"mutual_connections" if mutual else "public_literary_activity"}
        for _,mutual,activity,candidate in ranked[:limit]],"limit":limit,
        "algorithm":"mutual-connections-public-activity-v1","bounded":True,"candidate_window":500}

@app.get("/v1/feed/recommended")
def recommended_feed(limit:int=30,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Explainable, bounded ranking using relationship strength, engagement, and recency."""
    limit=max(1,min(limit,50))
    candidates=db.scalars(select(Post).order_by(Post.created_at.desc(),Post.id.desc()).limit(200)).all()
    followed_ids=set(db.scalars(select(Follow.followed_id).where(Follow.follower_id==user.id)).all())
    friend_ids=set()
    friendships=db.scalars(select(FriendRequest).where(FriendRequest.status=="accepted",(
        (FriendRequest.sender_id==user.id)|(FriendRequest.recipient_id==user.id)
    )).limit(500)).all()
    for relation in friendships:
        friend_ids.add(relation.recipient_id if relation.sender_id==user.id else relation.sender_id)
    post_ids=[p.id for p in candidates]
    # Blocked or inactive participants must not influence the viewer's ranking
    # through engagement totals that are otherwise hidden from that viewer.
    block_rows=db.scalars(select(Block).where(
        (Block.blocker_id==user.id)|(Block.blocked_id==user.id)
    )).all()
    blocked_ids={row.blocked_id if row.blocker_id==user.id else row.blocker_id
        for row in block_rows}
    like_query=select(Reaction.post_id,func.count(Reaction.id)).join(
        User,User.id==Reaction.user_id
    ).where(Reaction.post_id.in_(post_ids),User.is_active==True,User.deleted_at.is_(None))
    comment_query=select(Comment.post_id,func.count(Comment.id)).join(
        User,User.id==Comment.author_id
    ).where(Comment.post_id.in_(post_ids),Comment.moderation_hidden==False,
        User.is_active==True,User.deleted_at.is_(None))
    if blocked_ids:
        like_query=like_query.where(Reaction.user_id.not_in(blocked_ids))
        comment_query=comment_query.where(Comment.author_id.not_in(blocked_ids))
    like_counts=dict(db.execute(like_query.group_by(Reaction.post_id)).all()) if post_ids else {}
    comment_counts=dict(db.execute(comment_query.group_by(Comment.post_id)).all()) if post_ids else {}
    now=datetime.now(timezone.utc)
    ranked=[]
    for post in candidates:
        if not visible(post,user,db): continue
        author=db.get(User,post.author_id)
        if not account_is_active(author): continue
        created=post.created_at
        if created.tzinfo is None: created=created.replace(tzinfo=timezone.utc)
        age_hours=max(0.0,(now-created).total_seconds()/3600)
        relationship=6.0 if post.author_id in friend_ids else 3.0 if post.author_id in followed_ids else 0.0
        engagement=min(4.0,0.35*like_counts.get(post.id,0)+0.5*comment_counts.get(post.id,0))
        recency=3.0/(1.0+age_hours/24.0)
        score=relationship+engagement+recency
        ranked.append((score,post,author,{"relationship":relationship,"engagement":engagement,"recency":recency}))
    ranked.sort(key=lambda item:(item[0],item[1].created_at,item[1].id),reverse=True)
    items=[]
    for score,post,author,signals in ranked[:limit]:
        items.append({"id":post.id,"title":post.title,"body":post.body,"category":post.category,
            "visibility":post.visibility,"author":profile_user_for_viewer(author,user,db),"created_at":post.created_at,
            "ranking":{"score":round(score,4),"signals":signals}})
    return {"items":items,"limit":limit,"candidate_window":200,"algorithm":"relationship-engagement-recency-v1"}

@app.get("/v1/notifications")
def list_notifications(limit:int=30,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    limit=max(1,min(limit,100)); offset=max(0,min(offset,10000))
    actor_is_visible=notification_actor_visible(user.id)
    rows=db.scalars(select(Notification).where(Notification.recipient_id==user.id,actor_is_visible).order_by(Notification.created_at.desc(),Notification.id.desc()).offset(offset).limit(limit)).all()
    items=[]
    for n in rows:
        actor=db.get(User,n.actor_id) if n.actor_id is not None else None
        items.append({"id":n.id,"kind":n.kind,"object_id":n.object_id,"related_id":n.related_id,"is_read":n.is_read,"actor":profile_user_for_viewer(actor,user,db) if actor else None,"created_at":n.created_at})
    unread=db.scalar(select(Notification.id).where(Notification.recipient_id==user.id,Notification.is_read==False,actor_is_visible).limit(1))
    return {"items":items,"has_unread":unread is not None,"limit":limit,"offset":offset}
@app.post("/v1/notifications/{notification_id}/read",status_code=204)
def mark_notification_read(notification_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    # A notification hidden by a blocked or inactive actor is not actionable.
    actor_is_visible=notification_actor_visible(user.id)
    row=db.scalar(select(Notification).where(
        Notification.id==notification_id,Notification.recipient_id==user.id,actor_is_visible
    ))
    if not row: raise HTTPException(404,"Notification not found")
    if not row.is_read:
        row.is_read=True; db.commit()
    return None
@app.post("/v1/notifications/read-all",status_code=204)
def mark_all_notifications_read(db:Session=Depends(db_session),user:User=Depends(current_user)):
    # Match the visibility rules used by the notification list. Hidden activity
    # remains unread if it becomes visible again after an unblock/reactivation.
    actor_is_visible=notification_actor_visible(user.id)
    rows=db.scalars(select(Notification).where(
        Notification.recipient_id==user.id,Notification.is_read==False,actor_is_visible
    )).all()
    for row in rows: row.is_read=True
    if rows: db.commit()
    return None
@app.post("/v1/reports",status_code=201)
def submit_report(data:ReportIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    """Accept a bounded report while serializing it with target deletion."""
    # User-target reports use the same deterministic pair-lock order as social
    # mutations. Other reports lock the reporter for quota accounting first.
    if data.target_type=="user":
        lock_user_pair(db,user.id,data.target_id)
        if not account_is_active(user):
            raise HTTPException(401,"Inactive account")
    else:
        lock_user(db,user.id)
        if not account_is_active(user):
            raise HTTPException(401,"Inactive account")
    now=datetime.now(timezone.utc)
    recent=db.scalar(select(func.count(Report.id)).where(
        Report.reporter_id==user.id,Report.created_at>=now-timedelta(hours=1)
    )) or 0
    if recent>=10: raise HTTPException(429,"Report limit reached; try again later")
    if data.target_type=="user":
        target=db.scalar(select(User).where(User.id==data.target_id)
            .execution_options(populate_existing=True))
        if not account_is_active(target) or target.id==user.id or is_blocked(user.id,target.id,db):
            raise HTTPException(404,"Report target not found")
    elif data.target_type=="post":
        target=db.scalar(select(Post).where(Post.id==data.target_id)
            .with_for_update().execution_options(populate_existing=True))
        if not target or target.author_id==user.id or not visible(target,user,db):
            raise HTTPException(404,"Report target not found")
    else:
        # Post deletion locks the parent before cascading to comments. Acquire
        # locks in that same order, then refresh the comment after waiting.
        initial=db.get(Comment,data.target_id)
        post_id=initial.post_id if initial else None
        post=db.scalar(select(Post).where(Post.id==post_id)
            .with_for_update().execution_options(populate_existing=True)) if post_id else None
        target=db.scalar(select(Comment).where(Comment.id==data.target_id)
            .with_for_update().execution_options(populate_existing=True))
        author=db.get(User,target.author_id) if target else None
        if (not target or target.post_id!=post_id or not post or target.author_id==user.id
            or not visible(post,user,db) or not account_is_active(author)
            or is_blocked(user.id,author.id,db)
            or (target.moderation_hidden and post.author_id!=user.id)):
            raise HTTPException(404,"Report target not found")
    duplicate=db.scalar(select(Report.id).where(
        Report.reporter_id==user.id,Report.target_type==data.target_type,
        Report.target_id==data.target_id,Report.status=="pending"
    ))
    if duplicate: raise HTTPException(409,"You already submitted a pending report for this item")
    report=Report(reporter_id=user.id,target_type=data.target_type,target_id=data.target_id,
        reason=data.reason,details=data.details.strip())
    db.add(report)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"You already submitted a pending report for this item")
    db.refresh(report)
    return {"id":report.id,"status":report.status,"notice":"Report received and queued for moderator review."}

@app.get("/v1/moderation/reports")
def moderation_reports(status:str|None=None,limit:int=30,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    require_moderator(user)
    if status is not None and status not in {"pending","reviewed","dismissed","actioned"}:
        raise HTTPException(422,"Invalid report status")
    limit=max(1,min(limit,100)); offset=max(0,min(offset,10000))
    query=select(Report)
    if status: query=query.where(Report.status==status)
    rows=db.scalars(query.order_by(Report.created_at.desc(),Report.id.desc()).offset(offset).limit(limit)).all()
    # Resolve target existence in three bounded batch queries, not one query per
    # report. Stale reports remain reviewable, but moderators can identify them
    # before attempting an enforcement action.
    target_ids={"user":set(),"post":set(),"comment":set()}
    for report in rows:
        target_ids[report.target_type].add(report.target_id)
    existing_ids={
        "user":set(db.scalars(select(User.id).where(User.id.in_(target_ids["user"]))).all()) if target_ids["user"] else set(),
        "post":set(db.scalars(select(Post.id).where(Post.id.in_(target_ids["post"]))).all()) if target_ids["post"] else set(),
        "comment":set(db.scalars(select(Comment.id).where(Comment.id.in_(target_ids["comment"]))).all()) if target_ids["comment"] else set(),
    }
    return {"items":[{"id":r.id,"reporter":public_user(db.get(User,r.reporter_id)),
        "target_type":r.target_type,"target_id":r.target_id,
        "target_exists":r.target_id in existing_ids[r.target_type],
        "reason":r.reason,"details":r.details,"status":r.status,"created_at":r.created_at} for r in rows],
        "limit":limit,"offset":offset,"status":status}

@app.get("/v1/moderation/reports/{report_id}/audit")
def report_audit(report_id:int,limit:int=50,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    require_moderator(user)
    if not db.get(Report,report_id): raise HTTPException(404,"Report not found")
    limit=max(1,min(limit,100)); offset=max(0,min(offset,10000))
    rows=db.scalars(select(ReportAudit).where(ReportAudit.report_id==report_id)
        .order_by(ReportAudit.created_at.asc(),ReportAudit.id.asc()).offset(offset).limit(limit)).all()
    return {"items":[{"id":a.id,"moderator":public_user(db.get(User,a.moderator_id)),
        "previous_status":a.previous_status,"new_status":a.new_status,"note":a.note,
        "created_at":a.created_at} for a in rows],"limit":limit,"offset":offset}

@app.patch("/v1/moderation/reports/{report_id}")
def review_report(report_id:int,data:ReportReviewIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    require_moderator(user)
    report=db.scalar(select(Report).where(Report.id==report_id).with_for_update())
    if not report: raise HTTPException(404,"Report not found")
    if report.status!="pending": raise HTTPException(409,"Report has already been reviewed")
    if data.status=="actioned":
        if report.target_type=="user":
            target=db.scalar(select(User).where(User.id==report.target_id)
                .with_for_update().execution_options(populate_existing=True))
            if not target: raise HTTPException(409,"Reported account no longer exists")
            if target.id==user.id: raise HTTPException(409,"A moderator cannot action their own account through a report")
            target.is_active=False
            # Revoke sessions permanently, even if an operator later reactivates the account.
            # Also invalidate outstanding email verification and password-reset tokens.
            target.token_version += 1
            db.execute(delete(AccountToken).where(AccountToken.user_id==target.id))
            # A suspended account must not leave pending invitations dormant
            # until a possible later reactivation. The target user row is
            # already locked, which serializes this with pair-locked request
            # creation and acceptance.
            pending_requests=db.scalars(select(FriendRequest).where(
                FriendRequest.status=="pending",
                or_(FriendRequest.sender_id==target.id,
                    FriendRequest.recipient_id==target.id)
            ).with_for_update()).all()
            for request in pending_requests:
                request.status="rejected"
        elif report.target_type=="post":
            target=db.scalar(select(Post).where(Post.id==report.target_id)
                .with_for_update().execution_options(populate_existing=True))
            if not target: raise HTTPException(409,"Reported post no longer exists")
            target.moderation_hidden=True
        else:
            target=db.scalar(select(Comment).where(Comment.id==report.target_id)
                .with_for_update().execution_options(populate_existing=True))
            if not target: raise HTTPException(409,"Reported comment no longer exists")
            target.moderation_hidden=True
    previous=report.status
    report.status=data.status
    db.add(ReportAudit(report_id=report.id,moderator_id=user.id,previous_status=previous,
        new_status=data.status,note=data.note.strip()))
    db.commit(); db.refresh(report)
    return {"id":report.id,"status":report.status,"enforcement_applied":data.status=="actioned"}

@app.post("/v1/users/{target_id}/block",status_code=204)
def block_user(target_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    if target_id==user.id: raise HTTPException(400,"You cannot block yourself")
    target=db.get(User,target_id)
    if not account_is_active(target): raise HTTPException(404,"User not found")
    lock_user_pair(db,user.id,target_id)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    if not account_is_active(target): raise HTTPException(404,"User not found")
    if not db.scalar(select(Block.id).where(Block.blocker_id==user.id,Block.blocked_id==target_id)):
        db.add(Block(blocker_id=user.id,blocked_id=target_id))
        for relation in db.scalars(select(Follow).where(((Follow.follower_id==user.id)&(Follow.followed_id==target_id))|((Follow.follower_id==target_id)&(Follow.followed_id==user.id)))).all(): db.delete(relation)
        for request in db.scalars(select(FriendRequest).where(FriendRequest.status=="pending",(((FriendRequest.sender_id==user.id)&(FriendRequest.recipient_id==target_id))|((FriendRequest.sender_id==target_id)&(FriendRequest.recipient_id==user.id)))).with_for_update()).all(): request.status="rejected"
        for request in db.scalars(select(FriendRequest).where(FriendRequest.status=="accepted",(((FriendRequest.sender_id==user.id)&(FriendRequest.recipient_id==target_id))|((FriendRequest.sender_id==target_id)&(FriendRequest.recipient_id==user.id)))).with_for_update()).all(): request.status="rejected"
        db.commit()
    return None
@app.delete("/v1/users/{target_id}/block",status_code=204)
def unblock_user(target_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    # Serialize unblock with follow, friend-request, messaging, and block
    # mutations so a concurrent operation cannot observe a half-updated pair.
    lock_user_pair(db,user.id,target_id)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    row=db.scalar(select(Block).where(Block.blocker_id==user.id,Block.blocked_id==target_id))
    if row: db.delete(row); db.commit()
    return None
@app.get("/v1/me/blocks")
def list_blocked_users(db:Session=Depends(db_session),user:User=Depends(current_user)):
    rows=db.scalars(select(Block).where(Block.blocker_id==user.id).order_by(Block.created_at.desc()).limit(200)).all()
    return {"items":[profile_user_for_viewer(target,user,db) for row in rows if (target:=db.get(User,row.blocked_id)) and account_is_active(target)],"limit":200}
@app.post("/v1/users/{target_id}/follow",status_code=204)
def follow(target_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    if target_id==user.id: raise HTTPException(400,"You cannot follow yourself")
    target=db.get(User,target_id)
    if not account_is_active(target): raise HTTPException(404,"User not found")
    lock_user_pair(db,user.id,target_id)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    if not account_is_active(target) or is_blocked(user.id,target_id,db): raise HTTPException(404,"User not found")
    if target.profile_visibility=="private": raise HTTPException(403,"This profile does not accept followers")
    if not db.scalar(select(Follow.id).where(Follow.follower_id==user.id,Follow.followed_id==target_id)):
        db.add(Follow(follower_id=user.id,followed_id=target_id)); notify(db,target_id,user.id,"follow")
        commit_unique_or_conflict(db,"You are already following this writer")
    return None
@app.delete("/v1/users/{target_id}/follow",status_code=204)
def unfollow(target_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    # Match follow/block lock ordering to prevent stale relationship writes.
    lock_user_pair(db,user.id,target_id)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    row=db.scalar(select(Follow).where(Follow.follower_id==user.id,Follow.followed_id==target_id))
    if row: db.delete(row); db.commit()
    return None
@app.get("/v1/posts/{post_id}/comments")
def list_comments(post_id:int,limit:int=30,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    post=db.get(Post,post_id)
    if not post or not visible(post,user,db):
        raise HTTPException(404,"Post not found")
    # Apply visibility before pagination so hidden, inactive, or blocked comments
    # never consume a reader's page slots.
    limit=max(1,min(limit,100)); offset=max(0,min(offset,10000))
    items=[]; visible_seen=0; scan_offset=0; batch_size=100
    while len(items)<limit:
        rows=db.scalars(select(Comment).where(Comment.post_id==post_id)
            .order_by(Comment.created_at.asc(),Comment.id.asc())
            .offset(scan_offset).limit(batch_size)).all()
        if not rows: break
        scan_offset+=len(rows)
        for comment in rows:
            if comment.moderation_hidden and comment.author_id!=user.id and post.author_id!=user.id:
                continue
            author=db.get(User,comment.author_id)
            if not account_is_active(author) or is_blocked(author.id,user.id,db):
                continue
            if visible_seen<offset:
                visible_seen+=1
                continue
            items.append({"id":comment.id,"post_id":post_id,"author":profile_user_for_viewer(author,user,db),"body":comment.body,"created_at":comment.created_at})
            if len(items)>=limit: break
        if len(rows)<batch_size: break
    return {"items":items,"limit":limit,"offset":offset}

@app.post("/v1/posts/{post_id}/comments",status_code=201)
def add_comment(post_id:int,data:CommentIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    p=db.get(Post,post_id)
    if not p or not visible(p,user,db): raise HTTPException(404,"Post not found")
    body=data.body.strip()
    if not body: raise HTTPException(422,"Comment cannot be empty")
    c=Comment(post_id=post_id,author_id=user.id,body=body)
    db.add(c); db.flush()
    notify(db,p.author_id,user.id,"comment",post_id,related_id=c.id)
    db.commit(); db.refresh(c)
    return {"id":c.id,"post_id":post_id,"author":public_user(user),"body":c.body,"created_at":c.created_at}
@app.patch("/v1/comments/{comment_id}")
def update_comment(comment_id:int,data:CommentIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    comment=db.scalar(select(Comment).where(Comment.id==comment_id).with_for_update().execution_options(populate_existing=True))
    if not comment: raise HTTPException(404,"Comment not found")
    if comment.author_id!=user.id: raise HTTPException(403,"Only the comment author can edit it")
    comment.body=data.body.strip()
    if not comment.body: raise HTTPException(422,"Comment cannot be empty")
    db.commit(); db.refresh(comment)
    return {"id":comment.id,"post_id":comment.post_id,"body":comment.body,"author":public_user(user),"created_at":comment.created_at}
@app.delete("/v1/comments/{comment_id}",status_code=204)
def delete_comment(comment_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    comment=db.scalar(select(Comment).where(Comment.id==comment_id).with_for_update().execution_options(populate_existing=True))
    if not comment: raise HTTPException(404,"Comment not found")
    if comment.author_id!=user.id: raise HTTPException(403,"Only the comment author can delete it")
    db.execute(delete(Notification).where(Notification.kind=="comment",Notification.related_id==comment.id))
    db.delete(comment); db.commit()
    return None
@app.post("/v1/posts/{post_id}/like",status_code=204)
def like(post_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    p=db.get(Post,post_id)
    if not p or not visible(p,user,db): raise HTTPException(404,"Post not found")
    if not db.scalar(select(Reaction.id).where(Reaction.post_id==post_id,Reaction.user_id==user.id)):
        db.add(Reaction(post_id=post_id,user_id=user.id)); notify(db,p.author_id,user.id,"like",post_id)
        commit_unique_or_conflict(db,"This post was already liked")
    return None
@app.delete("/v1/posts/{post_id}/like",status_code=204)
def unlike(post_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    post=db.get(Post,post_id)
    if not post or not visible(post,user,db): raise HTTPException(404,"Post not found")
    row=db.scalar(select(Reaction).where(Reaction.post_id==post_id,Reaction.user_id==user.id))
    if row: db.delete(row); db.commit()
    return None

def are_friends(a:int,b:int,db:Session)->bool:
    return db.scalar(select(FriendRequest.id).where(
        FriendRequest.status=="accepted",
        ((FriendRequest.sender_id==a)&(FriendRequest.recipient_id==b)) |
        ((FriendRequest.sender_id==b)&(FriendRequest.recipient_id==a))
    )) is not None
@app.post("/v1/friend-requests/{target_id}",status_code=201)
def send_friend_request(target_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    if target_id==user.id: raise HTTPException(400,"You cannot add yourself")
    target=db.get(User,target_id)
    if not account_is_active(target): raise HTTPException(404,"User not found")
    lock_user_pair(db,user.id,target_id)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    if not account_is_active(target) or is_blocked(user.id,target_id,db): raise HTTPException(404,"User not found")
    if are_friends(user.id,target_id,db): raise HTTPException(409,"Already friends")
    pending=db.scalar(select(FriendRequest).where(FriendRequest.status=="pending",(
        ((FriendRequest.sender_id==user.id)&(FriendRequest.recipient_id==target_id)) |
        ((FriendRequest.sender_id==target_id)&(FriendRequest.recipient_id==user.id))
    )))
    if pending: raise HTTPException(409,"A pending request already exists")
    req=FriendRequest(sender_id=user.id,recipient_id=target_id,status="pending")
    db.add(req)
    try:
        db.flush()
        notify(db,target_id,user.id,"friend_request",req.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"A pending request already exists")
    db.refresh(req)
    return {"id":req.id,"status":req.status,"sender":public_user(user),"recipient":profile_user_for_viewer(target,user,db),"created_at":req.created_at}
@app.get("/v1/friend-requests/incoming")
def incoming_requests(db:Session=Depends(db_session),user:User=Depends(current_user)):
    rows=db.scalars(select(FriendRequest).where(FriendRequest.recipient_id==user.id,FriendRequest.status=="pending").order_by(FriendRequest.created_at.desc()).limit(100)).all()
    return {"items":[{"id":r.id,"sender":profile_user_for_viewer(sender,user,db),"created_at":r.created_at} for r in rows if (sender:=db.get(User,r.sender_id)) and account_is_active(sender) and not is_blocked(user.id,sender.id,db)]}
def lock_pending_friend_request(request_id:int,recipient_id:int,db:Session)->FriendRequest:
    # Acquire the user-pair locks before the request-row lock. Block creation
    # follows this same order, avoiding a User <-> FriendRequest deadlock.
    hint=db.execute(select(FriendRequest.sender_id,FriendRequest.recipient_id).where(
        FriendRequest.id==request_id
    )).one_or_none()
    if not hint or hint.recipient_id!=recipient_id:
        raise HTTPException(404,"Pending request not found")
    lock_user_pair(db,recipient_id,hint.sender_id)
    req=db.scalar(select(FriendRequest).where(FriendRequest.id==request_id)
        .with_for_update().execution_options(populate_existing=True))
    if not req or req.recipient_id!=recipient_id or req.status!="pending":
        raise HTTPException(404,"Pending request not found")
    return req

@app.post("/v1/friend-requests/{request_id}/accept")
def accept_friend_request(request_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    req=lock_pending_friend_request(request_id,user.id,db)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    sender=db.get(User,req.sender_id)
    if not account_is_active(sender) or is_blocked(user.id,req.sender_id,db): raise HTTPException(404,"Pending request not found")
    req.status="accepted"; notify(db,req.sender_id,user.id,"friend_accept",req.id); db.commit()
    return {"id":req.id,"status":req.status}
@app.post("/v1/friend-requests/{request_id}/reject")
def reject_friend_request(request_id:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    req=lock_pending_friend_request(request_id,user.id,db)
    if not account_is_active(user): raise HTTPException(401,"Inactive account")
    sender=db.get(User,req.sender_id)
    if not account_is_active(sender) or is_blocked(user.id,req.sender_id,db): raise HTTPException(404,"Pending request not found")
    req.status="rejected"; db.commit()
    return {"id":req.id,"status":req.status}
@app.get("/v1/messages/threads")
def list_message_threads(db:Session=Depends(db_session),user:User=Depends(current_user)):
    """List active friend conversations and surviving read-only history with deleted peers."""
    conversation=((DirectMessage.sender_id==user.id)|(DirectMessage.recipient_id==user.id))
    peer_expr=case((DirectMessage.sender_id==user.id,DirectMessage.recipient_id),else_=DirectMessage.sender_id)
    history_ids=set(db.scalars(select(peer_expr).where(conversation).group_by(peer_expr)
        .order_by(func.max(DirectMessage.created_at).desc(),peer_expr).limit(100)).all())
    friend_rows=db.execute(select(FriendRequest.sender_id,FriendRequest.recipient_id).where(
        FriendRequest.status=="accepted",
        ((FriendRequest.sender_id==user.id)|(FriendRequest.recipient_id==user.id))
    )).all()
    friend_ids={row.recipient_id if row.sender_id==user.id else row.sender_id for row in friend_rows}
    candidate_ids=history_ids|friend_ids
    items=[]
    for peer_id in sorted(candidate_ids,reverse=True):
        peer=db.get(User,peer_id)
        if peer is None or is_blocked(user.id,peer_id,db):
            continue
        if peer.deleted_at is not None:
            if peer_id not in history_ids:
                continue
            items.append({"peer":public_user(peer),"read_only":True})
        elif account_is_active(peer) and peer_id in friend_ids:
            items.append({"peer":public_user(peer),"read_only":False})
    return {"items":items[:100]}

@app.get("/v1/messages/{peer_id}")
def get_messages(peer_id:int,limit:int=50,offset:int=0,db:Session=Depends(db_session),user:User=Depends(current_user)):
    peer=db.get(User,peer_id)
    if peer_id==user.id or peer is None:
        raise HTTPException(403,"Conversation is unavailable")
    # Serialize history reads with account deletion, block/unblock and friendship mutations.
    lock_user_pair(db,user.id,peer_id)
    if not account_is_active(user):
        raise HTTPException(401,"Account unavailable")
    peer=db.get(User,peer_id, populate_existing=True)
    if peer is None or is_blocked(user.id,peer_id,db):
        raise HTTPException(403,"Conversation is unavailable")
    conversation=((DirectMessage.sender_id==user.id)&(DirectMessage.recipient_id==peer_id)) | ((DirectMessage.sender_id==peer_id)&(DirectMessage.recipient_id==user.id))
    if peer.deleted_at is not None:
        # A tombstone grants read-only access solely to an already existing conversation.
        # No friendship edge or send permission is restored.
        if db.scalar(select(DirectMessage.id).where(conversation).limit(1)) is None:
            raise HTTPException(403,"Conversation history is unavailable")
    elif not account_is_active(peer) or not are_friends(user.id,peer_id,db):
        raise HTTPException(403,"Messaging requires an active accepted friendship and no active block")
    limit=max(1,min(limit,100)); offset=max(0,min(offset,10000))
    rows=db.scalars(select(DirectMessage).where(conversation)
        .order_by(DirectMessage.created_at.desc(),DirectMessage.id.desc()).offset(offset).limit(limit)).all()
    rows=list(reversed(rows))
    return {"items":[{"id":m.id,"sender_id":m.sender_id,"recipient_id":m.recipient_id,
        "body":"[تم حذف محتوى الرسالة]" if (m.sender_id==peer_id and peer.deleted_at is not None) else m.body,
        "created_at":m.created_at} for m in rows],"limit":limit,"offset":offset,"read_only":peer.deleted_at is not None}
@app.post("/v1/messages/{peer_id}",status_code=201)
def send_message(peer_id:int,data:MessageIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    peer=db.get(User,peer_id)
    if peer_id==user.id or not account_is_active(peer): raise HTTPException(403,"Messaging requires an active accepted friendship and no active block")
    lock_user_pair(db,user.id,peer_id)
    if not account_is_active(user) or not account_is_active(peer):
        raise HTTPException(403,"Messaging requires active accounts, an accepted friendship, and no active block")
    if is_blocked(user.id,peer_id,db) or not are_friends(user.id,peer_id,db): raise HTTPException(403,"Messaging requires an active accepted friendship and no active block")
    msg=DirectMessage(sender_id=user.id,recipient_id=peer_id,body=data.body.strip()); db.add(msg); db.flush(); notify(db,peer_id,user.id,"message",msg.id); db.commit(); db.refresh(msg)
    return {"id":msg.id,"sender_id":msg.sender_id,"recipient_id":msg.recipient_id,"body":msg.body,"created_at":msg.created_at}

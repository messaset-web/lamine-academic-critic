import os
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
import sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["DATABASE_URL"]="sqlite://"
os.environ["COMMUNITY_JWT_SECRET"]="test-only-secret-that-is-at-least-32-characters-long"
os.environ["COMMUNITY_ALLOW_UNVERIFIED_SIGNUP"]="true"

from fastapi.testclient import TestClient
import main
from main import Base, engine, app

# The full API suite intentionally exercises hundreds of requests from one test client.
os.environ["COMMUNITY_API_RATE_LIMIT_ALL"]="100000"
os.environ["COMMUNITY_API_RATE_LIMIT_WRITES"]="100000"
main.API_RATE_LIMIT_ALL=100000
main.API_RATE_LIMIT_WRITES=100000

Base.metadata.create_all(bind=engine)
client=TestClient(app)

def register(email, username):
    response=client.post("/v1/auth/register",json={"email":email,"username":username,"display_name":username.title(),"password":"strong-test-password-123"})
    assert response.status_code==201, response.text
    return response.json()["access_token"]


def test_general_api_rate_limit_applies_to_all_api_routes_and_resets(monkeypatch):
    from main import SessionLocal, ApiRateLimit

    monkeypatch.setattr(main,"API_RATE_LIMIT_ALL",2)
    monkeypatch.setattr(main,"API_RATE_LIMIT_WRITES",10)
    monkeypatch.setattr(main,"API_RATE_WINDOW_MINUTES",15)
    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()

    first=client.get("/v1/me")
    second=client.get("/v1/me")
    third=client.get("/v1/me")
    assert first.status_code==401
    assert second.status_code==401
    assert third.status_code==429
    assert third.headers["Retry-After"]=="900"
    assert third.json()=={"detail":"Too many API requests. Try again later."}
    assert client.get("/healthz").status_code==200

    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()




def test_cors_preflight_does_not_consume_general_api_rate_limit(monkeypatch):
    from main import SessionLocal, ApiRateLimit

    monkeypatch.setattr(main,"API_RATE_LIMIT_ALL",1)
    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()

    preflight=client.options("/v1/me",headers={
        "Origin":"https://community.example.test",
        "Access-Control-Request-Method":"GET",
        "Access-Control-Request-Headers":"authorization",
    })
    assert preflight.status_code in {200,405}
    # A preflight request must not consume the single available API request.
    assert client.get("/v1/me").status_code==401
    limited=client.get("/v1/me")
    assert limited.status_code==429

    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()


def test_general_api_rate_limit_persists_only_hmac_ip_identifiers():
    from main import SessionLocal, ApiRateLimit

    remote_host="203.0.113.77"
    keys=main.api_rate_limit_keys(remote_host,True)
    assert len(keys)==2
    assert all(len(key)==64 and all(ch in "0123456789abcdef" for ch in key) for key in keys)
    assert remote_host not in repr(keys)

    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        assert main.enforce_api_rate_limit(db,remote_host,True) is True

    with SessionLocal() as db:
        stored=db.scalars(main.select(ApiRateLimit).where(ApiRateLimit.bucket_key.in_(keys))).all()
        assert len(stored)==2
        assert remote_host not in repr([row.bucket_key for row in stored])
        db.execute(main.delete(ApiRateLimit).where(ApiRateLimit.bucket_key.in_(keys)))
        db.commit()


def test_general_api_write_limit_is_separate_from_read_limit(monkeypatch):
    from main import SessionLocal, ApiRateLimit

    monkeypatch.setattr(main,"API_RATE_LIMIT_ALL",10)
    monkeypatch.setattr(main,"API_RATE_LIMIT_WRITES",1)
    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()

    first=client.post("/v1/auth/logout")
    second=client.post("/v1/auth/logout")
    assert first.status_code==401
    assert second.status_code==429
    assert second.headers["Retry-After"]=="900"

    with SessionLocal() as db:
        db.execute(main.delete(ApiRateLimit))
        db.commit()


def test_notification_related_lookup_index_matches_postgres_schema():
    indexes={index.name:tuple(column.name for column in index.columns)
             for index in main.Notification.__table__.indexes}
    assert indexes["ix_community_notifications_related"]==("kind","related_id")

    schema=(Path(__file__).resolve().parents[1]/"schema.sql").read_text()
    assert ("CREATE INDEX IF NOT EXISTS ix_community_notifications_related\n"
            "  ON community_notifications(kind, related_id);") in schema

    # Existing databases may not have related_id when this script first runs.
    # The migration must add the column before PostgreSQL parses the index DDL.
    add_column = "ALTER TABLE community_notifications ADD COLUMN IF NOT EXISTS related_id BIGINT;"
    create_index = "CREATE INDEX IF NOT EXISTS ix_community_notifications_related"
    assert add_column in schema
    assert schema.index(add_column) < schema.index(create_index)
    assert schema.count(create_index) == 1


def test_readiness_probe_checks_database_and_health_probe_remains_lightweight():
    health=client.get("/healthz")
    assert health.status_code==200
    assert health.json()["status"]=="ok"

    ready=client.get("/readyz")
    assert ready.status_code==200
    assert ready.json()=={"status":"ready","service":"literary-community-api"}

def test_readiness_probe_returns_503_when_database_query_fails(monkeypatch):
    from sqlalchemy.exc import OperationalError

    def unavailable(self,*args,**kwargs):
        raise OperationalError("SELECT 1",{},RuntimeError("database unavailable"))

    monkeypatch.setattr(main.Session,"execute",unavailable)
    response=client.get("/readyz")
    assert response.status_code==503
    assert response.json()=={"detail":"Backend dependencies are not ready"}

def test_production_environment_detection_is_case_and_whitespace_safe(monkeypatch):
    for value in ("production","Production"," PRODUCTION ","Production  "):
        monkeypatch.setenv("COMMUNITY_ENV",value)
        assert main.is_production_environment() is True

    for value in ("development","test","staging",""):
        monkeypatch.setenv("COMMUNITY_ENV",value)
        assert main.is_production_environment() is False

def test_registration_stays_closed_for_normalized_production_environment(monkeypatch):
    monkeypatch.setenv("COMMUNITY_ENV"," PRODUCTION ")
    monkeypatch.setenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP","true")
    response=client.post("/v1/auth/register",json={
        "email":"productionblocked@example.com",
        "username":"productionblocked",
        "display_name":"Production Blocked",
        "password":"strong-test-password-123"
    })
    assert response.status_code==503
    assert response.json()=={"detail":"Registration is disabled until email verification is configured"}

def test_registration_rejects_duplicate_email_or_username_with_conflict():
    register("uniqueconflict@example.com","uniqueconflict")
    duplicate_email=client.post("/v1/auth/register",json={
        "email":"uniqueconflict@example.com",
        "username":"anotherusername",
        "display_name":"Another Writer",
        "password":"strong-test-password-123"
    })
    assert duplicate_email.status_code==409

    duplicate_username=client.post("/v1/auth/register",json={
        "email":"anotheremail@example.com",
        "username":"uniqueconflict",
        "display_name":"Another Writer",
        "password":"strong-test-password-123"
    })
    assert duplicate_username.status_code==409

def test_logout_revokes_all_existing_tokens_and_new_login_works():
    token=register("logoutwriter@example.com","logoutwriter")
    headers={"Authorization":f"Bearer {token}"}
    assert client.get("/v1/me",headers=headers).status_code==200

    # A second independently issued session must also be revoked by logout.
    second_login=client.post("/v1/auth/login",json={
        "email":"logoutwriter@example.com",
        "password":"strong-test-password-123"
    })
    assert second_login.status_code==200, second_login.text
    second_headers={"Authorization":f"Bearer {second_login.json()['access_token']}"}
    assert client.get("/v1/me",headers=second_headers).status_code==200

    logged_out=client.post("/v1/auth/logout",headers=headers)
    assert logged_out.status_code==204
    assert client.get("/v1/me",headers=headers).status_code==401
    assert client.get("/v1/me",headers=second_headers).status_code==401

    login=client.post("/v1/auth/login",json={"email":"logoutwriter@example.com","password":"strong-test-password-123"})
    assert login.status_code==200, login.text
    fresh_token=login.json()["access_token"]
    fresh={"Authorization":f"Bearer {fresh_token}"}
    assert client.get("/v1/me",headers=fresh).status_code==200
    assert client.get("/v1/me",headers=headers).status_code==401
    assert client.get("/v1/me",headers=second_headers).status_code==401


def test_password_change_requires_authentication_and_validates_payload():
    unauthenticated=client.post("/v1/me/password",json={
        "current_password":"strong-test-password-123",
        "new_password":"another-strong-password-456"
    })
    assert unauthenticated.status_code==401

    token=register("passwordvalidation@example.com","passwordvalidation")
    headers={"Authorization":f"Bearer {token}"}
    wrong=client.post("/v1/me/password",headers=headers,json={
        "current_password":"incorrect-current-password",
        "new_password":"another-strong-password-456"
    })
    assert wrong.status_code==400
    assert wrong.json()=={"detail":"Current password is incorrect"}

    short=client.post("/v1/me/password",headers=headers,json={
        "current_password":"strong-test-password-123","new_password":"short"
    })
    assert short.status_code==422
    too_long=client.post("/v1/me/password",headers=headers,json={
        "current_password":"strong-test-password-123","new_password":"n"*129
    })
    assert too_long.status_code==422
    same=client.post("/v1/me/password",headers=headers,json={
        "current_password":"strong-test-password-123",
        "new_password":"strong-test-password-123"
    })
    assert same.status_code==400


def test_password_change_updates_hash_and_revokes_every_existing_session():
    token=register("passwordchange@example.com","passwordchange")
    headers={"Authorization":f"Bearer {token}"}
    second_login=client.post("/v1/auth/login",json={
        "email":"passwordchange@example.com",
        "password":"strong-test-password-123"
    })
    assert second_login.status_code==200, second_login.text
    second_headers={"Authorization":f"Bearer {second_login.json()['access_token']}"}
    assert client.get("/v1/me",headers=headers).status_code==200
    assert client.get("/v1/me",headers=second_headers).status_code==200

    changed=client.post("/v1/me/password",headers=headers,json={
        "current_password":"strong-test-password-123",
        "new_password":"brand-new-secure-password-789"
    })
    assert changed.status_code==200, changed.text
    assert changed.json()=={"message":"Password changed. Please sign in again."}
    assert client.get("/v1/me",headers=headers).status_code==401
    assert client.get("/v1/me",headers=second_headers).status_code==401

    old_login=client.post("/v1/auth/login",json={
        "email":"passwordchange@example.com",
        "password":"strong-test-password-123"
    })
    assert old_login.status_code==401
    new_login=client.post("/v1/auth/login",json={
        "email":"passwordchange@example.com",
        "password":"brand-new-secure-password-789"
    })
    assert new_login.status_code==200, new_login.text
    fresh_headers={"Authorization":f"Bearer {new_login.json()['access_token']}"}
    assert client.get("/v1/me",headers=fresh_headers).status_code==200
    assert "password_hash" not in changed.text
    assert "brand-new-secure-password-789" not in changed.text


def test_accounts_posts_visibility_and_follow_flow():
    author_token=register("writer@example.com","writer")
    reader_token=register("reader@example.com","reader")
    author={"Authorization":f"Bearer {author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    created=client.post("/v1/posts",headers=author,json={"title":"قصيدة","body":"نص أدبي","category":"poetry","visibility":"followers"})
    assert created.status_code==201
    post_id=created.json()["id"]
    assert client.get("/v1/feed",headers=reader).json()["items"]==[]

    followed=client.post(f"/v1/users/{created.json()['author']['id']}/follow",headers=reader)
    # A user cannot follow the author id returned for the currently authenticated author.
    assert followed.status_code==204
    feed=client.get("/v1/feed",headers=reader).json()["items"]
    assert len(feed)==1 and feed[0]["id"]==post_id

    comment=client.post(f"/v1/posts/{post_id}/comments",headers=reader,json={"body":"قراءة أولى"})
    assert comment.status_code==201
    assert client.post(f"/v1/posts/{post_id}/like",headers=reader).status_code==204
    assert client.post(f"/v1/posts/{post_id}/like",headers=reader).status_code==204

def test_feed_pagination_counts_only_posts_visible_to_the_reader():
    public_author_token=register("feedpagepublic@example.com","feedpagepublic")
    private_author_token=register("feedpageprivate@example.com","feedpageprivate")
    reader_token=register("feedpagereader@example.com","feedpagereader")
    public_author={"Authorization":f"Bearer {public_author_token}"}
    private_author={"Authorization":f"Bearer {private_author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    first=client.post("/v1/posts",headers=public_author,json={"body":"First visible post","visibility":"public"})
    hidden=client.post("/v1/posts",headers=private_author,json={"body":"Private post must not consume a page","visibility":"private"})
    second=client.post("/v1/posts",headers=public_author,json={"body":"Second visible post","visibility":"public"})
    assert first.status_code==201 and hidden.status_code==201 and second.status_code==201

    page_one=client.get("/v1/feed?limit=1&offset=0",headers=reader)
    page_two=client.get("/v1/feed?limit=1&offset=1",headers=reader)
    assert page_one.status_code==200 and page_two.status_code==200
    assert [item["id"] for item in page_one.json()["items"]]==[second.json()["id"]]
    assert [item["id"] for item in page_two.json()["items"]]==[first.json()["id"]]
    assert hidden.json()["id"] not in [item["id"] for item in page_one.json()["items"]+page_two.json()["items"]]


def test_private_posts_are_not_visible_to_other_accounts():
    author_token=register("private@example.com","privatewriter")
    reader_token=register("guest@example.com","guestwriter")
    response=client.post("/v1/posts",headers={"Authorization":f"Bearer {author_token}"},json={"body":"خاص","visibility":"private"})
    assert response.status_code==201
    feed=client.get("/v1/feed",headers={"Authorization":f"Bearer {reader_token}"}).json()["items"]
    assert all(item["id"]!=response.json()["id"] for item in feed)


def test_friend_request_and_private_messages():
    at=register('alice2@example.com','alice2')
    bt=register('bob2@example.com','bob2')
    ot=register('outsider2@example.com','outsider2')
    ah={'Authorization':f'Bearer {at}'}
    bh={'Authorization':f'Bearer {bt}'}
    oh={'Authorization':f'Bearer {ot}'}
    aid=client.get('/v1/me',headers=ah).json()['id']
    bid=client.get('/v1/me',headers=bh).json()['id']
    req=client.post(f'/v1/friend-requests/{bid}',headers=ah)
    assert req.status_code==201, req.text
    rid=req.json()['id']
    assert client.post(f'/v1/friend-requests/{rid}/accept',headers=oh).status_code==404
    assert client.post(f'/v1/friend-requests/{rid}/accept',headers=bh).status_code==200
    sent=client.post(f'/v1/messages/{bid}',headers=ah,json={'body':'private message test'})
    assert sent.status_code==201, sent.text
    assert client.get(f'/v1/messages/{aid}',headers=bh).json()['items'][0]['body']=='private message test'
    assert client.get(f'/v1/messages/{aid}',headers=oh).status_code==403
    # A terminal accepted request cannot be changed to rejected afterward.
    assert client.post(f'/v1/friend-requests/{rid}/reject',headers=bh).status_code==404


def test_friend_requests_are_unique_per_pair_but_can_be_resent_after_rejection():
    first_token=register("pairfirst@example.com","pairfirst")
    second_token=register("pairsecond@example.com","pairsecond")
    first={"Authorization":f"Bearer {first_token}"}
    second={"Authorization":f"Bearer {second_token}"}
    first_id=client.get("/v1/me",headers=first).json()["id"]
    second_id=client.get("/v1/me",headers=second).json()["id"]

    original=client.post(f"/v1/friend-requests/{second_id}",headers=first)
    assert original.status_code==201, original.text

    # Reverse-direction pending request must conflict, not create a second row.
    reverse=client.post(f"/v1/friend-requests/{first_id}",headers=second)
    assert reverse.status_code==409
    assert reverse.json()["detail"]=="A pending request already exists"

    # Rejection frees the pair for a fresh request without deleting history.
    rejected=client.post(
        f"/v1/friend-requests/{original.json()['id']}/reject",headers=second
    )
    assert rejected.status_code==200
    resent=client.post(f"/v1/friend-requests/{second_id}",headers=first)
    assert resent.status_code==201, resent.text
    assert resent.json()["id"]!=original.json()["id"]


def test_private_message_rejects_whitespace_only_body():
    sender_token=register("emptymsgsender@example.com","emptymsgsender")
    recipient_token=register("emptymsgrecipient@example.com","emptymsgrecipient")
    sender={"Authorization":f"Bearer {sender_token}"}
    recipient={"Authorization":f"Bearer {recipient_token}"}
    recipient_id=client.get("/v1/me",headers=recipient).json()["id"]

    request=client.post(f"/v1/friend-requests/{recipient_id}",headers=sender)
    assert request.status_code==201, request.text
    assert client.post(
        f"/v1/friend-requests/{request.json()['id']}/accept",headers=recipient
    ).status_code==200

    rejected=client.post(f"/v1/messages/{recipient_id}",headers=sender,json={"body":"       "})
    assert rejected.status_code==422
    history=client.get(f"/v1/messages/{recipient_id}",headers=sender)
    assert history.status_code==200
    assert history.json()["items"]==[]

def test_friend_request_payloads_respect_private_profile_fields():
    private_target_token=register("privaterequesttarget@example.com","privaterequesttarget")
    requester_token=register("privaterequester@example.com","privaterequester")
    private_sender_token=register("privaterequestsender@example.com","privaterequestsender")
    private_target={"Authorization":f"Bearer {private_target_token}"}
    requester={"Authorization":f"Bearer {requester_token}"}
    private_sender={"Authorization":f"Bearer {private_sender_token}"}

    assert client.patch("/v1/me",headers=private_target,json={
        "display_name":"Hidden Target Name","bio":"Target secret biography","profile_visibility":"private"
    }).status_code==200
    outgoing=client.post(
        f"/v1/friend-requests/{client.get('/v1/me',headers=private_target).json()['id']}",
        headers=requester
    )
    assert outgoing.status_code==201, outgoing.text
    recipient=outgoing.json()["recipient"]
    assert recipient["id"]==client.get("/v1/me",headers=private_target).json()["id"]
    assert recipient["username"]=="privaterequesttarget"
    assert recipient["display_name"]=="كاتب خاص"
    assert recipient["bio"]==""
    assert recipient["profile_visibility"]=="private"
    assert "Hidden Target Name" not in str(recipient)
    assert "Target secret biography" not in str(recipient)

    assert client.patch("/v1/me",headers=private_sender,json={
        "display_name":"Hidden Sender Name","bio":"Sender secret biography","profile_visibility":"private"
    }).status_code==200
    receiver_id=client.get("/v1/me",headers=requester).json()["id"]
    incoming=client.post(f"/v1/friend-requests/{receiver_id}",headers=private_sender)
    assert incoming.status_code==201, incoming.text
    inbox=client.get("/v1/friend-requests/incoming",headers=requester)
    assert inbox.status_code==200, inbox.text
    item=next(row for row in inbox.json()["items"] if row["id"]==incoming.json()["id"])
    sender=item["sender"]
    assert sender["username"]=="privaterequestsender"
    assert sender["display_name"]=="كاتب خاص"
    assert sender["bio"]==""
    assert sender["profile_visibility"]=="private"
    assert "Hidden Sender Name" not in str(sender)
    assert "Sender secret biography" not in str(sender)


def test_profile_edit_and_visibility_rules():
    owner_token=register("profileowner@example.com","profileowner")
    viewer_token=register("profileviewer@example.com","profileviewer")
    owner={"Authorization":f"Bearer {owner_token}"}
    viewer={"Authorization":f"Bearer {viewer_token}"}
    updated=client.patch("/v1/me",headers=owner,json={"display_name":"Profile Owner","bio":"Writer bio","profile_visibility":"followers"})
    assert updated.status_code==200, updated.text
    assert client.get("/v1/users/profileowner",headers=viewer).status_code==404
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    assert client.post(f"/v1/users/{owner_id}/follow",headers=viewer).status_code==204
    profile=client.get("/v1/users/profileowner",headers=viewer)
    assert profile.status_code==200
    assert profile.json()["bio"]=="Writer bio"
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    viewer_id=client.get("/v1/me",headers=viewer).json()["id"]
    changed=client.patch("/v1/me",headers=owner,json={"display_name":"Profile Owner","bio":"Writer bio","profile_visibility":"friends"})
    assert changed.status_code==200
    assert client.get("/v1/users/profileowner",headers=viewer).status_code==404
    req=client.post(f"/v1/friend-requests/{viewer_id}",headers=owner)
    assert req.status_code==201
    assert client.post(f"/v1/friend-requests/{req.json()['id']}/accept",headers=viewer).status_code==200
    assert client.get("/v1/users/profileowner",headers=viewer).status_code==200
    assert client.post(f"/v1/users/{owner_id}/follow",headers=viewer).status_code==204

def test_friends_only_posts_are_hidden_until_friend_request_is_accepted():
    writer_token=register("friendswriter@example.com","friendswriter")
    reader_token=register("friendsreader@example.com","friendsreader")
    outsider_token=register("friendsoutsider@example.com","friendsoutsider")
    writer={"Authorization":f"Bearer {writer_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}
    writer_id=client.get("/v1/me",headers=writer).json()["id"]
    post=client.post("/v1/posts",headers=writer,json={"body":"friends only","visibility":"friends"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    assert all(item["id"]!=post_id for item in client.get("/v1/feed",headers=reader).json()["items"])
    request=client.post(f"/v1/friend-requests/{writer_id}",headers=reader)
    assert request.status_code==201
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=writer).status_code==200
    assert any(item["id"]==post_id for item in client.get("/v1/feed",headers=reader).json()["items"])
    assert all(item["id"]!=post_id for item in client.get("/v1/feed",headers=outsider).json()["items"])


def test_notifications_are_private_and_can_be_marked_read():
    actor_token=register("notifyactor@example.com","notifyactor")
    owner_token=register("notifyowner@example.com","notifyowner")
    outsider_token=register("notifyoutsider@example.com","notifyoutsider")
    actor={"Authorization":f"Bearer {actor_token}"}
    owner={"Authorization":f"Bearer {owner_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    post=client.post("/v1/posts",headers=owner,json={"body":"notification target","visibility":"public"})
    post_id=post.json()["id"]
    assert client.post(f"/v1/users/{owner_id}/follow",headers=actor).status_code==204
    assert client.post(f"/v1/posts/{post_id}/comments",headers=actor,json={"body":"A comment"}).status_code==201
    assert client.post(f"/v1/posts/{post_id}/like",headers=actor).status_code==204

    inbox=client.get("/v1/notifications",headers=owner)
    assert inbox.status_code==200, inbox.text
    kinds={item["kind"] for item in inbox.json()["items"]}
    assert {"follow","comment","like"}.issubset(kinds)
    assert inbox.json()["has_unread"] is True
    notification_id=inbox.json()["items"][0]["id"]

    # Friend request and accepted-friend message events are delivered to their recipients.
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    req=client.post(f"/v1/friend-requests/{owner_id}",headers=actor)
    assert req.status_code==201
    assert client.post(f"/v1/friend-requests/{req.json()['id']}/accept",headers=owner).status_code==200
    assert client.post(f"/v1/messages/{owner_id}",headers=actor,json={"body":"hello privately"}).status_code==201
    owner_kinds={item["kind"] for item in client.get("/v1/notifications",headers=owner).json()["items"]}
    actor_kinds={item["kind"] for item in client.get("/v1/notifications",headers=actor).json()["items"]}
    assert {"friend_request","message"}.issubset(owner_kinds)
    assert "friend_accept" in actor_kinds

    assert client.get("/v1/notifications",headers=outsider).json()["items"]==[]
    assert client.post(f"/v1/notifications/{notification_id}/read",headers=outsider).status_code==404
    assert client.post("/v1/notifications/read-all",headers=owner).status_code==204
    refreshed=client.get("/v1/notifications",headers=owner)
    assert refreshed.json()["has_unread"] is False
    assert all(item["is_read"] for item in refreshed.json()["items"])



def test_notification_pagination_is_bounded_and_normalized():
    actor_token=register("notifypageactor@example.com","notifypageactor")
    owner_token=register("notifypageowner@example.com","notifypageowner")
    actor={"Authorization":f"Bearer {actor_token}"}
    owner={"Authorization":f"Bearer {owner_token}"}
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    assert client.post(f"/v1/users/{owner_id}/follow",headers=actor).status_code==204

    negative=client.get("/v1/notifications?limit=500&offset=-25",headers=owner)
    assert negative.status_code==200
    assert negative.json()["limit"]==100
    assert negative.json()["offset"]==0
    assert len(negative.json()["items"])>=1
    assert len(negative.json()["items"])<=100

    oversized=client.get("/v1/notifications?limit=1&offset=999999999",headers=owner)
    assert oversized.status_code==200
    assert oversized.json()["limit"]==1
    assert oversized.json()["offset"]==10000
    assert oversized.json()["items"]==[]

def test_writer_discovery_uses_mutual_connections_and_respects_privacy():
    viewer_token=register("discoverviewer@example.com","discoverviewer")
    mutual_token=register("discovermutual@example.com","discovermutual")
    shared_token=register("discovershared@example.com","discovershared")
    active_token=register("discoveractive@example.com","discoveractive")
    private_token=register("discoverprivate@example.com","discoverprivate")
    already_token=register("discoveralready@example.com","discoveralready")
    blocked_mutual_token=register("discoverblocked@example.com","discoverblocked")
    inactive_followed_token=register("discoverinactivefollowed@example.com","discoverinactivefollowed")
    viewer={"Authorization":f"Bearer {viewer_token}"}
    mutual={"Authorization":f"Bearer {mutual_token}"}
    shared={"Authorization":f"Bearer {shared_token}"}
    active={"Authorization":f"Bearer {active_token}"}
    private={"Authorization":f"Bearer {private_token}"}
    already={"Authorization":f"Bearer {already_token}"}
    blocked_mutual={"Authorization":f"Bearer {blocked_mutual_token}"}
    inactive_followed={"Authorization":f"Bearer {inactive_followed_token}"}

    viewer_id=client.get("/v1/me",headers=viewer).json()["id"]
    mutual_id=client.get("/v1/me",headers=mutual).json()["id"]
    shared_id=client.get("/v1/me",headers=shared).json()["id"]
    already_id=client.get("/v1/me",headers=already).json()["id"]
    blocked_mutual_id=client.get("/v1/me",headers=blocked_mutual).json()["id"]
    inactive_followed_id=client.get("/v1/me",headers=inactive_followed).json()["id"]

    # Viewer and suggested writer follow the same literary account.
    assert client.post(f"/v1/users/{shared_id}/follow",headers=viewer).status_code==204
    assert client.post(f"/v1/users/{shared_id}/follow",headers=mutual).status_code==204
    assert client.post(f"/v1/users/{shared_id}/follow",headers=blocked_mutual).status_code==204
    # An inactive followed account must not inflate mutual-connection metadata.
    assert client.post(f"/v1/users/{inactive_followed_id}/follow",headers=viewer).status_code==204
    assert client.post(f"/v1/users/{inactive_followed_id}/follow",headers=mutual).status_code==204
    from main import SessionLocal, User
    with SessionLocal() as db:
        db.get(User,inactive_followed_id).is_active=False
        db.commit()
    assert client.post(f"/v1/users/{blocked_mutual_id}/block",headers=viewer).status_code==204
    assert client.post(f"/v1/users/{already_id}/follow",headers=viewer).status_code==204
    assert client.post("/v1/posts",headers=active,json={"body":"A public literary work","category":"poetry","visibility":"public"}).status_code==201
    assert client.patch("/v1/me",headers=private,json={"display_name":"Hidden Writer","bio":"","profile_visibility":"private"}).status_code==200

    result=client.get("/v1/discover/writers?limit=20",headers=viewer)
    assert result.status_code==200, result.text
    data=result.json()
    suggested={item["user"]["id"]:item for item in data["items"]}
    assert mutual_id in suggested
    assert suggested[mutual_id]["mutual_connections"]==1
    assert already_id not in suggested
    assert viewer_id not in suggested
    assert client.get("/v1/users/discoverprivate",headers=viewer).status_code==404
    assert "discoverprivate" not in {item["user"]["username"] for item in data["items"]}
    assert data["algorithm"]=="mutual-connections-public-activity-v1"
    assert data["bounded"] is True


def test_recommended_feed_prioritizes_relationships_and_respects_visibility():
    viewer_token=register("rankviewer@example.com","rankviewer")
    stranger_token=register("rankstranger@example.com","rankstranger")
    followed_token=register("rankfollowed@example.com","rankfollowed")
    viewer={"Authorization":f"Bearer {viewer_token}"}
    stranger={"Authorization":f"Bearer {stranger_token}"}
    followed={"Authorization":f"Bearer {followed_token}"}
    followed_id=client.get("/v1/me",headers=followed).json()["id"]
    assert client.post(f"/v1/users/{followed_id}/follow",headers=viewer).status_code==204
    assert client.patch("/v1/me",headers=stranger,json={
        "display_name":"Rank Private Writer","bio":"Private ranking biography","profile_visibility":"private"
    }).status_code==200

    stranger_post=client.post("/v1/posts",headers=stranger,json={"title":"Stranger post","body":"A public text","visibility":"public"})
    followed_post=client.post("/v1/posts",headers=followed,json={"title":"Followed post","body":"A public text","visibility":"public"})
    private_post=client.post("/v1/posts",headers=stranger,json={"title":"Private post","body":"Not for viewer","visibility":"private"})
    assert all(r.status_code==201 for r in (stranger_post,followed_post,private_post))
    result=client.get("/v1/feed/recommended?limit=20",headers=viewer)
    assert result.status_code==200, result.text
    data=result.json()
    ids=[item["id"] for item in data["items"]]
    assert followed_post.json()["id"] in ids
    assert stranger_post.json()["id"] in ids
    assert private_post.json()["id"] not in ids
    assert ids.index(followed_post.json()["id"]) < ids.index(stranger_post.json()["id"])
    followed_item=next(item for item in data["items"] if item["id"]==followed_post.json()["id"])
    assert followed_item["ranking"]["signals"]["relationship"]==3.0
    stranger_item=next(item for item in data["items"] if item["id"]==stranger_post.json()["id"])
    assert stranger_item["author"]["display_name"]=="كاتب خاص"
    assert stranger_item["author"]["bio"]==""
    assert "Rank Private Writer" not in str(stranger_item)
    assert "Private ranking biography" not in str(stranger_item)
    assert data["algorithm"]=="relationship-engagement-recency-v1"
    assert data["candidate_window"]==200


def test_discovery_and_recommendation_ignore_moderation_hidden_activity():
    from main import SessionLocal, Post, Comment

    viewer_token=register("hiddenactivityviewer@example.com","hiddenactivityviewer")
    author_token=register("hiddenactivityauthor@example.com","hiddenactivityauthor")
    commenter_token=register("hiddenactivitycommenter@example.com","hiddenactivitycommenter")
    viewer={"Authorization":f"Bearer {viewer_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    commenter={"Authorization":f"Bearer {commenter_token}"}

    hidden_post=client.post("/v1/posts",headers=author,json={
        "body":"A post hidden by moderation","visibility":"public"
    })
    visible_post=client.post("/v1/posts",headers=author,json={
        "body":"A visible post with a hidden comment","visibility":"public"
    })
    assert hidden_post.status_code==201 and visible_post.status_code==201
    comment=client.post(
        f"/v1/posts/{visible_post.json()['id']}/comments",headers=commenter,
        json={"body":"A comment later hidden by moderation"}
    )
    assert comment.status_code==201
    visible_but_blocked_comment=client.post(
        f"/v1/posts/{visible_post.json()['id']}/comments",headers=commenter,
        json={"body":"A comment by a participant blocked by the viewer"}
    )
    assert visible_but_blocked_comment.status_code==201
    commenter_id=client.get("/v1/me",headers=commenter).json()["id"]
    assert client.post(f"/v1/users/{commenter_id}/block",headers=viewer).status_code==204

    with SessionLocal() as db:
        post=db.get(Post,hidden_post.json()["id"])
        post.moderation_hidden=True
        hidden_comment=db.get(Comment,comment.json()["id"])
        hidden_comment.moderation_hidden=True
        db.commit()

    discovery=client.get("/v1/discover/writers",headers=viewer)
    assert discovery.status_code==200, discovery.text
    author_id=client.get("/v1/me",headers=author).json()["id"]
    discovered_author=next(item for item in discovery.json()["items"]
        if item["user"]["id"]==author_id)
    assert discovered_author["public_posts"]==1

    recommended=client.get("/v1/feed/recommended?limit=20",headers=viewer)
    assert recommended.status_code==200, recommended.text
    item=next(item for item in recommended.json()["items"]
        if item["id"]==visible_post.json()["id"])
    assert item["ranking"]["signals"]["engagement"]==0.0


def test_social_graph_returns_relationship_edges_without_private_profile_leaks():
    me_token=register("graphme@example.com","graphme")
    followed_token=register("graphfollowed@example.com","graphfollowed")
    follower_token=register("graphfollower@example.com","graphfollower")
    friend_token=register("graphfriend@example.com","graphfriend")
    hidden_token=register("graphhidden@example.com","graphhidden")
    me={"Authorization":f"Bearer {me_token}"}
    followed={"Authorization":f"Bearer {followed_token}"}
    follower={"Authorization":f"Bearer {follower_token}"}
    friend={"Authorization":f"Bearer {friend_token}"}
    hidden={"Authorization":f"Bearer {hidden_token}"}

    me_id=client.get("/v1/me",headers=me).json()["id"]
    followed_id=client.get("/v1/me",headers=followed).json()["id"]
    follower_id=client.get("/v1/me",headers=follower).json()["id"]
    friend_id=client.get("/v1/me",headers=friend).json()["id"]
    hidden_id=client.get("/v1/me",headers=hidden).json()["id"]

    assert client.post(f"/v1/users/{followed_id}/follow",headers=me).status_code==204
    assert client.post(f"/v1/users/{me_id}/follow",headers=follower).status_code==204
    request=client.post(f"/v1/friend-requests/{friend_id}",headers=me)
    assert request.status_code==201
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=friend).status_code==200
    assert client.patch("/v1/me",headers=hidden,json={"display_name":"Graph Hidden","bio":"","profile_visibility":"private"}).status_code==200
    # A pending or rejected request is not a friendship edge and private profiles are omitted.
    hidden_request=client.post(f"/v1/friend-requests/{hidden_id}",headers=me)
    assert hidden_request.status_code==201

    graph=client.get("/v1/graph/me?limit=50",headers=me)
    assert graph.status_code==200, graph.text
    data=graph.json()
    ids={node["id"] for node in data["nodes"]}
    assert {me_id,followed_id,follower_id,friend_id}.issubset(ids)
    assert hidden_id not in ids
    edge_set={(edge["source"],edge["target"],edge["type"]) for edge in data["edges"]}
    assert (me_id,followed_id,"following") in edge_set
    assert (follower_id,me_id,"follower") in edge_set
    assert (me_id,friend_id,"friend") in edge_set
    assert not any(edge["type"]=="friend" and hidden_id in (edge["source"],edge["target"]) for edge in data["edges"])
    assert data["bounded"] is True


def test_posts_and_comments_reject_whitespace_only_bodies():
    token=register("blankcontentwriter@example.com","blankcontentwriter")
    headers={"Authorization":f"Bearer {token}"}
    blank_post=client.post("/v1/posts",headers=headers,json={"body":"       "})
    assert blank_post.status_code==422
    valid_post=client.post("/v1/posts",headers=headers,json={"body":"A valid literary post"})
    assert valid_post.status_code==201, valid_post.text
    post_id=valid_post.json()["id"]

    blank_comment=client.post(
        f"/v1/posts/{post_id}/comments",headers=headers,json={"body":"       "}
    )
    assert blank_comment.status_code==422
    valid_comment=client.post(
        f"/v1/posts/{post_id}/comments",headers=headers,json={"body":"A valid comment"}
    )
    assert valid_comment.status_code==201, valid_comment.text

    assert client.patch(
        f"/v1/posts/{post_id}",headers=headers,json={"body":"       "}
    ).status_code==422
    assert client.patch(
        f"/v1/comments/{valid_comment.json()['id']}",headers=headers,json={"body":"       "}
    ).status_code==422

def test_post_and_comment_mutations_are_owner_only():
    author_token=register("manageauthor@example.com","manageauthor")
    reader_token=register("managereader@example.com","managereader")
    author={"Authorization":f"Bearer {author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    created=client.post("/v1/posts",headers=author,json={"title":"Before","body":"Original text","category":"poetry","visibility":"public"})
    assert created.status_code==201, created.text
    post_id=created.json()["id"]
    assert client.patch(f"/v1/posts/{post_id}",headers=reader,json={"title":"Hijacked"}).status_code==403
    changed=client.patch(f"/v1/posts/{post_id}",headers=author,json={"title":"After","body":"Revised text"})
    assert changed.status_code==200, changed.text
    assert changed.json()["title"]=="After" and changed.json()["body"]=="Revised text"

    comment=client.post(f"/v1/posts/{post_id}/comments",headers=reader,json={"body":"Reader comment"})
    assert comment.status_code==201, comment.text
    comment_id=comment.json()["id"]
    assert client.patch(f"/v1/comments/{comment_id}",headers=author,json={"body":"Unauthorized edit"}).status_code==403
    edited=client.patch(f"/v1/comments/{comment_id}",headers=reader,json={"body":"Reader edit"})
    assert edited.status_code==200, edited.text
    assert edited.json()["body"]=="Reader edit"
    assert client.delete(f"/v1/comments/{comment_id}",headers=author).status_code==403
    assert client.delete(f"/v1/comments/{comment_id}",headers=reader).status_code==204

    assert client.delete(f"/v1/posts/{post_id}",headers=reader).status_code==403
    assert client.delete(f"/v1/posts/{post_id}",headers=author).status_code==204
    assert all(item["id"]!=post_id for item in client.get("/v1/feed",headers=reader).json()["items"])


def test_blocking_hides_profiles_posts_and_disables_social_interactions():
    owner_token=register("blockowner@example.com","blockowner")
    visitor_token=register("blockvisitor@example.com","blockvisitor")
    owner={"Authorization":f"Bearer {owner_token}"}
    visitor={"Authorization":f"Bearer {visitor_token}"}
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    post=client.post("/v1/posts",headers=owner,json={"body":"Visible until blocked","visibility":"public"})
    assert post.status_code==201
    post_id=post.json()["id"]
    assert client.get("/v1/users/blockowner",headers=visitor).status_code==200
    assert client.post(f"/v1/users/{owner_id}/follow",headers=visitor).status_code==204
    visitor_id=client.get("/v1/me",headers=visitor).json()["id"]
    request=client.post(f"/v1/friend-requests/{owner_id}",headers=visitor)
    assert request.status_code==201
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=owner).status_code==200
    assert client.post(f"/v1/messages/{owner_id}",headers=visitor,json={"body":"before block"}).status_code==201
    pre_block_inbox=client.get("/v1/notifications",headers=owner).json()["items"]
    blocked_actor_notice=next(item for item in pre_block_inbox if item["actor"] and item["actor"]["id"]==visitor_id)
    assert client.post(f"/v1/users/{owner_id}/block",headers=visitor).status_code==204
    assert client.get("/v1/users/blockowner",headers=visitor).status_code==404
    # A stale notification ID must not bypass the new block relationship.
    assert client.post(f"/v1/notifications/{blocked_actor_notice['id']}/read",headers=owner).status_code==404
    assert client.post(f"/v1/friend-requests/{owner_id}",headers=visitor).status_code==404
    assert client.get(f"/v1/messages/{owner_id}",headers=visitor).status_code==403
    owner_inbox=client.get("/v1/notifications",headers=owner).json()["items"]
    assert all(item["actor"] is None or item["actor"]["id"]!=visitor_id for item in owner_inbox)
    feed=client.get("/v1/feed",headers=visitor)
    assert all(item["id"]!=post_id for item in feed.json()["items"])
    assert client.post(f"/v1/users/{owner_id}/follow",headers=visitor).status_code==404
    assert client.get("/v1/me/blocks",headers=visitor).json()["items"][0]["id"]==owner_id
    assert client.delete(f"/v1/users/{owner_id}/block",headers=visitor).status_code==204
    assert client.get("/v1/users/blockowner",headers=visitor).status_code==200


def test_block_is_mutual_in_visibility_and_blocks_reverse_direction_too():
    first_token=register("mutualblockfirst@example.com","mutualblockfirst")
    second_token=register("mutualblocksecond@example.com","mutualblocksecond")
    first={"Authorization":f"Bearer {first_token}"}
    second={"Authorization":f"Bearer {second_token}"}
    first_id=client.get("/v1/me",headers=first).json()["id"]
    second_id=client.get("/v1/me",headers=second).json()["id"]
    second_post=client.post("/v1/posts",headers=second,json={"body":"Second writer text","visibility":"public"})
    assert second_post.status_code==201
    second_post_id=second_post.json()["id"]
    # Establish a real conversation before the reverse-direction block.
    request=client.post(f"/v1/friend-requests/{second_id}",headers=first)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=second).status_code==200
    assert client.post(f"/v1/messages/{second_id}",headers=first,json={"body":"before reverse block"}).status_code==201
    assert client.post(f"/v1/users/{first_id}/block",headers=second).status_code==204
    assert client.get("/v1/users/mutualblocksecond",headers=first).status_code==404
    assert all(item["id"]!=second_post_id for item in client.get("/v1/feed",headers=first).json()["items"])
    assert client.post(f"/v1/users/{second_id}/follow",headers=first).status_code==404
    assert client.post(f"/v1/friend-requests/{second_id}",headers=first).status_code==404
    # A block in either direction closes reads and sends for both participants.
    assert client.get(f"/v1/messages/{second_id}",headers=first).status_code==403
    assert client.post(f"/v1/messages/{second_id}",headers=first,json={"body":"must not send"}).status_code==403
    assert client.get(f"/v1/messages/{first_id}",headers=second).status_code==403
    assert client.post(f"/v1/messages/{first_id}",headers=second,json={"body":"must not send"}).status_code==403



def test_reports_accept_valid_visible_targets_and_reject_duplicates_or_private_targets():
    reporter_token=register("reporter@example.com","reporter")
    author_token=register("reportauthor@example.com","reportauthor")
    outsider_token=register("reportoutsider@example.com","reportoutsider")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}

    post=client.post("/v1/posts",headers=author,json={"body":"Public literary work","visibility":"public"})
    assert post.status_code==201, post.text
    payload={"target_type":"post","target_id":post.json()["id"],"reason":"harassment","details":"Please review this comment thread."}
    created=client.post("/v1/reports",headers=reporter,json=payload)
    assert created.status_code==201, created.text
    assert created.json()["status"]=="pending"
    assert created.json()["notice"]=="Report received and queued for moderator review."
    assert client.post("/v1/reports",headers=reporter,json=payload).status_code==409

    private=client.post("/v1/posts",headers=author,json={"body":"Private work","visibility":"private"})
    assert private.status_code==201
    hidden_payload={"target_type":"post","target_id":private.json()["id"],"reason":"spam"}
    assert client.post("/v1/reports",headers=outsider,json=hidden_payload).status_code==404

    # A comment is reportable only while its author and content are visible.
    from main import SessionLocal, Comment, User
    commenter_token=register("reportcommenter@example.com","reportcommenter")
    commenter={"Authorization":f"Bearer {commenter_token}"}
    comment=client.post(
        f"/v1/posts/{post.json()['id']}/comments",headers=commenter,
        json={"body":"Comment that may become hidden"}
    )
    assert comment.status_code==201, comment.text
    comment_payload={"target_type":"comment","target_id":comment.json()["id"],"reason":"spam"}
    commenter_id=client.get("/v1/me",headers=commenter).json()["id"]
    assert client.post(f"/v1/users/{commenter_id}/block",headers=reporter).status_code==204
    assert client.post("/v1/reports",headers=reporter,json=comment_payload).status_code==404
    assert client.delete(f"/v1/users/{commenter_id}/block",headers=reporter).status_code==204
    with SessionLocal() as db:
        hidden_comment=db.get(Comment,comment.json()["id"])
        hidden_comment.moderation_hidden=True
        db.commit()
    assert client.post("/v1/reports",headers=reporter,json=comment_payload).status_code==404

    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    self_payload={"target_type":"user","target_id":reporter_id,"reason":"other"}
    assert client.post("/v1/reports",headers=reporter,json=self_payload).status_code==404

    malformed={"target_type":"account","target_id":reporter_id,"reason":"spam"}
    assert client.post("/v1/reports",headers=reporter,json=malformed).status_code==422


def test_moderation_review_is_closed_by_default_and_audited_when_allowlisted(monkeypatch):
    reporter_token=register("modreporter@example.com","modreporter")
    author_token=register("modauthor@example.com","modauthor")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"Reported public text","visibility":"public"})
    assert post.status_code==201
    created=client.post("/v1/reports",headers=reporter,json={
        "target_type":"post","target_id":post.json()["id"],"reason":"spam"
    })
    assert created.status_code==201
    report_id=created.json()["id"]
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    # Ordinary authenticated members must not read the queue, inspect audit
    # notes, or change a report—even when another account is allowlisted.
    assert client.get("/v1/moderation/reports",headers=author).status_code==403
    assert client.get(f"/v1/moderation/reports/{report_id}/audit",headers=author).status_code==403
    assert client.patch(f"/v1/moderation/reports/{report_id}",headers=author,
        json={"status":"dismissed","note":"Must not be accepted."}).status_code==403
    assert client.get("/v1/moderation/reports",headers=reporter).status_code==403
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    assert client.get("/v1/moderation/reports",headers=author).status_code==403
    assert client.get(f"/v1/moderation/reports/{report_id}/audit",headers=author).status_code==403
    assert client.patch(f"/v1/moderation/reports/{report_id}",headers=author,
        json={"status":"dismissed","note":"Must not be accepted."}).status_code==403
    queue=client.get("/v1/moderation/reports",headers=reporter)
    assert queue.status_code==200, queue.text
    assert any(item["id"]==report_id for item in queue.json()["items"])
    reviewed=client.patch(f"/v1/moderation/reports/{report_id}",headers=reporter,
        json={"status":"dismissed","note":"Reviewed; no policy violation found."})
    assert reviewed.status_code==200, reviewed.text
    assert reviewed.json()["status"]=="dismissed"
    assert client.patch(f"/v1/moderation/reports/{report_id}",headers=reporter,
        json={"status":"actioned"}).status_code==409



def test_moderation_report_pagination_is_bounded(monkeypatch):
    reporter_token=register("modpage_reporter@example.com","modpage_reporter")
    author_token=register("modpage_author@example.com","modpage_author")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"Pagination test target","visibility":"public"})
    assert post.status_code==201
    created=client.post("/v1/reports",headers=reporter,json={
        "target_type":"post","target_id":post.json()["id"],"reason":"spam"
    })
    assert created.status_code==201
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))

    negative=client.get("/v1/moderation/reports?limit=500&offset=-10",headers=reporter)
    assert negative.status_code==200
    assert negative.json()["limit"]==100
    assert negative.json()["offset"]==0
    assert any(item["id"]==created.json()["id"] for item in negative.json()["items"])
    assert len(negative.json()["items"])<=100

    oversized=client.get("/v1/moderation/reports?limit=1&offset=999999999",headers=reporter)
    assert oversized.status_code==200
    assert oversized.json()["limit"]==1
    assert oversized.json()["offset"]==10000
    assert oversized.json()["items"]==[]

def test_moderator_action_hides_reported_post_and_exposes_audit(monkeypatch):
    reporter_token=register("actionreporter@example.com","actionreporter")
    author_token=register("actionauthor@example.com","actionauthor")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"This should disappear after a moderator action","visibility":"public"})
    assert post.status_code==201
    post_id=post.json()["id"]
    report=client.post("/v1/reports",headers=reporter,json={
        "target_type":"post","target_id":post_id,"reason":"spam"
    })
    assert report.status_code==201
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    acted=client.patch(f"/v1/moderation/reports/{report.json()['id']}",headers=reporter,
        json={"status":"actioned","note":"Confirmed spam; content hidden."})
    assert acted.status_code==200, acted.text
    assert acted.json()["enforcement_applied"] is True
    # Moderation hides the post from other readers while retaining author access for appeal context.
    assert any(p["id"]==post_id for p in client.get("/v1/feed",headers=author).json()["items"])
    reader_token=register("actionreader@example.com","actionreader")
    reader={"Authorization":f"Bearer {reader_token}"}
    assert all(p["id"]!=post_id for p in client.get("/v1/feed",headers=reader).json()["items"])
    audit=client.get(f"/v1/moderation/reports/{report.json()['id']}/audit",headers=reporter)
    assert audit.status_code==200, audit.text
    assert audit.json()["items"][0]["new_status"]=="actioned"
    assert audit.json()["items"][0]["note"]=="Confirmed spam; content hidden."


def test_moderator_action_hides_reported_comment_for_other_readers(monkeypatch):
    reporter_token=register("commentactionreporter@example.com","commentactionreporter")
    author_token=register("commentactionauthor@example.com","commentactionauthor")
    commenter_token=register("commentactioncommenter@example.com","commentactioncommenter")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    commenter={"Authorization":f"Bearer {commenter_token}"}
    post=client.post("/v1/posts",headers=author,json={
        "body":"A public post with a reportable comment","visibility":"public"
    })
    assert post.status_code==201, post.text
    comment=client.post(f"/v1/posts/{post.json()['id']}/comments",headers=commenter,
        json={"body":"A comment that moderators will hide"})
    assert comment.status_code==201, comment.text
    report=client.post("/v1/reports",headers=reporter,json={
        "target_type":"comment","target_id":comment.json()["id"],"reason":"harassment"
    })
    assert report.status_code==201, report.text
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    acted=client.patch(f"/v1/moderation/reports/{report.json()['id']}",headers=reporter,
        json={"status":"actioned","note":"Comment violates community rules."})
    assert acted.status_code==200, acted.text
    # The post author retains context; unrelated readers do not see the hidden comment.
    author_comments=client.get(f"/v1/posts/{post.json()['id']}/comments",headers=author)
    assert any(item["id"]==comment.json()["id"] for item in author_comments.json()["items"])
    reader_token=register("commentactionreader@example.com","commentactionreader")
    reader={"Authorization":f"Bearer {reader_token}"}
    reader_comments=client.get(f"/v1/posts/{post.json()['id']}/comments",headers=reader)
    assert all(item["id"]!=comment.json()["id"] for item in reader_comments.json()["items"])


def test_moderator_action_can_suspend_reported_account(monkeypatch):
    reporter_token=register("suspendreporter@example.com","suspendreporter")
    target_token=register("suspendtarget@example.com","suspendtarget")
    friend_token=register("suspendfriend@example.com","suspendfriend")
    pending_peer_token=register("suspendpendingpeer@example.com","suspendpendingpeer")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    target={"Authorization":f"Bearer {target_token}"}
    friend={"Authorization":f"Bearer {friend_token}"}
    pending_peer={"Authorization":f"Bearer {pending_peer_token}"}
    target_id=client.get("/v1/me",headers=target).json()["id"]
    friend_id=client.get("/v1/me",headers=friend).json()["id"]
    pending_request=client.post(f"/v1/friend-requests/{target_id}",headers=pending_peer)
    assert pending_request.status_code==201, pending_request.text
    public_post=client.post("/v1/posts",headers=target,json={
        "body":"This public post must disappear when its author is suspended.",
        "visibility":"public"
    })
    assert public_post.status_code==201, public_post.text
    assert any(item["id"]==public_post.json()["id"]
        for item in client.get("/v1/feed",headers=friend).json()["items"])

    # Establish a real conversation before suspension; afterward neither side
    # may continue using the suspended account as a messaging peer.
    request=client.post(f"/v1/friend-requests/{friend_id}",headers=target)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=friend).status_code==200
    sent=client.post(f"/v1/messages/{friend_id}",headers=target,json={"body":"Before suspension"})
    assert sent.status_code==201, sent.text

    report=client.post("/v1/reports",headers=reporter,json={
        "target_type":"user","target_id":target_id,"reason":"impersonation"
    })
    assert report.status_code==201
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    acted=client.patch(f"/v1/moderation/reports/{report.json()['id']}",headers=reporter,
        json={"status":"actioned","note":"Impersonation confirmed; account suspended."})
    assert acted.status_code==200, acted.text
    assert client.get("/v1/me",headers=target).status_code==401
    assert client.get("/v1/users/suspendtarget",headers=friend).status_code==404
    assert client.get(f"/v1/messages/{target_id}",headers=friend).status_code==403
    assert client.post(f"/v1/messages/{target_id}",headers=friend,json={"body":"After suspension"}).status_code==403
    assert client.post(f"/v1/users/{target_id}/follow",headers=friend).status_code==404
    assert client.post(f"/v1/friend-requests/{target_id}",headers=friend).status_code==404
    # Pending requests involving a suspended account are terminally rejected,
    # rather than silently resurfacing if the account is later reactivated.
    with main.SessionLocal() as db:
        stored_request=db.get(main.FriendRequest,pending_request.json()["id"])
        assert stored_request is not None
        assert stored_request.status=="rejected"
    assert client.post(
        f"/v1/friend-requests/{pending_request.json()['id']}/accept",headers=target
    ).status_code==401
    # Suspension must also remove public content and notifications generated
    # by the unavailable account from other members' ordinary views.
    assert all(item["id"]!=public_post.json()["id"]
        for item in client.get("/v1/feed",headers=friend).json()["items"])
    notifications=client.get("/v1/notifications",headers=friend)
    assert notifications.status_code==200, notifications.text
    assert all(item["actor"] is None or item["actor"]["id"]!=target_id
        for item in notifications.json()["items"])
    discovered=client.get("/v1/discover/writers",headers=friend)
    assert discovered.status_code==200, discovered.text
    assert all(item["user"]["id"]!=target_id for item in discovered.json()["items"])


def test_login_persists_rate_limits_for_email_and_client_ip():
    register("ratelimit@example.com","ratelimit")
    payload={"email":"ratelimit@example.com","password":"wrong-password"}
    for attempt in range(10):
        response=client.post("/v1/auth/login",json=payload)
        assert response.status_code==401, (attempt,response.text)
        assert response.json()=={"detail":"Incorrect email or password"}

    limited=client.post("/v1/auth/login",json=payload)
    assert limited.status_code==429
    assert limited.json()=={"detail":"Too many login attempts. Try again later."}
    assert limited.headers["retry-after"]=="900"

    # Unknown addresses receive the same generic lockout response.
    unknown=client.post("/v1/auth/login",json={
        "email":"ratelimit@example.com","password":"anything-else"
    })
    assert unknown.status_code==429
    email_key=main.hmac.new(main.JWT_SECRET.encode(),("email:ratelimit@example.com").encode(),main.hashlib.sha256).hexdigest()
    with main.SessionLocal() as db:
        rows=db.scalars(select(main.LoginAttempt).where(main.LoginAttempt.email_key==email_key)).all()
        assert len(rows)==10
        assert all(len(row.email_key)==64 and len(row.ip_key)==64 for row in rows)
        assert all("ratelimit@example.com" not in row.email_key for row in rows)


def test_successful_login_clears_only_the_matching_email_ip_failure_history():
    token=register("ratelimit-reset@example.com","ratelimitreset")
    bad={"email":"ratelimit-reset@example.com","password":"incorrect"}
    for _ in range(9):
        assert client.post("/v1/auth/login",json=bad).status_code==401

    good=client.post("/v1/auth/login",json={
        "email":"ratelimit-reset@example.com","password":"strong-test-password-123"
    })
    assert good.status_code==200, good.text
    assert good.json()["access_token"]
    for _ in range(9):
        response=client.post("/v1/auth/login",json=bad)
        assert response.status_code==401, response.text



def test_login_rate_limit_window_expires_after_fifteen_minutes():
    register("window-expiry@example.com","windowexpiry")
    email="window-expiry@example.com"
    email_key=main.hmac.new(main.JWT_SECRET.encode(),("email:"+email).encode(),main.hashlib.sha256).hexdigest()
    ip_key=main.hmac.new(main.JWT_SECRET.encode(),("ip:testclient").encode(),main.hashlib.sha256).hexdigest()
    expired_at=main.datetime.now(main.timezone.utc)-main.timedelta(minutes=16)
    with main.SessionLocal() as db:
        db.execute(main.delete(main.LoginAttempt).where(main.LoginAttempt.email_key==email_key))
        db.add_all([main.LoginAttempt(email_key=email_key,ip_key=ip_key,created_at=expired_at) for _ in range(10)])
        db.commit()
    response=client.post("/v1/auth/login",json={"email":email,"password":"wrong-password"})
    assert response.status_code==401, response.text
    assert response.json()=={"detail":"Incorrect email or password"}


def test_login_ip_limit_counts_failures_across_distinct_emails():
    ip_key=main.hmac.new(main.JWT_SECRET.encode(),("ip:testclient").encode(),main.hashlib.sha256).hexdigest()
    with main.SessionLocal() as db:
        db.execute(main.delete(main.LoginAttempt).where(main.LoginAttempt.ip_key==ip_key))
        db.commit()
    try:
        for attempt in range(30):
            response=client.post("/v1/auth/login",json={
                "email":f"ip-bucket-{attempt}@example.com","password":"wrong-password"
            })
            assert response.status_code==401, (attempt,response.text)
        limited=client.post("/v1/auth/login",json={
            "email":"ip-bucket-final@example.com","password":"wrong-password"
        })
        assert limited.status_code==429
        assert limited.headers["retry-after"]=="900"
    finally:
        with main.SessionLocal() as db:
            db.execute(main.delete(main.LoginAttempt).where(main.LoginAttempt.ip_key==ip_key))
            db.commit()


def test_unknown_and_known_accounts_share_the_same_failed_login_response():
    register("generic-denial@example.com","genericdenial")
    known=client.post("/v1/auth/login",json={
        "email":"generic-denial@example.com","password":"incorrect-password"
    })
    unknown=client.post("/v1/auth/login",json={
        "email":"does-not-exist-generic@example.com","password":"incorrect-password"
    })
    assert known.status_code==unknown.status_code==401
    assert known.json()==unknown.json()=={"detail":"Incorrect email or password"}

def test_login_fails_closed_for_corrupted_stored_password_hash():
    register("corruptedhash@example.com","corruptedhash")
    with main.SessionLocal() as db:
        user=db.query(main.User).filter(main.User.email=="corruptedhash@example.com").one()
        user.password_hash="not-a-valid-password-hash"
        db.commit()

    response=client.post("/v1/auth/login",json={
        "email":"corruptedhash@example.com",
        "password":"strong-test-password-123"
    })
    assert response.status_code==401
    assert response.json()=={"detail":"Incorrect email or password"}

def test_login_rejects_deactivated_accounts():
    from main import SessionLocal, User
    token=register("disabled-login@example.com","disabledlogin")
    with SessionLocal() as db:
        user=db.query(User).filter(User.email=="disabled-login@example.com").one()
        user.is_active=False
        db.commit()
    response=client.post("/v1/auth/login",json={"email":"disabled-login@example.com","password":"strong-test-password-123"})
    assert response.status_code==401
    assert response.json()["detail"]=="Incorrect email or password"
    # A previously issued token is also rejected after account deactivation,
    # including access to sensitive account-data export.
    headers={"Authorization":f"Bearer {token}"}
    assert client.get("/v1/me",headers=headers).status_code==401
    assert client.get("/v1/me/export",headers=headers).status_code==401


def test_post_and_comment_mutations_are_owner_only_with_author_owned_comment():
    owner_token=register("contentowner@example.com","contentowner")
    other_token=register("contentother@example.com","contentother")
    owner={"Authorization":f"Bearer {owner_token}"}
    other={"Authorization":f"Bearer {other_token}"}

    post=client.post("/v1/posts",headers=owner,json={"title":"Original title","body":"Original body","visibility":"public"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    assert client.patch(f"/v1/posts/{post_id}",headers=other,json={"body":"Hijacked body"}).status_code==403
    edited=client.patch(f"/v1/posts/{post_id}",headers=owner,json={"title":"Revised title","body":"Revised body"})
    assert edited.status_code==200, edited.text
    assert edited.json()["title"]=="Revised title"
    assert edited.json()["body"]=="Revised body"

    comment=client.post(f"/v1/posts/{post_id}/comments",headers=owner,json={"body":"Original comment"})
    assert comment.status_code==201, comment.text
    comment_id=comment.json()["id"]
    assert client.patch(f"/v1/comments/{comment_id}",headers=other,json={"body":"Hijacked comment"}).status_code==403
    changed=client.patch(f"/v1/comments/{comment_id}",headers=owner,json={"body":"Revised comment"})
    assert changed.status_code==200, changed.text
    assert changed.json()["body"]=="Revised comment"
    assert client.delete(f"/v1/comments/{comment_id}",headers=other).status_code==403
    assert client.delete(f"/v1/comments/{comment_id}",headers=owner).status_code==204

    second=client.post("/v1/posts",headers=owner,json={"body":"Post to delete","visibility":"public"})
    assert second.status_code==201
    second_id=second.json()["id"]
    assert client.delete(f"/v1/posts/{second_id}",headers=other).status_code==403
    assert client.delete(f"/v1/posts/{second_id}",headers=owner).status_code==204


def test_comment_listing_requires_post_visibility_and_filters_moderated_comments():
    author_token=register("commentlistowner@example.com","commentlistowner")
    reader_token=register("commentlistreader@example.com","commentlistreader")
    outsider_token=register("commentlistoutsider@example.com","commentlistoutsider")
    owner={"Authorization":f"Bearer {author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}
    post=client.post("/v1/posts",headers=owner,json={"body":"Comment listing target","visibility":"followers"})
    assert post.status_code==201
    post_id=post.json()["id"]
    assert client.get(f"/v1/posts/{post_id}/comments",headers=outsider).status_code==404
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    assert client.post(f"/v1/users/{owner_id}/follow",headers=reader).status_code==204
    first=client.post(f"/v1/posts/{post_id}/comments",headers=reader,json={"body":"Visible comment"})
    second=client.post(f"/v1/posts/{post_id}/comments",headers=owner,json={"body":"Owner comment"})
    assert first.status_code==201 and second.status_code==201
    listed=client.get(f"/v1/posts/{post_id}/comments?limit=1&offset=0",headers=reader)
    assert listed.status_code==200, listed.text
    assert len(listed.json()["items"])==1
    assert listed.json()["items"][0]["body"]=="Visible comment"
    assert listed.json()["limit"]==1 and listed.json()["offset"]==0
    # The owner may still inspect a comment hidden by moderation; unrelated readers may not.
    from main import Comment
    db=next(__import__("main").db_session())
    try:
        hidden=db.get(Comment,second.json()["id"])
        hidden.moderation_hidden=True
        db.commit()
    finally:
        db.close()
    owner_view=client.get(f"/v1/posts/{post_id}/comments",headers=owner).json()["items"]
    reader_view=client.get(f"/v1/posts/{post_id}/comments",headers=reader).json()["items"]
    assert any(item["id"]==second.json()["id"] for item in owner_view)
    assert all(item["id"]!=second.json()["id"] for item in reader_view)



def test_comment_pagination_counts_only_comments_visible_to_the_reader():
    owner_token=register("commentpageowner@example.com","commentpageowner")
    hidden_token=register("commentpagehidden@example.com","commentpagehidden")
    second_token=register("commentpagesecond@example.com","commentpagesecond")
    reader_token=register("commentpagereader@example.com","commentpagereader")
    owner={"Authorization":f"Bearer {owner_token}"}
    hidden_author={"Authorization":f"Bearer {hidden_token}"}
    second_author={"Authorization":f"Bearer {second_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    post=client.post("/v1/posts",headers=owner,json={
        "body":"Comment pagination target","visibility":"public"
    })
    assert post.status_code==201, post.text
    post_id=post.json()["id"]

    hidden=client.post(f"/v1/posts/{post_id}/comments",headers=hidden_author,
        json={"body":"Hidden comment must not consume a page slot"})
    first_visible=client.post(f"/v1/posts/{post_id}/comments",headers=reader,
        json={"body":"First visible comment"})
    second_visible=client.post(f"/v1/posts/{post_id}/comments",headers=second_author,
        json={"body":"Second visible comment"})
    assert hidden.status_code==201 and first_visible.status_code==201 and second_visible.status_code==201

    from main import Comment, SessionLocal
    with SessionLocal() as db:
        hidden_row=db.get(Comment,hidden.json()["id"])
        hidden_row.moderation_hidden=True
        db.commit()

    page_one=client.get(f"/v1/posts/{post_id}/comments?limit=1&offset=0",headers=reader)
    page_two=client.get(f"/v1/posts/{post_id}/comments?limit=1&offset=1",headers=reader)
    assert page_one.status_code==200 and page_two.status_code==200
    assert [item["body"] for item in page_one.json()["items"]]==["First visible comment"]
    assert [item["body"] for item in page_two.json()["items"]]==["Second visible comment"]

def test_moderation_queue_filters_and_paginates_and_audit_is_restricted(monkeypatch):
    reporter_token=register("queueuser@example.com","queueuser")
    author_token=register("queueauthor@example.com","queueauthor")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    post_ids=[]
    for body in ("First report target","Second report target"):
        post=client.post("/v1/posts",headers=author,json={"body":body,"visibility":"public"})
        assert post.status_code==201, post.text
        post_ids.append(post.json()["id"])
    reports=[]
    for post_id in post_ids:
        created=client.post("/v1/reports",headers=reporter,json={
            "target_type":"post","target_id":post_id,"reason":"spam"
        })
        assert created.status_code==201, created.text
        reports.append(created.json()["id"])
    assert client.get(f"/v1/moderation/reports/{reports[0]}/audit",headers=reporter).status_code==403
    moderator_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(moderator_id))
    reviewed=client.patch(f"/v1/moderation/reports/{reports[0]}",headers=reporter,
        json={"status":"reviewed","note":"Checked context."})
    assert reviewed.status_code==200, reviewed.text
    pending=client.get("/v1/moderation/reports?status=pending&limit=1&offset=0",headers=reporter)
    assert pending.status_code==200, pending.text
    assert [item["id"] for item in pending.json()["items"]]==[reports[1]]
    assert pending.json()["limit"]==1 and pending.json()["offset"]==0
    reviewed_queue=client.get("/v1/moderation/reports?status=reviewed",headers=reporter)
    assert [item["id"] for item in reviewed_queue.json()["items"]]==[reports[0]]
    assert client.get("/v1/moderation/reports?status=unknown",headers=reporter).status_code==422


def test_post_and_comment_creation_rejects_whitespace_only_content():
    author_token=register("whitespaceauthor@example.com","whitespaceauthor")
    author={"Authorization":f"Bearer {author_token}"}
    empty_post=client.post("/v1/posts",headers=author,json={"body":"   ","visibility":"public"})
    assert empty_post.status_code==422, empty_post.text
    post=client.post("/v1/posts",headers=author,json={"body":"Valid post","visibility":"public"})
    assert post.status_code==201, post.text
    empty_comment=client.post(f"/v1/posts/{post.json()['id']}/comments",headers=author,json={"body":"   "})
    assert empty_comment.status_code==422, empty_comment.text
    valid_comment=client.post(f"/v1/posts/{post.json()['id']}/comments",headers=author,json={"body":"  Valid comment  "})
    assert valid_comment.status_code==201, valid_comment.text
    assert valid_comment.json()["body"]=="Valid comment"


def test_unlike_requires_current_post_visibility_and_remains_idempotent():
    author_token=register("unlikeauthor@example.com","unlikeauthor")
    reader_token=register("unlikereader@example.com","unlikereader")
    author={"Authorization":f"Bearer {author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"A public post","visibility":"public"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    assert client.post(f"/v1/posts/{post_id}/like",headers=reader).status_code==204
    # The author changes visibility after the reaction was created.
    changed=client.patch(f"/v1/posts/{post_id}",headers=author,json={"visibility":"private"})
    assert changed.status_code==200, changed.text
    assert client.delete(f"/v1/posts/{post_id}/like",headers=reader).status_code==404
    # The author can restore public visibility; the reader can then remove their reaction.
    restored=client.patch(f"/v1/posts/{post_id}",headers=author,json={"visibility":"public"})
    assert restored.status_code==200, restored.text
    assert client.delete(f"/v1/posts/{post_id}/like",headers=reader).status_code==204
    assert client.delete(f"/v1/posts/{post_id}/like",headers=reader).status_code==204
    assert client.post(f"/v1/posts/{post_id}/like",headers=reader).status_code==204
    assert client.post(f"/v1/users/{post.json()['author']['id']}/block",headers=reader).status_code==204
    assert client.delete(f"/v1/posts/{post_id}/like",headers=reader).status_code==404


def test_blocked_pending_friend_request_cannot_be_accepted_or_listed():
    sender_token=register("blockedrequestsender@example.com","blockedrequestsender")
    recipient_token=register("blockedrequestrecipient@example.com","blockedrequestrecipient")
    sender={"Authorization":f"Bearer {sender_token}"}
    recipient={"Authorization":f"Bearer {recipient_token}"}
    sender_id=client.get("/v1/me",headers=sender).json()["id"]
    recipient_id=client.get("/v1/me",headers=recipient).json()["id"]
    request=client.post(f"/v1/friend-requests/{recipient_id}",headers=sender)
    assert request.status_code==201, request.text
    assert len(client.get("/v1/friend-requests/incoming",headers=recipient).json()["items"])==1
    assert client.post(f"/v1/users/{sender_id}/block",headers=recipient).status_code==204
    assert client.get("/v1/friend-requests/incoming",headers=recipient).json()["items"]==[]
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=recipient).status_code==404


def test_suspended_account_content_and_notifications_are_hidden(monkeypatch):
    reporter_token=register("suspensionobserver@example.com","suspensionobserver")
    target_token=register("suspensiontarget@example.com","suspensiontarget")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    target={"Authorization":f"Bearer {target_token}"}
    target_id=client.get("/v1/me",headers=target).json()["id"]
    # Outstanding one-time account tokens must not survive a suspension.
    with main.SessionLocal() as db:
        expiry=main.datetime.now(main.timezone.utc)+main.timedelta(hours=1)
        db.add(main.AccountToken(user_id=target_id,purpose="verify_email",token_digest="a"*64,expires_at=expiry))
        db.add(main.AccountToken(user_id=target_id,purpose="reset_password",token_digest="b"*64,expires_at=expiry))
        db.commit()
    # Create both public content and an activity notification before suspension.
    post=client.post("/v1/posts",headers=target,json={"body":"Visible only while account is active","visibility":"public"})
    assert post.status_code==201, post.text
    assert client.post(f"/v1/users/{client.get('/v1/me',headers=reporter).json()['id']}/follow",headers=target).status_code==204
    assert any(n["actor"] and n["actor"]["id"]==target_id for n in client.get("/v1/notifications",headers=reporter).json()["items"])
    report=client.post("/v1/reports",headers=reporter,json={
        "target_type":"user","target_id":target_id,"reason":"impersonation"
    })
    assert report.status_code==201, report.text
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    acted=client.patch(f"/v1/moderation/reports/{report.json()['id']}",headers=reporter,
        json={"status":"actioned","note":"Account suspended after review."})
    assert acted.status_code==200, acted.text
    with main.SessionLocal() as db:
        remaining_tokens=db.scalars(select(main.AccountToken).where(main.AccountToken.user_id==target_id)).all()
        assert remaining_tokens==[]
    assert client.get(f"/v1/users/suspensiontarget",headers=reporter).status_code==404
    assert all(item["id"]!=post.json()["id"] for item in client.get("/v1/feed",headers=reporter).json()["items"])
    assert all(not item["actor"] or item["actor"]["id"]!=target_id for item in client.get("/v1/notifications",headers=reporter).json()["items"])
    assert client.get("/v1/me",headers=target).status_code==401
    # Reactivation must not revive the bearer token issued before suspension.
    with main.SessionLocal() as db:
        suspended=db.get(main.User,target_id)
        assert suspended.token_version==1
        suspended.is_active=True
        db.commit()
    assert client.get("/v1/me",headers=target).status_code==401


def test_deleting_post_removes_notifications_for_its_likes_and_comments():
    author_token=register("deletepostauthor@example.com","deletepostauthor")
    reader_token=register("deletepostreader@example.com","deletepostreader")
    author={"Authorization":f"Bearer {author_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"A post to delete","visibility":"public"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    liked=client.post(f"/v1/posts/{post_id}/like",headers=reader)
    assert liked.status_code==204
    comment=client.post(f"/v1/posts/{post_id}/comments",headers=reader,json={"body":"A comment to remove"})
    assert comment.status_code==201, comment.text
    before=client.get("/v1/notifications",headers=author).json()["items"]
    assert any(n["kind"]=="like" and n["object_id"]==post_id for n in before)
    assert any(n["kind"]=="comment" and n["object_id"]==post_id for n in before)
    deleted=client.delete(f"/v1/posts/{post_id}",headers=author)
    assert deleted.status_code==204
    after=client.get("/v1/notifications",headers=author).json()["items"]
    assert all(not (n["kind"]=="like" and n["object_id"]==post_id) for n in after)
    assert all(not (n["kind"]=="comment" and n["object_id"]==post_id) for n in after)
    assert client.get(f"/v1/posts/{post_id}/comments",headers=reader).status_code==404

def test_read_all_does_not_mark_blocked_actor_notifications_as_read():
    actor_token=register("hiddenactivityactor@example.com","hiddenactivityactor")
    recipient_token=register("hiddenactivityrecipient@example.com","hiddenactivityrecipient")
    actor={"Authorization":f"Bearer {actor_token}"}
    recipient={"Authorization":f"Bearer {recipient_token}"}
    recipient_id=client.get("/v1/me",headers=recipient).json()["id"]

    assert client.post(f"/v1/users/{recipient_id}/follow",headers=actor).status_code==204
    visible=client.get("/v1/notifications",headers=recipient).json()["items"]
    assert len(visible)==1 and visible[0]["kind"]=="follow"
    notification_id=visible[0]["id"]

    actor_id=client.get("/v1/me",headers=actor).json()["id"]
    assert client.post(f"/v1/users/{actor_id}/block",headers=recipient).status_code==204
    assert client.get("/v1/notifications",headers=recipient).json()["items"]==[]
    assert client.post(f"/v1/notifications/{notification_id}/read",headers=recipient).status_code==404
    assert client.post("/v1/notifications/read-all",headers=recipient).status_code==204

    assert client.delete(f"/v1/users/{actor_id}/block",headers=recipient).status_code==204
    restored=client.get("/v1/notifications",headers=recipient).json()["items"]
    item=next((n for n in restored if n["id"]==notification_id),None)
    assert item is not None
    assert item["is_read"] is False

def test_deleting_comment_removes_only_its_own_activity_notification():
    author_token=register("commentcleanupauthor@example.com","commentcleanupauthor")
    first_token=register("commentcleanupfirst@example.com","commentcleanupfirst")
    second_token=register("commentcleanupsecond@example.com","commentcleanupsecond")
    author={"Authorization":f"Bearer {author_token}"}
    first={"Authorization":f"Bearer {first_token}"}
    second={"Authorization":f"Bearer {second_token}"}
    post=client.post("/v1/posts",headers=author,json={"body":"Keep unrelated comment activity","visibility":"public"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    first_comment=client.post(f"/v1/posts/{post_id}/comments",headers=first,json={"body":"First comment"})
    second_comment=client.post(f"/v1/posts/{post_id}/comments",headers=second,json={"body":"Second comment"})
    assert first_comment.status_code==201 and second_comment.status_code==201
    before=client.get("/v1/notifications",headers=author).json()["items"]
    comment_notifications=[n for n in before if n["kind"]=="comment"]
    assert len(comment_notifications)==2
    assert all(n["object_id"]==post_id for n in comment_notifications)
    assert {n["related_id"] for n in comment_notifications}=={first_comment.json()["id"],second_comment.json()["id"]}

    deleted=client.delete(f"/v1/comments/{first_comment.json()['id']}",headers=first)
    assert deleted.status_code==204
    after=client.get("/v1/notifications",headers=author).json()["items"]
    remaining=[n for n in after if n["kind"]=="comment"]
    assert len(remaining)==1
    assert remaining[0]["related_id"]==second_comment.json()["id"]


def test_private_messages_are_scoped_ordered_and_reject_inactive_peers():
    from main import SessionLocal, User

    first_token=register("messageauditfirst@example.com","messageauditfirst")
    second_token=register("messageauditsecond@example.com","messageauditsecond")
    outsider_token=register("messageauditoutsider@example.com","messageauditoutsider")
    first={"Authorization":f"Bearer {first_token}"}
    second={"Authorization":f"Bearer {second_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}
    first_id=client.get("/v1/me",headers=first).json()["id"]
    second_id=client.get("/v1/me",headers=second).json()["id"]

    request=client.post(f"/v1/friend-requests/{second_id}",headers=first)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=second).status_code==200

    for body in ("message one","message two","message three"):
        sent=client.post(f"/v1/messages/{second_id}",headers=first,json={"body":body})
        assert sent.status_code==201, sent.text

    latest=client.get(f"/v1/messages/{first_id}?limit=2",headers=second)
    assert latest.status_code==200, latest.text
    assert [item["body"] for item in latest.json()["items"]]==["message two","message three"]
    assert all(item["sender_id"]==first_id and item["recipient_id"]==second_id for item in latest.json()["items"])
    assert latest.json()["limit"]==2 and latest.json()["offset"]==0
    older=client.get(f"/v1/messages/{first_id}?limit=2&offset=2",headers=second)
    assert older.status_code==200, older.text
    assert [item["body"] for item in older.json()["items"]]==["message one"]
    assert older.json()["offset"]==2
    # Negative offsets are safely normalized rather than passed to the database.
    normalized=client.get(f"/v1/messages/{first_id}?limit=1&offset=-5",headers=second)
    assert normalized.status_code==200
    assert normalized.json()["offset"]==0
    # An unrelated account cannot read the pair's conversation.
    assert client.get(f"/v1/messages/{first_id}",headers=outsider).status_code==403

    # Deactivating either participant immediately closes access to the conversation.
    with SessionLocal() as db:
        peer=db.get(User,second_id)
        peer.is_active=False
        db.commit()
    assert client.get(f"/v1/messages/{second_id}",headers=first).status_code==403


def test_account_export_is_authenticated_complete_and_scoped_to_requester():
    owner_token=register("exportowner@example.com","exportowner")
    peer_token=register("exportpeer@example.com","exportpeer")
    outsider_token=register("exportoutsider@example.com","exportoutsider")
    owner={"Authorization":f"Bearer {owner_token}"}
    peer={"Authorization":f"Bearer {peer_token}"}
    outsider={"Authorization":f"Bearer {outsider_token}"}

    own_post=client.post("/v1/posts",headers=owner,json={
        "title":"My work","body":"My original literary work","visibility":"public"
    })
    peer_post=client.post("/v1/posts",headers=peer,json={
        "title":"Peer work","body":"A peer's literary work","visibility":"public"
    })
    outsider_post=client.post("/v1/posts",headers=outsider,json={
        "title":"Outsider work","body":"Must not leak into export","visibility":"public"
    })
    assert own_post.status_code==201 and peer_post.status_code==201 and outsider_post.status_code==201

    own_comment=client.post(f"/v1/posts/{peer_post.json()['id']}/comments",headers=owner,json={"body":"My comment"})
    peer_comment=client.post(f"/v1/posts/{own_post.json()['id']}/comments",headers=peer,json={"body":"Peer comment on my work"})
    assert own_comment.status_code==201 and peer_comment.status_code==201
    assert client.post(f"/v1/posts/{peer_post.json()['id']}/like",headers=owner).status_code==204
    peer_id=client.get("/v1/me",headers=peer).json()["id"]
    assert client.post(f"/v1/users/{peer_id}/follow",headers=owner).status_code==204

    request=client.post(f"/v1/friend-requests/{client.get('/v1/me',headers=owner).json()['id']}",headers=peer)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=owner).status_code==200
    assert client.post(f"/v1/messages/{peer_id}",headers=owner,json={"body":"My sent message"}).status_code==201
    assert client.post(f"/v1/messages/{client.get('/v1/me',headers=owner).json()['id']}",headers=peer,json={"body":"Peer sent message"}).status_code==201
    assert client.post("/v1/reports",headers=owner,json={
        "target_type":"user","target_id":peer_id,"reason":"other","details":"Test report"
    }).status_code==201

    response=client.get("/v1/me/export",headers=owner)
    assert response.status_code==200, response.text
    assert response.headers["cache-control"]=="private, no-store, max-age=0"
    assert response.headers["pragma"]=="no-cache"
    assert response.headers["x-content-type-options"]=="nosniff"
    data=response.json()
    assert data["format"]=="literary-community-account-export-v1"
    assert data["profile"]["email"]=="exportowner@example.com"
    assert data["profile"]["email_verified"] is False
    assert [item["body"] for item in data["posts"]]==["My original literary work"]
    assert [item["body"] for item in data["comments"]]==["My comment"]
    assert data["reactions"] and data["reactions"][0]["post_id"]==peer_post.json()["id"]
    assert data["follows"]["following"]==[{"user_id":peer_id}]
    assert len(data["friend_requests"])==1
    assert {item["body"] for item in data["messages"]}=={"My sent message","Peer sent message"}
    assert any(item["kind"]=="friend_request" for item in data["notifications"])
    assert len(data["reports_filed"])==1
    assert all("Outsider work" not in str(item) for item in data["posts"])
    assert all(item["sender_id"]!=client.get("/v1/me",headers=outsider).json()["id"] for item in data["messages"])
    assert client.get("/v1/me/export").status_code==401
    assert client.get("/v1/me/export",headers=peer).json()["profile"]["email"]=="exportpeer@example.com"
    # The export is user data, never authentication material or moderator-only state.
    serialized_export=str(data)
    assert "password_hash" not in serialized_export
    assert "token_version" not in serialized_export
    assert "access_token" not in serialized_export
    assert "moderator_audit" not in serialized_export
    assert "Moderator-only audit notes" in data["exclusions"][0]




def test_account_export_rejects_more_than_record_limit_without_truncating():
    token=register("exportrecordcap@example.com","exportrecordcap")
    headers={"Authorization":f"Bearer {token}"}
    uid=client.get("/v1/me",headers=headers).json()["id"]
    with main.SessionLocal() as db:
        db.add_all([
            main.Post(author_id=uid,title=f"post {i}",body="bounded export test",
                category="other",visibility="private")
            for i in range(main.MAX_ACCOUNT_EXPORT_RECORDS+1)
        ])
        db.commit()
    response=client.get("/v1/me/export",headers=headers)
    assert response.status_code==413
    assert "500-record limit" in response.json()["detail"]
    assert "no records were omitted" in response.json()["detail"]


def test_account_export_rejects_serialized_payload_over_byte_limit():
    token=register("exportbytecap@example.com","exportbytecap")
    headers={"Authorization":f"Bearer {token}"}
    uid=client.get("/v1/me",headers=headers).json()["id"]
    # JSON escapes each control character, expanding the encoded response.
    large_body=chr(1)*(1500*1024)
    with main.SessionLocal() as db:
        db.add(main.Post(author_id=uid,title="large control-text post",body=large_body,
            category="other",visibility="private"))
        db.commit()
    response=client.get("/v1/me/export",headers=headers)
    assert response.status_code==413
    assert "8 MiB response limit" in response.json()["detail"]
    assert "no records were omitted" in response.json()["detail"]



def test_private_profile_fields_are_redacted_in_feed_comments_and_notifications():
    private_token=register("activityprivate@example.com","activityprivate")
    reader_token=register("activityreader@example.com","activityreader")
    private={"Authorization":f"Bearer {private_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    assert client.patch("/v1/me",headers=private,json={
        "display_name":"Secret Activity Name","bio":"Secret activity biography","profile_visibility":"private"
    }).status_code==200

    private_post=client.post("/v1/posts",headers=private,json={
        "body":"A public poem from a private-profile writer","visibility":"public"
    })
    reader_post=client.post("/v1/posts",headers=reader,json={
        "body":"A public poem for comments","visibility":"public"
    })
    assert private_post.status_code==201
    assert reader_post.status_code==201

    feed=client.get("/v1/feed",headers=reader)
    assert feed.status_code==200
    feed_item=next(item for item in feed.json()["items"] if item["id"]==private_post.json()["id"])
    assert feed_item["author"]["username"]=="activityprivate"
    assert feed_item["author"]["display_name"]=="كاتب خاص"
    assert feed_item["author"]["bio"]==""
    assert "Secret Activity Name" not in str(feed_item)
    assert "Secret activity biography" not in str(feed_item)

    comment=client.post(
        f"/v1/posts/{reader_post.json()['id']}/comments",headers=private,
        json={"body":"A comment from a private-profile writer"}
    )
    assert comment.status_code==201
    comments=client.get(f"/v1/posts/{reader_post.json()['id']}/comments",headers=reader)
    assert comments.status_code==200
    comment_item=next(item for item in comments.json()["items"] if item["id"]==comment.json()["id"])
    assert comment_item["author"]["display_name"]=="كاتب خاص"
    assert comment_item["author"]["bio"]==""
    assert "Secret Activity Name" not in str(comment_item)
    assert "Secret activity biography" not in str(comment_item)

    notifications=client.get("/v1/notifications",headers=reader)
    assert notifications.status_code==200
    activity=next(item for item in notifications.json()["items"] if item["kind"]=="comment")
    assert activity["actor"]["username"]=="activityprivate"
    assert activity["actor"]["display_name"]=="كاتب خاص"
    assert activity["actor"]["bio"]==""
    assert "Secret Activity Name" not in str(activity)
    assert "Secret activity biography" not in str(activity)

    assert client.post(
        f"/v1/users/{client.get('/v1/me',headers=private).json()['id']}/block",headers=reader
    ).status_code==204
    blocked=client.get("/v1/me/blocks",headers=reader)
    assert blocked.status_code==200
    blocked_private=next(item for item in blocked.json()["items"] if item["username"]=="activityprivate")
    assert blocked_private["display_name"]=="كاتب خاص"
    assert blocked_private["bio"]==""
    assert "Secret Activity Name" not in str(blocked_private)
    assert "Secret activity biography" not in str(blocked_private)

    # Blocking the commenter must also hide that comment and its notification.
    after_block_comments=client.get(
        f"/v1/posts/{reader_post.json()['id']}/comments",headers=reader
    )
    assert after_block_comments.status_code==200
    assert all(item["id"]!=comment.json()["id"] for item in after_block_comments.json()["items"])
    assert client.post(
        f"/v1/notifications/{activity['id']}/read",headers=reader
    ).status_code==404


def test_blocked_pending_friend_request_cannot_be_rejected():
    sender_token=register("blockedrejectsender@example.com","blockedrejectsender")
    recipient_token=register("blockedrejectrecipient@example.com","blockedrejectrecipient")
    sender={"Authorization":f"Bearer {sender_token}"}
    recipient={"Authorization":f"Bearer {recipient_token}"}
    sender_id=client.get("/v1/me",headers=sender).json()["id"]
    recipient_id=client.get("/v1/me",headers=recipient).json()["id"]

    request=client.post(f"/v1/friend-requests/{recipient_id}",headers=sender)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/users/{sender_id}/block",headers=recipient).status_code==204
    rejected=client.post(f"/v1/friend-requests/{request.json()['id']}/reject",headers=recipient)
    assert rejected.status_code==404


def test_registration_stays_closed_when_email_verification_is_not_enabled(monkeypatch):
    payload={
        "email":"closedregistration@example.com",
        "username":"closedregistration",
        "display_name":"Closed Registration",
        "password":"strong-test-password-123"
    }
    expected={"detail":"Registration is disabled until email verification is configured"}

    # Missing configuration must fail closed, not silently enable public signup.
    monkeypatch.delenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP",raising=False)
    response=client.post("/v1/auth/register",json=payload)
    assert response.status_code==503
    assert response.json()==expected

    # Explicitly setting the flag to false must have the same safe result.
    monkeypatch.setenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP","false")
    response=client.post("/v1/auth/register",json=payload)
    assert response.status_code==503
    assert response.json()==expected

    # A test-only opt-in must never override the production environment.
    monkeypatch.setenv("COMMUNITY_ENV","production")
    monkeypatch.setenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP","true")
    response=client.post("/v1/auth/register",json=payload)
    assert response.status_code==503
    assert response.json()==expected

def test_registration_and_profile_update_reject_whitespace_only_display_names():
    rejected=client.post("/v1/auth/register",json={
        "email":"blankname@example.com",
        "username":"blankname",
        "display_name":"   ",
        "password":"strong-test-password-123"
    })
    assert rejected.status_code==422

    token=register("displaynameowner@example.com","displaynameowner")
    headers={"Authorization":f"Bearer {token}"}
    updated=client.patch("/v1/me",headers=headers,json={
        "display_name":"   ",
        "bio":"Still unchanged",
        "profile_visibility":"public"
    })
    assert updated.status_code==422
    assert client.get("/v1/me",headers=headers).json()["display_name"]=="Displaynameowner"



def test_unknown_email_login_still_performs_dummy_password_verification(monkeypatch):
    original_verify = main.password_hash.verify
    verified_hashes = []

    def tracking_verify(password, encoded_hash):
        verified_hashes.append(encoded_hash)
        return original_verify(password, encoded_hash)

    monkeypatch.setattr(main.password_hash, "verify", tracking_verify)
    response = client.post("/v1/auth/login", json={
        "email": "not-registered@example.com",
        "password": "some-password-123"
    })
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"
    assert verified_hashes == [main.DUMMY_PASSWORD_HASH]



def test_unknown_email_wrong_password_and_inactive_account_share_login_error():
    from main import SessionLocal, User
    register("loginuniform@example.com", "loginuniform")
    register("logininactive@example.com", "logininactive")
    with SessionLocal() as db:
        inactive = db.query(User).filter(User.email == "logininactive@example.com").one()
        inactive.is_active = False
        db.commit()

    attempts = [
        client.post("/v1/auth/login", json={
            "email": "absent-login@example.com",
            "password": "wrong-password-123"
        }),
        client.post("/v1/auth/login", json={
            "email": "loginuniform@example.com",
            "password": "wrong-password-123"
        }),
        client.post("/v1/auth/login", json={
            "email": "logininactive@example.com",
            "password": "wrong-password-123"
        }),
    ]
    assert all(response.status_code == 401 for response in attempts)
    assert all(response.json() == {"detail": "Incorrect email or password"} for response in attempts)


def test_database_constraints_reject_invalid_profile_and_post_enums():
    token=register("dbconstraints@example.com","dbconstraints")
    headers={"Authorization":f"Bearer {token}"}
    user_id=client.get("/v1/me",headers=headers).json()["id"]

    from main import SessionLocal, User, Post
    with SessionLocal() as db:
        user=db.get(User,user_id)
        user.profile_visibility="secret"
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(Post(author_id=user_id,body="Invalid category must fail",category="secret",visibility="public"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(Post(author_id=user_id,body="Invalid visibility must fail",category="poetry",visibility="secret"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_concurrent_duplicate_write_rolls_back_and_returns_conflict():
    from fastapi import HTTPException

    class DuplicateWriteSession:
        rolled_back=False
        def commit(self):
            raise IntegrityError("INSERT duplicate", {}, Exception("unique constraint"))
        def rollback(self):
            self.rolled_back=True

    session=DuplicateWriteSession()
    with pytest.raises(HTTPException) as error:
        main.commit_unique_or_conflict(session,"Already exists")
    assert error.value.status_code==409
    assert error.value.detail=="Already exists"
    assert session.rolled_back is True

def test_unfollow_and_unblock_keep_pair_relationship_state_consistent():
    first_token=register("pairstatefirst@example.com","pairstatefirst")
    second_token=register("pairstatesecond@example.com","pairstatesecond")
    first={"Authorization":f"Bearer {first_token}"}
    second={"Authorization":f"Bearer {second_token}"}
    first_id=client.get("/v1/me",headers=first).json()["id"]
    second_id=client.get("/v1/me",headers=second).json()["id"]

    assert client.post(f"/v1/users/{second_id}/follow",headers=first).status_code==204
    graph=client.get("/v1/graph/me",headers=first).json()
    assert any(edge["type"]=="following" and edge["target"]==second_id for edge in graph["edges"])

    assert client.delete(f"/v1/users/{second_id}/follow",headers=first).status_code==204
    graph=client.get("/v1/graph/me",headers=first).json()
    assert not any(edge["type"]=="following" and edge["target"]==second_id for edge in graph["edges"])

    assert client.post(f"/v1/users/{second_id}/block",headers=first).status_code==204
    assert client.post(f"/v1/users/{second_id}/follow",headers=first).status_code==404
    assert client.delete(f"/v1/users/{second_id}/block",headers=first).status_code==204
    assert client.post(f"/v1/users/{second_id}/follow",headers=first).status_code==204


def test_cors_origin_configuration_rejects_wildcards_and_non_origin_urls():
    assert main.parse_cors_origins("https://literary.example, https://app.example:8443") == [
        "https://literary.example", "https://app.example:8443"
    ]
    for unsafe in (
        "*",
        "https://literary.example/community",
        "https://user:password@literary.example",
        "https://literary.example?mode=api",
        "ftp://literary.example",
        "https://literary.example:invalid",
        "https://literary.example:70000",
        "https:///missing-host",
        "https://literary.example\n.evil.example",
    ):
        with pytest.raises(RuntimeError, match="COMMUNITY_CORS_ORIGINS"):
            main.parse_cors_origins(unsafe)


def test_pending_report_target_uniqueness_index_is_declared():
    indexes = {index.name: index for index in main.Report.__table__.indexes}
    index = indexes["uq_community_reports_pending_target"]
    assert index.unique is True
    assert [column.name for column in index.columns] == ["reporter_id","target_type","target_id"]


def test_feed_and_comment_pagination_indexes_are_declared():
    post_indexes = {index.name for index in main.Post.__table__.indexes}
    comment_indexes = {index.name for index in main.Comment.__table__.indexes}
    assert "ix_community_posts_created_id" in post_indexes
    assert "ix_community_comments_post_created_id" in comment_indexes


def test_conversation_notification_and_moderation_ordering_indexes_are_declared():
    message_indexes = {index.name for index in main.DirectMessage.__table__.indexes}
    notification_indexes = {index.name for index in main.Notification.__table__.indexes}
    report_indexes = {index.name for index in main.Report.__table__.indexes}
    audit_indexes = {index.name for index in main.ReportAudit.__table__.indexes}
    assert "ix_community_messages_sender_recipient_created_id" in message_indexes
    assert "ix_community_messages_recipient_sender_created_id" in message_indexes
    assert "ix_community_notifications_recipient_unread" in notification_indexes
    assert "ix_community_notifications_recipient_created" in notification_indexes
    assert "ix_community_reports_status_created_id" in report_indexes
    assert "ix_community_report_audit_report_created_id" in audit_indexes



def test_feed_and_comment_ordering_use_id_as_a_stable_tiebreaker():
    from datetime import datetime, timezone
    from main import Comment, Post, SessionLocal

    owner_token=register("stableorderowner@example.com","stableorderowner")
    reader_token=register("stableorderreader@example.com","stableorderreader")
    owner={"Authorization":f"Bearer {owner_token}"}
    reader={"Authorization":f"Bearer {reader_token}"}

    older=client.post("/v1/posts",headers=owner,json={"body":"Tie-break post one","visibility":"public"})
    newer=client.post("/v1/posts",headers=owner,json={"body":"Tie-break post two","visibility":"public"})
    assert older.status_code==201 and newer.status_code==201

    post_id=older.json()["id"]
    first_comment=client.post(f"/v1/posts/{post_id}/comments",headers=owner,json={"body":"Tie-break comment one"})
    second_comment=client.post(f"/v1/posts/{post_id}/comments",headers=owner,json={"body":"Tie-break comment two"})
    assert first_comment.status_code==201 and second_comment.status_code==201

    tied_time=datetime(2025,1,1,tzinfo=timezone.utc)
    with SessionLocal() as db:
        for post_id_to_tie in (older.json()["id"],newer.json()["id"]):
            db.get(Post,post_id_to_tie).created_at=tied_time
        for comment_id in (first_comment.json()["id"],second_comment.json()["id"]):
            db.get(Comment,comment_id).created_at=tied_time
        db.commit()

    feed=client.get("/v1/feed",headers=reader)
    comments=client.get(f"/v1/posts/{post_id}/comments",headers=reader)
    assert feed.status_code==200 and comments.status_code==200
    relevant_post_ids={older.json()["id"],newer.json()["id"]}
    relevant_feed_ids=[
        item["id"] for item in feed.json()["items"] if item["id"] in relevant_post_ids
    ]
    assert relevant_feed_ids==[newer.json()["id"],older.json()["id"]]
    assert [item["id"] for item in comments.json()["items"]]==[
        first_comment.json()["id"],second_comment.json()["id"]
    ]


def test_authenticated_api_responses_are_never_cached():
    token=register("cache-policy@example.com","cachepolicy")
    headers={"Authorization":f"Bearer {token}"}

    profile=client.get("/v1/me",headers=headers)
    assert profile.status_code==200
    assert profile.headers["cache-control"]=="private, no-store, max-age=0"
    assert profile.headers["pragma"]=="no-cache"
    assert profile.headers["expires"]=="0"
    assert profile.headers["x-content-type-options"]=="nosniff"
    assert profile.headers["x-frame-options"]=="DENY"
    assert profile.headers["referrer-policy"]=="no-referrer"

    feed=client.get("/v1/feed",headers=headers)
    assert feed.status_code==200
    assert feed.headers["cache-control"]=="private, no-store, max-age=0"
    assert feed.headers["x-content-type-options"]=="nosniff"

def test_session_tokens_require_complete_and_strictly_typed_claims():
    from datetime import datetime, timedelta, timezone
    import jwt

    now=datetime.now(timezone.utc)
    valid={
        "sub":"1",
        "ver":0,
        "iat":now,
        "exp":now+timedelta(minutes=5),
    }
    malformed=[
        {key:value for key,value in valid.items() if key!="sub"},
        {key:value for key,value in valid.items() if key!="ver"},
        {key:value for key,value in valid.items() if key!="iat"},
        {key:value for key,value in valid.items() if key!="exp"},
        {**valid,"sub":"01"},
        {**valid,"sub":"1.0"},
        {**valid,"sub":"١"},
        {**valid,"sub":"0"},
        {**valid,"ver":True},
        {**valid,"ver":"0"},
        {**valid,"ver":-1},
        {**valid,"iat":str(int(now.timestamp()))},
        {**valid,"exp":str(int((now+timedelta(minutes=5)).timestamp()))},
        {**valid,"exp":now+timedelta(hours=2,seconds=1)},
        {**valid,"exp":now},
    ]

    for claims in malformed:
        token=jwt.encode(claims,main.JWT_SECRET,algorithm="HS256")
        response=client.get("/v1/me",headers={"Authorization":f"Bearer {token}"})
        assert response.status_code==401, claims
        assert response.json()=={"detail":"Invalid or expired session"}


def test_private_profiles_are_excluded_from_discovery_and_social_graph():
    private_token=register("privacyisolationwriter@example.com","privacyisolationwriter")
    viewer_token=register("privacyisolationviewer@example.com","privacyisolationviewer")
    private={"Authorization":f"Bearer {private_token}"}
    viewer={"Authorization":f"Bearer {viewer_token}"}
    private_id=client.get("/v1/me",headers=private).json()["id"]
    viewer_id=client.get("/v1/me",headers=viewer).json()["id"]

    # Establish an incoming follow edge while the profile is still public;
    # then make it private to test that graph/discovery re-check current privacy.
    assert client.post(f"/v1/users/{private_id}/follow",headers=viewer).status_code==204
    assert client.patch("/v1/me",headers=private,json={
        "display_name":"Hidden Writer Name",
        "bio":"Private biography",
        "profile_visibility":"private",
    }).status_code==200
    post=client.post("/v1/posts",headers=private,json={
        "body":"A public poem from a private-profile writer",
        "visibility":"public",
    })
    assert post.status_code==201

    discovery=client.get("/v1/discover/writers",headers=viewer)
    assert discovery.status_code==200, discovery.text
    assert all(item["user"]["id"]!=private_id for item in discovery.json()["items"])
    assert "Hidden Writer Name" not in discovery.text
    assert "Private biography" not in discovery.text

    graph=client.get("/v1/graph/me",headers=viewer)
    assert graph.status_code==200, graph.text
    assert all(node["id"]!=private_id for node in graph.json()["nodes"])
    assert all(edge["source"]!=private_id and edge["target"]!=private_id
        for edge in graph.json()["edges"])
    assert viewer_id in [node["id"] for node in graph.json()["nodes"]]

def test_deleted_report_target_can_be_dismissed_with_attributed_audit(monkeypatch):
    """A dangling polymorphic target cannot be actioned but can be closed transparently."""
    reporter_token=register("staletargetreporter@example.com","staletargetreporter")
    author_token=register("staletargetauthor@example.com","staletargetauthor")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    post=client.post("/v1/posts",headers=author,json={
        "body":"Target will be deleted after report submission","visibility":"public"
    })
    assert post.status_code==201, post.text
    post_id=post.json()["id"]
    created=client.post("/v1/reports",headers=reporter,json={
        "target_type":"post","target_id":post_id,"reason":"spam"
    })
    assert created.status_code==201, created.text
    report_id=created.json()["id"]
    moderator_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(moderator_id))

    deleted=client.delete(f"/v1/posts/{post_id}",headers=author)
    assert deleted.status_code==204, deleted.text

    queue=client.get("/v1/moderation/reports?status=pending",headers=reporter)
    assert queue.status_code==200, queue.text
    queued_report=next(item for item in queue.json()["items"] if item["id"]==report_id)
    assert queued_report["target_exists"] is False

    # The missing target must never be marked actioned; the moderator can still
    # close the stale report with an explicit dismissal and durable audit entry.
    actioned=client.patch(f"/v1/moderation/reports/{report_id}",headers=reporter,
        json={"status":"actioned","note":"Target disappeared."})
    assert actioned.status_code==409, actioned.text
    dismissed=client.patch(f"/v1/moderation/reports/{report_id}",headers=reporter,
        json={"status":"dismissed","note":"Target was deleted before review."})
    assert dismissed.status_code==200, dismissed.text
    assert dismissed.json()["status"]=="dismissed"

    audit=client.get(f"/v1/moderation/reports/{report_id}/audit",headers=reporter)
    assert audit.status_code==200, audit.text
    assert len(audit.json()["items"])==1
    entry=audit.json()["items"][0]
    assert entry["moderator"]["id"]==moderator_id
    assert entry["previous_status"]=="pending"
    assert entry["new_status"]=="dismissed"
    assert entry["note"]=="Target was deleted before review."

def test_social_read_endpoints_clamp_extreme_page_sizes():
    token=register("boundedpages@example.com","boundedpages")
    headers={"Authorization":f"Bearer {token}"}
    post=client.post("/v1/posts",headers=headers,json={
        "body":"A post used to verify bounded comment pagination.",
        "visibility":"public",
    })
    assert post.status_code==201, post.text
    post_id=post.json()["id"]

    bounded_endpoints=[
        ("/v1/feed",50),
        ("/v1/graph/me",100),
        ("/v1/discover/writers",50),
        ("/v1/feed/recommended",50),
        (f"/v1/posts/{post_id}/comments",100),
    ]
    for endpoint,maximum in bounded_endpoints:
        oversized=client.get(f"{endpoint}?limit=999999",headers=headers)
        assert oversized.status_code==200, (endpoint,oversized.text)
        assert oversized.json()["limit"]==maximum
        negative=client.get(f"{endpoint}?limit=-999",headers=headers)
        assert negative.status_code==200, (endpoint,negative.text)
        assert negative.json()["limit"]==1

def test_request_payload_limits_accept_exact_maximum_and_reject_overflow():
    author_token=register("payloadlimit_author@example.com","payloadlimit_author")
    member_token=register("payloadlimit_member@example.com","payloadlimit_member")
    author={"Authorization":f"Bearer {author_token}"}
    member={"Authorization":f"Bearer {member_token}"}

    post=client.post("/v1/posts",headers=author,json={"body":"Boundary test post","visibility":"public"})
    assert post.status_code==201, post.text
    post_id=post.json()["id"]

    # CommentIn permits exactly 1000 characters, but never 1001.
    exact_comment="c"*1000
    accepted_comment=client.post(f"/v1/posts/{post_id}/comments",headers=member,
        json={"body":exact_comment})
    assert accepted_comment.status_code==201, accepted_comment.text
    too_long_comment=client.post(f"/v1/posts/{post_id}/comments",headers=member,
        json={"body":exact_comment+"c"})
    assert too_long_comment.status_code==422

    # Direct messages are available only after an accepted friendship.
    member_id=client.get("/v1/me",headers=member).json()["id"]
    request=client.post(f"/v1/friend-requests/{member_id}",headers=author)
    assert request.status_code==201, request.text
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",
        headers=member).status_code==200

    exact_message="m"*4000
    accepted_message=client.post(f"/v1/messages/{member_id}",headers=author,
        json={"body":exact_message})
    assert accepted_message.status_code==201, accepted_message.text
    too_long_message=client.post(f"/v1/messages/{member_id}",headers=author,
        json={"body":exact_message+"m"})
    assert too_long_message.status_code==422

    # Report details have an independent 1000-character boundary.
    exact_report={"target_type":"post","target_id":post_id,"reason":"spam",
        "details":"d"*1000}
    accepted_report=client.post("/v1/reports",headers=member,json=exact_report)
    assert accepted_report.status_code==201, accepted_report.text
    too_long_report={**exact_report,"details":"d"*1001}
    rejected_report=client.post("/v1/reports",headers=member,json=too_long_report)
    assert rejected_report.status_code==422


def test_report_audit_history_is_bounded_and_paginated(monkeypatch):
    from datetime import datetime, timezone
    from main import ReportAudit, SessionLocal

    reporter_token=register("auditpage_reporter@example.com","auditpage_reporter")
    author_token=register("auditpage_author@example.com","auditpage_author")
    reporter={"Authorization":f"Bearer {reporter_token}"}
    author={"Authorization":f"Bearer {author_token}"}
    reporter_id=client.get("/v1/me",headers=reporter).json()["id"]
    monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS",str(reporter_id))
    post=client.post("/v1/posts",headers=author,json={
        "body":"A real target for audit pagination","visibility":"public"
    })
    assert post.status_code==201, post.text
    created=client.post("/v1/reports",headers=reporter,json={
        "target_type":"post","target_id":post.json()["id"],"reason":"spam"
    })
    assert created.status_code==201, created.text
    report_id=created.json()["id"]

    with SessionLocal() as db:
        for index in range(3):
            db.add(ReportAudit(report_id=report_id,moderator_id=reporter_id,
                previous_status="pending",new_status="reviewed",
                note=f"Audit entry {index}",created_at=datetime.now(timezone.utc)))
        db.commit()

    first=client.get(f"/v1/moderation/reports/{report_id}/audit?limit=1&offset=0",headers=reporter)
    assert first.status_code==200, first.text
    assert len(first.json()["items"])==1
    assert first.json()["limit"]==1 and first.json()["offset"]==0

    second=client.get(f"/v1/moderation/reports/{report_id}/audit?limit=1&offset=1",headers=reporter)
    assert second.status_code==200, second.text
    assert len(second.json()["items"])==1
    assert second.json()["items"][0]["id"]!=first.json()["items"][0]["id"]

    oversized=client.get(f"/v1/moderation/reports/{report_id}/audit?limit=999999&offset=-5",headers=reporter)
    assert oversized.status_code==200, oversized.text
    assert oversized.json()["limit"]==100 and oversized.json()["offset"]==0
    assert len(oversized.json()["items"])==3

 
def test_deleted_tombstone_marker_blocks_sessions_login_and_public_identity():
    from datetime import datetime, timezone
    from main import SessionLocal, User

    token=register("tombstoneguard@example.com","tombstoneguard")
    headers={"Authorization":f"Bearer {token}"}
    me=client.get("/v1/me",headers=headers)
    assert me.status_code==200
    user_id=me.json()["id"]

    with SessionLocal() as db:
        user=db.get(User,user_id)
        user.deleted_at=datetime.now(timezone.utc)
        user.is_active=False
        user.email_verified=False
        user.token_version+=1
        db.commit()
        tombstone=db.get(User,user_id)
        projected=main.public_user(tombstone)
        assert projected=={
            "id":user_id,
            "username":f"deleted-{user_id}",
            "display_name":"حساب محذوف",
            "bio":"",
            "profile_visibility":"private",
        }

    assert client.get("/v1/me",headers=headers).status_code==401
    login=client.post("/v1/auth/login",json={
        "email":"tombstoneguard@example.com",
        "password":"strong-test-password-123",
    })
    assert login.status_code==401


def test_deleted_at_is_present_in_sqlalchemy_and_forward_schema():
    from pathlib import Path
    assert "deleted_at" in main.User.__table__.columns
    schema=(Path(__file__).resolve().parents[1]/"schema.sql").read_text()
    assert "ALTER TABLE community_users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;" in schema
    assert "CREATE INDEX IF NOT EXISTS ix_community_users_deleted_at ON community_users(deleted_at);" in schema

 
def test_account_token_helpers_refuse_deleted_tombstones():
    from datetime import datetime, timezone
    from main import AccountToken, SessionLocal, User
    from account_token_lifecycle import issue_account_token, consume_account_token

    register("tombstonetoken@example.com","tombstonetoken")
    with SessionLocal() as db:
        user=db.scalar(select(User).where(User.email=="tombstonetoken@example.com"))
        raw=issue_account_token(db,user,AccountToken,"verify_email")
        db.commit()
        user.deleted_at=datetime.now(timezone.utc)
        user.is_active=False
        db.commit()
        assert consume_account_token(db,raw,AccountToken,User,"verify_email") is None
        db.rollback()
        with pytest.raises(ValueError,match="unavailable account"):
            issue_account_token(db,user,AccountToken,"reset_password")


def test_deleted_friend_conversation_is_read_only_and_redacts_deleted_sender():
    from datetime import datetime, timezone
    from main import SessionLocal, User, FriendRequest, DirectMessage

    owner_token=register("tombstoneowner@example.com","tombstoneowner")
    peer_token=register("tombstonepeer@example.com","tombstonepeer")
    owner={"Authorization":f"Bearer {owner_token}"}
    peer={"Authorization":f"Bearer {peer_token}"}
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    peer_id=client.get("/v1/me",headers=peer).json()["id"]

    request=client.post(f"/v1/friend-requests/{peer_id}",headers=owner)
    assert request.status_code==201
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=peer).status_code==200
    assert client.post(f"/v1/messages/{peer_id}",headers=owner,json={"body":"message from surviving member"}).status_code==201
    assert client.post(f"/v1/messages/{owner_id}",headers=peer,json={"body":"message from deleted member"}).status_code==201

    with SessionLocal() as db:
        deleted=db.get(User,peer_id)
        deleted.deleted_at=datetime.now(timezone.utc)
        deleted.is_active=False
        deleted.email_verified=False
        deleted.token_version+=1
        deleted.email=f"deleted-{peer_id}@invalid.example"
        deleted.username=f"deleted-{peer_id}"
        deleted.display_name="حساب محذوف"
        deleted.bio=""
        deleted.password_hash="!deleted!"
        db.query(FriendRequest).filter(
            ((FriendRequest.sender_id==owner_id)&(FriendRequest.recipient_id==peer_id)) |
            ((FriendRequest.sender_id==peer_id)&(FriendRequest.recipient_id==owner_id))
        ).delete(synchronize_session=False)
        db.commit()

    history=client.get(f"/v1/messages/{peer_id}",headers=owner)
    assert history.status_code==200, history.text
    assert [x["body"] for x in history.json()["items"]]==[
        "message from surviving member","[تم حذف محتوى الرسالة]"
    ]
    assert client.post(f"/v1/messages/{peer_id}",headers=owner,json={"body":"must not send"}).status_code==403
    assert client.get(f"/v1/messages/{owner_id}",headers=peer).status_code==401
    assert client.get("/v1/users/deleted-"+str(peer_id),headers=owner).status_code==404


def test_deleted_peer_without_existing_conversation_cannot_be_opened():
    from datetime import datetime, timezone
    from main import SessionLocal, User

    owner_token=register("tombstonenoconvo@example.com","tombstonenoconvo")
    peer_token=register("tombstoneempty@example.com","tombstoneempty")
    owner={"Authorization":f"Bearer {owner_token}"}
    peer_id=client.get("/v1/me",headers=peer_token and {"Authorization":f"Bearer {peer_token}"}).json()["id"]
    with SessionLocal() as db:
        deleted=db.get(User,peer_id)
        deleted.deleted_at=datetime.now(timezone.utc)
        deleted.is_active=False
        db.commit()
    assert client.get(f"/v1/messages/{peer_id}",headers=owner).status_code==403


def test_message_threads_include_deleted_history_as_read_only():
    from datetime import datetime, timezone
    from main import SessionLocal, User, FriendRequest

    owner_token=register("threadowner@example.com","threadowner")
    peer_token=register("threaddeleted@example.com","threaddeleted")
    owner={"Authorization":f"Bearer {owner_token}"}
    peer={"Authorization":f"Bearer {peer_token}"}
    owner_id=client.get("/v1/me",headers=owner).json()["id"]
    peer_id=client.get("/v1/me",headers=peer).json()["id"]
    request=client.post(f"/v1/friend-requests/{peer_id}",headers=owner)
    assert client.post(f"/v1/friend-requests/{request.json()['id']}/accept",headers=peer).status_code==200
    assert client.post(f"/v1/messages/{peer_id}",headers=owner,json={"body":"history remains"}).status_code==201
    with SessionLocal() as db:
        deleted=db.get(User,peer_id)
        deleted.deleted_at=datetime.now(timezone.utc)
        deleted.is_active=False
        deleted.token_version+=1
        deleted.username=f"deleted-{peer_id}"
        deleted.display_name="حساب محذوف"
        deleted.email=f"deleted-{peer_id}@invalid.example"
        deleted.password_hash="!deleted!"
        db.query(FriendRequest).filter(
            ((FriendRequest.sender_id==owner_id)&(FriendRequest.recipient_id==peer_id)) |
            ((FriendRequest.sender_id==peer_id)&(FriendRequest.recipient_id==owner_id))
        ).delete(synchronize_session=False)
        db.commit()
    threads=client.get("/v1/messages/threads",headers=owner)
    assert threads.status_code==200
    entry=next(x for x in threads.json()["items"] if x["peer"]["id"]==peer_id)
    assert entry["read_only"] is True
    assert entry["peer"]["display_name"]=="حساب محذوف"
    history=client.get(f"/v1/messages/{peer_id}",headers=owner)
    assert history.status_code==200 and history.json()["read_only"] is True


def test_account_deletion_tombstones_identity_and_preserves_shared_evidence():
    from main import (SessionLocal, User, Post, Comment, Reaction, Follow, Block,
        FriendRequest, DirectMessage, Notification, Report, ReportAudit)
    token=register("erase-me@example.com","erasewriter")
    peer_token=register("erase-peer@example.com","erasepeer")
    moderator_token=register("erase-mod@example.com","erasemod")
    headers={"Authorization":f"Bearer {token}"}
    peer_headers={"Authorization":f"Bearer {peer_token}"}
    moderator_id=client.get("/v1/me",headers={"Authorization":f"Bearer {moderator_token}"}).json()["id"]
    user_id=client.get("/v1/me",headers=headers).json()["id"]
    peer_id=client.get("/v1/me",headers=peer_headers).json()["id"]

    with SessionLocal() as db:
        own_post=Post(author_id=user_id,title="Private draft",body="erase this post")
        peer_post=Post(author_id=peer_id,title="Peer post",body="keep this post")
        db.add_all([own_post,peer_post]); db.flush()
        own_comment=Comment(post_id=peer_post.id,author_id=user_id,body="erase this comment")
        db.add(own_comment); db.flush()
        report=Report(reporter_id=user_id,target_type="post",target_id=peer_post.id,
            reason="spam",details="report evidence")
        db.add(report); db.flush()
        audit=ReportAudit(report_id=report.id,moderator_id=moderator_id,
            previous_status="pending",new_status="reviewed",note="moderator evidence")
        db.add_all([
            Reaction(post_id=peer_post.id,user_id=user_id),
            Follow(follower_id=user_id,followed_id=peer_id),
            Block(blocker_id=peer_id,blocked_id=user_id),
            FriendRequest(sender_id=user_id,recipient_id=peer_id,status="rejected"),
            DirectMessage(sender_id=user_id,recipient_id=peer_id,body="erase my message"),
            DirectMessage(sender_id=peer_id,recipient_id=user_id,body="keep peer message"),
            Notification(recipient_id=peer_id,actor_id=user_id,kind="comment",object_id=peer_post.id,related_id=own_comment.id),
            Notification(recipient_id=user_id,actor_id=peer_id,kind="follow"),
            audit,
        ])
        db.commit()
        own_post_id=own_post.id
        peer_post_id=peer_post.id
        own_comment_id=own_comment.id
        report_id=report.id
        audit_id=audit.id

    wrong=client.request("DELETE","/v1/me",headers=headers,json={"current_password":"wrong-password-123"})
    assert wrong.status_code==400
    assert client.get("/v1/me",headers=headers).status_code==200

    deleted=client.request("DELETE","/v1/me",headers=headers,json={"current_password":"strong-test-password-123"})
    assert deleted.status_code==204
    assert client.get("/v1/me",headers=headers).status_code==401
    assert client.get("/v1/me/export",headers=headers).status_code==401
    assert client.post("/v1/auth/login",json={"email":"erase-me@example.com","password":"strong-test-password-123"}).status_code==401

    with SessionLocal() as db:
        tombstone=db.get(User,user_id)
        assert tombstone.deleted_at is not None and tombstone.is_active is False
        assert tombstone.email==f"deleted-{user_id}@deleted.invalid"
        assert tombstone.username==f"deleted-{user_id}"
        assert tombstone.display_name=="حساب محذوف"
        assert tombstone.bio=="" and tombstone.profile_visibility=="private"
        assert db.get(Post,own_post_id) is None
        assert db.get(Comment,own_comment_id) is None
        assert db.get(Post,peer_post_id) is not None
        assert db.scalar(select(Reaction.id).where(Reaction.user_id==user_id)) is None
        assert db.scalar(select(Follow.id).where(Follow.follower_id==user_id)) is None
        assert db.scalar(select(Block.id).where(Block.blocked_id==user_id)) is None
        assert db.scalar(select(FriendRequest.id).where(FriendRequest.sender_id==user_id)) is None
        messages=db.scalars(select(DirectMessage).where(
            (DirectMessage.sender_id==user_id)|(DirectMessage.recipient_id==user_id)
        ).order_by(DirectMessage.id)).all()
        assert [m.body for m in messages]==["[تم حذف محتوى الرسالة]","keep peer message"]
        assert db.scalar(select(Notification.id).where(
            (Notification.recipient_id==user_id)|(Notification.actor_id==user_id)
        )) is None
        assert db.get(Report,report_id).reporter_id==user_id
        assert db.get(ReportAudit,audit_id).moderator_id==moderator_id

    reused=client.post("/v1/auth/register",json={
        "email":"erase-me@example.com","username":"erasewriter",
        "display_name":"Replacement Writer","password":"strong-test-password-456"
    })
    assert reused.status_code==201, reused.text
    reserved=client.post("/v1/auth/register",json={
        "email":"reserved@example.com","username":f"deleted-{user_id}",
        "display_name":"Reserved Name","password":"strong-test-password-456"
    })
    assert reserved.status_code==422


def test_account_deletion_rolls_back_every_change_on_failure(monkeypatch):
    from main import SessionLocal, User, Post, DirectMessage
    token=register("rollback-delete@example.com","rollbackwriter")
    peer_token=register("rollback-peer@example.com","rollbackpeer")
    headers={"Authorization":f"Bearer {token}"}
    user_id=client.get("/v1/me",headers=headers).json()["id"]
    peer_id=client.get("/v1/me",headers={"Authorization":f"Bearer {peer_token}"}).json()["id"]
    with SessionLocal() as db:
        post=Post(author_id=user_id,title="Keep me",body="must survive rollback")
        db.add(post); db.flush()
        message=DirectMessage(sender_id=user_id,recipient_id=peer_id,body="must remain intact")
        db.add(message); db.commit()
        post_id=post.id
        message_id=message.id

    original=main.apply_account_deletion
    def fail_after_mutations(db,user):
        original(db,user)
        raise RuntimeError("injected deletion failure")
    monkeypatch.setattr(main,"apply_account_deletion",fail_after_mutations)
    response=client.request("DELETE","/v1/me",headers=headers,json={
        "current_password":"strong-test-password-123"
    })
    assert response.status_code==500
    assert client.get("/v1/me",headers=headers).status_code==200
    with SessionLocal() as db:
        account=db.get(User,user_id)
        assert account.deleted_at is None and account.is_active is True
        assert db.get(Post,post_id) is not None
        assert db.get(DirectMessage,message_id).body=="must remain intact"


def test_account_deletion_avoids_preexisting_tombstone_placeholder_collisions():
    from main import SessionLocal, User
    token=register("placeholder-collision@example.com","placeholderowner")
    headers={"Authorization":f"Bearer {token}"}
    user_id=client.get("/v1/me",headers=headers).json()["id"]
    with SessionLocal() as db:
        legacy=User(
            email=f"deleted-{user_id}@deleted.invalid",
            username=f"deleted-{user_id}",
            display_name="Legacy Reserved Collision",
            password_hash="test-only",
        )
        db.add(legacy)
        db.commit()
        legacy_id=legacy.id

    response=client.request("DELETE","/v1/me",headers=headers,json={
        "current_password":"strong-test-password-123"
    })
    assert response.status_code==204
    with SessionLocal() as db:
        tombstone=db.get(User,user_id)
        assert tombstone.deleted_at is not None
        assert tombstone.username.startswith(f"deleted-{user_id}-")
        assert tombstone.email.startswith(f"deleted-{user_id}-")
        assert tombstone.username!="deleted-"+str(user_id)
        assert tombstone.email!=f"deleted-{user_id}@deleted.invalid"
        db.delete(db.get(User,legacy_id))
        db.commit()

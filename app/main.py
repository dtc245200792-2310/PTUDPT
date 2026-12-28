import asyncio
import hashlib
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

import aio_pika
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.domain import advance_order, calculate_total, set_order_status, summarize_orders, utc_now, undo_order_status
from app.messaging import declare_messaging, publish_order, publish_status
from app.storage import (
    change_user_password,
    count_admins,
    count_users,
    create_session,
    create_user,
    delete_order,
    delete_session,
    delete_user,
    get_order as read_order,
    get_session_user,
    get_user_by_username,
    initialize_database,
    list_users,
    list_orders as read_orders,
    save_order,
    update_user,
)


DATABASE_PATH = os.getenv("DATABASE_PATH", "data/orders.db")
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost/")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database(DATABASE_PATH)
    connection = None
    for attempt in range(30):
        try:
            connection = await aio_pika.connect_robust(RABBITMQ_URL)
            break
        except Exception:
            if attempt == 29:
                raise
            await asyncio.sleep(1)
    channel = await connection.channel()
    await declare_messaging(channel)
    app.state.rabbit_channel = channel
    yield
    await connection.close()


app = FastAPI(title="Mạch Đơn", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class OrderItem(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=999)
    unit_price: float = Field(ge=0, le=1_000_000_000)


class OrderRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=100)
    customer_email: str = Field(min_length=3, max_length=254)
    items: Annotated[list[OrderItem], Field(min_length=1, max_length=20)]


class StatusRequest(BaseModel):
    status: str


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(default="", max_length=100)


class PasswordRequest(BaseModel):
    old_password: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(default="staff")


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    role: str | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)


SESSION_COOKIE = "mach_don_session"


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, salt, expected = password_hash.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
        return secrets.compare_digest(actual, expected)
    except ValueError:
        return False


def require_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Bạn cần đăng nhập")
    user = get_session_user(DATABASE_PATH, token)
    if not user:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn")
    if datetime.fromisoformat(user["expires_at"]) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn")
    return user


def require_admin(request: Request) -> dict:
    user = require_user(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Chức năng chỉ dành cho quản trị viên")
    return user


@app.get("/")
async def home():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.post("/orders", status_code=201)
async def create_order(payload: OrderRequest, request: Request):
    require_user(request)
    now = utc_now()
    items = [item.model_dump() for item in payload.items]
    order = {
        "id": f"DH-{uuid4().hex[:8].upper()}",
        "customer_name": payload.customer_name.strip(),
        "customer_email": payload.customer_email.strip(),
        "items": items,
        "total": calculate_total(items),
        "status": "pending",
        "created_at": now,
        "updated_at": now,
        "timeline": [{"status": "pending", "at": now}],
    }
    await run_in_threadpool(save_order, DATABASE_PATH, order)
    try:
        await publish_order(request.app.state.rabbit_channel, order)
    except Exception as error:
        order = advance_order(order, "failed")
        await run_in_threadpool(save_order, DATABASE_PATH, order)
        raise HTTPException(status_code=503, detail="Không thể đưa đơn vào hàng đợi") from error
    return order


@app.get("/orders")
async def list_orders(request: Request, search: str = "", status: str = ""):
    require_user(request)
    if status and status not in ("pending", "processing", "completed", "failed"):
        raise HTTPException(status_code=400, detail="Trạng thái lọc không hợp lệ")
    return await run_in_threadpool(read_orders, DATABASE_PATH, search, status)


@app.get("/orders/stats")
async def order_stats(request: Request, period: str = "day"):
    require_user(request)
    if period not in ("day", "month", "year"):
        raise HTTPException(status_code=400, detail="Kỳ thống kê không hợp lệ")
    orders = await run_in_threadpool(read_orders, DATABASE_PATH)
    return summarize_orders(orders, period)


@app.get("/orders/{order_id}")
async def get_order(order_id: str, request: Request):
    require_user(request)
    order = await run_in_threadpool(read_order, DATABASE_PATH, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    return order


@app.delete("/orders/{order_id}", status_code=204)
async def remove_order(order_id: str, request: Request):
    require_admin(request)
    deleted = await run_in_threadpool(delete_order, DATABASE_PATH, order_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    return None


@app.patch("/orders/{order_id}/status")
async def update_order_status(order_id: str, payload: StatusRequest, request: Request):
    user = require_user(request)
    order = await run_in_threadpool(read_order, DATABASE_PATH, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    try:
        order = set_order_status(order, payload.status, user["display_name"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    await run_in_threadpool(save_order, DATABASE_PATH, order)
    try:
        await publish_status(request.app.state.rabbit_channel, order)
    except Exception:
        pass
    return order


@app.post("/auth/register")
async def register(payload: AuthRequest, response: Response):
    username = payload.username.strip().lower()
    if not username.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Tên đăng nhập chỉ gồm chữ, số, '-' hoặc '_'")
    if await run_in_threadpool(count_users, DATABASE_PATH):
        raise HTTPException(status_code=403, detail="Đã có tài khoản trong hệ thống. Hãy đăng nhập.")
    display_name = payload.display_name.strip() or username
    user = await run_in_threadpool(create_user, DATABASE_PATH, username, display_name, hash_password(payload.password), "admin", utc_now())
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    await run_in_threadpool(create_session, DATABASE_PATH, token, user["id"], expires.isoformat())
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=7 * 24 * 60 * 60)
    return user


@app.post("/auth/login")
async def login(payload: AuthRequest, response: Response):
    user = await run_in_threadpool(get_user_by_username, DATABASE_PATH, payload.username)
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Sai tên đăng nhập hoặc mật khẩu")
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    await run_in_threadpool(create_session, DATABASE_PATH, token, user["id"], expires.isoformat())
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=7 * 24 * 60 * 60)
    return {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"]}


@app.post("/auth/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await run_in_threadpool(delete_session, DATABASE_PATH, token)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/auth/me")
async def auth_me(request: Request):
    user = require_user(request)
    return {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"]}


@app.post("/auth/password")
async def update_password(payload: PasswordRequest, request: Request):
    user = require_user(request)
    account = await run_in_threadpool(get_user_by_username, DATABASE_PATH, user["username"])
    if not account or not verify_password(payload.old_password, account["password_hash"]):
        raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không đúng")
    await run_in_threadpool(change_user_password, DATABASE_PATH, user["id"], hash_password(payload.new_password))
    return {"ok": True}


@app.post("/orders/{order_id}/undo")
async def undo_order(order_id: str, request: Request):
    user = require_user(request)
    order = await run_in_threadpool(read_order, DATABASE_PATH, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Không tìm thấy đơn hàng")
    try:
        order = undo_order_status(order, user["display_name"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    await run_in_threadpool(save_order, DATABASE_PATH, order)
    try:
        await publish_status(request.app.state.rabbit_channel, order)
    except Exception:
        pass
    return order


@app.post("/users", status_code=201)
async def create_user_account(payload: UserCreateRequest, request: Request):
    require_admin(request)
    username = payload.username.strip().lower()
    if not username.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Tên đăng nhập chỉ gồm chữ, số, '-' hoặc '_'")
    if await run_in_threadpool(get_user_by_username, DATABASE_PATH, username):
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    display_name = payload.display_name.strip() or username
    user = await run_in_threadpool(create_user, DATABASE_PATH, username, display_name, hash_password(payload.password), payload.role, utc_now())
    return {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"]}


@app.patch("/users/{user_id}")
async def update_user_account(user_id: str, payload: UserUpdateRequest, request: Request):
    require_admin(request)
    updates = payload.model_dump(exclude_unset=True)
    if "password" in updates:
        updates["password_hash"] = hash_password(updates.pop("password"))
    user = await run_in_threadpool(update_user, DATABASE_PATH, user_id, updates)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")
    return {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"]}


@app.get("/users")
async def list_users_endpoint(request: Request, search: str = "", role: str = ""):
    require_admin(request)
    if role and role not in ("admin", "staff"):
        raise HTTPException(status_code=400, detail="Vai trò lọc không hợp lệ")
    return await run_in_threadpool(list_users, DATABASE_PATH, search, role)


@app.get("/admin/users")
async def admin_list_users(request: Request):
    require_admin(request)
    return await run_in_threadpool(list_users, DATABASE_PATH)


@app.post("/admin/users", status_code=201)
async def admin_create_user(payload: UserCreateRequest, request: Request):
    require_admin(request)
    username = payload.username.strip().lower()
    if not username.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Tên đăng nhập chỉ gồm chữ, số, '-' hoặc '_'")
    if payload.role not in ("admin", "staff"):
        raise HTTPException(status_code=400, detail="Vai trò không hợp lệ")
    if await run_in_threadpool(get_user_by_username, DATABASE_PATH, username):
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    display_name = payload.display_name.strip()
    user = await run_in_threadpool(create_user, DATABASE_PATH, username, display_name, hash_password(payload.password), payload.role, utc_now())
    return user


@app.patch("/admin/users/{user_id}")
async def admin_update_user(user_id: int, payload: UserUpdateRequest, request: Request):
    admin = require_admin(request)
    users = await run_in_threadpool(list_users, DATABASE_PATH)
    target = next((item for item in users if item["id"] == user_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
    if payload.role is not None:
        if payload.role not in ("admin", "staff"):
            raise HTTPException(status_code=400, detail="Vai trò không hợp lệ")
        if target["role"] == "admin" and payload.role != "admin":
            admin_count = await run_in_threadpool(count_admins, DATABASE_PATH)
            if admin_count <= 1:
                raise HTTPException(status_code=400, detail="Không thể hạ quyền quản trị viên cuối cùng")
    password_hash = hash_password(payload.password) if payload.password else None
    updated = await run_in_threadpool(
        update_user,
        DATABASE_PATH,
        user_id,
        payload.display_name.strip() if payload.display_name is not None else None,
        payload.role,
        password_hash,
    )
    return updated


@app.delete("/admin/users/{user_id}", status_code=204)
async def admin_delete_user(user_id: int, request: Request):
    admin = require_admin(request)
    if admin["id"] == user_id:
        raise HTTPException(status_code=400, detail="Không thể xóa tài khoản đang đăng nhập")
    users = await run_in_threadpool(list_users, DATABASE_PATH)
    target = next((item for item in users if item["id"] == user_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
    if target["role"] == "admin":
        admin_count = await run_in_threadpool(count_admins, DATABASE_PATH)
        if admin_count <= 1:
            raise HTTPException(status_code=400, detail="Không thể xóa quản trị viên cuối cùng")
    deleted = await run_in_threadpool(delete_user, DATABASE_PATH, user_id)
    return None

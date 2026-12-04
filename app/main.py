"""학원장부: 출결·수납. 학원(테넌트) 격리는 앱이 아니라 PostgreSQL RLS가 최종적으로 보장한다.
인증은 두 가지: 학원 API 토큰(원장 권한, 시험·연동용)과 화면 로그인 세션(원장·강사·학생 역할).
"""
import hashlib, json, os, secrets, socket
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import psycopg
import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

pool = ConnectionPool(os.environ["DATABASE_URL"], min_size=2, max_size=10, open=True)
cache = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=0.2, socket_connect_timeout=0.2)
HOST = socket.gethostname()
STATIC = Path(__file__).parent / "static"
SESSION_HOURS = 8
app = FastAPI(title="hakwon", docs_url=None, redoc_url=None, openapi_url=None)  # API 문서는 외부에 노출하지 않는다


def cache_get(key):
    try:
        v = cache.get(key)
        return json.loads(v) if v else None
    except redis.RedisError:
        return None  # 캐시 장애 → DB로 폴백 (SPOF 아님)


def cache_set(key, value, ttl=10):
    try:
        cache.set(key, json.dumps(value), ex=ttl)
    except redis.RedisError:
        pass


def cache_del(key):
    try:
        cache.delete(key)
    except redis.RedisError:
        pass


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


@dataclass
class Who:
    tid: int
    role: str                  # owner | teacher | student
    name: str
    tenant: str
    uid: int | None = None     # None = API 토큰
    sid: int | None = None     # 학생 본인 원생 번호


def who(authorization: str = Header(default="")) -> Who:
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "missing token")
    digest = sha(token)
    with pool.connection() as conn:
        row = conn.execute("SELECT id, name FROM tenants WHERE token_hash = %s", (digest,)).fetchone()
        if row:
            return Who(row[0], "owner", "API", row[1])
        row = conn.execute(
            "SELECT u.tenant_id, u.role, u.name, t.name, u.id, u.student_id FROM sessions s "
            "JOIN users u ON u.id = s.user_id JOIN tenants t ON t.id = u.tenant_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()", (digest,)).fetchone()
    if not row:
        raise HTTPException(401, "invalid token")
    return Who(*row)


def role(*allowed):
    def dep(w: Who = Depends(who)) -> Who:
        if w.role not in allowed:
            raise HTTPException(403, "forbidden")
        return w
    return dep


owner = role("owner")
staff = role("owner", "teacher")


def run(tid, fn):
    """학원 컨텍스트를 건 트랜잭션. RLS 정책이 app.tenant_id로 행을 거른다."""
    conn = pool.getconn()
    try:
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tid),))
        out = fn(conn)
        conn.commit()
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def audit(c, tid, action, detail):
    c.execute("INSERT INTO audit_log (tenant_id, action, detail) VALUES (%s, %s, %s)", (tid, action, json.dumps(detail)))


# ── 화면 (정적 파일). 인라인 스크립트 없이 /app.js만 허용하는 CSP, 값은 textContent로만 넣는다(XSS 차단).
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
SEC = {"Content-Security-Policy": CSP, "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


@app.get("/")
def page():
    return FileResponse(STATIC / "index.html", headers=SEC)


@app.get("/app.js")
def page_js():
    return FileResponse(STATIC / "app.js", media_type="text/javascript", headers=SEC)


@app.get("/app.css")
def page_css():
    return FileResponse(STATIC / "app.css", media_type="text/css", headers=SEC)


@app.get("/healthz")
def healthz():
    return {"ok": True, "host": HOST}


@app.get("/readyz")
def readyz():
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"ok": True, "host": HOST}


# ── 로그인
class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


MAX_FAILS = 5  # 아이디별 15분에 5번 틀리면 잠근다(대입 공격 방지). Redis 장애 시에는 잠금 없이 동작한다.


def fails(username, add=False):
    key = f"loginfail:{sha(username)}"
    try:
        if add:
            n = cache.incr(key)
            cache.expire(key, 900)
            return n
        return int(cache.get(key) or 0)
    except redis.RedisError:
        return 0


@app.post("/auth/login")
def login(body: Login, request: Request):
    if fails(body.username) >= MAX_FAILS:
        raise HTTPException(429, "로그인 시도가 너무 많습니다. 15분 뒤 다시 시도하세요")
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT u.id, u.tenant_id, u.role, u.name, t.name, u.pw_hash = crypt(%s, u.pw_hash) "
            "FROM users u JOIN tenants t ON t.id = u.tenant_id WHERE u.username = %s",
            (body.password, body.username)).fetchone()
        if not row:
            conn.execute("SELECT crypt(%s, gen_salt('bf', 10))", (body.password,))  # 없는 아이디도 같은 시간이 걸리게
        if not row or not row[5]:
            fails(body.username, add=True)
            raise HTTPException(401, "아이디 또는 비밀번호가 올바르지 않습니다")
        token = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at < now()", (row[0],))
        conn.execute("INSERT INTO sessions VALUES (%s, %s, now() + make_interval(hours => %s))",
                     (sha(token), row[0], SESSION_HOURS))
    run(row[1], lambda c: audit(c, row[1], "login", {"user": row[0], "ip": request.headers.get("x-forwarded-for", "")}))
    return {"token": token, "role": row[2], "name": row[3], "tenant": row[4]}


@app.post("/auth/logout", status_code=204)
def logout(authorization: str = Header(default="")):
    with pool.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (sha(authorization.removeprefix("Bearer ").strip()),))


@app.get("/me")
def me(w: Who = Depends(who)):
    return {"role": w.role, "name": w.name, "tenant": w.tenant, "host": HOST}


# ── 원장·강사
@app.get("/students")
def students(w: Who = Depends(staff)):
    key = f"students:{w.tid}"
    state = "hit"
    if (items := cache_get(key)) is None:
        rows = run(w.tid, lambda c: c.execute("SELECT id, name, class, unpaid FROM students ORDER BY id").fetchall())
        items = [{"id": i, "name": n, "class": k, "unpaid": u} for i, n, k, u in rows]
        cache_set(key, items)
        state = "miss"
    if w.role != "owner":  # 강사는 수납 정보를 받지 않는다
        items = [{**x, "unpaid": None} for x in items]
    return {"host": HOST, "cache": state, "items": items}


@app.get("/students/all-tenants")
def students_unscoped(w: Who = Depends(staff)):
    """보안 시험용: 학원 필터 없이 전체를 조회해도 RLS 때문에 내 학원 행만 나와야 한다."""
    rows = run(w.tid, lambda c: c.execute("SELECT tenant_id, count(*) FROM students GROUP BY tenant_id").fetchall())
    return {"visible_tenants": {str(t): n for t, n in rows}}


class Checkin(BaseModel):
    student_id: int = Field(gt=0)
    kind: Literal["in", "out"] = "in"


@app.post("/attendance", status_code=201)
def checkin(body: Checkin, w: Who = Depends(staff)):
    def tx(c):
        if not c.execute("SELECT 1 FROM students WHERE id = %s", (body.student_id,)).fetchone():
            raise HTTPException(404, "unknown student")  # 다른 학원 학생도 RLS로 안 보여 404
        aid = c.execute("INSERT INTO attendance (tenant_id, student_id, kind) VALUES (%s, %s, %s) RETURNING id",
                        (w.tid, body.student_id, body.kind)).fetchone()[0]
        audit(c, w.tid, "attendance", {"id": aid, "student": body.student_id, "kind": body.kind, "by": w.uid})
        return aid
    return {"host": HOST, "attendance_id": run(w.tid, tx)}


@app.get("/attendance")
def list_attendance(w: Who = Depends(staff)):
    rows = run(w.tid, lambda c: c.execute(
        "SELECT id, student_id, kind, at FROM attendance ORDER BY id DESC LIMIT 20").fetchall())
    return {"host": HOST, "items": [{"id": i, "student_id": s, "kind": k, "at": a.isoformat()} for i, s, k, a in rows]}


@app.get("/attendance/today")
def attendance_today(w: Who = Depends(staff)):
    """원생별 오늘 마지막 출결(출결 체크 화면용). 날짜 경계는 한국 시간."""
    rows = run(w.tid, lambda c: c.execute(
        "SELECT DISTINCT ON (student_id) student_id, kind, at FROM attendance "
        "WHERE at >= (date_trunc('day', now() AT TIME ZONE 'Asia/Seoul') AT TIME ZONE 'Asia/Seoul') "
        "ORDER BY student_id, id DESC").fetchall())
    return {"host": HOST, "items": {str(s): {"kind": k, "at": a.isoformat()} for s, k, a in rows}}


class Payment(BaseModel):
    student_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=2_000_000)


@app.post("/payments", status_code=201)
def pay(body: Payment, w: Who = Depends(owner)):
    def tx(c):
        row = c.execute("UPDATE students SET unpaid = unpaid - %s WHERE id = %s AND unpaid >= %s RETURNING unpaid",
                        (body.amount, body.student_id, body.amount)).fetchone()
        if not row:
            raise HTTPException(409, "unknown student or overpayment")  # 원자적 차감: 초과 수납 방지
        pid = c.execute("INSERT INTO payments (tenant_id, student_id, amount) VALUES (%s, %s, %s) RETURNING id",
                        (w.tid, body.student_id, body.amount)).fetchone()[0]
        audit(c, w.tid, "payment", {"id": pid, "student": body.student_id, "amount": body.amount, "by": w.uid})
        return pid, row[0]
    try:
        pid, left = run(w.tid, tx)
    except psycopg.Error:
        raise HTTPException(503, "db error")
    cache_del(f"students:{w.tid}")
    return {"host": HOST, "payment_id": pid, "unpaid_left": left}


@app.get("/payments")
def list_payments(w: Who = Depends(owner)):
    rows = run(w.tid, lambda c: c.execute(
        "SELECT id, student_id, amount, at FROM payments ORDER BY id DESC LIMIT 20").fetchall())
    return {"host": HOST, "items": [{"id": i, "student_id": s, "amount": m, "at": a.isoformat()} for i, s, m, a in rows]}


# ── 학생 본인: 자기 원생 번호의 행만 조회한다 (학원 격리는 RLS, 학생 간 격리는 이 WHERE)
@app.get("/my")
def my(w: Who = Depends(role("student"))):
    def tx(c):
        st = c.execute("SELECT name, class, unpaid FROM students WHERE id = %s", (w.sid,)).fetchone()
        att = c.execute("SELECT kind, at FROM attendance WHERE student_id = %s ORDER BY id DESC LIMIT 30", (w.sid,)).fetchall()
        pay = c.execute("SELECT amount, at FROM payments WHERE student_id = %s ORDER BY id DESC LIMIT 10", (w.sid,)).fetchall()
        return st, att, pay
    st, att, pay = run(w.tid, tx)
    return {"host": HOST, "name": st[0], "class": st[1], "unpaid": st[2], "tenant": w.tenant,
            "attendance": [{"kind": k, "at": a.isoformat()} for k, a in att],
            "payments": [{"amount": m, "at": a.isoformat()} for m, a in pay]}

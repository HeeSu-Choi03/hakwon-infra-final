"""학원장부 API: 출결·수납. 학원(테넌트) 격리는 앱이 아니라 PostgreSQL RLS가 최종적으로 보장한다."""
import hashlib, json, os, socket
from typing import Literal

import psycopg
import redis
from fastapi import Depends, FastAPI, Header, HTTPException
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

pool = ConnectionPool(os.environ["DATABASE_URL"], min_size=2, max_size=10, open=True)
cache = redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=0.2, socket_connect_timeout=0.2)
HOST = socket.gethostname()
app = FastAPI(title="hakwon")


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


def tenant_id(authorization: str = Header(default="")) -> int:
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "missing token")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with pool.connection() as conn:
        row = conn.execute("SELECT id FROM tenants WHERE token_hash = %s", (digest,)).fetchone()
    if not row:
        raise HTTPException(401, "invalid token")
    return row[0]


def tenant_conn(tid: int):
    """학원 컨텍스트를 건 트랜잭션. RLS 정책이 app.tenant_id로 행을 거른다."""
    conn = pool.getconn()
    conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tid),))
    return conn


def run(tid, fn):
    conn = tenant_conn(tid)
    try:
        out = fn(conn)
        conn.commit()
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


@app.get("/healthz")
def healthz():
    return {"ok": True, "host": HOST}


@app.get("/readyz")
def readyz():
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"ok": True, "host": HOST}


@app.get("/students")
def students(tid: int = Depends(tenant_id)):
    key = f"students:{tid}"
    if (hit := cache_get(key)) is not None:
        return {"host": HOST, "cache": "hit", "items": hit}
    rows = run(tid, lambda c: c.execute("SELECT id, name, class, unpaid FROM students ORDER BY id").fetchall())
    items = [{"id": i, "name": n, "class": k, "unpaid": u} for i, n, k, u in rows]
    cache_set(key, items)
    return {"host": HOST, "cache": "miss", "items": items}


@app.get("/students/all-tenants")
def students_unscoped(tid: int = Depends(tenant_id)):
    """보안 시험용: 학원 필터 없이 전체를 조회해도 RLS 때문에 내 학원 행만 나와야 한다."""
    rows = run(tid, lambda c: c.execute("SELECT tenant_id, count(*) FROM students GROUP BY tenant_id").fetchall())
    return {"visible_tenants": {str(t): n for t, n in rows}}


class Checkin(BaseModel):
    student_id: int = Field(gt=0)
    kind: Literal["in", "out"] = "in"


@app.post("/attendance", status_code=201)
def checkin(body: Checkin, tid: int = Depends(tenant_id)):
    def tx(c):
        if not c.execute("SELECT 1 FROM students WHERE id = %s", (body.student_id,)).fetchone():
            raise HTTPException(404, "unknown student")  # 다른 학원 학생도 RLS로 안 보여 404
        aid = c.execute("INSERT INTO attendance (tenant_id, student_id, kind) VALUES (%s, %s, %s) RETURNING id",
                        (tid, body.student_id, body.kind)).fetchone()[0]
        c.execute("INSERT INTO audit_log (tenant_id, action, detail) VALUES (%s, 'attendance', %s)",
                  (tid, json.dumps({"id": aid, "student": body.student_id, "kind": body.kind})))
        return aid
    return {"host": HOST, "attendance_id": run(tid, tx)}


@app.get("/attendance")
def list_attendance(tid: int = Depends(tenant_id)):
    rows = run(tid, lambda c: c.execute(
        "SELECT id, student_id, kind, at FROM attendance ORDER BY id DESC LIMIT 20").fetchall())
    return {"host": HOST, "items": [{"id": i, "student_id": s, "kind": k, "at": a.isoformat()} for i, s, k, a in rows]}


class Payment(BaseModel):
    student_id: int = Field(gt=0)
    amount: int = Field(gt=0, le=2_000_000)


@app.post("/payments", status_code=201)
def pay(body: Payment, tid: int = Depends(tenant_id)):
    def tx(c):
        row = c.execute("UPDATE students SET unpaid = unpaid - %s WHERE id = %s AND unpaid >= %s RETURNING unpaid",
                        (body.amount, body.student_id, body.amount)).fetchone()
        if not row:
            raise HTTPException(409, "unknown student or overpayment")  # 원자적 차감: 초과 수납 방지
        pid = c.execute("INSERT INTO payments (tenant_id, student_id, amount) VALUES (%s, %s, %s) RETURNING id",
                        (tid, body.student_id, body.amount)).fetchone()[0]
        c.execute("INSERT INTO audit_log (tenant_id, action, detail) VALUES (%s, 'payment', %s)",
                  (tid, json.dumps({"id": pid, "student": body.student_id, "amount": body.amount})))
        return pid, row[0]
    try:
        pid, left = run(tid, tx)
    except psycopg.Error:
        raise HTTPException(503, "db error")
    cache_del(f"students:{tid}")
    return {"host": HOST, "payment_id": pid, "unpaid_left": left}

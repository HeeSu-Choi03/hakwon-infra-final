"""로그인·역할 권한 시험. 계정은 terraform output(demo_accounts)에서 읽고 비밀번호·토큰은 출력하지 않는다.
사용: python -I scripts/role_test.py  (최종과제 폴더에서)
"""
import json, secrets, ssl, subprocess, sys, urllib.request

sys.path.insert(0, "scripts")
from smoke import req, tok, url  # noqa: E402  (API 토큰·주소도 terraform output에서 읽는다)

acc = json.loads(subprocess.run("terraform output -json demo_accounts", cwd="terraform", capture_output=True,
                                text=True, encoding="utf-8", shell=True).stdout)


def login(k, pw=None):
    return req("/auth/login", body={"username": acc[k]["username"], "password": pw or acc[k]["password"]})


def headers(path):
    with urllib.request.urlopen(url + path, context=ssl._create_unverified_context(), timeout=10) as f:
        return {k.lower(): v for k, v in f.headers.items()}


checks = []
s, _ = login("owner", "wrong-password"); checks.append(("틀린 비밀번호 → 401", s == 401))
s, o = login("owner"); checks.append(("원장 로그인 200", s == 200 and o["role"] == "owner"))
s, t = login("teacher"); checks.append(("강사 로그인 200", s == 200 and t["role"] == "teacher"))
s, st = login("student"); checks.append(("학생 로그인 200", s == 200 and st["role"] == "student"))
O, T, S = o["token"], t["token"], st["token"]

s, d = req("/students", O); checks.append(("원장: 원생·미납액 조회", s == 200 and all(isinstance(x["unpaid"], int) for x in d["items"])))
s, _ = req("/payments", O); checks.append(("원장: 수납 내역 조회", s == 200))
s, d = req("/students", T); checks.append(("강사: 원생 조회는 되지만 미납액은 받지 않음", s == 200 and all(x["unpaid"] is None for x in d["items"])))
s, _ = req("/payments", T, {"student_id": 1, "amount": 1000}); checks.append(("강사: 수납 처리 403", s == 403))
s, _ = req("/payments", T); checks.append(("강사: 수납 내역 403", s == 403))
s, _ = req("/students", S); checks.append(("학생: 원생 목록 403", s == 403))
s, _ = req("/attendance", S, {"student_id": 1, "kind": "in"}); checks.append(("학생: 출결 입력 403", s == 403))
s, d = req("/my", S); checks.append(("학생: 내 기록만 조회", s == 200 and d["name"] == "이서연"))
s, _ = req("/my", O); checks.append(("원장 토큰으로 학생 화면 API 403", s == 403))
s, d = req("/students/all-tenants", O); checks.append(("해오름 원장도 RLS로 자기 학원만", s == 200 and len(d["visible_tenants"]) == 1))
s, _ = req("/students", tok["a"]); checks.append(("기존 학원 API 토큰 계속 동작", s == 200))

lo = urllib.request.Request(url + "/auth/logout", method="POST", headers={"Authorization": "Bearer " + T})
with urllib.request.urlopen(lo, context=ssl._create_unverified_context(), timeout=10) as f:
    s = f.status  # 204 (본문 없음)
s2, _ = req("/me", T); checks.append(("로그아웃 후 세션 무효 (401)", s == 204 and s2 == 401))
ghost = "nobody-" + secrets.token_hex(4)
codes = [req("/auth/login", body={"username": ghost, "password": "x"})[0] for _ in range(6)]
checks.append(("같은 아이디 5회 실패 후 잠금 (429)", codes[:5] == [401] * 5 and codes[5] == 429))

h = headers("/"); checks.append(("화면 CSP·X-Frame-Options 헤더", "script-src 'self'" in h.get("content-security-policy", "") and h.get("x-frame-options") == "DENY"))
s, _ = req("/docs"); checks.append(("API 문서(/docs) 비공개 → 404", s == 404))

for name, ok in checks:
    print(("PASS " if ok else "FAIL ") + name)
print(f"{sum(ok for _, ok in checks)}/{len(checks)} 통과")
sys.exit(0 if all(ok for _, ok in checks) else 1)

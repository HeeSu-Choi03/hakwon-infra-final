-- 로그인 계정·세션 + 시연용 학원(해오름). 여러 번 실행해도 결과가 같다.
-- terraform_data.migrate가 primary에서 postgres로 실행한다. 비밀번호는 psql 변수(:pw_*)로만 받는다.
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- crypt()/gen_salt('bf'): 비밀번호는 bcrypt 해시로만 저장

SET ROLE hakwon_owner;
CREATE TABLE IF NOT EXISTS users (
  id         serial PRIMARY KEY,
  tenant_id  int  NOT NULL REFERENCES tenants(id),
  username   text NOT NULL UNIQUE,
  pw_hash    text NOT NULL,
  role       text NOT NULL CHECK (role IN ('owner', 'teacher', 'student')),
  student_id int,                                  -- role = student일 때 본인 원생 번호
  name       text NOT NULL,
  FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id),
  CHECK ((role = 'student') = (student_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS sessions (               -- 서버 쪽 세션: 로그아웃·만료 시 즉시 무효
  token_hash text PRIMARY KEY,                     -- 세션 토큰의 sha256. 원문은 저장하지 않는다.
  user_id    int  NOT NULL REFERENCES users(id),
  expires_at timestamptz NOT NULL
);
GRANT SELECT ON users TO hakwon_app;
GRANT SELECT, INSERT, DELETE ON sessions TO hakwon_app;
RESET ROLE;

-- 시연용 학원. API 토큰은 쓰지 않으므로 임의 값의 해시를 넣는다. 이름은 모두 가상의 이름이다.
INSERT INTO tenants (name, token_hash)
SELECT '해오름 수학·영어학원', encode(digest(gen_random_bytes(32), 'sha256'), 'hex')
WHERE NOT EXISTS (SELECT 1 FROM tenants WHERE name = '해오름 수학·영어학원');

DO $$
DECLARE t int := (SELECT id FROM tenants WHERE name = '해오름 수학·영어학원');
BEGIN
  IF EXISTS (SELECT 1 FROM students WHERE tenant_id = t) THEN RETURN; END IF;
  INSERT INTO students (tenant_id, id, name, class, unpaid) VALUES
    (t, 1, '이서연', '중2 수학 A', 280000), (t, 2, '김민준', '중2 수학 A', 0),
    (t, 3, '박지호', '중3 수학 심화', 0),    (t, 4, '최하은', '고1 영어', 150000),
    (t, 5, '정우진', '고1 영어', 0),         (t, 6, '강예린', '중3 수학 심화', 320000),
    (t, 7, '윤도현', '중2 수학 A', 0),       (t, 8, '한지민', '고1 영어', 0),
    (t, 9, '오세훈', '중3 수학 심화', 0),    (t, 10, '서다인', '중2 수학 A', 160000);
  -- 지난 2주 출결(평일 오후 등원·하원, 한국 시간) + 지난달 수납 기록
  INSERT INTO attendance (tenant_id, student_id, kind, at)
  SELECT t, s, k, d - interval '9 hours' + make_interval(hours => 16 + (s % 3), mins => (s * 7) % 50) + (CASE k WHEN 'out' THEN interval '2 hours' ELSE interval '0' END)
  FROM generate_series(1, 10) s, unnest(ARRAY['in', 'out']) k,
       generate_series(date_trunc('day', now()) - interval '13 days', date_trunc('day', now()) - interval '1 day', interval '1 day') d
  WHERE extract(isodow FROM d) < 6 AND (s + extract(day FROM d)::int) % 6 <> 0
  ORDER BY d, s, k;
  INSERT INTO payments (tenant_id, student_id, amount, at)
  SELECT t, s, 280000, date_trunc('month', now()) - interval '1 month' + make_interval(days => s) FROM generate_series(1, 10) s;
END $$;

INSERT INTO users (tenant_id, username, pw_hash, role, student_id, name)
SELECT id, u.username, crypt(u.pw, gen_salt('bf', 10)), u.role, u.sid, u.name
FROM tenants, (VALUES ('haeoreum', :'pw_owner', 'owner', NULL::int, '김해오 원장'),
                      ('teacher.park', :'pw_teacher', 'teacher', NULL::int, '박선영 강사'),
                      ('seoyeon', :'pw_student', 'student', 1, '이서연')) u(username, pw, role, sid, name)
WHERE tenants.name = '해오름 수학·영어학원'
ON CONFLICT (username) DO UPDATE SET pw_hash = EXCLUDED.pw_hash;  -- 다시 실행하면 비밀번호를 state 값에 맞춘다

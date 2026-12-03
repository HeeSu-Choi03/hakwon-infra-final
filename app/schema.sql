-- 학원장부 스키마. 테이블 소유자는 hakwon_owner, 앱은 hakwon_app(비소유자)로 접속해 RLS를 강제로 받는다.
-- 테넌트 = 학원. 학원 A의 원장·강사는 학원 B의 학생·출결·수납 기록을 볼 수 없어야 한다.
CREATE TABLE tenants (
  id         serial PRIMARY KEY,
  name       text NOT NULL,
  token_hash text NOT NULL UNIQUE          -- API 토큰의 sha256. 원문은 저장하지 않는다.
);

CREATE TABLE students (
  tenant_id int  NOT NULL REFERENCES tenants(id),
  id        int  NOT NULL,
  name      text NOT NULL,                 -- 시험 데이터만 사용 (실제 개인정보 금지)
  class     text NOT NULL,
  unpaid    int  NOT NULL CHECK (unpaid >= 0),   -- 미납 수강료(원)
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE attendance (
  id         bigserial PRIMARY KEY,
  tenant_id  int  NOT NULL,
  student_id int  NOT NULL,
  kind       text NOT NULL CHECK (kind IN ('in', 'out')),
  at         timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id)
);

CREATE TABLE payments (
  id         bigserial PRIMARY KEY,
  tenant_id  int  NOT NULL,
  student_id int  NOT NULL,
  amount     int  NOT NULL CHECK (amount > 0),
  at         timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id)
);

CREATE TABLE audit_log (                    -- 변경 기록 (S3: 12개월 보존)
  id        bigserial PRIMARY KEY,
  tenant_id int  NOT NULL,
  action    text NOT NULL,
  detail    jsonb,
  at        timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['students', 'attendance', 'payments', 'audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
      USING (tenant_id = current_setting('app.tenant_id', true)::int)
      WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::int)$p$, t);
  END LOOP;
END $$;

GRANT SELECT ON tenants TO hakwon_app;
GRANT SELECT, UPDATE ON students TO hakwon_app;   -- 미납액 차감만 (UPDATE), 삭제 불가
GRANT SELECT, INSERT ON attendance, payments TO hakwon_app;
GRANT INSERT ON audit_log TO hakwon_app;          -- 감사로그는 앱이 지우거나 고칠 수 없다
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO hakwon_app;

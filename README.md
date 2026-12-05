# 학원장부 - 학원 출결·수납 관리 인프라

인프라 설계 및 구축 (2026-2) 최종과제. 우선순위: **1. 보안·규제 / 2. 가용성**

공개 저장소: https://github.com/HeeSu-Choi03/hakwon-infra-final
(주소·학번 같은 환경 정보는 저장소에 두지 않는다. 주소는 `terraform.tfvars`와 `terraform output`에서만 쓴다.)

## 구성도

![전체 아키텍처](docs/img/architecture.png)

자세한 설계 근거와 측정 결과는 [docs/REPORT.md](docs/REPORT.md) (PDF: docs/REPORT.pdf).

## 구성

```
README.md          소개, 구성도, 주요 수치, 실행 방법
CLAUDE.md          AI 작업 지침
ai-log.md          AI 활용 기록
THIRD_PARTY.md     오픈소스 라이선스·출처
docs/REPORT.md     리포트 원본 (REPORT.pdf와 같은 내용, 그림은 docs/img/)
.github/workflows  push마다 fmt·validate·Trivy·정책 selftest·gitleaks
terraform/         인프라 코드
  templates/       서버 설정(config): Nginx·PostgreSQL·Keepalived·Redis·Prometheus 경보·Grafana 대시보드 cloud-config
scripts/           테스트(tests): 부하·캐시·웹/DB 장애·롤링 교체·보안 경보·격리·역할 권한
policies/          Policy as Code (plan JSON 검사)
app/               FastAPI 앱(로그인·역할별 화면 app/static), 스키마(RLS), 마이그레이션
evidence/          측정 결과 원본과 캡처(screenshots/). 시나리오 기록은 리포트 6장 + evidence/s4-*, s5-*, dr-*, failover-db.txt
```

## 실행 방법

사전 조건: Solid Cloud VPN 연결, Terraform 1.x, Python 3.

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # 값 직접 입력 (커밋 금지)
python ../scripts/cs_probe.py                   # 오퍼링·한도·현재 VM 확인 (읽기 전용)
terraform init
terraform fmt -check && terraform validate
terraform plan
terraform apply                                 # plan 확인 후
```

## 주요 수치 (실측, 근거는 evidence/)

| 항목 | 값 |
|---|---|
| 50 RPS (목표 피크) | p95 146ms, 오류 0% |
| 400 RPS, web 3대 | p95 126ms, 오류 0% (web 2대일 때 1167ms, 11-24 측정) |
| 웹 앱 1대 장애 | 성공률 100% (우회 적용 전 50%) |
| DB primary 장애 | RTO 11.3초, RPO 0 (장애 직전 마지막 출석 기록까지 replica에 이미 복제되어 있어 유실 0건. 복제는 비동기라 쓰기가 몰리면 마지막 몇 건을 잃을 수 있다) |
| 암호화 백업 복구 | 출석 9,135건 일치, 복구 21초 |
| mon(백업 서버) 소실 → 오프사이트 사본 복구 | 4분 32초 (1차 시도 실패 → 슬롯·WAL 포함 백업으로 수정) |
| 긴급 취약점 패치 (S5) | HIGH 3건 포함 7건 → 0건, 롤링 중 실패 0건 / 1,811건 |
| 백업 수신기 정지 감지 | 133초 만에 page 경보 |
| 롤링 교체 중 가용성 | 실패 0건 / 1,852건, 95% 신뢰 하한 99.84% (LB drain 적용 전 98.99%) |
| 보안 경보 (SSH 대입·토큰 추측·설정 변조) | 3종 모두 탐지, 34~83초 |
| destroy → apply | 255초 + 274초, 다시 plan 변경 0 |
| 정책 검사 P1~P5 | 위반 0건 |
| 테넌트 격리 스모크 | 9/9 통과 |
| 로그인·역할 권한 | 19/19 통과 |
| 캐시 히트율 (50 RPS) | 91.3% |

## 검증 스크립트

```bash
python scripts/smoke.py                 # 헬스·출석·수납·RLS 학원 격리
python scripts/role_test.py             # 로그인·역할 권한(원장·강사·학생)·세션·잠금·보안 헤더 19개
python scripts/kick.py                  # seed 재부팅 뒤 다른 tier에서 안 보이는 VM만 재부팅
python scripts/load.py 50 60 50rps      # 부하
python scripts/cache_hit.py 50 60       # 부하 중 Redis 캐시 히트율
python scripts/failover_web.py          # 웹 앱 장애
python scripts/failover_db.py           # DB 장애 (RTO/RPO)
python scripts/offsite_backup.py        # mon 백업을 암호화 번들로 PC에 복사 (3-2-1 오프사이트)
powershell -File scripts/rolling.ps1    # 웹 롤링 교체 + 가용성 프로브
powershell -File scripts/repro.ps1      # destroy → apply
python policies/check_plan.py <plan.json>
python scripts/sec_test.py              # 보안 경보 테스트 (SSH 대입, 토큰 추측, 설정 변조)
```

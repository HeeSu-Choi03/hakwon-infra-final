# 학원장부 — 학원 출결·수납 관리 인프라 설계 및 구축

> 수치는 2026-12-03 Solid Cloud(DKU 존)에서 실측했다(5.1절의 web 2대 비교만 2026-11-24 측정). 원본 출력은 `evidence/`에 있다. 추정치에는 "가정"이라고 표시했다.

## 1. 서비스 소개와 요구사항  (평가 ① 8점)

### 1.1 문제
동네 보습·예체능 학원은 원생이 수십~백여 명이다. 출결과 수납은 종이 출석부, 메신저, 엑셀로 나눠 관리한다. 여기서 세 가지 문제가 생긴다고 가정했다.

1. **학부모 연락처와 미납 정보가 흩어져 있다.** 강사 개인 휴대폰과 PC에 남고, 강사가 그만둬도 회수되지 않는다.
2. **등원 시간에 기록이 몰린다.** 수업 시작 정각 전후 몇 분 동안 원생 대부분이 들어온다. 이때 시스템이 멈추면 "아이가 학원에 왔는지"를 확인할 수 없다.
3. **여러 학원이 한 서비스를 함께 쓴다.** SaaS로 만들면 A학원 원장이 B학원 원생 명단이나 미납액을 보는 사고가 곧 서비스 신뢰 붕괴다.

### 1.2 사용자 (가정)
| 사용자 | 하는 일 | 볼 수 있어야 하는 범위 |
|---|---|---|
| 원장 | 수납 등록, 미납 확인, 전체 출결 조회 | 자기 학원 전체 |
| 강사·데스크 | 등원·하원 체크, 반 명단 조회 | 자기 학원 |
| 운영자(우리) | 인프라 운영, 장애 대응 | 인프라만. 학원 데이터는 원칙적으로 보지 않는다 |

실제 학원 인터뷰는 하지 않았다. 위 사용자와 문제는 과제 범위에서 세운 **가정**이다. 데이터도 전부 시험용이다(학생1-1, 학생1-2 …).

**기능**: 학생 목록 조회, 등원·하원 기록(`POST /attendance`), 수납 등록(`POST /payments`, 미납액 원자적 차감, 초과 수납은 409), 출결 조회. 접근은 학원(테넌트)별 API 토큰으로 한다. 기록마다 감사 로그가 남는다.

### 1.3 문제 → 요구사항 → 설계
| 문제 | 요구사항 | 설계로 반영한 것 |
|---|---|---|
| 다른 학원 데이터 노출 | 앱에 버그가 있어도 학원 간 조회 0건 | PostgreSQL RLS(FORCE). 앱은 테이블 소유자가 아닌 계정으로 접속 (2.3절) |
| 원생 개인정보·수납 기록 | 전송·저장 암호화, 변경 기록 보존 | TLS, 백업 AES-256, 감사 로그는 INSERT만 허용 |
| 연락처·키 유출 | 시크릿을 코드·저장소에 두지 않음, 공격 탐지 | random_password + gitleaks, 보안 경보 (4.4절) |
| 등원 시간 장애 | 서버 1대나 DB 1대가 죽어도 출결 기록은 계속 | 웹 3대 + 서버 간 우회, DB 복제 + VIP |
| 수납 기록 유실 | 결제 기록은 잃으면 안 됨 | WAL 실시간 수신 → RPO 0 목표 |
| 작은 예산 | 학원당 월 비용 1천 원 이하 | 8 vCPU 안에서 VM + Docker (8장) |

### 1.4 우선순위와 트레이드오프
| 순위 | 항목 | 이유 | 양보한 것 |
|---|---|---|---|
| 1 | 보안·규제 | 미성년자 개인정보와 수납 기록을 다룬다. 다른 학원에 보이면 바로 신뢰를 잃는다 | TLS·RLS·감사 로그로 지연이 늘어나는 것을 감수 |
| 2 | 가용성 | 등원 시간에 멈추면 출결 확인이 안 되고 학부모 문의가 몰린다 | 이중화에 자원을 전부(8 vCPU) 사용 |
| - | 성능·확장 | 학원 트래픽은 작고 몰리는 시간대를 예측할 수 있다 | 자동 확장 없이 Terraform 변수로 수동 확장 |
| - | 비용 | 교내 Solid Cloud를 쓴다 | 상용 단가는 8장에서 가정으로 계산 |

### 1.5 규모 가정과 산정 근거
- 학원 300곳 × 원생 평균 80명 = 원생 2만 4천 명 (가정)
- 원생 1명당 하루 API 호출 약 6회(등원 1, 하원 1, 명단·출결 조회 4) → 하루 약 14만 건
- 그중 60%가 오후 3~6시(3시간)에 몰린다 → 평균 약 8 RPS
- 수업 시작 정각 전후로 다시 약 5배 몰린다 → **피크 약 40 RPS, 여유를 두어 목표는 50 RPS**
- 부하 시험의 요청 비율도 이 가정을 따른다: 학생 목록 조회 70%, 등원 체크 25%, 수납 5%

### 1.6 수치 목표와 결과
| 구분 | 목표 | 실측 | 근거 |
|---|---|---|---|
| 성능 | 50 RPS에서 p95 ≤ 300ms, 오류율 ≤ 1% | p95 146ms, 오류 0% | `evidence/load-50rps.txt` |
| 여유 용량 | 목표 RPS의 3배 이상 | 400 RPS(8배)에서 p95 126ms, 오류 0% | `evidence/load-400rps-web3.txt` |
| 웹 장애 | 앱 1대 장애 시 오류 없음 | 성공률 100% (106/106) | `evidence/failover-web.txt` |
| DB 장애 | RTO ≤ 30분, RPO ≤ 1분 | RTO 11.3초, RPO 0 | `evidence/failover-db.txt` |
| 백업 복구 | 암호화 백업에서 복구 가능 | 출석 9,132건 일치, 복구 4~18초 | `evidence/restore-test.txt` |
| 무중단 배포 | 가용성 99% 이상 | 롤링 교체 중 100% (1,852/1,852) | `evidence/rolling-probe.txt` |
| 테넌트 분리 | 다른 학원 데이터 조회 0건 | 9/9 통과 | `evidence/smoke-test.txt` |
| 보안 탐지 | SSH 대입·토큰 추측·설정 변조 경보 | 3종 모두 탐지, 34~83초 | `evidence/security-monitoring.txt` |
| 외부 개방 | 443, 2222, 3000만. 출처는 VPN 게이트웨이 1개 | 정책 P1·P4로 강제, 위반 0건 | `evidence/policy-check.txt` |
| 재현성 | 코드만으로 다시 만들 수 있음 | destroy 255초 → apply 274초, 다시 plan 변경 0 | `evidence/repro.txt` |

## 2. 아키텍처와 설계 근거  (평가 ② 20점)

### 2.1 전체 구성도
![그림 1. 전체 아키텍처 (docs/diagrams.py로 생성)](img/architecture.png)

### 2.2 자원 배분 (가용 8 vCPU / 64 GiB 안에서)
| VM | 오퍼링 | 수량 | vCPU | 메모리 |
|---|---|---|---|---|
| web | Small (1 vCPU/2GB) | 3 | 3 | 6 GB |
| db | Medium (2 vCPU/4GB) | 2 | 4 | 8 GB |
| mon (bastion) | Small | 1 | 1 | 2 GB |
| **합계** | | 6 | **8** | **16 GB** |

처음에는 web 2대(7 vCPU)로 설계했다. 부하 시험에서 웹 CPU가 병목으로 확인돼(5.1절) 3대로 늘렸다. 남은 CPU는 0이다. 메모리는 여유가 있다.

### 2.3 설계 요소
| 요소 | 내용 | 근거 |
|---|---|---|
| 네트워크 분리 | VPC 3 tier + tier별 Network ACL. 데이터 tier는 web에서 오는 5432/6379만 받는다 | 최소 권한 |
| egress 통제 | 80/443/DNS/NTP만 허용하고 나머지는 명시적으로 거부 | 침해 시 외부 유출과 C2 통신 차단 (S4) |
| 부하분산 | VR LB 규칙 443 → web 전체 | 포트포워딩은 VM 1대에 고정된다 |
| 앱 장애 우회 | 각 Nginx가 자기 앱이 실패(502/503/504)하면 옆 웹 서버 8443으로 넘긴다 | VR LB에는 헬스체크가 없다 (5.2절) |
| DB 이중화 | 스트리밍 복제 + Keepalived VIP. 상태 검사 `pg_is_primary`로 primary만 VIP를 갖는다 | 앱은 VIP 하나만 안다 |
| 승격 방식 | 운영자가 `pg_promote()`를 1회 실행 (자동 승격 안 함) | 네트워크가 갈라졌을 때 primary가 둘 생기는 split-brain을 막는다. RTO 목표 30분 안에 충분하다 |
| 복귀 방식 | 변수 `db_primary`를 바꾸고 옛 primary를 `-replace` → 새 VM이 replica로 붙는다 | 손으로 복제를 다시 맞추지 않는다 (6.2절) |
| 테넌트 분리 | PostgreSQL RLS(FORCE). 앱은 테이블 소유자가 아닌 `hakwon_app`으로 접속한다 | 앱에 버그가 있어도 DB가 차단한다 |
| 암호화 | 전송: Nginx TLS 1.2+, HSTS, 앱→DB `sslmode=require` / 저장: 백업 AES-256 | 개인정보 보호 요건 |
| 시크릿 | Terraform `random_password`로 생성해 state(gitignore)에만 둔다. 저장소에는 없다 | 키 유출 10점 감점 규정 |
| 감사 | 출석·수납마다 `audit_log`에 INSERT (앱 권한은 INSERT만) | 기록 변경 불가 |
| 관측 | Prometheus(node·postgres exporter, blackbox HTTPS 프로브), Grafana, 가용성 경보 4종 + 보안 경보 5종 (4.4절) | SLI 측정, 공격 탐지 |
| 백업 | `pg_receivewal --synchronous`로 WAL 실시간 수신 + 매일 암호화 베이스 백업 | RPO 0에 가깝게 |
| 주소 관리 | 사설 대역·VPN 주소는 `terraform.tfvars` 변수. tier와 호스트 주소는 `cidrsubnet`/`cidrhost`로 계산 | 저장소에 내부 주소를 남기지 않는다 |

### 2.4 SPOF 분석
| 구성요소 | SPOF 여부 | 대응 / 한계 |
|---|---|---|
| web | 아니오 | 3대 + LB + 서버 간 우회 |
| DB | 아니오 | Replica 승격(RTO 11.3초 실측) |
| Redis | 아니오 | 캐시 장애 시 DB로 폴백 (성능만 저하) |
| 가상 라우터 | 완화 | Redundant VPC offering(VR 2대) 사용 |
| mon | 서비스 경로 밖 | 장애 시 관측·관리 접근만 영향. WAL 백업이 끊긴다 |

### 2.5 대안 비교
| 결정 | 선택 | 대안 | 이유 |
|---|---|---|---|
| 워크로드 | VM + Docker | Kubernetes | 8 vCPU에서는 K8s 컨트롤 플레인 오버헤드가 크다 |
| 설정 전달 | Terraform이 bastion을 거쳐 SSH로 cloud-config를 NoCloud seed에 넣는다 | VR user-data | 이 환경의 VR이 user-data를 주지 않았다 (7장) |
| 변경 반영 | VM 교체(불변 인프라, `-replace`) | 실행 중인 VM에서 cloud-init 재실행 | 상태 있는 DB에서 재실행하면 위험하다 |
| 테넌트 분리 | RLS (공유 DB) | 학원별 DB | 학원 300곳에 DB 300개는 운영할 수 없다 |

### 2.6 워크플로우
![그림 2. 요청 흐름과 변경·배포 흐름](img/flows.png)

- **요청**: 학원 단말 → VR LB:443 → web Nginx(TLS) → 앱 → (Redis 캐시) → VIP → Primary DB
- **배포**: 코드 수정 → `terraform fmt/validate` → `plan` → 정책 검사(P1~P5) → `apply` → 웹은 한 대씩 `-replace` (scripts/rolling.ps1)
- **장애**: Prometheus 경보 → 런북(6.2절) → 조치 → 회고

![그림 3. 시나리오 대응 흐름 (6장의 S1·S4가 이 흐름을 따랐다)](img/incident.png)

## 3. 구축과 재현성  (평가 ③ 12점)

| 파일 | 내용 |
|---|---|
| `terraform/network.tf` | VPC, tier, ACL(ingress/egress, 전체 거부), 공용 IP, LB, 포트포워딩 |
| `terraform/compute.tf` | 시크릿 생성, VM 6대, cloud-config 렌더링 |
| `terraform/provision.tf` | bastion MTU 조정 → bastion 경유 SSH 프로비저닝 (mon은 마지막) |
| `terraform/templates/*` | web/db/mon cloud-config, 보안 지표 스크립트, Grafana 대시보드 |

![그림 4. 콘솔: VM 6대 (what은 기존 자원, 건드리지 않음)](../evidence/screenshots/01-console-vm.jpg)

![그림 5. 콘솔: VPC tier 3개와 tier별 ACL](../evidence/screenshots/02-console-vpc-tiers.jpg)

- 모든 자원은 Terraform으로 만든다. 콘솔에서 손으로 만든 자원은 없다. 이 Terraform이 만들지 않은 기존 자원(8 vCPU / 64 GiB)은 조회만 하고 건드리지 않았다.
- **재현성 시험**: `terraform destroy` → `apply` → 다시 `plan` (scripts/repro.ps1). 결과는 `evidence/repro.txt`:
  - destroy: 255초, 38개 삭제
  - apply: 274초, 38개 생성 (VM 6대, SSH 프로비저닝 포함)
  - 다시 plan: "No changes" (멱등)
  - 이후 약 5분 안에 VM 6대 모두 cloud-init `done`, 스모크 9/9 통과 (`evidence/smoke-test.txt`)
- 매 변경마다 `fmt` → `validate` → `plan` → `check_plan.py` → `apply` 순서로 진행했다.
- 주제를 바꾸기 전 결과(소상공인 주문·재고)는 git 태그 `v1-gage`로 남겼다. 같은 인프라 코드에서 앱·스키마만 바꿔 다시 만들 수 있었다는 것도 재현성의 근거다.

## 4. 보안·DevSecOps  (평가 ⑤ 10점)

### 4.1 접근 제어
- 외부 개방은 443(서비스), 2222(SSH→mon), 3000(Grafana) 세 개뿐이다. 출처는 VPN 게이트웨이 주소 하나다(변수 `vpn_cidr`).
- SSH는 키 인증만 허용한다(`ssh_pwauth: false`). 내부 VM은 mon을 거쳐서만 들어갈 수 있다.
- DB는 web tier에서 TLS(`hostssl`)로만 받는다. 복제는 data·mgmt tier에서만 받는다.

![그림 6. 콘솔: web tier ACL (ingress는 필요한 출처만, egress는 마지막에 전체 거부)](../evidence/screenshots/03-console-acl-web.jpg)

### 4.2 정적 분석과 Policy as Code
- Trivy·Checkov에는 CloudStack 리소스 규칙이 없다(Trivy 0건, Checkov는 외부 정책 로드 실패). 그래서 plan JSON을 검사하는 `policies/check_plan.py`를 직접 만들었다.

| 규칙 | 내용 |
|---|---|
| P1 | ingress 출처 0.0.0.0/0 금지 |
| P2 | 오퍼링은 Small/Medium만 (한도·비용 상한) |
| P3 | `expunge = true` (destroy 후 볼륨이 남지 않게) |
| P4 | 공개 포트는 443/2222/3000만 |
| P5 | 모든 ACL에 egress 전체 거부 규칙 필수 (S4 시험에서 추가) |

- 앱 코드도 `trivy fs --scanners vuln,secret,misconfig app`으로 검사했다. 의존성 취약점 0, 시크릿 0, Dockerfile 설정 문제 0건이다 (`evidence/trivy-app.txt`). Trivy가 잡지 못하는 CloudStack 규칙은 정책 P1~P5로 보완했다. 실제로 P5가 egress 미차단을 잡았다(6.1절).
- `--selftest`로 위반 샘플을 넣어 다섯 규칙이 모두 잡히는지 확인했다. 수정 전 plan은 P5 위반 1건(`evidence/policy-check-s4-before.txt`), 현재 plan은 위반 0건이다.
- 파이프라인: `.github/workflows/check.yml`이 push마다 fmt·validate, Trivy, 정책 selftest, gitleaks(커밋 이력 전체)를 실행한다. apply는 VPN 안에서 사람이 plan을 확인한 뒤 실행한다.

### 4.3 시크릿과 환경 정보 관리
- API 키는 `terraform.tfvars`(gitignore)에만 둔다. DB, Redis, Grafana, 백업, 학원 토큰은 Terraform이 생성한다.
- 사설 대역과 VPN 주소도 tfvars 변수로 뺐다. 검증 스크립트는 `terraform output addrs`에서 주소를 읽는다. 저장소와 리포트의 주소·화면은 `scripts/sanitize.py`, `scripts/mask_shots.py`로 가린다.
- 커밋 전 `gitleaks`로 검사한다. plan 파일과 `terraform show -json` 출력에는 sensitive 값이 평문으로 들어가는 것을 확인했다. 그래서 `.gitignore`에 추가했다 (6.1절).

### 4.4 보안 모니터링 (Prometheus + Grafana)
가용성 지표만으로는 공격을 볼 수 없다. 그래서 같은 Prometheus·Grafana에 보안 지표를 더했다. 에이전트를 새로 깔지 않고, 이미 있는 node_exporter의 textfile collector를 썼다.

![그림 7. 보안 모니터링 구성](img/security-monitoring.png)

| 지표 (`hakwon-secmon`, 1분마다) | 수집 위치 | 경보 | 대응하는 위협 |
|---|---|---|---|
| SSH 인증 실패 (5분) | web, mon(bastion) | `SSHAuthFailures` > 5 | 무차별 대입 |
| HTTP 401/403 누적 | web Nginx | `HttpAuthDeniedSpike` 분당 60건 초과 | 토큰 추측, 다른 학원 접근 시도 |
| 설정 파일 해시 불일치 | web, mon | `IntegrityViolation` > 0 | sshd·sudoers·authorized_keys 변조(백도어) |
| 수집 파일 갱신 시각 | web, mon | `SecurityTelemetryMissing` 3분 | 공격자가 수집을 멈춰 경보를 끄는 경우 |
| TLS 인증서 만료일 | blackbox | `TLSCertExpiringSoon` 30일 | 인증서 만료로 인한 장애 |
| sudo 실행, 로그인 세션 | web, mon | 대시보드만 | 권한 상승 추적 |

- Grafana "학원장부 Security" 대시보드는 Terraform이 프로비저닝한다(`terraform/templates/security-dashboard.json`). 콘솔에서 손으로 만들지 않는다.
- DB VM에는 SSH가 mon(bastion)을 거쳐서만 들어온다. 그래서 bastion의 SSH 실패 지표가 사실상 입구를 감시한다.

**시험** (`scripts/sec_test.py`, 결과 `evidence/security-monitoring.txt`). 시작 전 경보는 0건이었다.

| 공격 흉내 | 결과 | 경보 | 탐지까지 |
|---|---|---|---|
| bastion에 없는 사용자로 SSH 10회 | 모두 거부 | `SSHAuthFailures` | 69.7초 |
| 잘못된 토큰으로 API 300회 | 280건 401, 20건 연결 시간 초과 | `HttpAuthDeniedSpike` | 82.7초 |
| mon의 sshd_config에 한 줄 추가 | - | `IntegrityViolation` | 34.1초 |

![그림 8. Grafana Security 대시보드 (시험 직후)](../evidence/screenshots/04-grafana-security.jpg)

![그림 9. Prometheus 경보 규칙 (가용성 4 + 보안 5)](../evidence/screenshots/05-grafana-alert-rules.jpg)

- 원복하자 불일치가 0으로 돌아왔다. 탐지 시간은 수집 주기(1분)에 경보 대기(`for`)를 더한 값이다. 더 빨라야 하면 수집 주기를 줄이면 된다.
- 이 모니터링이 실제로 문제를 잡은 사례가 있다. 재구축 직후 대시보드가 "No data"였다. Windows에서 작업한 스크립트가 CRLF 줄바꿈으로 들어가 실행되지 않았기 때문이다(7장). `SecurityTelemetryMissing`이 노리는 "조용해진 감시"가 바로 이런 상황이다.
- 한계: 로그 기반이라 공격자가 root를 얻으면 로그와 스크립트를 지울 수 있다. 로그를 외부로 보내 보관하는 것은 다음 과제다.

## 5. 검증과 수치  (평가 ④ 15점)

### 5.1 부하 시험과 병목
`scripts/load.py`: open model. 결과는 `evidence/load-50rps.txt`, `load-150rps.txt`, `load-400rps-web3.txt`. 학생 목록 조회 70% / 등원 체크 25% / 수납 5%. 두 학원 토큰을 섞어 보낸다.

| 조건 | 실제 RPS | p50 | p95 | p99 | 오류율 |
|---|---|---|---|---|---|
| web 3대, 50 RPS (목표) | 49.9 | 78ms | 146ms | 332ms | 0% |
| web 3대, 150 RPS | 149.8 | 71ms | 143ms | 368ms | 0% |
| web 3대, 400 RPS | 399.4 | 62ms | **126ms** | 315ms | 0% |
| (참고) web 2대, 400 RPS — 2026-11-24, `evidence/load-400rps.txt` | 390.3 | 122ms | **1167ms** | 1363ms | 0% |

- **병목 찾기** (2026-11-24, 같은 인프라에서 이전 앱으로 측정): 400 RPS 부하 중 `vmstat`을 보니 web01은 CPU user 78% + sys 20~22%로 유휴가 0~1%였다. db01은 유휴가 78%였다. 그래서 병목은 웹 CPU(Small 1 vCPU)다.
- **조치**: `web_count` 2 → 3 (Terraform 변수 하나). 400 RPS의 p95가 1167ms에서 126ms로 줄었다. 남은 CPU 한도가 0이라 더 늘릴 수는 없다.
- 목표 피크(50 RPS)의 8배에서도 p95가 300ms 아래다. 등원 시간 쏠림이 가정보다 훨씬 커도 버틴다.

### 5.2 웹 장애
- 시험: web01의 앱 컨테이너를 멈추고 60초 동안 0.5초마다 `/healthz`를 호출했다.
- 우회 적용 전(2026-11-24): 성공률 50.0%. VR LB는 헬스체크 없이 죽은 서버에도 계속 보낸다.
- 조치: Nginx `error_page 502 503 504 = @peer` → 옆 서버의 8443(앱 직결, 다시 넘기지 않음)으로 우회.
- **현재: 성공률 100% (106/106)**. 응답은 살아 있는 앱 두 곳에서 나왔다.
- 한계: VM 자체가 갑자기 죽으면 LB가 여전히 그 VM으로 보낸다. 계획된 교체는 drain으로 해결했다(5.5절). 갑작스러운 VM 장애는 헬스체크가 있는 LB가 필요하다.

### 5.3 DB 장애 (RTO/RPO)
`scripts/failover_db.py`: 1초마다 출석을 기록한다. 장애 시점에 db01 PostgreSQL을 SIGKILL하고, 3회 연속 실패하면 db02에서 `pg_promote()`를 실행한다.

| 항목 | 값 |
|---|---|
| 장애 주입 | 12.9s |
| 승격 실행 (감지 후) | 17.9s |
| 첫 출석 성공 | 24.2s |
| **RTO** | **11.3초** |
| **RPO** | **0** (장애 직전 마지막 출석 id=9131이 db02에 있음) |

승격 후 출석 id가 9131에서 9153으로 건너뛴다. PostgreSQL 시퀀스는 replica에 32개 단위로 미리 기록되기 때문이다. 데이터 유실은 아니다.

### 5.4 백업·복구
`scripts/restore_test.sh`(mon): 베이스 백업(AES-256) → 복호화 → WAL 재생 → PostgreSQL 16 컨테이너로 기동.
- 복구 4초, 백업 시작부터 조회 가능까지 5초 (첫 회는 컨테이너 이미지 내려받기 때문에 18초/23초)
- 복구본과 운영 DB 모두 출석 9,132건이고, 마지막 출석 시각(11:18:29.093247)도 같다 → **RPO 0** (쓰기가 없는 상태에서 측정)
- DB 장애 시험으로 timeline이 바뀐 뒤에도 복구가 됐다.

### 5.5 SLI / SLO
- SLI: blackbox HTTPS 프로브 성공률 `avg(avg_over_time(probe_success[5m]))` (Prometheus 기록 규칙)
- SLO: 월 99.9% (허용 중단 약 43분/월)
- 롤링 교체 중 외부 프로브(`evidence/rolling-probe.txt`): **1,852건 중 1,852건 성공, 100%**.
- 처음에는 98.99%(1,675건 중 17건 실패)로 목표에 못 미쳤다. 실패는 VM이 삭제되는 순간과 새 VM이 부팅하는 동안에 몰렸다. VR LB에 헬스체크가 없어서, 지워지는 VM과 아직 준비 안 된 VM에도 요청을 보냈기 때문이다.
- 조치 (scripts/rolling.ps1, scripts/lb_drain.py):
  1. 교체할 VM을 API로 LB에서 먼저 뺀다(drain). 10초 동안 진행 중인 요청이 끝나기를 기다린다.
  2. 새 VM은 `-target`으로 LB 규칙을 건드리지 않고 만든다. LB 밖에서 부팅·설정한다.
  3. 앱 `/readyz`가 응답한 뒤 전체 `terraform apply`로 LB `member_ids`에 넣는다. 다시 plan하면 변경 0이다.
- 첫 시도(97.28%)는 스크립트가 새 서버 준비를 기다리지 않은 버그였다(7장).

## 6. 시나리오 대응  (평가 ⑧ 20점)

### 6.1 S4 보안 사고: 시크릿 유출 + 이상 egress
2026-11-24 처음 구축할 때 발견하고 고친 사건이다. 2026-12-03 재구축 뒤에도 같은 결과인지 다시 확인했다.

| 시각(UTC) | 사건 |
|---|---|
| 05:50 | 침해된 VM이 외부로 나가는 상황을 가정하고 db02에서 외부 포트 연결 시험 |
| 05:54 | 허용 목록 밖 포트(2052/2082/8880/8443/8080)가 모두 통과하는 것을 발견 |
| 05:55 | API로 ACL 조회: 허용 규칙만 있고 거부 규칙이 없음. 기본 동작이 "허용" |
| 06:00 | Terraform `deny_egress` 자원 추가(허용 규칙보다 큰 번호), 정책 P5 추가 |
| 06:05 | 재시험: 80/443만 열림, 나머지 차단. DNS 정상, 서비스 정상 |
| 06:06 | 더미 AWS 키를 커밋하려 하자 gitleaks가 2건 탐지. 같은 과정에서 `tf.plan`·`tfplan.json`이 스테이징된 것을 발견해 제외 |

| | 수정 전 | 수정 후 | 재구축 후 (12-03) |
|---|---|---|---|
| 외부 임의 포트 egress | 5/5 통과 | 0/5 통과 | 443만 허용, 4444/22/6667/8080 차단 |
| 정책 검사 | P5 위반 1건 | 0건 | 0건 |
| 스테이징된 시크릿 파일 | tf.plan, tfplan.json | 0 (gitleaks no leaks) | 0 |

근거: `evidence/s4-egress-before.txt`, `s4-egress-after.txt`(12-03 재확인), `s4-secret-leak.txt`, `trivy-config-before.txt`(Trivy가 CloudStack 규칙을 못 잡은 기록).

**회고**
- 근본 원인은 "허용만 적으면 나머지는 막힌다"는 검증하지 않은 가정이다. 처음 시험에서 고른 포트(4444 등)는 상대 서버가 원래 열지 않은 포트여서 차단처럼 보였다.
- 교훈: 차단을 시험할 때는 "상대가 확실히 응답하는 포트"를 대조군으로 쓴다.
- 재발 방지: P5 정책이 plan 단계에서 막는다. 재구축한 뒤에도 규칙이 그대로 만들어졌다.

### 6.2 S1 장애: DB primary 중단 (2026-12-03)
| 시각(상대) | 사건 |
|---|---|
| 0s | 출석 트래픽 1 RPS 진행 중 |
| 12.9s | db01 PostgreSQL 비정상 종료 (SIGKILL) |
| 13~17s | 출석 실패(500) 3회 → 감지 |
| 17.9s | 런북 3단계: db02 `SELECT pg_promote()` |
| ~20s | keepalived 상태 검사가 db02를 primary로 인식 → VIP 이동 |
| 24.2s | 출석 성공 재개 |
| +5분 | 런북 5단계: `db_primary = 1`로 바꾸고 db01을 `-replace` → 새 db01이 db02의 replica로 붙음(`streaming`) |

**런북**
1. 경보 `NoPostgresPrimary` 또는 `PostgresDown`을 확인한다.
2. 옛 primary가 정말 죽었는지 확인한다 (split-brain 방지).
3. replica에서 `pg_promote()`를 실행한다.
4. VIP 이동과 `/readyz`를 확인한다.
5. 변수 `db_primary`를 새 primary 번호로 바꾸고, 옛 primary를 Terraform `-replace`로 새로 만든다. 새 VM은 replica로 붙는다.

**회고**
- 처음 구축 때(11-24)는 첫 시험에서 VIP가 옮겨가지 않았다(keepalived 문법 오류). 장애 시험을 하지 않았다면 실제 장애 때 처음 발견했을 문제다.
- 이번에는 5단계에서 문제를 찾았다. DB 템플릿이 "0번 DB = primary"로 고정되어 있어, 그대로 db01을 교체하면 **새 primary가 하나 더 생기는** 구조였다. plan을 실행하기 전에 템플릿을 읽고 발견했다. 그래서 primary 번호를 변수(`db_primary`)로 바꿨다. 이제 장애 뒤 복귀도 코드로 한다.

## 7. AI 활용  (평가 ⑥ 8점)
- 지침: [CLAUDE.md](../CLAUDE.md). 시크릿 금지, Terraform 전용, 기존 자원 수정 금지, 실측만 기록.
- AI가 틀린 사례 18건을 [ai-log.md](../ai-log.md)에 남겼다. 모두 실행 결과로 발견했다.
- 대표 사례:
  - VPN 출처 대역을 잘못 지정했다.
  - VR이 user-data를 주지 않는데도 cloud-init에 의존했다.
  - MTU 1500으로 tier 간 SSH가 멈췄다. 재구축 때는 bastion 자신도 같은 문제에 걸렸다.
  - keepalived 문법 오류로 VIP 상태 검사가 꺼져 있었다.
  - egress가 기본 허용이었다.
  - plan 파일에 시크릿이 평문으로 들어갔다.
  - Windows 줄바꿈(CRLF) 때문에 보안 지표 스크립트가 실행되지 않았다.
- 사람이 확인한 지점: 콘솔 화면 캡처(cloud-init 미적용 확인), 기존 자원 보호 범위, 주제 선정(안내서 예시 주제를 피해 학원 출결·수납으로 변경), 진행 승인.

## 8. 비용과 상용화  (평가 ⑦ 7점)
Solid Cloud는 교내 자원이라 과금이 없다. 아래는 상용 클라우드 단가를 **가정**한 값이다.

| 항목 | 가정 단가(월) | 수량 | 월 비용 |
|---|---|---|---|
| 1 vCPU/2GB VM | 15,000원 | 4 | 60,000원 |
| 2 vCPU/4GB VM | 30,000원 | 2 | 60,000원 |
| 공용 IP | 5,000원 | 2 | 10,000원 |
| 백업 스토리지 50GB | 3,000원 | 1 | 3,000원 |
| **합계** | | | **약 133,000원** |

- 학원 300곳 기준 학원당 약 440원/월 (가정). 1.3절 목표(1천 원 이하)를 만족한다.
- **차별점**: 학원용 관리 서비스는 기능(알림톡, 시간표)으로 경쟁한다. 이 설계는 "다른 학원 데이터가 절대 안 보인다"(DB 수준 RLS)와 "등원 시간에 멈추지 않는다"(서버·DB 1대 장애 무중단 실측)를 숫자로 보여줄 수 있다. 학부모·원장에게 설명할 수 있는 신뢰 근거가 된다.
- **규모 확대 위험**
  - 웹은 수평 확장이 된다. 계획된 교체는 drain으로 무중단이지만, VR LB에 헬스체크가 없어 갑작스러운 VM 장애는 대수가 늘수록 영향이 커진다.
  - DB는 쓰기가 primary 한 대에 몰린다. 학원이 10배가 되면 읽기 replica 분리나 학원 단위 샤딩이 필요하다.
  - 승격이 수동이라 야간 장애 때 사람이 대응해야 한다. 다만 학원은 밤에 쓰지 않아 영향이 작다.

## 9. 회고
- 가장 시간이 많이 든 것은 서비스가 아니라 **환경의 숨은 동작**이었다. 모두 문서가 아니라 측정으로 알아냈다.
  - VPN SNAT 주소
  - VR의 user-data 미제공
  - tier 간 MTU
  - egress 기본 허용
  - 줄바꿈(CRLF)
- "설정했다"와 "동작한다"는 다르다. keepalived, exporter, egress ACL, 보안 지표 수집 모두 설정은 있었지만 동작하지 않았다. 장애·보안 시험과 대시보드 확인이 이것을 드러냈다.
- 주제를 바꿔 처음부터 다시 만든 것이 그 자체로 재현성 시험이 됐다. 인프라 코드는 그대로 쓸 수 있었다. 문제는 코드 밖(줄바꿈, bastion MTU)에서 나왔다.
- 다음에 할 일: VM 갑작스러운 장애를 위한 LB 헬스체크(외부 LB 또는 감시 스크립트가 자동 drain), primary 자동 승격(펜싱 포함), 보안 로그 외부 보관.

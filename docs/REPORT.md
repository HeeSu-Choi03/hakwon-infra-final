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
| 백업 복구 | 암호화 백업에서 복구 가능 | 출석 9,135건 일치, 복구 21초. mon 소실 뒤 오프사이트 사본으로 4분 32초 | `evidence/restore-test.txt`, `dr-offsite.txt` |
| 무중단 배포 | 가용성 99% 이상 | 롤링 교체 중 실패 0건 / 1,852건 (95% 신뢰 하한 99.84%) | `evidence/rolling-probe.txt` |
| 테넌트 분리 | 다른 학원 데이터 조회 0건 | 9/9 통과 | `evidence/smoke-test.txt` |
| 보안 탐지 | SSH 대입·토큰 추측·설정 변조 경보 | 3종 모두 탐지, 34~83초 | `evidence/security-monitoring.txt` |
| 외부 개방 | 443, 2222, 3000만. 출처는 VPN 게이트웨이 1개 | 정책 P1·P4로 강제, 위반 0건 | `evidence/policy-check.txt` |
| 긴급 패치 | HIGH 취약점 당일 반영, 무중단 | 7건 → 0건, 패치 중 실패 0건 / 1,811건 | `evidence/s5-*.txt` |
| 재현성 | 코드만으로 다시 만들 수 있음 | destroy 255초 → apply 274초, 다시 plan 변경 0 | `evidence/repro.txt` |

## 2. 아키텍처와 설계 근거  (평가 ② 20점)

### 2.1 전체 구성도
![그림 1. 전체 아키텍처 (draw.io, 원본 docs/architecture.drawio)](img/architecture.png)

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
| 백업 | `pg_receivewal --synchronous --slot`으로 WAL 실시간 수신 + 매일 WAL 포함 암호화 베이스 백업 + PC 오프사이트 사본 | RPO 0. mon을 잃어도 오프사이트 사본으로 복구 (6.4절) |
| 주소 관리 | 사설 대역·VPN 주소는 `terraform.tfvars` 변수. tier와 호스트 주소는 `cidrsubnet`/`cidrhost`로 계산 | 저장소에 내부 주소를 남기지 않는다 |

### 2.4 SPOF 분석
| 구성요소 | SPOF 여부 | 대응 / 한계 |
|---|---|---|
| web | 아니오 | 3대 + LB + 서버 간 우회 |
| DB | 아니오 | Replica 승격(RTO 11.3초 실측) |
| Redis | 아니오 | 캐시 장애 시 DB로 폴백 (성능만 저하) |
| 가상 라우터 | 완화 | Redundant VPC offering(VR 2대) 사용 |
| mon | 서비스 경로 밖 | 장애 시 관측·관리 접근만 영향. 백업 사본은 PC에 오프사이트로 있다(6.4절). mon 자체 장애는 경보가 없다 |

### 2.5 대안 비교
| 결정 | 선택 | 대안 | 이유 |
|---|---|---|---|
| 워크로드 | VM + Docker | Kubernetes | 8 vCPU에서는 K8s 컨트롤 플레인 오버헤드가 크다 |
| 설정 전달 | Terraform이 bastion을 거쳐 SSH로 cloud-config를 NoCloud seed에 넣는다 | VR user-data | 이 환경의 VR이 user-data를 주지 않았다 (7장) |
| 변경 반영 | VM 교체(불변 인프라, `-replace`) | 실행 중인 VM에서 cloud-init 재실행 | 상태 있는 DB에서 재실행하면 위험하다 |
| 웹 장애 감지 | VR LB(헬스체크 없음) + 각 웹 Nginx의 실패 우회 + 교체 시 drain | 앞단에 Nginx LB VM(passive 헬스체크 `max_fails`) | vCPU가 8/8이라 LB VM을 두려면 웹을 2대로 줄여야 한다(5.1절 병목 재발). LB 1대는 그 자체로 SPOF이고, Keepalived 2대는 자원이 더 든다 |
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
  - apply: 274초, 38개 생성 (VM 6대, SSH 프로비저닝 포함) — 이후 설정 해시 자원 6개를 더해 지금은 44개 (6.4절)
  - 다시 plan: "No changes" (멱등)
  - 이후 약 5분 안에 VM 6대 모두 cloud-init `done`, 스모크 9/9 통과 (`evidence/smoke-test.txt`)
- 매 변경마다 `fmt` → `validate` → `plan` → `check_plan.py` → `apply` 순서로 진행했다.
- 주제를 바꾸기 전 결과(소상공인 주문·재고)는 git 태그 `v1-gage`로 남겼다. 같은 인프라 코드에서 앱·스키마만 바꿔 다시 만들 수 있었다는 것도 재현성의 근거다.

### 3.1 운영 절차
| 작업 | 절차 | 걸린 시간(실측) | 서비스 영향 |
|---|---|---|---|
| 처음 배포 | `terraform.tfvars` 작성 → `init` → `plan` → `check_plan.py` → `apply` → `smoke.py` | apply 274초 + 기동 약 5분 | - |
| 앱 변경 배포 | `app/` 수정 → `scripts/rolling.ps1` (한 대씩 drain → 교체 → `/readyz` 확인 → LB 복귀) | 3대 약 18분 | 실패 0건 (5.5절) |
| 웹 확장·축소 | 변수 `web_count` 변경 → `plan`에서 추가 VM만 생기는지 확인 → `apply` | VM 1대 약 5분 | 없음 |
| DB 장애 후 복귀 | `pg_promote()` → `db_primary` 변경 → 옛 primary `-replace` (6.2절 런북) | 승격 11.3초, 복귀 약 5분 | 승격 동안만 쓰기 실패 |
| 백업 복구 시험 | mon에서 `restore_test.sh` (복호화 → WAL 재생 → 출석 수 비교) | 23초 | 없음 (운영 DB와 별도 컨테이너) |
| 오프사이트 복사 | PC에서 `scripts/offsite_backup.py` (매일). 복구는 번들을 올리고 `restore_test.sh <번들>` | 복사 17초, 복구 30초 | 없음 |
| 설정(템플릿) 변경 | 템플릿 수정 → plan에서 해당 VM 교체 확인 → 웹은 `rolling.ps1`, mon은 `apply`, DB는 멈추고 6.2절 순서로 | VM 1대 약 5분 | DB 외 없음 |
| 전체 재구축 | `scripts/repro.ps1` (destroy → apply → plan 변경 0 확인) | 약 9분 + 기동 5분 | 전체 중단 (시험 환경에서만) |

- seed 재부팅 직후 VM이 다른 tier에서 보이지 않는 경우가 드물게 있었다(원인 미확인, 콘솔에서는 정상 부팅). `scripts/kick.py`가 bastion에서 응답 없는 VM만 골라 API로 한 번 재부팅한다.
- 주소·시크릿은 `terraform output`에서 읽는다. 스크립트와 문서에 주소를 적지 않는다.

## 4. 보안·DevSecOps  (평가 ⑤ 10점)

### 4.0 위협 모델
지킬 것은 **학원별 원생 명단(미성년자 개인정보)**과 **수납 기록**이다. 공격자와 사고 유형별로 막는 곳과 남은 위험을 정리했다.

| 자산 / 위협 | 경로 | 대응 (설계) | 확인 방법 | 남은 위험 |
|---|---|---|---|---|
| 다른 학원 데이터 조회 | 앱 버그, 토큰 바꿔치기 | 토큰 → 학원 매핑, RLS(FORCE), 앱 계정은 비소유자 | 스모크: 필터 없는 쿼리도 자기 학원만 | 토큰 자체가 유출되면 그 학원 데이터는 보인다 |
| 토큰 추측·대입 | API 무차별 요청 | 토큰 해시 저장, 401 지표 + `HttpAuthDeniedSpike` | 300회 시험 → 82.7초 탐지 | 요청 제한(rate limit)은 없다 |
| 서버 침입 | SSH 대입 | 외부는 bastion 2222만, 키 인증만, 출처는 VPN 1개 | 10회 시험 → 69.7초 탐지 | VPN 계정이 털리면 입구까지는 온다 |
| 백도어 설치 | sshd·sudoers·authorized_keys 변조 | 해시 비교 + `IntegrityViolation` | 변조 → 34.1초 탐지 | root 권한이면 스크립트도 지울 수 있다 (`SecurityTelemetryMissing`로 보완) |
| 데이터 반출·C2 | 침해된 VM에서 외부 연결 | egress 허용 목록 + 전체 거부, 정책 P5 | 6.1절 전후 비교 | 443은 열려 있어 HTTPS로 나가는 것은 막지 못한다 |
| 시크릿 유출 | 코드·plan 파일·캡처 | `random_password`, tfvars·plan gitignore, gitleaks(CI), 캡처 가림 | gitleaks 이력 전체 0건 | 로컬 PC의 state 파일은 보호 대상 |
| 의존성 취약점 | 라이브러리 CVE | 하위 의존성까지 고정, CI Trivy(HIGH 이상 실패) | 6.3절 S5 | 새 CVE는 발표 뒤에만 잡힌다 |
| 기록 위·변조 | 수납 기록 수정·삭제 | 감사 로그는 INSERT만 허용, 수납은 원자적 차감 | 권한 표(app/schema.sql) | DB 관리자(postgres) 권한은 막지 못한다 |
| 데이터 유실 | DB 장애, 실수, 백업 서버 소실 | 복제 + WAL 실시간 수신(슬롯) + WAL 포함 암호화 백업 + 오프사이트 사본 | RPO 0, 로컬·오프사이트 복구 시험 | 오프사이트는 수동 복사라 마지막 복사 이후분은 잃는다 (6.4절) |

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

- 앱 코드도 `trivy fs --scanners vuln,secret,misconfig app`으로 검사했다. 시크릿 0, Dockerfile 설정 문제 0건이다 (`evidence/trivy-app.txt`). 의존성 취약점도 0건이었지만, 이것은 직접 의존성 목록만 본 결과였다. 실행 중인 컨테이너를 검사하자 HIGH 3건이 나왔다(6.3절 S5). 지금은 설치 전체를 고정하고 CI가 HIGH 이상이면 실패시킨다. Trivy가 잡지 못하는 CloudStack 규칙은 정책 P1~P5로 보완했다. 실제로 P5가 egress 미차단을 잡았다(6.1절).
- `--selftest`로 위반 샘플을 넣어 다섯 규칙이 모두 잡히는지 확인했다. 수정 전 plan은 P5 위반 1건(`evidence/policy-check-s4-before.txt`), 현재 plan은 위반 0건이다.
- 파이프라인: `.github/workflows/check.yml`이 push마다 fmt·validate, Trivy(설정 + 앱 의존성 취약점), 정책 selftest, gitleaks(커밋 이력 전체)를 실행한다. apply는 VPN 안에서 사람이 plan을 확인한 뒤 실행한다.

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

![그림 9. Prometheus 경보 규칙 (첫 구축 때 화면, 가용성 4 + 보안 5. 지금은 백업·SLO 경보를 더해 16개)](../evidence/screenshots/05-grafana-alert-rules.jpg)

- 원복하자 불일치가 0으로 돌아왔다. 탐지 시간은 수집 주기(1분)에 경보 대기(`for`)를 더한 값이다. 더 빨라야 하면 수집 주기를 줄이면 된다.
- 이 모니터링이 실제로 문제를 잡은 사례가 있다. 재구축 직후 대시보드가 "No data"였다. Windows에서 작업한 스크립트가 CRLF 줄바꿈으로 들어가 실행되지 않았기 때문이다(7장). `SecurityTelemetryMissing`이 노리는 "조용해진 감시"가 바로 이런 상황이다.
- 한계: 로그 기반이라 공격자가 root를 얻으면 로그와 스크립트를 지울 수 있다. 로그를 외부로 보내 보관하는 것은 다음 과제다.

## 5. 검증과 수치  (평가 ④ 15점)

### 5.0 시험 방법
| 시험 | 도구 | 방법 | 통과 기준 |
|---|---|---|---|
| 부하 | `scripts/load.py` (Python 스레드, open model) | 목표 RPS로 60초 동안 일정 간격 요청. 학생 조회 70% / 등원 25% / 수납 5%, 두 학원 토큰 섞음. 응답이 늦어도 다음 요청은 예정대로 보낸다 | 50 RPS에서 p95 ≤ 300ms, 오류율 ≤ 1% |
| 웹 장애 | `scripts/failover_web.py` | web01 앱 컨테이너 중지 → 60초 동안 0.5초마다 `/healthz` | 성공률 100% |
| DB 장애 | `scripts/failover_db.py` | 1초마다 출석 기록, db01 PostgreSQL SIGKILL, 3회 연속 실패 시 `pg_promote()` | RTO ≤ 30분, 마지막 성공 기록이 새 primary에 있음 |
| 백업 복구 | `scripts/restore_test.sh` | 베이스 백업 → 복호화 → WAL 재생 → 별도 컨테이너 기동 → 출석 수·마지막 시각 비교 | 운영 DB와 일치 |
| 롤링 교체 | `scripts/rolling.ps1` + `probe.py` | 교체 동안 외부에서 0.5초마다 HTTPS 요청 | 가용성 ≥ 99% |
| 보안 탐지 | `scripts/sec_test.py` | SSH 대입, 잘못된 토큰, 설정 변조를 흉내 내고 Prometheus 경보가 firing될 때까지 시간 측정 | 3종 모두 경보 |
| 격리 | `scripts/smoke.py` | 학원 A·B 토큰으로 조회·기록 후 서로의 데이터가 보이거나 바뀌는지 확인 | 9/9 |

- 부하는 VPN을 거친 PC 한 대에서 보냈다. VPN 구간 지연이 포함된 값이다. 실제 학원 단말은 인터넷을 거치므로 지연이 더 클 수 있다.
- 모든 원본 출력은 `evidence/`에 있다. 수치는 그 파일에서 그대로 옮겼다.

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
`scripts/restore_test.sh`(mon): 베이스 백업(AES-256, WAL 포함) → 복호화 → WAL 재생 → PostgreSQL 16 컨테이너로 기동.
- mon 로컬 백업: 복구 21초, 백업 시작부터 조회 가능까지 23초 (첫 회는 이미지 내려받기 포함)
- 복구본과 운영 DB 모두 출석 9,135건이고, 마지막 출석 시각도 같다 → **RPO 0** (`evidence/restore-test.txt`)
- 오프사이트 번들(PC 보관): mon을 지운 뒤 새 mon에서 복구 4분 32초(6.4절). 처음에는 복구되지 않았다. 이 시험으로 WAL 수신기 정지와 베이스 백업의 WAL 누락을 찾았다.
- 스냅샷은 같은 저장소에 있어 원본과 함께 사라지므로 백업으로 세지 않았다. 3-2-1 기준:

| 규칙 | 이 구성 | 판정 |
|---|---|---|
| 사본 3개 | 운영 primary + replica + mon 백업 + PC 오프사이트 번들 | 충족 |
| 매체 2종 | CloudStack 볼륨 + PC 디스크 | 충족 |
| 오프사이트 1개 | PC의 암호화 번들 (수동, 매일 실행 가정) | 부분 충족: 자동 예약과 불변 저장소(WORM)는 없다 |

### 5.5 SLI / SLO
- SLI: blackbox HTTPS 프로브 성공률 `avg(avg_over_time(probe_success[5m]))` (Prometheus 기록 규칙)
- SLO: 월 99.9%. **에러버짓 = 100% − 99.9% = 0.1% → 30일 × 24 × 60 × 0.001 = 43.2분**.
- 에러버짓 정책: 예산이 남으면 평소처럼 배포한다. 다 쓰면 보안 패치(S5 같은 경우)와 긴급 수정 외 배포를 멈추고 안정화에 집중한다.
- 시험에서 쓴 예산 (계획된 시험도 사용자 영향으로 계산):

| 사건 | 사용자 영향 | 예산 사용 |
|---|---|---|
| S1 DB primary 중단 | 쓰기 11.3초 실패 (조회는 정상) | 11.3초 ÷ 2,592초 = **0.44%** |
| 웹 1대 장애 | 실패 0건 | 0% |
| 롤링 교체 2회 (5.5절, S5) | 실패 0건 / 3,663건 | 0% (표본 한계 안에서) |

- 알림은 원인이 아니라 **증상(사용자 영향)**에 건다. 번레이트(오류율 ÷ 0.1%)를 두 창으로 본다 (`terraform/templates/mon.yaml.tftpl`).

| 알림 | 조건 | 뜻 | 등급 |
|---|---|---|---|
| SLOBurnRateFast | 5분·1시간 번레이트 모두 > 10 | 3일 안에 한 달 예산을 다 쓰는 속도 | page (즉시 호출) |
| SLOBurnRateSlow | 30분·6시간 모두 > 2, 15분 지속 | 15일 안에 다 쓰는 속도 | ticket (업무 시간) |
| NoPostgresPrimary, PostgresDown | 쓰기 불가 | 출결·수납 중단 | page |
| InstanceDown, WebProbeFailed | 서버 1대 이상 | 이중화로 사용자 영향 없음 | ticket |
| 보안 경보 5종 | 4.4절 | 증거 보존이 먼저 | page (인증서 만료만 ticket) |

- Alertmanager가 `severity` 라벨로 page·ticket을 나눈다. 모든 알림에 "지금 할 조치"를 `annotations.action`으로 붙였다. 실제 수신처(Slack 웹훅 URL)는 시크릿이라 저장소에 넣지 않았다. 규칙은 `promtool check rules`(16개)와 `amtool check-config`로 검사했다.
- 롤링 교체 중 외부 프로브(`evidence/rolling-probe.txt`): **1,852건 중 실패 0건**. 0.5초 간격 표본이라 "100% 무중단"이 아니라, 통계적으로 말할 수 있는 것은 **가용성 99.84% 이상(95% 신뢰, 실패율 상한 ≈ 3/n)**이다. 계획된 교체에 한한 값이다.
- 처음에는 98.99%(1,675건 중 17건 실패)로 목표에 못 미쳤다. 실패는 VM이 삭제되는 순간과 새 VM이 부팅하는 동안에 몰렸다. VR LB에 헬스체크가 없어서, 지워지는 VM과 아직 준비 안 된 VM에도 요청을 보냈기 때문이다.
- 조치 (scripts/rolling.ps1, scripts/lb_drain.py):
  1. 교체할 VM을 API로 LB에서 먼저 뺀다(drain). 10초 동안 진행 중인 요청이 끝나기를 기다린다.
  2. 새 VM은 `-target`으로 LB 규칙을 건드리지 않고 만든다. LB 밖에서 부팅·설정한다.
  3. 앱 `/readyz`가 응답한 뒤 전체 `terraform apply`로 LB `member_ids`에 넣는다. 다시 plan하면 변경 0이다.
- 첫 시도(97.28%)는 스크립트가 새 서버 준비를 기다리지 않은 버그였다(7장).

## 6. 시나리오 대응  (평가 ⑧ 20점)
세 시나리오를 같은 틀로 정리했다: **상황·목표 → 타임라인(주입·감지·완화·복구) → 조치와 설계 변경 → 전후 수치 → 포스트모템**. 시각은 KST로 통일했다. 포스트모템은 비난 없는(blameless) 방식으로, 사람의 실수 대신 그 실수를 통과시킨 구조를 적었다. 원인은 트리거(직접 계기)·잠재 요인(오래된 결함)·증폭 요인(피해를 키운 조건)으로 나눴다.

| 시나리오 | 대응 목표 | 감지 지연 | 완화까지 | 복구까지 | 목표 달성 |
|---|---|---|---|---|---|
| S4 egress·시크릿 | 발견 30분 안에 차단, 서비스 중단 0 | 발견 = 시험 (경보 없음) | 10분 (Terraform 거부 규칙) | 15분 (재시험 통과) | 달성 |
| S1 DB 중단 | 쓰기 RTO ≤ 30분, RPO ≤ 1분 | 3.2초 | 5.0초 (pg_promote) | 11.3초 | 달성 (RPO 0) |
| S5 HIGH CVE | 당일 패치, 배포 중 실패 0 | 검사 = 발견 | 2분 (고정 + CI 차단) | 19분 (3대 교체) | 달성 |
| S1-b 백업 서버 소실 | 오프사이트 사본으로 복구, RPO ≤ 1일 | 경보 없음 (감시 서버 자신) | 4분 1초 (새 mon) | 4분 32초 (복구본 조회) | 달성 (2차 시도, 1차 실패) |

### 6.1 S4 보안 사고: 시크릿 유출 + 이상 egress
**상황.** 웹 서버 하나가 침해됐다고 가정한다. 공격자는 외부 C2 서버로 연결하거나 데이터를 내보내려 하고, 같은 시기에 코드 저장소로 시크릿이 새어 나간다. **목표:** 발견 30분 안에 허용 목록 밖 egress를 막고 서비스는 멈추지 않는다. 시크릿은 저장소에 들어가기 전에 막는다.

2026-11-24 처음 구축할 때 발견하고 고친 사건이다. 2026-12-03 재구축 뒤에도 같은 결과인지 다시 확인했다.

| 시각(KST, 11-24) | 사건 |
|---|---|
| 14:50 | 침해된 VM이 외부로 나가는 상황을 가정하고 db02에서 외부 포트 연결 시험 |
| 14:54 | 허용 목록 밖 포트(2052/2082/8880/8443/8080)가 모두 통과하는 것을 발견 |
| 14:55 | API로 ACL 조회: 허용 규칙만 있고 거부 규칙이 없음. 기본 동작이 "허용" |
| 15:00 | Terraform `deny_egress` 자원 추가(허용 규칙보다 큰 번호), 정책 P5 추가 |
| 15:05 | 재시험: 80/443만 열림, 나머지 차단. DNS 정상, 서비스 정상 |
| 15:06 | 더미 AWS 키를 커밋하려 하자 gitleaks가 2건 탐지. 같은 과정에서 `tf.plan`·`tfplan.json`이 스테이징된 것을 발견해 제외 |

| | 수정 전 | 수정 후 | 재구축 후 (12-03) |
|---|---|---|---|
| 외부 임의 포트 egress | 5/5 통과 | 0/5 통과 | 443만 허용, 4444/22/6667/8080 차단 |
| 정책 검사 | P5 위반 1건 | 0건 | 0건 |
| 스테이징된 시크릿 파일 | tf.plan, tfplan.json | 0 (gitleaks no leaks) | 0 |

근거: `evidence/s4-egress-before.txt`, `s4-egress-after.txt`(12-03 재확인), `s4-secret-leak.txt`, `trivy-config-before.txt`(Trivy가 CloudStack 규칙을 못 잡은 기록).

**실제 침해였다면 대응 순서** (보안 사고는 빠른 복구보다 증거가 먼저다)
1. 증거 보존: 해당 VM의 `/var/log`, `hakwon_sec` 지표, 컨테이너 로그, CloudStack 이벤트를 mon으로 복사한다. 재시작·삭제는 그 뒤에 한다.
2. 격리: 해당 VM을 LB에서 뺀다(`lb_drain.py`). 출결·수납은 나머지 웹 서버가 처리한다.
3. 시크릿 폐기·교체: DB 앱 비밀번호, 학원 토큰을 바꾼다. `random_password`를 `-replace`하고 웹을 롤링 교체한다. 유출된 값은 바꾸기 전까지 계속 유효하다.
4. 감사 로그 확인: DB 감사 로그(INSERT만 가능)와 CloudStack API 이벤트로 범위를 정한다.
5. 재생성: 침해된 VM은 고치지 않고 `-replace`로 새로 만든다(불변 인프라).
- 재현은 더미 키와 시험 포트로만 했다. 실제 키는 쓰지 않았다.

**포스트모템**
- 트리거: 침해된 VM이 임의 포트로 외부 연결 (가정).
- 잠재 요인: CloudStack VPC ACL의 egress 기본값이 "허용"인데, 허용 규칙만 적었다.
- 증폭 요인: 처음 시험에서 고른 포트가 상대 서버에서 원래 닫혀 있어 차단된 것처럼 보였다. Trivy에 CloudStack 규칙이 없었다.
- 5 Whys: egress가 열렸다 → 거부 규칙이 없었다 → 허용 규칙만으로 충분하다고 가정했다 → 기본 동작을 시험으로 확인하지 않았다 → **차단 시험에 대조군(확실히 열린 포트)을 쓰는 기준이 없었다**.

| 재발 방지 | 담당 | 확인 방법 |
|---|---|---|
| 정책 P5: egress 전체 거부 규칙이 없으면 plan 단계에서 실패 | 인프라 | `policies/check_plan.py` selftest (CI) |
| 차단 시험에 대조군 포트(443) 포함 | 운영 | `scripts/egress_test.sh` |
| gitleaks 커밋 이력 전체 검사, plan 파일 gitignore | 개발 | CI gitleaks 단계 |

**회고**
- 근본 원인은 "허용만 적으면 나머지는 막힌다"는 검증하지 않은 가정이다. 처음 시험에서 고른 포트(4444 등)는 상대 서버가 원래 열지 않은 포트여서 차단처럼 보였다.
- 교훈: 차단을 시험할 때는 "상대가 확실히 응답하는 포트"를 대조군으로 쓴다.
- 재발 방지: P5 정책이 plan 단계에서 막는다. 재구축한 뒤에도 규칙이 그대로 만들어졌다.

### 6.2 S1 장애: DB primary 중단 (2026-12-03)
**상황.** 수업 시간 중 출결이 몰리는 때 DB primary가 갑자기 멈춘다. 출석·수납 기록(쓰기)이 실패한다. **목표:** 쓰기 RTO 30분 이내, RPO 1분 이내(결제 기록 유실 0이 이상적), 조회는 계속.

| 시각(장애 시험 시작 기준) | 사건 |
|---|---|
| 0s | 출석 트래픽 1 RPS 진행 중 |
| 12.9s | db01 PostgreSQL 비정상 종료 (SIGKILL) |
| 13.9s | 첫 출석 실패(500) — 영향 시작 |
| 16.1s | 3회 연속 실패 → 감지 (감지 지연 3.2초) |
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

**포스트모템**
- 트리거: db01 PostgreSQL 프로세스 비정상 종료.
- 잠재 요인: 자동 승격이 없다(split-brain 방지를 위한 선택). DB 템플릿이 "0번 = primary"로 고정되어 있었다.
- 증폭 요인: 없음. 조회는 replica와 캐시로 계속됐고, 감지는 3초 만에 됐다.

| 재발 방지 | 담당 | 확인 방법 |
|---|---|---|
| primary 번호를 변수 `db_primary`로 | 인프라 | 교체 뒤 `pg_stat_replication`에 streaming |
| `NoPostgresPrimary`를 page 등급 + 런북 조치 문구 | 운영 | 알림 annotations에 "pg_promote()" |
| 자동 승격(펜싱 포함) 검토 | 인프라 | 9장 다음 할 일 |

**회고**
- 처음 구축 때(11-24)는 첫 시험에서 VIP가 옮겨가지 않았다(keepalived 문법 오류). 장애 시험을 하지 않았다면 실제 장애 때 처음 발견했을 문제다.
- 이번에는 5단계에서 문제를 찾았다. DB 템플릿이 "0번 DB = primary"로 고정되어 있어, 그대로 db01을 교체하면 **새 primary가 하나 더 생기는** 구조였다. plan을 실행하기 전에 템플릿을 읽고 발견했다. 그래서 primary 번호를 변수(`db_primary`)로 바꿨다. 이제 장애 뒤 복귀도 코드로 한다.

### 6.3 S5 긴급 취약점: 운영 중인 웹 의존성의 HIGH CVE (2026-12-03)
**목표:** HIGH 이상 취약점을 발견 당일 모든 웹 서버에 반영하고, 배포 중 사용자 요청 실패 0건.

**상황.** 12-03 재구축이 끝난 뒤 "실제로 돌고 있는 것"을 다시 검사했다. 기존 CI의 Trivy는 `app/requirements.txt`를 검사해 0건이었지만, 이 파일에는 직접 의존성만 있었다. 운영 컨테이너 안의 `pip freeze`(하위 의존성 포함)를 검사하자 결과가 달랐다.

| 시각(KST) | 사건 |
|---|---|
| 22:05 | web01 컨테이너 `pip freeze` → Trivy: **7건 (HIGH 3, MEDIUM 3, LOW 1)**. 모두 하위 의존성 starlette 0.41.3 (CVE-2025-62727 등) |
| 22:06 | 영향 판단: 인터넷 노출은 없지만(VPN 출처만) 웹 3대 모두 같은 이미지. HIGH가 있으므로 당일 패치 |
| 22:07 | `requirements.txt`를 하위 의존성까지 전부 고정(fastapi 0.165.0, starlette 1.10.0). 새 목록 Trivy 0건. CI에 "HIGH 이상이면 실패" 단계 추가 |
| 22:07:34 | 롤링 교체 시작 (web01 drain → 교체) |
| 22:12:14 | web01 새 버전 준비 완료, LB 복귀 |
| 22:12:37 | web02 drain → 교체 |
| 22:18:39 | web02 준비 완료 |
| 22:19:02 | web03 drain → 교체 |
| 22:24:34 | web03 준비 완료, 롤링 종료 (약 17분) |
| 22:26 | 3대 `pip freeze` 재검사 0건, 스모크 테스트 전부 통과 |

**조치와 설계 변경**
- 의존성: 직접 의존성만 적던 방식 → 설치되는 전부를 버전 고정. 이미지가 매번 같은 버전으로 만들어진다.
- 파이프라인: `check.yml`에 `trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 app` 추가. 고정 목록에 HIGH가 생기면 push가 실패한다.
- Terraform: 자원 정의는 바뀌지 않았다. 앱은 cloud-config로 VM 생성 시 빌드되므로 `rolling.ps1`(drain → `-replace` → `/readyz` → LB 복귀)로 반영했다.
- 안전장치: 새 버전이 `/readyz`를 통과하지 못하면 롤링이 그 자리에서 멈추고 나머지 2대는 옛 버전으로 계속 서비스한다.

| | 패치 전 | 패치 후 |
|---|---|---|
| 운영 컨테이너 취약점 | 7건 (HIGH 3) | 0건 |
| starlette / fastapi | 0.41.3 / 0.115.6 | 1.10.0 / 0.165.0 |
| 패치 중 외부 요청 실패 | - | 0건 / 1,811건 |
| CI가 잡는 범위 | 직접 의존성 목록만 | 설치 전체 목록, HIGH 이상이면 실패 |

근거: `evidence/s5-vuln-before.txt`, `s5-vuln-after-lock.txt`, `s5-vuln-after-deploy.txt`, `s5-rolling.log`, `s5-probe.txt`.

**포스트모템**
- 트리거: starlette 0.41.3에 HIGH CVE 공개.
- 잠재 요인: `requirements.txt`에 직접 의존성만 적어, 하위 의존성은 빌드 시점마다 달라지고 검사 대상에서도 빠졌다.
- 증폭 요인: CI 검사가 "0건"을 보여 줘 안전하다고 믿게 만들었다.
- 5 Whys: 취약한 라이브러리가 돌았다 → 하위 의존성이 고정되지 않았다 → 검사도 직접 의존성만 봤다 → 검사 대상을 "실제 설치 목록"으로 정하지 않았다 → **배포물 기준으로 검사한다는 기준이 없었다**.

| 재발 방지 | 담당 | 확인 방법 |
|---|---|---|
| 설치 전체를 버전 고정 | 개발 | 컨테이너 `pip freeze` = `requirements.txt` |
| CI: HIGH 이상이면 실패 | 개발 | `check.yml` trivy vuln 단계 |
| 매주 예약 재검사 (아직 없음) | 운영 | 9장 다음 할 일 |

**회고**
- 근본 원인은 "검사한 파일"과 "실행되는 것"이 달랐던 것이다. 4.2절의 "앱 의존성 취약점 0"은 직접 의존성 목록에 대한 결과였다.
- 교훈: 취약점 검사는 배포되는 실제 목록(잠금 파일 또는 이미지)을 대상으로 한다.
- 재발 방지: 전부 고정 + CI 차단. 새 CVE가 발표되면 CI가 다음 push에서 실패한다. 정기 재검사(예: 매주 예약 실행)는 아직 없다.

### 6.4 S1-b 재해: 백업 서버(mon) 소실과 오프사이트 복구 (2026-12-03)
**상황.** mon VM이 통째로 사라진다(디스크 손상, 실수로 삭제). mon에는 Prometheus·Grafana와 함께 **모든 백업(WAL, 암호화 베이스 백업)**이 있다. 서비스 경로 밖이라 출결·수납은 계속되지만, 이때 DB까지 잃으면 되돌릴 사본이 없다. **목표:** mon 밖의 사본(3-2-1의 "1")만으로 DB를 복구한다. 오프사이트 RPO ≤ 1일(매일 복사), 복구 시간 ≤ 30분.

**1차 시도 — 실패 (22:48~22:57)**

| 시각(KST) | 구분 | 사건 |
|---|---|---|
| 22:48:52 | 준비 | `offsite_backup.py`로 mon 백업을 암호화 번들(155.7MB)로 PC에 복사 |
| 22:49:08 | 준비 | 복사 뒤 출석 1건 기록 (운영 DB 9,135건) |
| 22:49:33 | 주입 | Terraform `-replace`로 mon 삭제·재생성 → 옛 백업 소실 확인(새 mon `/backup/base` 0개) |
| 22:53:46 | 완화 | 새 mon 준비 |
| 22:56:30 | 실패 | 번들로 복구 시도 → PostgreSQL 기동 실패: `could not locate required checkpoint record` |

번들을 열어 보니 WAL이 세그먼트 `…09`에서 끝나 있었다. 베이스 백업은 `…0A`부터의 WAL이 있어야 복구된다. **옛 mon의 WAL 수신기는 어느 시점에 멈춰 있었고, 아무도 몰랐다.** 지금까지의 "RPO 0"은 수신기가 살아 있을 때만 맞는 말이었다.

**원인 (5 Whys)**
1. 복구가 실패했다 → 베이스 백업에 필요한 WAL이 번들에 없었다.
2. WAL이 없었다 → `pg_receivewal`이 `…09` 이후 받지 못했다. 베이스 백업은 `-X none`이라 자기 WAL이 없다.
3. 수신이 멈췄다 → 복제 슬롯이 없어서, 연결이 끊긴 동안 primary가 그 WAL을 지우면 다시 이어 받을 수 없다(추정: 장애 시험과 DB 재가입 때 끊겼을 가능성). 옛 mon의 로그는 VM과 함께 사라져 확정할 수 없었다.
4. 몰랐다 → 수신기 상태를 보는 지표와 경보가 없었다. 서비스는 계속 정상이었다.
5. 지표가 없었다 → **"백업은 복원해 봐야 안다"를 mon 밖 사본으로 시험한 적이 없었다.** mon 안에서 바로 복구하는 시험(5.4절)은 같은 순간의 WAL이 옆에 있어서 통과했다.

| 원인 구분 | 내용 |
|---|---|
| 트리거 | mon 소실 (가정, Terraform으로 재현) |
| 잠재 요인 | 수신기에 슬롯 없음, 베이스 백업이 WAL을 포함하지 않음, 백업이 mon 한 곳에만 있음 |
| 증폭 요인 | 수신기 상태 경보 없음. 감시(Prometheus)도 mon에 있어 mon이 사라지면 경보도 함께 사라진다 |

**조치와 설계 변경** (`terraform/templates/mon.yaml.tftpl`, `scripts/offsite_backup.py`, `scripts/restore_test.sh`)
- 베이스 백업 `-X none` → `-X fetch`: 파일 하나로 복구된다.
- `pg_receivewal --slot=mon`: 시작할 때 슬롯을 만들고(`--if-not-exists`, 페일오버 뒤 새 primary에도) 그 슬롯으로 받는다.
- 백업 지표 `hakwon-backupmon`(1분): 수신기 상태, 슬롯 기준 WAL 지연(바이트), 마지막 베이스 백업 나이 → 경보 `BackupReceiverDown`·`BackupWALLagging`(page), `BackupBaseStale`·`DiskSpaceLow`(ticket).
- 오프사이트: 베이스 백업 + WAL을 AES-256으로 묶어 PC로 복사(`offsite/`, gitignore). 복구 스크립트가 번들을 직접 받는다.
- Terraform: 위 변경을 적용하려다 **템플릿을 고쳐도 plan이 "변경 0"**인 것을 발견했다(`ignore_changes = [user_data]`). VM마다 설정 해시(`terraform_data.ud_*`)를 두고 `replace_triggered_by`로 연결했다. 이제 설정이 바뀌면 plan에 그 VM의 교체가 나온다.

**2차 시도 — 성공 (23:08~23:14)**

| 시각(KST) | 구분 | 사건 |
|---|---|---|
| 23:08:12 | 확인 | 고친 mon에서 로컬 복구 시험: 9,135건, 마지막 시각 일치 |
| 23:08:43 | 준비 | 오프사이트 번들(88.1MB, 16.9초) |
| 23:09:02 | 준비 | 복사 뒤 출석 1건 기록 (운영 DB 9,136건) |
| 23:09:25 | 주입 | mon 삭제·재생성 |
| 23:13:26 | 완화 | 새 mon 준비 (주입 후 4분 1초) |
| 23:13:57 | 복구 | 번들 업로드(10.4초) → 복호화·WAL 재생·기동(19초) → **9,135건 조회 가능** (주입 후 4분 32초) |

| | 1차 (수정 전) | 2차 (수정 후) |
|---|---|---|
| mon 소실 뒤 복구 | 불가 | 4분 32초 |
| 오프사이트 RPO | - | 42초 (복사 23:08:43 → 소실 23:09:25). 복사 뒤 기록 1건(9,136번)은 번들에 없다 |
| 수신기 정지 감지 | 감지 못 함 | `BackupReceiverDown` 133초 만에 page로 전달 (23:14:57 정지 → 23:17:08) |
| 수신기 재시작 뒤 WAL 지연 | - | 0바이트 (슬롯이 정지 동안의 WAL을 붙잡아 둠) |
| 설정 변경이 plan에 보이는가 | 아니오 ("변경 0") | 예 (해당 VM 교체) |

![그림 10. 수신기를 멈추자 BackupReceiverDown이 FIRING (severity=page, 조치 문구 포함)](../evidence/screenshots/06-prometheus-alert-firing.jpg)

![그림 11. Alertmanager가 같은 경보를 page 수신처로 보냄](../evidence/screenshots/07-alertmanager-page-route.jpg)

근거: `evidence/dr-mon-apply.log`(1차), `dr-offsite.txt`(2차), `restore-test.txt`, `alert-rules.txt`(규칙 16개 상태, 수신기 정지 재현).

**재발 방지**

| 조치 | 담당 | 확인 방법 |
|---|---|---|
| 베이스 백업 WAL 포함 + 수신기 슬롯 | 인프라 | 오프사이트 번들로 복구 시험 (분기 1회) |
| 백업 상태 경보 4종 | 운영 | 수신기를 멈춰 page 수신 확인 (위 133초) |
| 오프사이트 복사 매일 | 운영 | 지금은 PC에서 수동 실행. 예약 실행과 객체 저장소(불변 보관)는 아직 없다 |
| 감시를 mon 밖에서도 | 인프라 | mon 자체 장애는 경보가 없다. 외부 헬스체크가 필요하다 (9장) |

**회고**
- 장애 시험(S1)과 mon 안의 복구 시험(5.4절)은 모두 통과했지만, 둘 다 "백업 서버가 살아 있다"는 같은 가정 위에 있었다. 백업 서버를 지우고 나서야 사본이 쓸모없다는 것을 알았다.
- 사라진 VM의 로그는 되찾을 수 없다. 원인을 "추정"으로 남긴 것 자체가 로그를 외부에 보관해야 하는 이유다.

## 7. AI 활용  (평가 ⑥ 8점)
- AI(Claude Code)를 그냥 쓰지 않고, 할 수 있는 범위를 먼저 정해 두는 하네스(harness)를 만들었다.

| 요소 | 이 저장소의 수단 | 막는 것 |
|---|---|---|
| 지침 | [CLAUDE.md](../CLAUDE.md): 시크릿 금지, Terraform 전용, 기존 자원 수정 금지, 실측만 기록 | 규칙을 모르는 실수 |
| 권한 | CloudStack API 키는 tfvars에만, AI는 파일을 읽지 않고 스크립트가 값을 출력하지 않음. 기존 자원은 조회만 | 키 노출, 남의 자원 변경 |
| 도구 제한 | [.claude/settings.json](../.claude/settings.json): tfvars·tfstate·오프사이트 백업 읽기와 `terraform show -json`·`import`·강제 push 금지, `apply`·`destroy`·`push`는 확인 요청 | 시크릿 출력, 되돌릴 수 없는 변경 |
| 사람 승인과 기록 | 상태 있는 서버 교체 plan은 멈추고 확인, 콘솔·Grafana 로그인은 사람이 직접, 틀린 사례는 ai-log | 책임이 AI로 넘어가는 것 |
- AI가 틀린 사례 21건을 [ai-log.md](../ai-log.md)에 남겼다. 모두 실행 결과로 발견했다.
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
- 백업은 복원해 보기 전까지 가설이었다. mon 안의 복구 시험은 통과했지만, mon을 지우고 오프사이트 사본으로 복구해 보자 실패했다(6.4절). 통과한 시험이 어떤 가정 위에 있는지 따로 적어 두어야 한다.
- 다음에 할 일: VM 갑작스러운 장애를 위한 LB 헬스체크(외부 LB 또는 감시 스크립트가 자동 drain), primary 자동 승격(펜싱 포함), mon 밖의 외부 감시, 오프사이트 복사 예약 실행과 불변 저장소, 로그 외부 보관, 의존성 주간 재검사.

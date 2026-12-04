# AI 활용 기록

- 도구: Claude Code (Claude Opus 5.5)
- 지침: [CLAUDE.md](CLAUDE.md)

## 맡긴 일과 확인 방법

| 날짜 | 맡긴 일 | 확인 방법 | 결과 |
|---|---|---|---|
| 2026-12-03 | 주제 변경(소상공인 주문·재고 → 학원 출결·수납). 같은 인프라 구조에서 앱·스키마·스크립트·리포트를 바꿈 | 이전 결과는 git 태그 `v1-gage`로 보존. destroy → apply 재현성 시험, 스모크·부하·장애·보안 시험 재측정 | 채택 |

## AI가 틀린 사례 (2건 이상)

| 날짜 | AI 결과 | 무엇이 틀렸나 | 어떻게 알았나 | 수정 |
|---|---|---|---|---|
| 2026-12-03 | 같은 MTU 대책(bootcmd)이 있으니 다시 만들어도 프로비저닝이 된다고 판단 | MTU를 낮추는 bootcmd는 seed가 들어간 **뒤**에 실행된다. 맨 처음엔 bastion(mon)도 MTU 1500이라 같은 이유로 SSH 키 교환이 멈춤 | Terraform `remote command exited without exit status`, bastion에서 배너는 수신 | `terraform_data.bastion_mtu`로 프로비저닝 전에 mon MTU를 먼저 낮춤 |
| 2026-12-03 | Windows에서 작업한 스크립트를 그대로 cloud-config에 넣음 | git 체크아웃 과정에서 파일이 CRLF로 바뀌어 `hakwon-secmon`의 `#!/bin/sh
` 실행 실패 → 보안 지표 "No data" | Grafana 대시보드가 비어 있음 → VM에서 직접 실행 시 "No such file or directory", `file` 명령으로 CRLF 확인 | `.gitattributes`에 `eol=lf` 고정, 파일 37개 변환 후 전체 재생성 |
| 2026-12-03 | DB cloud-config에서 primary를 "0번 DB"로 고정 | 장애 뒤 런북 5단계(옛 primary를 `-replace`)를 하면 새 db01이 빈 primary로 시작해 primary가 둘이 되는 구조 | DB 장애 시험 후 교체 plan을 실행하기 전에 템플릿의 `role` 조건을 읽고 발견 | 변수 `db_primary` 추가, 새 primary에 복제 슬롯 생성 후 교체 → `pg_stat_replication`에 streaming 확인 |
| 2026-12-03 | 롤링 교체 스크립트의 준비 확인을 `ssh … "curl; sleep 5"` 90회 반복으로 작성 | 새 VM에 접속이 바로 실패하면 sleep이 실행되지 않아 90회가 4분 만에 끝남 → 앞 서버가 준비되기 전에 다음 서버를 지워 504 연속, 가용성 97.28% | 프로브 로그에서 실패가 web[2] 삭제 직후에 몰린 것과 rolling.log에 "준비됨" 줄이 없는 것을 대조 | 실패 시에도 5초 대기, 끝까지 준비 안 되면 중단(exit 1) |
| 2026-12-03 | 롤링 교체를 `-replace`만으로 설계 (LB 헬스체크가 없다는 것을 알면서 drain 생략) | 지워지는 VM과 부팅 중인 새 VM에 LB가 계속 요청 → 가용성 98.99%, 목표 99% 미달 | 프로브 로그의 실패 시각과 rolling.log의 교체 시각 대조 | `lb_drain.py`로 먼저 LB에서 빼고, 새 VM은 `-target`으로 LB 밖에서 만든 뒤 준비되면 전체 apply로 복귀 → 100% |
| 2026-12-03 | 앱 의존성 검사를 `requirements.txt`(직접 의존성만)에 대해서만 실행하고 "취약점 0"으로 보고 | 실제 컨테이너의 하위 의존성 starlette 0.41.3에 HIGH 3건 포함 7건 | 운영 컨테이너 `pip freeze`를 따로 Trivy로 검사 | 설치 전체를 버전 고정, CI에 HIGH 이상 실패 단계 추가, 롤링으로 3대 교체 (6.3절 S5) |
| 2026-12-03 | 백업을 `pg_receivewal`(슬롯 없음) + `pg_basebackup -X none`으로 설계하고 mon 안에서만 복구 시험 | 수신기가 어느 시점에 멈춰 WAL이 끊겼고, 베이스 백업은 자기 WAL이 없어 mon 밖 사본으로는 복구 불가 | mon을 지운 뒤 오프사이트 번들로 복구 → `could not locate required checkpoint record` | `-X fetch`, `--slot=mon`, 백업 상태 경보 4종, 오프사이트 복사 → 2차 시도 4분 32초 복구 (6.4절) |
| 2026-12-03 | VM에 `ignore_changes = [user_data]`만 두고 설정 변경은 `-replace`로 한다고 가정 | 템플릿을 고쳐도 plan이 "변경 0"이라 실행 중인 VM과 코드가 달라져도 보이지 않음 | 백업 수정을 적용하려던 plan 결과가 0건 | `terraform_data.ud_*`(설정 해시) + `replace_triggered_by` → 설정이 바뀐 VM만 plan에 교체로 나옴 |
| 2026-12-04 | 화면 추가 배포에서 웹 서버 한 대만 교체하려고 `-target=terraform_data.provision`(전체)·`-target=cloudstack_instance.web[i]`로 적용 | provision이 모든 VM의 user-data를 참조해 다른 서버의 user-data 해시 기록까지 갱신됨 → 나머지 두 대는 교체 없이 "변경 없음"으로 남아 옛 코드로 동작 | 서버별 응답 헤더(CSP 유무)를 확인 | 대마다 `-replace`로 교체, LB 재투입은 `lb_drain.py --add`로 한 대씩 (전체 apply가 두 대를 동시에 교체하지 않게) |
| 2026-12-04 | 시연 계정 비밀번호를 `\set` 줄로 만든 파일과 SQL 파일을 `cat`으로 이어 psql에 전달 | 마지막 `\set` 줄 끝에 줄바꿈이 없어 SQL 첫 줄이 강사 비밀번호 값에 붙음 → 강사만 로그인 실패 | 권한 시험(`role_test.py`)에서 강사 로그인 401, DB에 계정은 있음 | 각 줄 끝에 줄바꿈, 마이그레이션은 다시 실행하면 해시를 갱신하도록 수정 |
| 2026-12-04 | MTU 1400을 cloud-config `bootcmd`로 한 번만 설정 | 몇 시간 뒤 DB 2대·mon의 MTU가 1500으로 돌아가, 큰 응답(원생 50명 조회)이 VR에서 버려져 요청이 멈춤 | 권한 시험의 API 토큰 조회 시간 초과 → 컨테이너 안 스택 추적에서 DB 결과 읽기 대기, DB는 `idle in transaction` → VM별 MTU 확인 | `terraform_data.mtu_guard`: 모든 VM에 1분마다 MTU 1400 재설정 cron (네트워크 재시작·VM 교체 없음) |
| 2026-12-04 | 시연 출결 데이터를 DB 시간(UTC) 기준 오후 4시로 생성 | 화면에서 한국 시간 새벽 1~5시로 보임 | 대시보드 캡처 확인 | 생성 식을 한국 시간 기준으로 수정, 이미 넣은 행은 9시간 당김 |

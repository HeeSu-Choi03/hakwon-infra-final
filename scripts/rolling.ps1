# 웹 서버 롤링 교체: 한 대씩 terraform -replace, 다음 대는 새 서버가 응답한 뒤 진행.
# 동시에 scripts/probe.py가 2 RPS로 가용성을 기록한다 (evidence/rolling-probe.txt).
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
$env:PYTHONIOENCODING = 'utf-8'
Push-Location terraform; $url = terraform output -raw service_url; Pop-Location
$probe = Start-Process python -ArgumentList '-I', 'scripts\probe.py', $url, '1800', 'evidence\rolling-probe.txt' -PassThru -NoNewWindow
Push-Location terraform
$count = [int](terraform output -raw web_count)
$addrs = terraform output -json addrs | ConvertFrom-Json   # 주소는 저장소에 적지 않는다
for ($i = 0; $i -lt $count; $i++) {
    "== web[$i] 교체 $(Get-Date -Format HH:mm:ss)"
    python ..\scripts\lb_drain.py ("hakwon-web{0:d2}" -f ($i + 1))   # LB에서 먼저 뺀다 (헬스체크가 없으므로)
    # 새 VM은 LB 밖에서 만든다(-target으로 LB 규칙 갱신을 미룬다). 준비된 뒤 전체 apply가 LB에 넣는다.
    terraform apply -no-color -auto-approve -replace="cloudstack_instance.web[$i]" -target="cloudstack_instance.web[$i]" -target="terraform_data.provision" | Select-String 'Apply complete|Error'
    $ip = $addrs.web[$i]
    $o = '-o StrictHostKeyChecking=no -o UserKnownHostsFile=NUL -o LogLevel=ERROR'
    for ($t = 0; $t -lt 90; $t++) {
        $r = ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=NUL -o LogLevel=ERROR -o ConnectTimeout=10 -o "ProxyCommand=ssh $o -p 2222 -W %h:%p ubuntu@$($addrs.bastion)" ubuntu@$ip "curl -s -m3 127.0.0.1:8000/readyz; sleep 5"
        if ($r -match 'true') { "   web[$i] 준비됨 $(Get-Date -Format HH:mm:ss)"; break }
        Start-Sleep 5   # 접속이 바로 실패해도 기다린다 (2026-12-03: 기다리지 않아 준비 전 다음 대를 지움)
    }
    if ($r -notmatch 'true') { "   web[$i] 준비 안 됨 - 중단"; Stop-Process -Id $probe.Id; exit 1 }
    terraform apply -no-color -auto-approve | Select-String 'Apply complete|Error'   # LB member_ids에 새 VM 추가
    "   web[$i] LB 복귀 $(Get-Date -Format HH:mm:ss)"
}
Pop-Location
Stop-Process -Id $probe.Id

"""seed 재부팅 직후 다른 tier에서 SSH가 안 되는 VM만 API로 한 번 더 재부팅한다(2026-12-03 관찰, 원인 미확인).
사용: python scripts/kick.py   (VPN 필요, 키는 terraform.tfvars에서 읽고 출력하지 않음)
"""
import sys
sys.path.insert(0, "scripts")
import cs_probe as c  # noqa: E402
from infra import A, mon  # noqa: E402

hosts = {f"hakwon-web{i + 1:02d}": ip for i, ip in enumerate(A["web"])} | {f"hakwon-db{i + 1:02d}": ip for i, ip in enumerate(A["db"])}
probe = "; ".join(f'timeout 3 bash -c "exec 3<>/dev/tcp/{ip}/22 && head -c 4 <&3" 2>/dev/null | grep -q SSH || echo {n}' for n, ip in hosts.items())
dead = mon(probe).split()
print("응답 없음:", dead or "없음")
v = c.parse_tfvars(c.TFVARS.read_text(encoding="utf-8"))
for vm in c.call("listVirtualMachines", v["api_key"], v["secret_key"]).get("virtualmachine", []):
    if vm["name"] in dead:
        c.call("rebootVirtualMachine", v["api_key"], v["secret_key"], id=vm["id"])
        print("재부팅:", vm["name"])

"""롤링 교체 전 drain: 교체할 웹 VM을 LB 규칙에서 먼저 뺀다. VR LB에 헬스체크가 없어서,
빼지 않으면 삭제 중인 VM으로 요청이 계속 간다(2026-12-03 실측 98.99%).
새 VM은 이어지는 terraform apply가 member_ids로 다시 넣는다.
사용: python scripts/lb_drain.py hakwon-web01
"""
import sys, time
sys.path.insert(0, __import__("os").path.dirname(__file__))
import cs_probe as c  # noqa: E402

name = sys.argv[1]
v = c.parse_tfvars(c.TFVARS.read_text(encoding="utf-8"))
k, s = v["api_key"], v["secret_key"]
rule = next(r for r in c.call("listLoadBalancerRules", k, s).get("loadbalancerrule", []) if r["name"] == "hakwon-https")
vm = next(x for x in c.call("listVirtualMachines", k, s).get("virtualmachine", []) if x["name"] == name)
job = c.call("removeFromLoadBalancerRule", k, s, id=rule["id"], virtualmachineids=vm["id"])["jobid"]
while c.call("queryAsyncJobResult", k, s, jobid=job)["jobstatus"] == 0:
    time.sleep(2)
left = [m["name"] for m in c.call("listLoadBalancerRuleInstances", k, s, id=rule["id"]).get("loadbalancerruleinstance", [])]
print(f"drain {name}: LB 남은 멤버 {left}")
time.sleep(10)  # 진행 중인 요청이 끝날 시간

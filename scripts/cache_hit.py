"""캐시 히트율: 부하 테스트 전후 Redis keyspace_hits/misses 차이. 사용: python scripts/cache_hit.py [rps] [초]
비밀번호는 DB VM 안에서 redis.conf로 읽고 화면에 내지 않는다. 결과는 evidence/cache-hit.txt."""
import subprocess, sys
sys.path.insert(0, "scripts")
from infra import A, on  # noqa: E402

CMD = ("sudo sh -c 'REDISCLI_AUTH=$(awk \"/^requirepass/{print \$2}\" /etc/redis/redis.conf) "
       "redis-cli --no-auth-warning INFO stats' | grep -E '^keyspace_(hits|misses)'")


def stats():
    t = {"keyspace_hits": 0, "keyspace_misses": 0}
    for ip in A["db"]:
        for line in on(ip, CMD).splitlines():
            k, v = line.strip().split(":")
            t[k] += int(v)
    return t


rps, dur = (sys.argv[1:3] + ["50", "60"][len(sys.argv) - 1:])[:2]
b = stats()
subprocess.run([sys.executable, "scripts/load.py", rps, dur, "cache"], check=True)
a = stats()
h, m = a["keyspace_hits"] - b["keyspace_hits"], a["keyspace_misses"] - b["keyspace_misses"]
out = f"부하 {rps} RPS × {dur}초 동안 Redis GET\nhits {h}, misses {m}, 히트율 {h / max(h + m, 1) * 100:.1f}%\n"
open("evidence/cache-hit.txt", "w", encoding="utf-8").write(out)
print(out)

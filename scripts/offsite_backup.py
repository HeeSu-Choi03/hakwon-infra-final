"""3-2-1의 '1': mon의 백업(베이스 백업 + WAL)을 묶어 암호화한 뒤 이 PC로 가져온다.
mon이 통째로 사라져도(VM 삭제, 재해) 이 사본으로 복구한다. 복구: restore_test.sh <번들>.
사용: python scripts/offsite_backup.py   → offsite/hakwon-<시각>.tar.enc (gitignore)
"""
import hashlib, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from infra import BASTION  # noqa: E402

REMOTE = r'''set -eu
/usr/local/bin/hakwon-basebackup >&2
b=$(ls -t /backup/base/*.enc | head -1)
tar -C /backup -cf - "base/$(basename "$b")" wal | openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:/etc/hakwon/backup.key
'''
out = Path("offsite"); out.mkdir(exist_ok=True)
f = out / time.strftime("hakwon-%Y%m%d-%H%M%S.tar.enc")
t0 = time.time()
with open(f, "wb") as w:
    r = subprocess.run(BASTION + ["sudo sh -s"], input=REMOTE.encode(), stdout=w, stderr=subprocess.PIPE)
if r.returncode:
    f.unlink(); sys.exit("실패: " + r.stderr.decode(errors="replace")[-300:])
print(f"오프사이트 사본: {f} {f.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.1f}s")
print("sha256:", hashlib.sha256(f.read_bytes()).hexdigest())
print("복사 완료 시각:", time.strftime("%Y-%m-%d %H:%M:%S"))

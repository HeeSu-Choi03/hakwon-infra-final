"""draw.io 아키텍처 구성도 생성: docs/architecture.drawio → docs/img/architecture.png
제품 아이콘은 docs/icons/ (simple-icons, CC0). 주소는 넣지 않는다(역할 이름만).
실행: python docs/drawio_arch.py   (draw.io 데스크톱 필요: PNG 내보내기)
"""
import base64, html, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ICON = ROOT / "icons"
cells, n = [], [1]


def nid():
    n[0] += 1
    return f"c{n[0]}"


def esc(s):
    return html.escape(s, quote=True)


def box(x, y, w, h, label="", style="", parent="1"):
    i = nid()
    cells.append(f'<mxCell id="{i}" value="{esc(label)}" style="{style}" vertex="1" parent="{parent}">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def icon(name, x, y, s=34, label="", parent="1"):
    b64 = base64.b64encode((ICON / f"{name}.svg").read_bytes()).decode()
    st = (f"shape=image;aspect=fixed;image=data:image/svg+xml,{b64};verticalLabelPosition=bottom;"
          "verticalAlign=top;fontSize=11;fontColor=#333333;html=1;whiteSpace=wrap;")
    return box(x, y, s, s, label, st, parent)


def shape(kind, x, y, w, h, label="", parent="1", color="#232F3E"):
    st = (f"shape=mxgraph.{kind};html=1;verticalLabelPosition=bottom;verticalAlign=top;fontSize=11;"
          f"fillColor={color};strokeColor=none;")
    return box(x, y, w, h, label, st, parent)


def group(x, y, w, h, label, fill, stroke, dashed=False, fs=13):
    st = (f"rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
          f"verticalAlign=top;align=left;spacingLeft=8;spacingTop=4;fontStyle=1;fontSize={fs};"
          + ("dashed=1;" if dashed else ""))
    return box(x, y, w, h, label, st)


def text(x, y, w, h, label, fs=11, color="#333333", bold=False, align="left", va="middle"):
    st = (f"text;html=1;whiteSpace=wrap;fontSize={fs};fontColor={color};align={align};verticalAlign={va};"
          + ("fontStyle=1;" if bold else ""))
    return box(x, y, w, h, label, st)


def edge(a, b, label="", color="#555555", dashed=False, width=1.5, ex=None, en=None):
    i = nid()
    st = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};"
          f"strokeWidth={width};fontSize=10;fontColor={color};labelBackgroundColor=#ffffff;"
          + ("dashed=1;" if dashed else "")
          + (f"exitX={ex[0]};exitY={ex[1]};" if ex else "") + (f"entryX={en[0]};entryY={en[1]};" if en else ""))
    cells.append(f'<mxCell id="{i}" value="{esc(label)}" style="{st}" edge="1" parent="1" source="{a}" target="{b}">'
                 '<mxGeometry relative="1" as="geometry"/></mxCell>')


def vm(x, y, w, h, title, icons, note=""):
    g = box(x, y, w, h, title, "rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor=#ffffff;strokeColor=#9AA0A6;"
            "verticalAlign=top;fontStyle=1;fontSize=12;spacingTop=2;")
    gap = 62 if len(icons) > 2 else 100
    ix = x + (w - gap * (len(icons) - 1) - 30) / 2  # 아이콘을 상자 가운데로
    for name, lab in icons:
        icon(name, ix, y + 26, 30, lab)
        ix += 62
    if note:
        text(x + 4, y + h - 24, w - 8, 20, note, fs=10, color="#5F6368", align="center")
    return g


# ── 바깥: 사용자, VPN, CI
users = shape("networks.users", 10, 300, 60, 54, "학원 단말<br>(원장·강사)")
vpn = icon("openvpn", 120, 308, 40, "VPN")
gh = group(370, 10, 520, 95, "변경·배포 파이프라인", "#F8F9FA", "#BDC1C6", dashed=True)
icon("githubactions", 395, 40, 30, "GitHub Actions")
icon("terraform", 490, 40, 30, "Terraform")
icon("trivy", 580, 40, 30, "Trivy")
text(640, 36, 245, 50, "gitleaks · 정책 검사 P1~P5<br>fmt·validate · 앱 의존성 취약점", fs=10)

# ── VPC
vpc = group(200, 130, 1280, 470, "Redundant VPC (CloudStack, Terraform으로 생성)", "#F1F8E9", "#7CB342", fs=14)
vr = shape("networks.router", 225, 300, 60, 40, "가상 라우터 2대<br>(VR, 이중화)", color="#1A73E8")
text(212, 175, 150, 100, "<b>VR 기능</b><br>LB :443 → web 3대<br>포트포워딩 :2222, :3000<br>tier별 Network ACL<br>egress 허용 목록 + 전체 거부", fs=10)

# web tier
web = group(370, 165, 640, 175, "web tier - ACL: 443은 VPN·web·mgmt, 22·9100은 mgmt만", "#E3F2FD", "#64B5F6")
w = [vm(390 + i * 205, 195, 190, 115, f"web0{i + 1} (1 vCPU)",
       [("nginx", "Nginx TLS"), ("docker", "Docker"), ("fastapi", "FastAPI")], "node_exporter · 보안 지표") for i in range(3)]
text(390, 312, 600, 22, "앱 실패(502/503/504) 시 옆 서버 :8443으로 우회 · 롤링 교체 시 LB에서 먼저 제외(drain)", fs=10, color="#1565C0")

# data tier
data = group(370, 360, 640, 215, "data tier - ACL: 5432·6379는 web만, 복제·백업은 mgmt만", "#FCE4EC", "#F06292")
d1 = vm(390, 392, 250, 115, "db01 Primary (2 vCPU)", [("postgresql", "PostgreSQL 16"), ("redis", "Redis 캐시")],
        "RLS(FORCE) · 감사 로그")
d2 = vm(740, 392, 250, 115, "db02 Replica (2 vCPU)", [("postgresql", "PostgreSQL 16"), ("redis", "Redis")],
        "승격 대기 (pg_promote)")
vip = box(655, 514, 70, 28, "VIP", "ellipse;whiteSpace=wrap;html=1;fillColor=#FFF3E0;strokeColor=#FB8C00;fontStyle=1;fontSize=12;")
text(390, 545, 600, 24, "web → VIP: SQL(TLS)·캐시 · Keepalived: Primary만 VIP 보유(pg_is_primary 검사)", fs=10, color="#AD1457")

# mgmt tier
mg = group(1030, 165, 430, 410, "mgmt tier - ACL: 22(2222)·3000은 VPN만", "#EDE7F6", "#9575CD")
mon = box(1045, 195, 400, 365, "mon (bastion, 1 vCPU)", "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#ffffff;"
          "strokeColor=#9AA0A6;verticalAlign=top;fontStyle=1;fontSize=12;")
icon("prometheus", 1070, 225, 34, "Prometheus")
icon("grafana", 1170, 225, 34, "Grafana")
icon("prometheus", 1270, 225, 34, "Alertmanager")
icon("ubuntu", 1370, 225, 34, "SSH bastion")
text(1060, 290, 375, 260, "<b>백업</b><br>pg_receivewal (복제 슬롯, WAL 실시간 → RPO 0)<br>매일 베이스 백업(WAL 포함) AES-256 암호화<br>PC로 오프사이트 사본<br><br>"
     "<b>관측</b><br>node·postgres exporter, blackbox HTTPS 프로브(SLI)<br><br><b>경보</b> → Alertmanager (page / ticket)<br>SLO 번레이트 · DB primary 없음 · 백업 수신 중단<br>SSH 대입 · 토큰 추측 · 설정 변조 · 수집 중단<br><br>"
     "<b>프로비저닝</b><br>Terraform → bastion 경유 SSH로<br>cloud-config(NoCloud seed) 주입", fs=11, va="top")

# ── 연결
edge(users, vpn, "HTTPS")
edge(vpn, vr, "443 / 2222 / 3000")
edge(vr, web, "LB :443 → 3대 분산", color="#1A73E8", width=2, en=(0, 0.5))
edge(w[1], vip, "", color="#AD1457", ex=(0.5, 1), en=(0.5, 0))
edge(vip, d1, "", color="#AD1457", ex=(0, 0.5), en=(1, 0.85))
edge(d1, d2, "스트리밍 복제", color="#AD1457", dashed=True, ex=(1, 0.3), en=(0, 0.3))
edge(vr, mon, "SSH 2222 · Grafana 3000 (VPN 출처만)", color="#6A1B9A", dashed=True, ex=(0.5, 1), en=(0.5, 1))
edge(d2, mon, "WAL 수신·백업", color="#6A1B9A", dashed=True, ex=(1, 0.6), en=(0, 0.6))
edge(gh, vpc, "plan → 정책 검사 → apply", color="#844FBA", dashed=True, ex=(0.5, 1), en=(0.5, 0))

xml = ('<mxfile host="drawio"><diagram name="architecture"><mxGraphModel dx="1600" dy="950" grid="0" page="0">'
       '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
out = ROOT / "architecture.drawio"
out.write_text(xml, encoding="utf-8")
exe = str(Path.home() / "AppData/Local/Programs/draw.io/draw.io.exe")
subprocess.run([exe, "-x", "-f", "png", "-s", "2", "-b", "16", "-o", str(ROOT / "img" / "architecture.png"), str(out)], check=True)
print("written", out)

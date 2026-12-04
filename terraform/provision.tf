# Redundant VPC의 VR은 메타데이터·SSH 키는 주지만 user-data는 주지 않는다(2026-11-24 실측).
# 그래서 Terraform이 bastion(mon) 경유 SSH로 같은 cloud-config를 NoCloud seed로 넣고 재부팅한다.
locals {
  ssh_key = file(pathexpand(replace(var.ssh_public_key_path, ".pub", "")))
  bastion = cloudstack_ipaddress.mgmt.ip_address
  seed_cmd = [
    "sudo mkdir -p /var/lib/cloud/seed/nocloud",
    "sudo mv /tmp/user-data /var/lib/cloud/seed/nocloud/user-data",
    "echo 'datasource_list: [NoCloud, None]' | sudo tee /etc/cloud/cloud.cfg.d/99-hakwon.cfg",
    "sudo cloud-init clean --logs",
    "sudo systemd-run --on-active=3 /usr/bin/systemctl reboot",
  ]
  # mon은 bastion이므로 다른 VM을 다 넣은 뒤 마지막에 재부팅한다.
  targets = merge(
    { for i, v in local.ud_web : "web${i}" => { ip = local.ip.web[i], ud = v, id = cloudstack_instance.web[i].id } },
    { for i, v in local.ud_db : "db${i}" => { ip = local.ip.db[i], ud = v, id = cloudstack_instance.db[i].id } },
  )
}

# seed 전 mon은 MTU 1500이라 tier 간 SSH 키 교환 패킷이 VR에서 버려진다(2026-12-03 실측). 먼저 낮춘다.
resource "terraform_data" "bastion_mtu" {
  triggers_replace = [cloudstack_instance.mon.id]
  connection {
    type        = "ssh"
    user        = "ubuntu"
    private_key = local.ssh_key
    host        = local.bastion
    port        = 2222
    timeout     = "10m"
  }
  provisioner "remote-exec" {
    inline = ["for i in $(ls /sys/class/net | grep ^e); do sudo ip link set $i mtu 1400; done"]
  }
  depends_on = [cloudstack_port_forward.mgmt]
}

# 부팅 때 낮춘 MTU가 몇 시간 뒤 1500으로 돌아간다(2026-12-04 실측: DB 2대·mon). 그러면 큰 응답(원생 50명 조회)이
# VR에서 버려져 요청이 멈춘다. 네트워크 재시작 없이 1분마다 1400을 다시 건다.
resource "terraform_data" "mtu_guard" {
  for_each         = merge({ for k, v in local.targets : k => { ip = v.ip, id = v.id } }, { mon = { ip = local.bastion, id = cloudstack_instance.mon.id } })
  triggers_replace = [each.value.id, "v1"]
  connection {
    type         = "ssh"
    user         = "ubuntu"
    private_key  = local.ssh_key
    host         = each.value.ip
    port         = each.key == "mon" ? 2222 : 22
    bastion_host = each.key == "mon" ? null : local.bastion
    bastion_port = each.key == "mon" ? null : 2222
    timeout      = "15m"
  }
  provisioner "remote-exec" {
    inline = [
      "echo '* * * * * root for i in $(ls /sys/class/net | grep ^e); do [ $(cat /sys/class/net/$i/mtu) = 1400 ] || ip link set $i mtu 1400; done' | sudo tee /etc/cron.d/hakwon-mtu >/dev/null",
      "for i in $(ls /sys/class/net | grep ^e); do sudo ip link set $i mtu 1400; done",
    ]
  }
  depends_on = [terraform_data.provision_mon]
}

resource "terraform_data" "provision" {
  for_each         = local.targets
  triggers_replace = [each.value.id] # 불변 인프라: 설정 변경은 VM 교체(-replace)로 반영

  connection {
    type         = "ssh"
    user         = "ubuntu"
    private_key  = local.ssh_key
    host         = each.value.ip
    port         = 22
    bastion_host = local.bastion
    bastion_port = 2222
    timeout      = "10m"
  }

  provisioner "file" {
    content     = each.value.ud
    destination = "/tmp/user-data"
  }
  provisioner "remote-exec" {
    inline = concat(
      ["printf 'instance-id: ${each.value.id}\nlocal-hostname: ${each.key}\n' | sudo tee /tmp/meta-data >/dev/null",
      "sudo mkdir -p /var/lib/cloud/seed/nocloud && sudo mv /tmp/meta-data /var/lib/cloud/seed/nocloud/meta-data"],
      local.seed_cmd
    )
  }
  depends_on = [terraform_data.bastion_mtu, cloudstack_network_acl_rule.tier]
}

resource "terraform_data" "provision_mon" {
  triggers_replace = [cloudstack_instance.mon.id]

  connection {
    type        = "ssh"
    user        = "ubuntu"
    private_key = local.ssh_key
    host        = local.bastion
    port        = 2222
    timeout     = "10m"
  }

  provisioner "file" {
    content     = local.ud_mon
    destination = "/tmp/user-data"
  }
  provisioner "remote-exec" {
    inline = concat(
      ["printf 'instance-id: ${cloudstack_instance.mon.id}\nlocal-hostname: mon\n' | sudo tee /tmp/meta-data >/dev/null",
      "sudo mkdir -p /var/lib/cloud/seed/nocloud && sudo mv /tmp/meta-data /var/lib/cloud/seed/nocloud/meta-data"],
      local.seed_cmd
    )
  }
  depends_on = [terraform_data.provision]
}

# 로그인 계정·세션 테이블과 시연 학원 데이터. DB VM을 다시 만들지 않고 primary에 SQL만 적용한다.
# (schema.sql을 고치면 DB user_data가 바뀌어 DB가 교체되므로, 이후 스키마 변경은 이 마이그레이션으로 한다.)
resource "random_password" "demo" {
  for_each = toset(["owner", "teacher", "student"])
  length   = 16
  special  = false
}

resource "terraform_data" "migrate" {
  triggers_replace = [filesha256("${path.module}/../app/migrations/001_accounts.sql"), cloudstack_instance.db[var.db_primary].id]

  connection {
    type         = "ssh"
    user         = "ubuntu"
    private_key  = local.ssh_key
    host         = local.ip.db[var.db_primary]
    bastion_host = local.bastion
    bastion_port = 2222
    timeout      = "15m"
  }
  provisioner "file" {
    source      = "${path.module}/../app/migrations/001_accounts.sql"
    destination = "/tmp/001_accounts.sql"
  }
  provisioner "file" {                                                                             # 비밀번호는 psql 변수 파일로만 넘기고 바로 지운다
    content     = join("\n", [for k, v in random_password.demo : "\\set pw_${k} '${v.result}'\n"]) # 마지막 줄바꿈 필수: 없으면 SQL 파일 첫 줄이 마지막 값에 붙는다
    destination = "/tmp/demo_pw.psql"
  }
  provisioner "remote-exec" {
    inline = [
      "chmod 600 /tmp/demo_pw.psql",
      "for i in $(seq 120); do sudo -u postgres psql -d hakwon -tAc 'select 1 from tenants limit 1' >/dev/null 2>&1 && break; sleep 5; done",
      "cat /tmp/demo_pw.psql /tmp/001_accounts.sql | sudo -u postgres psql -d hakwon -v ON_ERROR_STOP=1 -q; rc=$?; rm -f /tmp/demo_pw.psql /tmp/001_accounts.sql; exit $rc",
    ]
  }
  depends_on = [terraform_data.provision]
}

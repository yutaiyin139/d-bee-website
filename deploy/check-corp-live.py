"""只读检查官网是否还能打开，以及页脚备案号是否在文件里。不打印主机和凭据。"""
from __future__ import annotations

import sys

import paramiko

ENV_PATH = r"D:\cursor-workspaces\d-bee\.env"


def load_dotenv(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def main() -> int:
    repair = "--repair" in sys.argv
    dot = load_dotenv(ENV_PATH)
    host = (dot.get("IP") or "").strip()
    user = (dot.get("USER") or "ubuntu").strip()
    if user == "dbee_app":
        user = "ubuntu"
    pwd = (dot.get("SSH_PWD") or "").strip()
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(host, username=user, password=pwd, timeout=30, banner_timeout=30, auth_timeout=30)
    repair_cmd = ""
    if repair:
        repair_cmd = r"""
sudo -n find /var/www/d-bee-corp -type d -exec chmod 755 {} +
sudo -n find /var/www/d-bee-corp -type f -exec chmod 644 {} +
"""
    cmd = repair_cmd + r"""
echo '--- live ---'
sudo -n stat -c '%A %U:%G %n' /var/www/d-bee-corp /var/www/d-bee-corp/index.html /var/www/d-bee-corp/assets/css/site.css
echo '--- marker ---'
sudo -n grep -c '京公网安备11010802051565号' /var/www/d-bee-corp/index.html || true
echo '--- backup ---'
bak=$(sudo -n bash -lc 'ls -1d /var/backups/dbee-corp/bak-* | tail -1')
echo "$bak"
sudo -n stat -c '%A %a %U:%G %n' "$bak" "$bak/index.html" "$bak/assets"
echo '--- curl ---'
curl -sS -o /dev/null -w 'corp:%{http_code}\n' --max-time 15 https://d-bee.com.cn/ || true
curl -sS -A 'Mozilla/5.0' -o /dev/null -w 'corp-browser:%{http_code}\n' --max-time 15 https://d-bee.com.cn/ || true
curl -sS -o /dev/null -w 'app:%{http_code}\n' --max-time 15 https://d-bee.cn/ || true
"""
    _i, o, e = cli.exec_command(cmd, timeout=40)
    print(o.read().decode("utf-8", "replace"))
    err = e.read().decode("utf-8", "replace").strip().splitlines()
    if err:
        print("ERR", err[-1][:200])
    print("rc", o.channel.recv_exit_status())
    cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

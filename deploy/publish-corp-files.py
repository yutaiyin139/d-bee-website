"""把已构建的官网静态文件同步到 d-bee.com.cn。

不改 nginx，不碰 d-bee.cn。凭据从主项目 .env 读取，不打印。

用法：
  python deploy/publish-corp-files.py --apply
"""
from __future__ import annotations

import os
import posixpath
import sys
import time

import paramiko

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "app")
ENV_PATH = os.path.join(os.path.dirname(ROOT), "..", "cursor-workspaces", "d-bee", ".env")
# 主项目与官网不在同一盘符布局时，允许用环境变量指向凭据文件。
ENV_PATH = os.environ.get("DBEE_ENV", r"D:\cursor-workspaces\d-bee\.env")
MARKER = "京公网安备11010802051565号"
APPLY = "--apply" in sys.argv
REMOTE_TMP = "/tmp/dbee-corp-publish"
REMOTE_WWW = "/var/www/d-bee-corp"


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


def local_files() -> list[str]:
    found = []
    for dirpath, _dirs, names in os.walk(APP):
        for name in names:
            found.append(os.path.join(dirpath, name))
    return found


def main() -> int:
    index = open(os.path.join(APP, "index.html"), encoding="utf-8").read()
    if MARKER not in index:
        print("[x] 本地首页没有公安备案号，未上传")
        return 2
    files = local_files()
    print(f"本地文件 {len(files)} 个")
    if not APPLY:
        print("DRY-RUN 结束，生产未改。")
        return 0

    dot = load_dotenv(ENV_PATH)
    host = (dot.get("IP") or "").strip()
    user = (dot.get("USER") or "ubuntu").strip()
    if user == "dbee_app":
        user = "ubuntu"
    pwd = (dot.get("SSH_PWD") or "").strip()
    if not host or not pwd:
        print("[x] 凭据文件缺主机或 SSH_PWD")
        return 2

    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(host, username=user, password=pwd, timeout=30, banner_timeout=30, auth_timeout=30)

    def sh(cmd: str, timeout: int = 120) -> tuple[int, str, str]:
        _i, o, e = cli.exec_command(cmd, timeout=timeout)
        return o.channel.recv_exit_status(), o.read().decode("utf-8", "replace"), e.read().decode("utf-8", "replace")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = f"/var/backups/dbee-corp/bak-{stamp}"
    try:
        sh(f"rm -rf '{REMOTE_TMP}' && mkdir -p '{REMOTE_TMP}' && chmod 755 '{REMOTE_TMP}'")
        sftp = cli.open_sftp()
        for path in files:
            rel = os.path.relpath(path, APP).replace("\\", "/")
            remote = f"{REMOTE_TMP}/{rel}"
            remote_dir = posixpath.dirname(remote)
            sh(f"mkdir -p '{remote_dir}'")
            sftp.put(path, remote)
        sftp.close()

        rc, out, err = sh(
            f"sudo -n mkdir -p /var/backups/dbee-corp && "
            f"sudo -n cp -a '{REMOTE_WWW}' '{backup}' && "
            f"sudo -n cp -a '{REMOTE_TMP}/.' '{REMOTE_WWW}/' && "
            f"sudo -n chown -R --reference='{backup}/index.html' '{REMOTE_WWW}' && "
            f"sudo -n find '{REMOTE_WWW}' -type d -exec chmod 755 {{}} + && "
            f"sudo -n find '{REMOTE_WWW}' -type f -exec chmod 644 {{}} +"
        )
        if rc != 0:
            print("[x] 同步失败，线上目录未改" if "cp -a" in (err or "") else "[x] 同步失败")
            tail = (err or out).strip().splitlines()
            if tail:
                print(tail[-1][:200])
            return 3

        rc, out, err = sh(
            "python3 - <<'PY'\n"
            "import urllib.request\n"
            "def grab(url):\n"
            "    req = urllib.request.Request(url, headers={'User-Agent':'dbee-corp-check'})\n"
            "    with urllib.request.urlopen(req, timeout=20) as resp:\n"
            "        return resp.status, resp.read().decode('utf-8', 'replace')\n"
            "home, html = grab('https://d-bee.com.cn/')\n"
            "www, www_html = grab('https://www.d-bee.com.cn/')\n"
            "app, app_html = grab('https://d-bee.cn/')\n"
            "print('corp=' + str(home) + ' mark=' + str('京公网安备11010802051565号' in html))\n"
            "print('www=' + str(www) + ' mark=' + str('京公网安备11010802051565号' in www_html))\n"
            "print('app=' + str(app) + ' foreign=' + str('11010802051565' in app_html))\n"
            "PY"
        )
        print(out.strip())
        if "corp=200 mark=True" not in out or "www=200 mark=True" not in out or "app=200 foreign=False" not in out:
            print("[x] 上线验收未通过")
            return 3
        print("验收通过")
        return 0
    finally:
        try:
            sh(f"rm -rf '{REMOTE_TMP}'", timeout=20)
        except Exception:
            pass
        cli.close()


if __name__ == "__main__":
    raise SystemExit(main())

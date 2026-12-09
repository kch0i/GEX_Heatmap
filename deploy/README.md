# GEX_Heatmap 部署指南（第二阶段：Caddy Basic Auth + 后端 + Cloudflare Tunnel）

本指南说明如何在一台 Ubuntu（如 Ubuntu 24.04 / 26.04，1 核 2 GB 内存、20 GB 硬盘）服务器上部署完整的 `GEX_Heatmap`：定时取数、配置后端、全站 Basic Auth 的 Caddy 反向代理，以及通过 Cloudflare Tunnel 安全暴露私人网站。

## 安全边界与架构

```text
浏览器（公网） → Cloudflare Tunnel (cloudflared) → Caddy 127.0.0.1:8080（全站 Basic Auth）
                                                     ├ /        → 静态网页 /opt/gex_heatmap/web
                                                     ├ /data/*  → /var/lib/gex_heatmap/data（Cache-Control: no-store）
                                                     └ /api/*   → 后端 127.0.0.1:8101（反代剥离 Authorization 头）
本地调试       → ssh -L 8080:127.0.0.1:8080 → Caddy（走 Basic Auth）
                 ssh -L 8101:127.0.0.1:8101 → 后端（仅本地调试）
```

- **主机不开公网 Web 端口**：防火墙（`ufw`）只开 SSH（`22`），**不开 `80` / `443`**。OpenD（`11111`）、后端（`8101`）、Caddy（`8080`）、cloudflared 指标端口（`20241`）全部只监听 `127.0.0.1`。
- **Caddy 管理接口隔离本机进程**：通过 `/etc/systemd/system/caddy.service.d/gex-heatmap.conf` 将管理 API 绑定到 `/run/caddy/admin.sock`（目录权限 `0700`、`UMask=0077`，仅 `caddy` 与 `root` 可访问），不开 TCP `2019` 端口，防止同机其他进程读写 Caddy 运行配置。
- **无账号时默认拒绝**：未运行 `gex-heatmap-passwd` 设置密码前，Caddy 对所有路径返回 `401 Unauthorized`，不会裸奔开放网站。全站仅支持单个账号且无注册接口，服务器只保存 bcrypt 哈希。
- **只看行情，不触碰交易**：程序只连接本地行情接口，不调用交易或解锁交易接口。
- **不存储脚本托管的凭证**：OpenD 账号（`/etc/opend/opend.env`）、Tunnel Token（`/etc/cloudflared/token`）、网站密码均由部署者自行设置，`install.sh` 不创建、不读取、不打印任何凭证内容。
- **数据与日志有上限**：journald 日志限制在 200 MB 以内，`metrics.csv` 超过 20 MB 或表头升级时自动轮转为 `.1` 并只保留一份。

目录布局：

| 路径 | 用途 | 属主 / 权限 |
|---|---|---|
| `/opt/gex_heatmap/app` | 程序代码（仅发布文件） | `root:root` `0755` |
| `/opt/gex_heatmap/venv` | Python 虚拟环境（含 `[opend]` 依赖 `futu-api`） | `root:root` `0755` |
| `/opt/gex_heatmap/web` | 静态网页根目录（`data` 软链到 `/var/lib/gex_heatmap/data`） | `root:root` `0755` |
| `/var/lib/gex_heatmap/home` | `gex` 用户的可写 `HOME`（存放 SDK 运行日志） | `gex:gex` `0700` |
| `/var/lib/gex_heatmap/config.json` | 标的列表等运行配置 | `gex:gex` `0640` |
| `/var/lib/gex_heatmap/data` | 最新结果 JSON（`index.json`、`<symbol>.json`、`health.json`） | `gex:gex` `0750` |
| `/var/lib/gex_heatmap/history` | 历史快照 | `gex:gex` `0750` |
| `/var/lib/gex_heatmap/metrics.csv` | 主机与服务每分钟监控指标 | `gex:gex` |
| `/etc/gex_heatmap/server.env` | 后端允许的 `Origin` 列表（`GEX_ALLOWED_ORIGINS`） | `root:gex` `0640` |
| `/etc/caddy/Caddyfile` | 主配置（关闭自动 HTTPS、admin 使用 `/run/caddy/admin.sock`，`import sites/*.caddy`） | `root:root` `0644` |
| `/etc/caddy/sites/gex_heatmap.caddy` | 本项目站点片段（可与同机其他项目共存） | `root:root` `0644` |
| `/etc/caddy/auth/gex_heatmap.users` | 网站单账号 bcrypt 哈希 | `root:caddy` `0640` |
| `/etc/systemd/system/caddy.service.d/gex-heatmap.conf` | Caddy 运行目录 drop-in（`RuntimeDirectoryMode=0700`、`UMask=0077`） | `root:root` `0644` |
| `/usr/local/bin/gex-heatmap-passwd` | 交互式设置/修改网站账号密码命令 | `root:root` `0755` |
| `/etc/opend/opend.env` | OpenD 自动登录账号（`OPEND_LOGIN_ACCOUNT=...`，由部署者自行创建） | `root:root` `0600` |
| `/etc/cloudflared/token` | Cloudflare Tunnel 远程管理 Token（由部署者自行创建） | `root:root` `0600` |
| `/opt/opend` | 用户自行下载解压的命令行版 OpenD | `opend:opend` |
| `/var/lib/opend` | `opend` 用户的 `HOME` 目录（存放记住登录状态） | `opend:opend` `0700` |

---

## 1. 准备环境

以 `root` 或具备 `sudo` 权限的用户登录服务器，安装基础工具：

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-venv iproute2 curl ca-certificates
```

> 如果 Ubuntu 自带的 Python 版本过新导致 `pip install` 缺少预编译包（例如 `numpy`、`scipy`、`exchange_calendars` 或 `futu-api`），可先安装编译工具 `build-essential python3-dev`，或通过 `PYTHON_BIN=/usr/bin/python3.12` 指定兼容的 Python 3.11–3.13 解释器。
> **注意**：已有且健康的 `/opt/gex_heatmap/venv` 会被 `install.sh` 复用；若要切换 Python 解释器版本，必须先删除旧虚拟环境再重跑安装：
> ```bash
> sudo rm -rf /opt/gex_heatmap/venv
> sudo PYTHON_BIN=/usr/bin/python3.12 bash deploy/install.sh
> ```

---

## 2. 下载代码并运行安装脚本

> **版本要求**：必须使用同时包含发布模块 `gex_heatmap.publish`（含 T09）、后端模块 `gex_heatmap.server`（含 T10）与 `deploy/` 目录的完整仓库版本。`deploy/install.sh` 会在切换代码和启用服务前执行 `python -m gex_heatmap.publish --help` 与 `python -m gex_heatmap.server --help`，缺失任一模块会直接报错退出。

```bash
git clone https://github.com/kch0i/GEX_Heatmap.git /tmp/GEX_Heatmap
cd /tmp/GEX_Heatmap
sudo bash deploy/install.sh
```

`deploy/install.sh` 可以重复运行，会自动完成：

- 创建或校验无登录 shell 的系统用户 `gex`（`HOME=/var/lib/gex_heatmap/home`）和 `opend`（`HOME=/var/lib/opend`）；
- 仅将白名单已跟踪发布文件复制到 `/opt/gex_heatmap/app` 并统一设为 `root:root` 与安全只读权限；
- 建立或修复虚拟环境并安装 `.[opend]` 可选依赖（含 `futu-api`）；
- 从 Ubuntu 官方源安装 `caddy`（首次安装时通过临时 `policy-rc.d` 阻止默认 `:80` 站点自动启动，随后原样恢复主机策略），将 `caddy` 加入 `gex` 组，在临时目录校验通过后再写入配置（保留已有的自定义共享 `Caddyfile`），安装 `caddy.service.d/gex-heatmap.conf` 与 `/usr/local/bin/gex-heatmap-passwd`；
- 从 Cloudflare 官方 APT 源（`https://pkg.cloudflare.com/cloudflared`，GPG key 来自 `https://pkg.cloudflare.com/cloudflare-main.gpg`）安装 `/usr/bin/cloudflared` 并校验其支持 `--metrics` 与 `--token-file`；
- 启动 `gex-server.service` 与重启 `caddy.service`（确保新进程持有 `gex` 补充组与 Unix socket admin），待 `127.0.0.1:8101/api/health` 返回 `200`、未登录 `127.0.0.1:8080/` 返回 `401` 且校验通过 `caddy` 进程补充组与数据目录可读后，才停用并移除第一阶段遗留的 `gex-web.service`；
- 仅在不存在时创建默认 `config.json` 与 `server.env`（未运行 `gex-heatmap-passwd` 前不创建 `gex_heatmap.users`，Caddy 默认拒绝所有请求返回 `401`）；**绝不删除** `/etc/systemd/system/opend.service.d/` 里的现有 drop-in；不下载 OpenD，不创建/读取 `opend.env` 与 `cloudflared/token`。

---

## 3. 安装 OpenD 并配置自动登录

### 3.1 下载并解压到 `/opt/opend`

1. 从富途或 moomoo 官网下载 **Ubuntu 命令行版 OpenD** 压缩包并传到服务器。
2. 解压后，将命令行版目录内的文件放到 `/opt/opend`：
   - 富途 OpenD 默认包含 `FutuOpenD` 和 `FutuOpenD.xml`。
   - moomoo OpenD 若可执行文件名为 `OpenD`、配置文件名为 `OpenD.xml`，请创建软链接统一到 `/opt/opend/FutuOpenD` 和 `/opt/opend/FutuOpenD.xml`：

```bash
sudo mkdir -p /opt/opend
# 将解压后的命令行版目录内容复制到 /opt/opend
# 若为 moomoo OpenD（OpenD / OpenD.xml），取消下面两行注释：
# sudo ln -sfn /opt/opend/OpenD /opt/opend/FutuOpenD
# sudo ln -sfn /opt/opend/OpenD.xml /opt/opend/FutuOpenD.xml
sudo chown -R opend:opend /opt/opend
sudo chmod +x /opt/opend/FutuOpenD
```

### 3.2 确认 OpenD 只监听 `127.0.0.1`（含 API、Telnet、WebSocket）

前台首次登录与 `opend.service` 共用同一份配置文件 `/opt/opend/FutuOpenD.xml`：

- `<ip>` 必须是 `127.0.0.1`，`<api_port>` 为 `11111`；
- `<telnet_ip>` / `<telnet_port>` 建议保持注释禁用；如确需开启，必须显式设置 `<telnet_ip>127.0.0.1</telnet_ip>`；
- `<websocket_ip>` / `<websocket_port>` 建议保持注释禁用；如确需开启，必须显式设置 `<websocket_ip>127.0.0.1</websocket_ip>`。

运行内置校验脚本确认配置符合回环策略（`opend.service` 每次启动前也会自动执行此校验）：

```bash
sudo /opt/gex_heatmap/app/deploy/check-opend-config.sh /opt/opend/FutuOpenD.xml
```

### 3.3 前台首次登录与配置自动登录账号

OpenD 10.10 起首次登录必须在交互终端完成（需要输入账号、密码和短信验证码），之后才能用 `-login_by_remember=1` 自动登录。**实测确认**：`-login_by_remember=1` 必须同时在命令行传 `-login_account=<账号>`，只写在 `FutuOpenD.xml` 里会卡在「请输入账号」。

1. 先以前台交互方式完成首次登录并选择记住密码（与 `opend.service` 使用相同的 `opend` 身份、`HOME=/var/lib/opend` 与 `-cfg_file`）：

```bash
sudo -u opend -H env HOME=/var/lib/opend bash -c \
  'cd /opt/opend && ./FutuOpenD -cfg_file=/opt/opend/FutuOpenD.xml -api_ip=127.0.0.1 -api_port=11111 -websocket_ip=127.0.0.1'
```

看到登录成功、行情权限正常后，按 `Ctrl+C` 退出前台进程。

2. 先创建受限权限文件 `/etc/opend/opend.env`（`root:root 0600`），再用编辑器录入登录账号（**不要把账号直接写进命令行参数，以免进入 shell 历史或 sudo 日志**）：

```bash
sudo install -d -m 0700 -o root -g root /etc/opend
sudo install -m 0600 -o root -g root /dev/null /etc/opend/opend.env
sudo nano /etc/opend/opend.env
```

在编辑器中写入一行（不含密码）并保存：

```ini
OPEND_LOGIN_ACCOUNT=你的登录账号
```

3. 交给 systemd 托管，并用不展开进程命令行的命令核对状态（避免在转贴输出时泄露 `-login_account`）：

```bash
sudo systemctl enable --now opend.service
sudo systemctl show opend.service -p ActiveState -p SubState -p MainPID -p MemoryCurrent
```

> **从旧版升级提示**：如果你之前在 `/etc/systemd/system/opend.service.d/` 里建过用于传递 `-login_account` 的 drop-in（例如 `account.conf`），其中的 `ExecStart=` 会覆盖新版 `opend.service` 的 `ExecStart`。`install.sh` 不会删除你的 drop-in；升级完成后，确认 `/etc/opend/opend.env` 正常即可手动删除旧 drop-in 并重载：
> ```bash
> sudo rm -f /etc/systemd/system/opend.service.d/account.conf
> sudo systemctl daemon-reload
> sudo systemctl restart opend.service
> ```
>
> **开机等待提示**：部分使用 `ifupdown` 管理网络的 Ubuntu 云主机镜像中，`systemd-networkd-wait-online.service` 会导致每次开机额外等待 2 分钟超时才启动 `opend.service`。如遇到该情况，可手动禁用：`sudo systemctl disable systemd-networkd-wait-online.service`。

---

## 4. 设置网站登录账号

运行交互式命令设置全站唯一的 Basic Auth 账号（密码至少 20 位，输入不回显、不进 shell 历史、保留首尾空格，仅将 bcrypt 哈希写入 `/etc/caddy/auth/gex_heatmap.users` 并校验重载 Caddy；若校验或重载失败会自动恢复原账号文件）：

```bash
sudo gex-heatmap-passwd
```

再次运行该命令会覆盖旧账号和密码，全站始终只有一个账号。

---

## 5. 配置 Cloudflare Tunnel（开通公网访问）

1. 在 Cloudflare Zero Trust 控制台创建一条 **远程管理（Remotely-managed）** Tunnel。
2. 在该 Tunnel 的 **Published application routes（公网主机名）** 中添加路由：
   - 子域名：例如 `gex.<你的域名>`
   - Service：`http://127.0.0.1:8080`
3. 先创建受限权限文件 `/etc/cloudflared/token`（`root:root 0600`），再用交互式不回显方式或编辑器写入 Token（**切勿把 Token 写进命令行参数，以免留在 shell 历史、进程列表或 sudo 日志中**）：

方式 A（交互式不回显录入，推荐）：

```bash
sudo install -d -m 0700 -o root -g root /etc/cloudflared
sudo install -m 0600 -o root -g root /dev/null /etc/cloudflared/token
sudo bash -c 'IFS= read -r -s -p "Cloudflare Tunnel Token: " tok && printf "%s" "$tok" > /etc/cloudflared/token && unset tok && echo'
```

方式 B（编辑器直接粘贴，保存时确保无多余换行或空格）：

```bash
sudo install -d -m 0700 -o root -g root /etc/cloudflared
sudo install -m 0600 -o root -g root /dev/null /etc/cloudflared/token
sudo nano /etc/cloudflared/token
```

> **安全提醒**：如果你此前曾把 Tunnel Token 直接粘贴进普通 shell 命令行参数里执行过，请在 Cloudflare Zero Trust 控制台轮换（重新生成）该 Tunnel Token 并重新写入 `/etc/cloudflared/token`。

4. 启动并启用 `cloudflared.service`（使用 `--token-file` 与 `--metrics 127.0.0.1:20241`）：

```bash
sudo systemctl enable --now cloudflared.service
sudo systemctl show cloudflared.service -p ActiveState -p SubState -p MainPID -p MemoryCurrent
```

5. 把公网子域名加入后端允许的 `Origin` 列表（供网页保存配置时通过 CSRF 校验），然后重启后端：

```bash
sudo nano /etc/gex_heatmap/server.env
# 示例（多个 Origin 用空格分隔）：
# GEX_ALLOWED_ORIGINS="https://gex.<你的域名> http://127.0.0.1:8080"
sudo systemctl restart gex-server.service
```

---

## 6. 本地 SSH 隧道查看与端口核对

### 通过 SSH 隧道本地查看

在你的**本地电脑**终端执行：

```bash
ssh -L 8080:127.0.0.1:8080 <user>@<server>
```

在本地浏览器访问 `http://127.0.0.1:8080`，输入 `gex-heatmap-passwd` 设置的账号密码即可查看面板与修改配置。

### 确认所有服务只监听 `127.0.0.1` 与受限 Unix socket

只核对本地监听列（第 4 列）与进程列（第 6 列）：

```bash
sudo ss -H -tlnp | awk '$6 ~ /FutuOpenD|OpenD|caddy|python|cloudflared/ {print $4, $6}'
sudo ss -H -xlnp | grep '/run/caddy/admin.sock'
sudo ls -ld /run/caddy
```

预期核对结果：
- TCP 本地监听列只包含 `127.0.0.1:11111`（OpenD，及若启用的回环 Telnet/WebSocket）、`127.0.0.1:8101`（后端）、`127.0.0.1:8080`（Caddy）、`127.0.0.1:20241`（cloudflared metrics）；不得出现 `0.0.0.0`、`[::]` 或 `*`；
- Caddy 管理 API 只监听 `/run/caddy/admin.sock`，且 `/run/caddy` 权限为 `drwx------`（`caddy:caddy`）；
- `sudo ufw status` 仅放行 SSH（`22`），不放行 `80` / `443`。

---

## 7. 日常查看日志与监控指标

### 查看服务和定时器状态

```bash
for u in opend.service gex-publish.service gex-server.service caddy.service cloudflared.service; do
  echo "=== $u ==="
  sudo systemctl show "$u" -p ActiveState -p SubState -p MainPID -p MemoryCurrent
done
sudo systemctl list-timers 'gex-*' --no-pager
```

> 提醒：`opend.service` 按 OpenD 要求在启动参数传入 `-login_account`，如需向他人提供排障输出，请使用上面的 `systemctl show` 摘要，避免粘贴包含完整进程树的 `systemctl status opend.service`。

### 配置取数时段与刷新间隔

常驻的 `gex-publish.service` 每轮开始时重读 `/var/lib/gex_heatmap/config.json`。设置 `refresh_seconds`（15–300 秒，默认 30 秒）可调整目标间隔。请求较多时会自动延长间隔，实际调度目标见 `health.json` 的 `effective_refresh_seconds`，超时情况见 `round_overrun`。

各标的分别判断期权时段。默认在正规和延长时段取数，并继续取数至各标的最后收盘后 5 分钟。用 `close_buffer_minutes` 调整缓冲（0–15 分钟），用 `fetch_premarket` 和 `fetch_overnight` 开启盘前和夜盘。交易时段按美东时间计算。

目前只有 SPY 与 QQQ 有默认股息率。配置其他标的时，在 `q` 中提供对应的年化连续股息率，例如 `{"US.AAPL": 0.004}`（数值仅作配置示例）。

### 查看日志

```bash
sudo journalctl -u gex-publish.service -f
sudo journalctl -u gex-server.service -n 50 --no-pager
sudo journalctl -u caddy.service -n 50 --no-pager
sudo journalctl -u cloudflared.service -n 50 --no-pager
sudo journalctl -u opend.service -n 50 --no-pager
```

OpenD 自己的日志写在 `/var/lib/opend/.com.futunn.FutuOpenD/Log`，盘中每小时约 30 MiB，OpenD 不会自己删。安装脚本放了 `/etc/tmpfiles.d/opend-logs.conf`，由系统每天的 `systemd-tmpfiles-clean.timer` 删除 7 天没有改动的日志文件。

### 查看健康状态与主机指标

`/var/lib/gex_heatmap` 权限为 `0750`（属主 `gex:gex`），读取其中的文件需加 `sudo`：

```bash
sudo cat /var/lib/gex_heatmap/data/health.json
sudo tail -n 20 /var/lib/gex_heatmap/metrics.csv
```

`metrics.csv` 各列含义（每分钟第 30 秒追加一行，超过 20 MB 或旧版表头升级时自动轮转为 `metrics.csv.1`）：

| 列名 | 说明 |
|---|---|
| `utc_time` | UTC 时间（ISO-8601） |
| `mem_total_kb` | 物理内存总量（kB） |
| `mem_available_kb` | 可用内存（kB） |
| `swap_used_kb` | 已用 Swap（kB） |
| `root_avail_gib` | 根分区 `/` 剩余空间（GiB） |
| `opend_rss_kb` | OpenD 进程 RSS（kB；未运行时为 `NA`） |
| `caddy_rss_kb` | Caddy 进程 RSS（kB；未运行时为 `NA`） |
| `server_rss_kb` | `gex_heatmap.server` 后端进程 RSS（kB；未运行时为 `NA`） |
| `cloudflared_rss_kb` | `cloudflared` 进程 RSS（kB；未运行时为 `NA`） |
| `last_round_seconds` | 从 `health.json` 读取的上一轮耗时（秒；未取得为 `NA`） |
| `data_dir_mib` | `/var/lib/gex_heatmap` 目录占用（MiB） |

---

## 8. 停止、更新与卸载

### 临时停止全部服务（含在途任务）

```bash
sudo systemctl stop gex-metrics.timer
sudo systemctl stop gex-publish.service gex-metrics.service gex-server.service caddy.service cloudflared.service opend.service
```

### 更新代码

在代码仓库目录 `git pull` 后重新执行 `sudo bash deploy/install.sh`（不会覆盖 `config.json`、`server.env`、Basic Auth 账号、自定义共享 `Caddyfile`、`opend.env` 和 Tunnel Token）。

### 完全卸载

```bash
# 1. 停止并禁用定时器，再显式停止在途 oneshot 与常驻服务
sudo systemctl disable --now gex-publish.service gex-metrics.timer 2>/dev/null || true
sudo systemctl stop gex-metrics.service 2>/dev/null || true
sudo systemctl disable --now gex-publish.timer 2>/dev/null || true
sudo systemctl disable --now gex-server.service cloudflared.service opend.service 2>/dev/null || true

# 2. 移除本项目 Caddy 站点片段和账号文件（如无其他项目共用 Caddy，再停用 caddy.service 并删 drop-in）
sudo rm -f /etc/caddy/sites/gex_heatmap.caddy /etc/caddy/auth/gex_heatmap.users
sudo systemctl reload caddy.service 2>/dev/null || true
# 如确定无其他项目使用 Caddy：
# sudo systemctl disable --now caddy.service
# sudo rm -f /etc/systemd/system/caddy.service.d/gex-heatmap.conf

# 3. 删除 systemd unit、journald 限额与 CLI
sudo rm -f /etc/systemd/system/opend.service \
  /etc/systemd/system/gex-publish.service \
  /etc/systemd/system/gex-publish.timer \
  /etc/systemd/system/gex-server.service \
  /etc/systemd/system/gex-metrics.service \
  /etc/systemd/system/gex-metrics.timer \
  /etc/systemd/system/cloudflared.service \
  /etc/systemd/journald.conf.d/gex-heatmap.conf \
  /etc/tmpfiles.d/opend-logs.conf \
  /usr/local/bin/gex-heatmap-passwd
sudo systemctl daemon-reload
sudo systemctl restart systemd-journald

# 4. 删除程序目录（按需删除 OpenD、环境配置与数据目录）
sudo rm -rf /opt/gex_heatmap
# sudo rm -rf /opt/opend /etc/opend /etc/gex_heatmap /etc/cloudflared
# sudo rm -rf /var/lib/gex_heatmap /var/lib/opend
# sudo userdel gex
# sudo userdel opend
```

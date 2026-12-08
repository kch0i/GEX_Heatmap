# GEX_Heatmap 部署指南（第一阶段：SSH 隧道访问）

本指南说明如何在一台全新的 Ubuntu（如 Ubuntu 24.04 / 26.04，1 核 2 GB 内存、20 GB 硬盘）服务器上部署 `GEX_Heatmap`。

## 安全边界与结构

- **不开放任何公网端口**：OpenD（API、Telnet、WebSocket）和静态网页服务（`8100`）全部禁止公网监听，只允许 `127.0.0.1` 或禁用，通过 `ssh -L` 端口转发在本地浏览器查看。
- **只看行情，不触碰交易**：程序只连接本地行情接口，不调用交易或解锁交易接口。
- **不存储明文密码**：安装脚本不处理任何券商账号或密码。OpenD 首次登录必须由你在终端交互完成。
- **数据与日志有上限**：journald 日志限制在 200 MB 以内，`metrics.csv` 超过 20 MB 自动轮转并只保留一份 `.1`。

目录布局：

| 路径 | 用途 | 属主 |
|---|---|---|
| `/opt/gex_heatmap/app` | 程序代码（仅发布文件） | `root` |
| `/opt/gex_heatmap/venv` | Python 虚拟环境（含 `[opend]` 依赖 `futu-api`） | `root` |
| `/opt/gex_heatmap/web` | 静态网页根目录（`data` 软链到 `/var/lib/gex_heatmap/data`） | `root` |
| `/var/lib/gex_heatmap/home` | `gex` 用户的可写 `HOME`（存放 SDK 运行日志） | `gex` |
| `/var/lib/gex_heatmap/config.json` | 标的列表等运行配置 | `gex` |
| `/var/lib/gex_heatmap/data` | 最新结果 JSON（`index.json`、`<symbol>.json`、`health.json`） | `gex` |
| `/var/lib/gex_heatmap/history` | 历史快照 | `gex` |
| `/var/lib/gex_heatmap/metrics.csv` | 主机与服务每分钟监控指标 | `gex` |
| `/opt/opend` | 用户自行下载解压的命令行版 OpenD | `opend` |
| `/var/lib/opend` | `opend` 用户的 `HOME` 目录（存放记住登录状态） | `opend` |

---

## 1. 准备环境

以 `root` 或具备 `sudo` 权限的用户登录服务器，安装基础工具：

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-venv iproute2
```

> 如果 Ubuntu 自带的 Python 版本过新导致 `pip install` 缺少预编译包（例如 `numpy`、`scipy`、`exchange_calendars` 或 `futu-api`），可先安装编译工具 `build-essential python3-dev`，或通过 `PYTHON_BIN=/usr/bin/python3.12` 指定兼容的 Python 3.11–3.13 解释器。
> **注意**：已有且健康的 `/opt/gex_heatmap/venv` 会被 `install.sh` 复用；若要切换 Python 解释器版本，必须先删除旧虚拟环境再重跑安装：
> ```bash
> sudo rm -rf /opt/gex_heatmap/venv
> sudo PYTHON_BIN=/usr/bin/python3.12 bash deploy/install.sh
> ```

---

## 2. 下载代码并运行安装脚本

> **版本要求**：必须使用同时包含发布模块 `gex_heatmap.publish`（含 T09 发布命令）与 `deploy/` 目录的仓库版本（例如合并后的 `main` 或正式发布版本）。`deploy/install.sh` 会在启用定时器前用虚拟环境执行 `python -m gex_heatmap.publish --help`，缺失该模块时会直接报错退出。

```bash
git clone https://github.com/kch0i/GEX_Heatmap.git /tmp/GEX_Heatmap
cd /tmp/GEX_Heatmap
sudo bash deploy/install.sh
```

`deploy/install.sh` 可以重复运行：

- 创建或校验无登录 shell 的系统用户 `gex`（`HOME=/var/lib/gex_heatmap/home`）和 `opend`（`HOME=/var/lib/opend`）；若同名账号已存在但主组、HOME 或 shell 不符合要求，会报错拒绝复用；
- 仅将白名单发布文件复制到 `/opt/gex_heatmap/app` 并统一设为 `root:root` 与安全只读权限；
- 建立或修复虚拟环境并安装 `.[opend]` 可选依赖（包含 `futu-api`），验证 `gex_heatmap.publish --help` 后再切换代码并启用定时器；
- 仅在 `/var/lib/gex_heatmap/config.json` 不存在时写入默认配置 `{"symbols": ["US.SPY", "US.QQQ"]}`（已存在则保留不动）；
- 配置 `/etc/systemd/journald.conf.d/gex-heatmap.conf`（上限 200 MB）；
- 安装并启动 `gex-web.service`、`gex-publish.timer`、`gex-metrics.timer`，并校验 `127.0.0.1:8100` 确由 `gex-web.service` 监听且返回 HTTP 200；
- 检查 `/opt/opend/FutuOpenD` 与 `/opt/opend/FutuOpenD.xml`（**不会自动下载 OpenD**，不存在时会提示并跳过 `opend.service`）。

---

## 3. 安装 OpenD 并完成首次登录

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

### 3.3 前台首次交互登录

OpenD 10.10 起首次登录必须在交互终端完成（需要输入账号、密码和短信验证码），之后才能使用 `-login_by_remember=1` 自动登录。前台启动与 `opend.service` 使用相同的 `opend` 身份、`HOME=/var/lib/opend`、`-cfg_file=/opt/opend/FutuOpenD.xml` 和回环参数：

```bash
sudo -u opend -H env HOME=/var/lib/opend bash -c \
  'cd /opt/opend && ./FutuOpenD -cfg_file=/opt/opend/FutuOpenD.xml -api_ip=127.0.0.1 -api_port=11111 -websocket_ip=127.0.0.1'
```

按终端提示完成登录并选择记住登录状态。看到登录成功、行情权限正常后，按 `Ctrl+C` 退出前台进程。

### 3.4 交给 systemd 托管并核对全部监听端口

```bash
sudo systemctl enable --now opend.service
sudo systemctl status opend.service --no-pager
sudo ss -tlnp | grep -E 'FutuOpenD|OpenD|python3'
```

逐条核对 OpenD 和网页进程的**全部**监听地址（包括 API、Telnet、WebSocket 与网页 `8100`）：所有端口都必须只绑定在 `127.0.0.1`，不得出现 `0.0.0.0`、`[::]` 或 `*`。

---

## 4. 调整标的列表（可选）

编辑 `/var/lib/gex_heatmap/config.json`（无需重启服务，下一次定时取数会自动读取）：

```json
{
  "symbols": ["US.SPY", "US.QQQ"]
}
```

也可以手动触发一次取数确认链路正常：

```bash
sudo systemctl start gex-publish.service
sudo journalctl -u gex-publish.service -n 30 --no-pager
sudo ls -la /var/lib/gex_heatmap/data
```

> 非美股交易时段，`gex_heatmap.publish` 会直接退出且只更新 `health.json`；在尚未产生 `index.json` 前，网页会提示无法读取快照。

---

## 5. 用 SSH 隧道在本地浏览器查看网页

在你的**本地电脑**终端执行：

```bash
ssh -L 8100:127.0.0.1:8100 <user>@<server>
```

保持该 SSH 会话打开，然后在本地浏览器访问：

```text
http://127.0.0.1:8100
```

---

## 6. 日常查看日志与监控指标

### 查看服务和定时器状态

```bash
sudo systemctl status opend.service gex-web.service --no-pager
sudo systemctl list-timers 'gex-*' --no-pager
```

### 查看日志

```bash
# 实时查看取数日志
sudo journalctl -u gex-publish.service -f

# 查看最近 50 条 OpenD / 网页 / 监控日志
sudo journalctl -u opend.service -n 50 --no-pager
sudo journalctl -u gex-web.service -n 50 --no-pager
sudo journalctl -u gex-metrics.service -n 20 --no-pager
```

### 查看运行健康状态与主机指标

`/var/lib/gex_heatmap` 权限为 `0750`（属主 `gex:gex`），读取其中的文件需加 `sudo`：

- 最新取数健康状态：`sudo cat /var/lib/gex_heatmap/data/health.json`
- 主机与任务指标（每分钟第 30 秒追加一行，与整分钟取数错开；超过 20 MB 自动轮转为 `metrics.csv.1`）：

```bash
sudo tail -n 20 /var/lib/gex_heatmap/metrics.csv
```

`metrics.csv` 各列含义：

| 列名 | 说明 |
|---|---|
| `utc_time` | UTC 时间（ISO-8601） |
| `mem_total_kb` | 物理内存总量（kB，来自 `/proc/meminfo`） |
| `mem_available_kb` | 可用内存（kB） |
| `swap_used_kb` | 已用 Swap（kB） |
| `root_avail_gib` | 根分区 `/` 剩余空间（GiB） |
| `opend_rss_kb` | OpenD 进程 RSS 内存（kB；未运行时为 `NA`） |
| `publish_duration_ms` | 上一次已完成 `gex-publish.service` 的耗时（毫秒；运行中或未运行过时为 `NA`） |
| `publish_result` | 上一次已完成 `gex-publish.service` 的 systemd `Result`；采样时仍在运行记为 `running` |
| `publish_exit_code` | 正常退出时为退出码（如 `0`、`1`、`2`）；被信号终止（如超时 `SIGTERM`）记为 `sig:<信号编号>`（如 `sig:15`）；运行中为 `NA` |
| `data_dir_mib` | `/var/lib/gex_heatmap` 目录占用（MiB） |

---

## 7. 停止、更新与卸载

### 临时停止全部服务（含在途任务）

先停止定时器，再显式停止可能仍在运行的 oneshot 服务与常驻服务：

```bash
sudo systemctl stop gex-publish.timer gex-metrics.timer
sudo systemctl stop gex-publish.service gex-metrics.service gex-web.service opend.service
```

### 更新代码

在代码仓库目录 `git pull` 后重新执行 `sudo bash deploy/install.sh`（不会覆盖 `/var/lib/gex_heatmap/config.json`）。

### 完全卸载

```bash
# 1. 停止并禁用定时器，再显式停止在途的 oneshot 服务与常驻服务
sudo systemctl disable --now gex-publish.timer gex-metrics.timer 2>/dev/null || true
sudo systemctl stop gex-publish.service gex-metrics.service 2>/dev/null || true
sudo systemctl disable --now gex-web.service opend.service 2>/dev/null || true

# 2. 删除 systemd unit 和 journald 配置
sudo rm -f /etc/systemd/system/opend.service \
  /etc/systemd/system/gex-publish.service \
  /etc/systemd/system/gex-publish.timer \
  /etc/systemd/system/gex-web.service \
  /etc/systemd/system/gex-metrics.service \
  /etc/systemd/system/gex-metrics.timer \
  /etc/systemd/journald.conf.d/gex-heatmap.conf
sudo systemctl daemon-reload
sudo systemctl restart systemd-journald

# 3. 删除程序目录（以及按需删除 OpenD）
sudo rm -rf /opt/gex_heatmap
# sudo rm -rf /opt/opend

# 4. 如确认不再需要配置、历史数据和记住的登录状态，再删除数据目录与系统用户
# sudo rm -rf /var/lib/gex_heatmap /var/lib/opend
# sudo userdel gex
# sudo userdel opend
```

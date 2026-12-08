# GEX_Heatmap 部署指南（第一阶段：SSH 隧道访问）

本指南说明如何在一台全新的 Ubuntu（如 Ubuntu 24.04 / 26.04，1 核 2 GB 内存、20 GB 硬盘）服务器上部署 `GEX_Heatmap`。

## 安全边界与结构

- **不开放任何公网端口**：OpenD（`11111`）和静态网页服务（`8100`）全部只监听 `127.0.0.1`，通过 `ssh -L` 端口转发在本地浏览器查看。
- **只看行情，不触碰交易**：程序只连接本地行情接口，不调用交易或解锁交易接口。
- **不存储明文密码**：安装脚本不处理任何券商账号或密码。OpenD 首次登录必须由你在终端交互完成。
- **数据与日志有上限**：journald 日志限制在 200 MB 以内，`metrics.csv` 超过 20 MB 自动轮转并只保留一份 `.1`。

目录布局：

| 路径 | 用途 | 属主 |
|---|---|---|
| `/opt/gex_heatmap/app` | 程序代码 | `root` |
| `/opt/gex_heatmap/venv` | Python 虚拟环境 | `root` |
| `/opt/gex_heatmap/web` | 静态网页根目录（`data` 软链到 `/var/lib/gex_heatmap/data`） | `root` |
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
sudo apt-get install -y git python3 python3-venv
```

> 如果 Ubuntu 自带的 Python 版本过新导致 `pip install` 缺少预编译包（例如 `numpy`、`scipy`、`futu-api`），可先安装编译工具 `build-essential python3-dev`，或在运行 `install.sh` 时通过 `PYTHON_BIN=/usr/bin/python3.12` 指定兼容的 Python 3.11–3.13 版本。

---

## 2. 下载代码并运行安装脚本

```bash
git clone https://github.com/kch0i/GEX_Heatmap.git /tmp/GEX_Heatmap
cd /tmp/GEX_Heatmap
sudo bash deploy/install.sh
```

`deploy/install.sh` 可以重复运行：

- 创建无登录 shell 的系统用户 `gex` 和 `opend`；
- 复制代码到 `/opt/gex_heatmap/app`，建立虚拟环境并安装依赖；
- 仅在 `/var/lib/gex_heatmap/config.json` 不存在时写入默认配置 `{"symbols": ["US.SPY", "US.QQQ"]}`（已存在则保留不动）；
- 配置 `/etc/systemd/journald.conf.d/gex-heatmap.conf`（上限 200 MB）；
- 安装并启动 `gex-web.service`、`gex-publish.timer`、`gex-metrics.timer`；
- 检查 `/opt/opend/FutuOpenD`（**不会自动下载 OpenD**，不存在时会提示并跳过 `opend.service`）。

---

## 3. 安装 OpenD 并完成首次登录

### 3.1 下载并解压到 `/opt/opend`

1. 从富途或 moomoo 官网下载 **Ubuntu 命令行版 OpenD** 压缩包并传到服务器。
2. 解压后，将命令行版目录内的文件放到 `/opt/opend`（确保 `/opt/opend/FutuOpenD` 存在且可执行；如果 moomoo 版可执行文件名为 `OpenD`，可建软链 `sudo ln -s /opt/opend/OpenD /opt/opend/FutuOpenD`）：

```bash
sudo mkdir -p /opt/opend
# 将解压后的命令行版目录内容复制到 /opt/opend，然后设置属主
sudo chown -R opend:opend /opt/opend
sudo chmod +x /opt/opend/FutuOpenD
```

### 3.2 确认 OpenD 只监听 `127.0.0.1`

检查 `/opt/opend/FutuOpenD.xml`，确保监听地址为回环地址，且未开启公网 WebSocket 监听：

```bash
grep -E '<(ip|api_port|telnet_ip|websocket_ip)>' /opt/opend/FutuOpenD.xml
```

应包含 `<ip>127.0.0.1</ip>` 和 `<api_port>11111</api_port>`。同时 `opend.service` 启动参数也强制传入 `-api_ip=127.0.0.1 -api_port=11111`。

### 3.3 前台首次交互登录

OpenD 10.10 起首次登录必须在交互终端完成（需要输入账号、密码和短信验证码），之后才能使用 `-login_by_remember=1` 自动登录：

```bash
sudo -u opend -H bash -c 'cd /opt/opend && ./FutuOpenD -api_ip=127.0.0.1 -api_port=11111'
```

按终端提示完成登录并选择记住登录状态。看到登录成功、行情权限正常后，按 `Ctrl+C` 退出前台进程。

### 3.4 交给 systemd 托管并验证端口

```bash
sudo systemctl enable --now opend.service
sudo systemctl status opend.service --no-pager
ss -tlnp | grep -E '11111|8100'
```

确认输出中 `11111` 和 `8100` 都只绑定在 `127.0.0.1`，没有 `0.0.0.0` 或 `*`。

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
ls -la /var/lib/gex_heatmap/data
```

> 非美股交易时段，`gex_heatmap.publish` 会直接退出且不写入新快照；在尚未产生 `index.json` 前，网页会提示无法读取快照。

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

- 最新取数健康状态：`cat /var/lib/gex_heatmap/data/health.json`
- 主机与任务指标（每分钟追加一行，超过 20 MB 自动轮转为 `metrics.csv.1`）：

```bash
tail -n 20 /var/lib/gex_heatmap/metrics.csv
```

`metrics.csv` 各列含义：

| 列名 | 说明 |
|---|---|
| `utc_time` | UTC 时间（ISO-8601） |
| `mem_total_kb` | 物理内存总量（kB，来自 `/proc/meminfo`） |
| `mem_available_kb` | 可用内存（kB） |
| `swap_used_kb` | 已用 Swap（kB） |
| `root_avail_gb` | 根分区 `/` 剩余空间（GiB） |
| `opend_rss_kb` | OpenD 进程 RSS 内存（kB；未运行时为 `NA`） |
| `publish_duration_ms` | 上一次 `gex-publish.service` 耗时（毫秒） |
| `publish_result` | 上一次 `gex-publish.service` 的 systemd `Result` |
| `publish_exit_code` | 上一次 `gex-publish.service` 的进程退出码 |
| `data_dir_mb` | `/var/lib/gex_heatmap` 目录占用（MiB） |

---

## 7. 停止、更新与卸载

### 临时停止全部服务

```bash
sudo systemctl stop gex-publish.timer gex-metrics.timer gex-web.service opend.service
```

### 更新代码

在代码仓库目录 `git pull` 后重新执行 `sudo bash deploy/install.sh`（不会覆盖 `/var/lib/gex_heatmap/config.json`）。

### 完全卸载

```bash
# 1. 停止并禁用服务与定时器
sudo systemctl disable --now gex-publish.timer gex-metrics.timer gex-web.service opend.service 2>/dev/null || true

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

# GEX_Heatmap

> 🚧 早期开发中，还不能用。

一个可以自己部署的期权分析工具：用**你自己的**富途 / moomoo OpenAPI 账户取得期权数据，在**你自己的服务器**上计算 Gamma 敞口（GEX）并显示热力图。

计划中的功能：

- SPX、SPY、QQQ 等标的的 GEX、DEX 和关键价位
- 网页热力图面板
- 持仓希腊值总览，以及到期和被行权提醒
- Telegram / Discord 推送

## 原则

- 数据来自你自己的账户，只在你自己的机器上计算，不经过任何第三方服务器。
- OpenD 只监听 `127.0.0.1`，程序只登录行情，**永远不解锁交易、不下单**。
- 只做计算和展示。**本工具不提供任何投资建议或买卖信号。**

## 开发：跑测试

需要 Python 3.11 以上。

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m pytest
```

测试只用 `tests/` 里的合成数据，不会连接 OpenD 或任何网络服务。测试向量和标准答案都可以重新生成：

```bash
python tests/vectors/generate.py
```

## 网页示例

示例展示 SPY 和 QQQ 的合成期权数据。从仓库根目录启动本地服务，然后在浏览器打开 `http://127.0.0.1:8000`。

```bash
python -m http.server --bind 127.0.0.1 -d web
```

仓库已附上计算结果。要重新生成，安装项目后在仓库根目录运行：

```bash
python -m gex_heatmap.sample --out web/data
```

## 从 OpenD 取数

1. 安装 OpenD 依赖（需要用户自己在本机运行并登录富途 / moomoo OpenD，仅监听 `127.0.0.1:11111`）：

```bash
pip install -e ".[opend]"
```

2. 拉取期权链快照（输出为 `chain_snapshot_v1` JSON，输出路径必须位于 git 仓库之外）：

```bash
python -m gex_heatmap.fetch --symbol US.SPY --out ~/gex_snapshots/spy_snapshot.json
```

3. 拉取并直接计算 GEX 结果（输出 `gex_result_v1` JSON，可用 `--max-expiries` 调整到期日数量，默认 10）：

```bash
python -m gex_heatmap.fetch --symbol US.SPY --max-expiries 5 --compute --out ~/gex_snapshots/spy_gex.json
```

程序只建立本地行情连接（仅允许 `127.0.0.1`、`localhost`、`::1`），不连接交易接口，也不把输出写入仓库目录。

## 许可证

[MIT](LICENSE)

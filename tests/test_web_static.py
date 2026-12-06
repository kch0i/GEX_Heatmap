"""Check required disclosures and local-only web resources."""

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def test_visible_disclosures():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    notes = re.search(r'<ul id="method-notes">(.*?)</ul>', html, re.S)
    assert notes is not None
    items = re.findall(r"<li>(.*?)</li>", notes[1], re.S)
    required_terms = [
        ("估算", "真实持仓", "Gamma Flip", "Call / Put Wall"),
        ("做市商", "假设", "Put", "Call", "反转"),
        ("未平仓量每天更新一次", "盘中", "0DTE"),
        ("券商账户", "数据时间", "延迟"),
        ("宏观事件", "流动性冲击", "失效"),
        ("计算和展示", "投资建议", "交易信号", "下单", "期权风险"),
    ]
    assert len(items) == len(required_terms)
    for item, terms in zip(items, required_terms):
        assert all(term in item for term in terms), item


def test_static_files_use_local_resources_and_neutral_copy():
    for name in ("index.html", "app.js", "style.css"):
        source = (WEB / name).read_text(encoding="utf-8")
        assert all(word not in source for word in ("买入", "卖出", "推荐")), name
        source = source.replace('"http://www.w3.org/2000/svg"', '"SVG namespace"')
        assert not re.search(r"https?://|(?:[=\"'(]\s*)//[\w.-]", source), name

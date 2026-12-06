"""Strike walls and zero crossings."""

ZERO_REL_TOL = 1e-9


def nearest(prices, spot):
    """从候选价位选出最接近现价的一项，同距取较低价。"""
    return min(prices, key=lambda price: (abs(price - spot), price), default=None)


def wall(strikes, field, spot):
    """从行权价汇总中返回指定一侧绝对 GEX 最大的行权价。"""
    strongest = max((abs(row[field]) for row in strikes), default=0)
    if strongest == 0:
        return None
    return nearest((row["K"] for row in strikes if abs(row[field]) == strongest), spot)


def zero_signs(values):
    """按全曲线最大绝对值的相对容差把采样值转成 −1、0、1。"""
    tolerance = ZERO_REL_TOL * max(map(abs, values), default=0)
    return [int(value > tolerance) - int(value < -tolerance) for value in values]


def _interpolated_crossings(prices, values, signs):
    """从相邻异号的采样点线性插值，按价位升序返回根。"""
    return [
        left + (right - left) * (-y_left / (y_right - y_left))
        for left, right, y_left, y_right, sign_left, sign_right in zip(
            prices, prices[1:], values, values[1:], signs, signs[1:]
        )
        if sign_left * sign_right == -1
    ]


def zero_crossings(prices, values, signs):
    """从有序采样点返回翻转价，含两侧异号的零值点。"""
    roots = _interpolated_crossings(prices, values, signs)
    roots.extend(
        prices[index]
        for index in range(1, len(prices) - 1)
        if signs[index] == 0 and signs[index - 1] * signs[index + 1] == -1
    )
    return sorted(roots)

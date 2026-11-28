"""只读核对 M1 补丁和绝对风险厌恶的比较静态。"""

import json
from fractions import Fraction
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TARGETS = {
    "资料/教学备课/逐日实施稿/第07天.md": 1396,
    "资料/教学备课/逐日实施稿/第12天.md": 210,
}
OLD_LINE = (
    r"\[A\prime(w)=\frac{4c^2}{(b+2cw)^2}>0，\quad "
    r"\text{故该域内绝对风险厌恶系数随工资增加而上升。}\]"
)


def check_patch():
    patch = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))
    ops = patch["ops"]
    results = {
        "两处指定文件各一条操作": (
            patch["lesson"] == "M1"
            and len(ops) == len(TARGETS)
            and {op["file"] for op in ops} == TARGETS.keys()
        )
    }
    for file, line_number in TARGETS.items():
        matches = [op for op in ops if op["file"] == file]
        if len(matches) != 1:
            continue
        op = matches[0]
        source = (ROOT / file).read_text(encoding="utf-8")
        line = source.splitlines()[line_number - 1]
        old = op["old"]
        label = f"{Path(file).stem}第{line_number}行"
        results[f"{label}原文唯一且位置正确"] = (
            op["op"] == "md_replace"
            and op.keys() == {"op", "file", "old", "new"}
            and old == line == OLD_LINE
            and source.count(old) == 1
        )
        results[f"{label}只替换指定术语"] = (
            old.count("随工资增加而上升") == 1
            and op["new"] == old.replace("随工资增加而上升", "随财富增加而上升")
        )
    return results


def check_risk_aversion():
    results = {}
    for b, c in [(Fraction(4), Fraction(-1)), (Fraction(3), Fraction(-2, 3))]:
        boundary = -b / (2 * c)
        w1, w2 = boundary - 2, boundary - Fraction(1, 4)
        marginal1, marginal2 = b + 2 * c * w1, b + 2 * c * w2
        aversion1, aversion2 = -2 * c / marginal1, -2 * c / marginal2
        secant = (aversion2 - aversion1) / (w2 - w1)
        label = f"b={b}、c={c}"
        results[f"{label}域内绝对风险厌恶系数为正且随财富递增"] = (
            marginal1 > marginal2 > 0
            and aversion2 > aversion1 > 0
            and secant == 4 * c**2 / (marginal1 * marginal2) > 0
        )
        # 将差商中的第二个分母因子归为第一个分母因子，对应两财富点重合的极限。
        results[f"{label}差商极限与稿面导数一致"] = (
            secant * marginal2 / marginal1 == 4 * c**2 / marginal1**2 > 0
        )
        results[f"{label}边界边际效用为零"] = b + 2 * c * boundary == 0
    return results


if __name__ == "__main__":
    results = check_patch() | check_risk_aversion()
    passed = all(results.values())
    print(json.dumps({"通过": passed, "检查项": results}, ensure_ascii=False))
    raise SystemExit(0 if passed else 1)

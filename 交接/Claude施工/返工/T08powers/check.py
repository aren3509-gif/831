"""核对讲解算式、接手原答和补丁边界。运行 python3 -I -B check.py。"""
import hashlib
import json
import math
import re
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = "资料/教学备课/R5完整复验/工具逐段发送投影.json"
task = json.loads((ROOT / SOURCE).read_text(encoding="utf-8"))["tasks"][0]
patch = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))
op, = patch["ops"]
body = op["value"]
results = {}


def check(name, condition):
    results[name] = bool(condition)


def formula(tex, condition):
    check(tex, tex in body and condition)


check("补丁只改已有字段", op["op"] == "rewrite"
      and op["file"] == SOURCE and op["pointer"] == "/tasks/0/teacherText"
      and isinstance(task["teacherText"], str))
check("稳定号、任务、活动和两项输出", "gpt-author-T08powers-10" in patch["lesson"]
      and task["taskId"] == "R5-TOOL:T08.base:powers"
      and task["activityId"] == "TOOL:T08.base:powers"
      and [row["key"] for row in task["requiredOutputs"]]
      == ["R5-TOOL:T08.base:powers:o1", "R5-TOOL:T08.base:powers:o2"])
check("正文篇幅在原稿的1.5倍内", len(body) <= 1744 and len(body) * 2 <= len(task["teacherText"]) * 3)
parts = [part for part in re.split(r"(?m)^(?=### )", body) if part.strip()]
check("九块按五条发，末块接完整接手题", len(parts) == 9
      and parts[-1].startswith("### 接手") and "写完把答案交上来" in parts[-1])
comparison_heading = "### 第5步 比较效用（第4问后半）\n\n"
before, heading, after_heading = body.partition(comparison_heading)
comparison, next_heading, after = after_heading.partition("\n\n### 接手")
check("第5步之外逐字保留并行批正文", heading and next_heading
      and hashlib.sha256((before + heading + next_heading + after).encode()).hexdigest()
      == "82734e0f0619fd8d59b1ed3ed0b2ad9b2e181fd274f776798b55a418aaa20113")
check("四问先看题，交回要求只在末条", "先看示范，下条讲第（1）问" in parts[1]
      and parts[1].index("先看示范") < parts[1].index("（1）求")
      and "交上来" not in "".join(parts[:-1]) and body.count("交上来") == 1)
check("段首承接米菜支出，首次引出保罗的新例并定位后两段",
      "求值、判断有无定义" in parts[0] and "改写效用（得分）并比较两种买法" in parts[0]
      and "上一段核过米菜支出，这段看保罗的新例" in parts[0]
      and parts[0].count("保罗") == 1 and "后两段列支出、求最优买法" in parts[0])
check("接手题在合发时由登记来源带入", all(
    tex not in body for tex in (r"3^{-2}", r"27^{\frac{2}{3}}", r"0^{-1}")))
check("零底数的负幂仅示范负二次", set(re.findall(r"0\^\{-[^}]+\}", body)) == {"0^{-2}"}
      and parts[5].count("无定义") == 1 and r"\(0^{-2}\)无定义" in parts[5]
      and "零的负幂无定义" not in body and "零的正幂" not in body)
check("两种购买量、非负条件、平方根含义、效用式首次出现次序",
      parts[1].index(r"买\(t\)份蛋糕、\(s\)杯苏打水") < parts[1].index("购买量不能为负")
      < parts[1].index(r"乘积记作\(ts\)") < parts[1].index("平方等于乘积的非负数")
      < parts[1].index(r"U(t,s)=\sqrt{ts}"))
check("立方根先释义，再写记号和运算", parts[3].index("三次方等于8")
      < parts[3].index("左上角带3") < parts[3].index(r"\sqrt[3]{8}"))
check("分子分母首次定义早于一般式", parts[3].index(r"指数的分子\(m\)、分母\(n\)")
      < parts[3].index(r"根号左上写\(n\)") < parts[3].index(r"a^{\frac{m}{n}}"))
check("正底数用法、负整数非零底数域、零底数个案按顺序出现",
      parts[4].index("用1除以非零数") < parts[4].index("底数为正")
      < parts[4].index(r"底数\(a>0\)，\(r\)为正整数或正分数，则") < parts[4].index(r"a^{-r}=\frac{1}{a^r}")
      < parts[4].index("开平方省写根号左上的2")
      and parts[5].index("指数是负整数时，底数只要非零")
      < parts[5].index("负底数取正整数次幂也非零") < parts[5].index(r"若照样改写\(0^{-2}\)")
      < parts[5].index(r"0^2=0\times0=0") < parts[5].index(r"\(0^{-2}\)无定义"))
check("数值上先求正幂再取倒数，符号上明确先写分母再计算",
      parts[4].index(r"算\(2^3=8\)再取倒数")
      < parts[4].index(r"a^{-r}=\frac{1}{a^r}" + "\n\\]\n开平方省写根号左上的2。例如")
      < parts[4].index(r"4^{-\frac{1}{2}}=\frac{1}{4^{\frac{1}{2}}}")
      and "先取倒数" not in parts[4])
check("分母检查和零购买量分别归位", "效用" not in parts[5]
      and r"ts=0" in parts[6] and r"0^{\frac{1}{2}}=\sqrt0=0" in parts[6])
root_product_square = r"(\sqrt t\,\sqrt s)^2=(\sqrt t)^2(\sqrt s)^2=ts"
check("先判两量非负，再按定义判定根的乘积", "平方等于乘积的非负数" in parts[1]
      and parts[6].index("都非负") < parts[6].index("两个非负平方根的积")
      < parts[6].index("仍非负") < parts[6].index(root_product_square)
      < parts[6].index(r"所以它是\(ts\)的非负平方根"))
check("正底数通式保留，本问只以非负平方根定义二分之一次幂", r"底数\(a>0\)" in parts[3]
      and parts[6].index("本问用非负平方根定义二分之一次幂，零也适用")
      < parts[6].index(r"U(t,s)=\sqrt{ts}") < parts[6].index(r"0^2=0")
      < parts[6].index(r"0^{\frac{1}{2}}=\sqrt0=0"))
square_difference = r"u^2-v^2=(u-v)(u+v)"
check("先定义效用记号与定义域，再由平方差及三种关系反推", comparison.index(r"甲、乙效用分别记作\(u,v\)")
      < comparison.index("均非负（含零），平方是各自的乘积")
      < comparison.index("差为正，和也为正（甲效用必为正）")
      < comparison.index(square_difference)
      < comparison.index("乙较高同理，效用相等则平方相等")
      < comparison.index("三种结果一一对应，故乘积较大的一方效用只能较高，乘积相等则效用只能相等")
      < comparison.index(r"2\times3>4\times1"))
check("零在比较规则中统一覆盖，后面只留原试买组合", comparison.count("零") == 1
      and len(comparison.split("\n\n")) == 2)
check("保留原讲解独写核答分钟", task["pointMinutes"] == 13
      and "8分钟讲解、3分钟独写、2分钟核答" in task["currentMinuteAuthority"]["meaning"])
check("正文仅用数学定界符和横线分式", "$" not in body and "`" not in body
      and "/" not in body and not re.search(r"\\frac[^{]", body))

formula("2^3=8", 2**3 == 8)
formula(r"\sqrt[3]{8}=2", 2**3 == 8 and 2 > 0)
formula(r"8^{\frac{2}{3}}=(\sqrt[3]{8})^2=2^2=4", 2**3 == 8 and 2**2 == 4)
formula(r"a^{\frac{m}{n}}=(\sqrt[n]{a})^m", all(
    Fraction(root**n) ** m == Fraction(root**m) ** n
    for root in (2, 3, Fraction(1, 2))
    for m in range(1, 5) for n in range(1, 5)))
formula(r"a^{-r}=\frac{1}{a^r}", all(
    math.isclose(a**(-r), 1 / a**r)
    for a in (0.25, 0.5, 1, 2, 4, 9) for r in (0.5, 1, 1.5, 2, 3)))
check("非零底数的负整数次幂可取倒数，覆盖负底数及奇偶指数", all(
    a**n != 0 and a**(-n) == 1 / a**n
    for a in map(Fraction, (-4, -2, -1, 1, 2, 4, Fraction(-1, 2), Fraction(1, 2)))
    for n in range(1, 6)))
check("立方根验算及负幂分母均显示", body.count("2^3=8") == 2 and 2**3 == 8)
formula(r"2^{-3}=\frac{1}{2^3}=\frac{1}{8}", Fraction(2)**(-3) == Fraction(1, 2**3) == Fraction(1, 8))
formula(r"""4^{-\frac{1}{2}}=\frac{1}{4^{\frac{1}{2}}}
=\frac{1}{\sqrt4}=\frac{1}{2}""", Fraction(1, math.isqrt(4)) == Fraction(1, 2) and 4**(-0.5) == 0.5)
formula(r"0^2=0\times0=0", 0**2 == 0 * 0 == 0)
for exponent in (2, 1):
    try:
        1 / 0**exponent
    except ZeroDivisionError:
        undefined = True
    else:
        undefined = False
    check(f"零的负幂指数为负{exponent}时无定义", undefined)

quantities = (0, 0.25, 1, 2, 3, 4, 6, 9)
formula(root_product_square, all(
    math.sqrt(t) * math.sqrt(s) >= 0
    and math.isclose((math.sqrt(t) * math.sqrt(s)) ** 2, (math.sqrt(t) ** 2) * (math.sqrt(s) ** 2))
    and math.isclose((math.sqrt(t) ** 2) * (math.sqrt(s) ** 2), t * s)
    for t in quantities for s in quantities))
formula(r"ts=0", all(math.sqrt(0 * quantity) == math.sqrt(quantity * 0) == 0 for quantity in quantities))
formula(r"0^{\frac{1}{2}}=\sqrt0=0", 0**0.5 == math.sqrt(0) == 0)
formula(r"0^2=0", 0**2 == 0)
formula(r"""U(t,s)=\sqrt{ts}=\sqrt t\,\sqrt s
=t^{\frac{1}{2}}s^{\frac{1}{2}}""", all(
    math.isclose(math.sqrt(t * s), math.sqrt(t) * math.sqrt(s))
    and math.isclose(math.sqrt(t) * math.sqrt(s), t**0.5 * s**0.5)
    for t in quantities for s in quantities))
formula(r"\sqrt{9+16}=5", math.sqrt(9 + 16) == 5)
formula(r"\sqrt9+\sqrt{16}=7", math.sqrt(9) + math.sqrt(16) == 7 != 5)
check("非负效用的平方各等于购买量的乘积", "平方是各自的乘积" in comparison
      and all(math.isclose(math.sqrt(t * s)**2, t * s) for t in quantities for s in quantities))
utility_values = tuple(map(Fraction, quantities))
formula(square_difference, all(
    u**2 - v**2 == (u - v) * (u + v) for u in utility_values for v in utility_values))
check("非负效用严格较大时两因子为正，效用相等时差为零", all(
    (u - v > 0 and u + v > 0 and u**2 - v**2 > 0) if u > v else u**2 - v**2 == 0
    for u in utility_values for v in utility_values if u >= v))
formula(r"2\times3>4\times1", 2 * 3 == 6 and 4 * 1 == 4 and 6 > 4)
check("两组试买按乘积判定乙效用较高", r"因\(2\times3>4\times1\)，乙的效用较高" in comparison
      and math.sqrt(2 * 3) > math.sqrt(4 * 1))
check("两个非负效用与其平方同序，含零及相等", all(
    ((u > v) - (u < v)) == ((u**2 > v**2) - (u**2 < v**2))
    for u in utility_values for v in utility_values))
check("乘积与效用同序，含零及相等", all(
    ((a > b) - (a < b)) ==
    ((math.sqrt(a) > math.sqrt(b)) - (math.sqrt(a) < math.sqrt(b)))
    for a in quantities for b in quantities))
check("正乘积相等时效用相等，乘积只一边为零时正的一方效用较高", all(
    math.sqrt(q * 1) == math.sqrt(1 * q) > math.sqrt(0)
    for q in quantities if q > 0))
check("两组示范仍符合保罗原预算，未给最优购买量", all(
    Fraction(t, 10) + Fraction(s, 4) == cost <= 1 and (t, s) != (5, 2)
    for t, s, cost in ((4, 1, Fraction(65, 100)), (2, 3, Fraction(95, 100)))))

prompt = r"求 $3^{-2}$、$27^{\frac{2}{3}}$，并判断 $0^{-1}$ 是否有定义。"
answer = task["teacherAnswer"]
check("接手原题字样", task["studentPrompt"] == prompt)
check("原规范答卷与并行批逐字一致", hashlib.sha256(answer.encode()).hexdigest()
      == "17b5895da77a345b2550a0f9537e0435a182c1f2f125dbe0b45f70e7b156d31b")
check("接手负幂规范答卷", r"3^{-2}&=\frac{1}{3^2}=\frac{1}{9}" in answer
      and Fraction(3)**(-2) == Fraction(1, 3**2) == Fraction(1, 9))
check("接手分数幂规范答卷", r"27^{\frac{2}{3}}&=(\sqrt[3]{27})^2=3^2=9" in answer
      and 3**3 == 27 and 3**2 == 9)
check("接手零底数规范答卷", r"\(0^{-1}\)需要计算\(\frac{1}{0}\)，故无定义" in answer and 0**1 == 0)
failed = [name for name, passed in results.items() if not passed]
print(json.dumps({"通过": not failed, "检查项数": len(results), "未过": failed,
                  "原稿字符数": len(task["teacherText"]), "新稿字符数": len(body)}, ensure_ascii=False))
raise SystemExit(bool(failed))

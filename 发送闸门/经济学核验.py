"""独立重算教学题簇。验证引用的是具体条件、经济量和草稿里的实际断言。"""
from fractions import Fraction
from functools import lru_cache
import re


class _Radical:
    """精确根式：有理系数乘若干素数的分数次幂。只做乘法与幂，输出按 sympy 的写法。"""
    def __init__(self, coef, powers=None):
        self.coef, self.powers = Fraction(coef), dict(powers or {})
        self._normalize()

    @staticmethod
    def _factor(n):
        out, d = {}, 2
        while d * d <= n:
            while n % d == 0:
                out[d] = out.get(d, 0) + 1
                n //= d
            d += 1
        if n > 1:
            out[n] = out.get(n, 0) + 1
        return out

    @classmethod
    def power(cls, base, exponent):
        base, exponent = Fraction(base), Fraction(exponent)
        if base < 0:
            raise ValueError('核验器不处理负底数的分数次幂')
        if base == 0:
            return cls(0)
        powers = {}
        for prime, k in cls._factor(base.numerator).items():
            powers[prime] = powers.get(prime, 0) + k * exponent
        for prime, k in cls._factor(base.denominator).items():
            powers[prime] = powers.get(prime, 0) - k * exponent
        return cls(1, powers)

    def __mul__(self, other):
        other = other if isinstance(other, _Radical) else _Radical(other)
        powers = dict(self.powers)
        for prime, e in other.powers.items():
            powers[prime] = powers.get(prime, 0) + e
        return _Radical(self.coef * other.coef, powers)

    def _normalize(self):
        rest = {}
        for prime, e in self.powers.items():
            e = Fraction(e)
            whole = e.numerator // e.denominator
            self.coef *= Fraction(prime) ** whole
            if e - whole:
                rest[prime] = e - whole
        self.powers = rest

    def __str__(self):
        if not self.powers or self.coef == 0:
            return str(self.coef)
        if set(self.powers.values()) != {Fraction(1, 2)}:
            raise ValueError('核验器只输出平方根形式的根式')
        radicand = 1
        for prime in self.powers:
            radicand *= prime
        root = 'sqrt(' + str(radicand) + ')'
        return root if self.coef == 1 else str(self.coef) + '*' + root


def _poly_mul(a, b):
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] += Fraction(x) * Fraction(y)
    return out


def _poly_diff(a):
    return [i * Fraction(c) for i, c in enumerate(a)][1:] or [Fraction(0)]


def _poly_eval(a, x):
    return sum(Fraction(c) * Fraction(x) ** i for i, c in enumerate(a))


class _LaurentPolynomial:
    """有理系数的有限单项式和。负整数指数仅用于题设非零的变量。"""

    def __init__(self, terms):
        self.terms = {powers: Fraction(coef) for powers, coef in terms.items() if coef}

    @classmethod
    def variable(cls, name):
        return cls({((name, 1),): 1})

    @classmethod
    def _coerce(cls, value):
        if isinstance(value, cls):
            return value
        if type(value) is int or isinstance(value, Fraction):
            return cls({(): value})
        return NotImplemented

    def __add__(self, other):
        other = self._coerce(other)
        if other is NotImplemented:
            return NotImplemented
        terms = self.terms.copy()
        for powers, coef in other.terms.items():
            terms[powers] = terms.get(powers, 0) + coef
        return self.__class__(terms)

    __radd__ = __add__

    def __neg__(self):
        return self * -1

    def __sub__(self, other):
        return self + -other

    def __rsub__(self, other):
        return other + -self

    def __mul__(self, other):
        other = self._coerce(other)
        if other is NotImplemented:
            return NotImplemented
        terms = {}
        for left, left_coef in self.terms.items():
            for right, right_coef in other.terms.items():
                powers = dict(left)
                for name, exponent in right:
                    powers[name] = powers.get(name, 0) + exponent
                key = tuple(sorted((name, exp) for name, exp in powers.items() if exp))
                terms[key] = terms.get(key, 0) + left_coef * right_coef
        return self.__class__(terms)

    __rmul__ = __mul__

    def reciprocal(self):
        if len(self.terms) != 1:
            raise ValueError('符号核验只对题设非零的单项式取倒数')
        (powers, coef), = self.terms.items()
        return self.__class__({tuple((name, -exp) for name, exp in powers): 1 / coef})

    def constant(self, name):
        if any(self.terms):
            raise ValueError('核验器的符号恒等式不成立：' + name)
        return self.terms.get((), Fraction(0))


def _exact_reference_results():
    """不依赖第三方库的独立精确重算：有理数、多项式求导和根式均用标准库实现。"""
    Q = Fraction
    output = {}
    def record(name, computed, expected):
        computed = [str(v) for v in computed]
        if computed != [str(v) for v in expected]:
            raise ValueError('核验器的独立重算不一致：' + name)
        output[name] = computed
    p_r, p_v = (2, 1)
    record('最低费用与可行域', [3 - 1, 3 * p_r + 4 * p_v, 5 * p_r + 4 * p_v, 12 - p_r], [2, 10, 14, 10])
    cube = next(r for r in range(0, 28) if r ** 3 == 27)
    record('幂、根号与零的定义域', [Q(3) ** -2, cube ** 2], [Q(1, 9), 9])
    product = _poly_mul([0, 1 / Q(1, 10)], [1 / Q(1, 4), -1 / Q(1, 4)])
    first = _poly_diff(product)
    if len(first) != 2 or first[1] == 0:
        raise ValueError('保罗题一阶条件不是一次式')
    opt = -first[0] / first[1]
    second = _poly_diff(first)[0]
    record('保罗的两商品选择', [opt, second, opt / Q(1, 10), (1 - opt) / Q(1, 4), _Radical.power(_poly_eval(product, opt), Q(1, 2))],
           [Q(1, 2), -80, 5, 2, 'sqrt(10)'])
    # u = x^(1/3) y^(2/3)：单项式（系数, x次数, y次数）求偏导。
    u = (Q(1), Q(1, 3), Q(2, 3))
    mu_x = (u[0] * u[1], u[1] - 1, u[2])
    mu_y = (u[0] * u[2], u[1], u[2] - 1)
    ratio = (mu_x[0] / mu_y[0], mu_x[1] - mu_y[1], mu_x[2] - mu_y[2])
    if (ratio[1], ratio[2]) != (-1, 1):
        raise ValueError('边际替代率不是 y/x 的倍数')
    gap = 0 if ratio == (Q(1, 2), -1, 1) else 1
    slope = Q(1, 2) / ratio[0]
    x_opt = Q(12) / (1 + 2 * slope)
    y_opt = slope * x_opt
    utility = _Radical.power(x_opt, u[1]) * _Radical.power(y_opt, u[2])
    record('两商品边际效用及最优', [gap, x_opt, y_opt, utility], [0, 4, 4, 4])
    variable = _LaurentPolynomial.variable
    beta, gamma, px, py, pz, m = map(variable, ('beta', 'gamma', 'px', 'py', 'pz', 'm'))
    shares = [beta, gamma, 1 - beta - gamma]
    prices = [px, py, pz]
    # 一般需求题设中三项份额、价格、收入为正，故价格和最优支出均可作分母。
    demands = [share * m * price.reciprocal() for share, price in zip(shares, prices)]
    spending = [quantity * price for quantity, price in zip(demands, prices)]
    name = '三商品一般需求'
    budget_gap = (sum(spending) - m).constant(name)
    # 份额/各项支出 = 1/m 等价于份额*m - 各项支出 = 0。
    ratio_gaps = [(share * m - cost).constant(name) for share, cost in zip(shares, spending)]
    if ratio_gaps != [0, 0, 0]:
        raise ValueError('核验器的符号恒等式不成立：' + name)
    record(name, [budget_gap, '1/m', '1/m', '1/m'], [0, '1/m', '1/m', '1/m'])
    q = [Q(1, 2), Q(1, 4), Q(1, 4)]
    p = [2, 1, 4]
    d = [16 * a / b for a, b in zip(q, p)]
    total = _Radical(1)
    for v, a in zip(d, q):
        total = total * _Radical.power(v, a)
    record('三商品数值例', [*d, total], [4, 4, 1, '2*sqrt(2)'])
    minimums = list(map(variable, ('a', 'b', 'c')))
    remaining = m - sum(price * floor for price, floor in zip(prices, minimums))
    quantities = [floor + share * remaining * price.reciprocal()
                  for floor, share, price in zip(minimums, shares, prices)]
    name = '2018原问最低消费平移'
    budget_gap = (sum(quantity * price for quantity, price in zip(quantities, prices)) - m).constant(name)
    record(name, [budget_gap], [0])
    lo = [2, 1, 0]
    ps = [1, 2, 1]
    q = [Q(1, 4), Q(1, 2), Q(1, 4)]
    minimum = sum(a * b for a, b in zip(lo, ps))
    left = 16 - minimum
    extra = [left * a / b for a, b in zip(q, ps)]
    total = _Radical(1)
    for v, r in zip(extra, q):
        total = total * _Radical.power(v, r)
    record('2018核后图中金额与数量', [minimum, left, *[i + j for i, j in zip(lo, extra)], total], [4, 12, 5, 4, 3, 3])
    record('财富存量和储蓄流量', [10 - 6, 20 + 10 - 6], [4, 24])
    saving = 10 - 6
    record('本题财富期初为零的例外', [saving, 20 + saving, 0 + saving], [4, 24, 4])
    Y, C, G, NX, T = (1200, 720, 180, -60, 240)
    I = Y - C - G - NX
    sp = Y - T - C
    sg = T - G
    record('储蓄和投资核算', [I, Y - T, sp, sg, sp + sg, sp + sg - I], [360, 960, 240, 60, 300, -60])
    pr = [Q('1.5'), Q('1.8'), Q('1.8')]
    real = [900 / v for v in pr]
    record('实际购买力与相邻涨幅', [*real, pr[1] / pr[0] - 1, pr[2] / pr[1] - 1], [600, 500, 500, Q(1, 5), 0])
    income, tax = map(variable, ('Y', 'T'))
    before = 30 + Q(4, 5) * (income - tax)
    after = 30 + Q(4, 5) * (income - (tax - 10))
    name = '固定产出时的减税'
    record(name, [(after - before).constant(name)], [8])
    account = lambda alpha, ratio, basis: basis / (alpha + ratio * (1 - alpha))
    record('公开购债和两套加总', [20 + 80, 20 + 10, Q(20 + 80, 20 + 10)], [100, 30, Q(10, 3)])
    sign = lambda v: (v > 0) - (v < 0)
    small = [account(Q(1, 4), r, 120) for r in (Q(1, 5), 1, 2)]
    big = [account(Q(1, 2), r, 120) for r in (Q(1, 5), 1, 2)]
    record('提高持现比例的三方向', [sign(v - u) for u, v in zip(small, big)], [-1, 0, 1])
    record('零存款边界', [0 + 10 - 10, 10 + 0, 10 + 3], [0, 10, 13])
    dep = Q(12000) / (2 + Q(1, 4))
    old = [2 * dep, dep, dep / 4]
    mon = old[0] + old[1]
    M = account(Q(3, 5), Q(1, 5), 12000)
    new = [M * Q(3, 5), M * Q(2, 5), M * Q(2, 25)]
    record('混合货币题初始账户', [old[0] / mon, old[0] / dep, mon / 12000, mon, *old], [Q(2, 3), 2, Q(4, 3), 16000, Q(32000, 3), Q(16000, 3), Q(4000, 3)])
    record('混合货币题新账户', [new[0] / new[1], M / 12000, M, new[0] + new[1], new[0] + new[2]], [Q(3, 2), Q(25, 17), Q(300000, 17), Q(300000, 17), 12000])
    record('参数不等式的三个解集', [a * v <= 4 for a, v in [(2, 1), (2, 2), (2, 3), (-2, -3), (-2, -2), (-2, 0), (0, -100), (0, 100)]], [True, True, False, False, True, True, True, True])
    record('生产和成本的齐次次数', [_Radical.power(8, Q(1, 3) + Q(2, 3)), _Radical.power(8, Q(1, 3)), Q(2, 3) + Q(1, 4)], [8, 2, Q(11, 12)])
    return output


@lru_cache(maxsize=1)
def reference_results():
    """标准库精确重算始终执行；装有 sympy 时再用符号运算独立重算一遍，两者须逐项一致。"""
    exact = _exact_reference_results()
    try:
        symbolic = _sympy_reference_results()
    except ModuleNotFoundError as exc:
        if exc.name == 'sympy':
            return exact
        raise
    if symbolic != exact:
        raise ValueError('两套独立重算不一致：' + '、'.join(k for k in exact if exact.get(k) != symbolic.get(k)))
    return exact


def _sympy_reference_results():
    import sympy as s
    from sympy import Rational as Q
    output = {}
    def record(name, computed, expected):
        if list(computed) != list(expected):
            raise ValueError('核验器的独立重算不一致：' + name)
        output[name] = list(map(str,computed))
    p_r, p_v = (2, 1)
    record('最低费用与可行域', [3 - 1, 3 * p_r + 4 * p_v, 5 * p_r + 4 * p_v, 12 - p_r], [2, 10, 14, 10])
    record('幂、根号与零的定义域', [s.Integer(3) ** (-2), s.real_root(27, 3) ** 2], [Q(1, 9), 9])
    w = s.symbols('w', real=True)
    product = w / Q(1, 10) * ((1 - w) / Q(1, 4))
    opt = s.solve(s.diff(product, w), w)[0]
    record('保罗的两商品选择', [opt, s.diff(product, w, 2), opt / Q(1, 10), (1 - opt) / Q(1, 4), s.sqrt(product.subs(w, opt))], [Q(1, 2), -80, 5, 2, s.sqrt(10)])
    x, y = s.symbols('x y', positive=True)
    u = x ** Q(1, 3) * y ** Q(2, 3)
    mu_x, mu_y = (s.diff(u, x), s.diff(u, y))
    answer = s.solve([mu_x / mu_y - Q(1, 2), x + 2 * y - 12], [x, y], dict=True)[0]
    record('两商品边际效用及最优', [s.simplify(mu_x / mu_y - y / (2 * x)), answer[x], answer[y], u.subs(answer)], [0, 4, 4, 4])
    beta, gamma, eta = s.symbols('beta gamma eta', positive=True)
    px, py, pz, m = s.symbols('px py pz m', positive=True)
    shares = [beta, gamma, eta]
    prices = [px, py, pz]
    demands = [share * m / price for share, price in zip(shares, prices)]
    budget = sum((v * p for v, p in zip(demands, prices))).subs(eta, 1 - beta - gamma)
    mk = [s.simplify(share / (v * p)) for share, v, p in zip(shares, demands, prices)]
    record('三商品一般需求', [s.simplify(budget - m), *mk], [0, 1 / m, 1 / m, 1 / m])
    q = [Q(1, 2), Q(1, 4), Q(1, 4)]
    p = [2, 1, 4]
    d = [16 * a / b for a, b in zip(q, p)]
    record('三商品数值例', [*d, s.prod((v ** a for v, a in zip(d, q)))], [4, 4, 1, 2 * s.sqrt(2)])
    a, b, c = s.symbols('a b c', nonnegative=True)
    rem = m - (px * a + py * b + pz * c)
    tot = [lo + r * rem / p for lo, r, p in zip([a, b, c], shares, prices)]
    diff = s.simplify((sum((v * p for v, p in zip(tot, prices))) - m).subs(eta, 1 - beta - gamma))
    record('2018原问最低消费平移', [diff], [0])
    lo = [2, 1, 0]
    ps = [1, 2, 1]
    q = [Q(1, 4), Q(1, 2), Q(1, 4)]
    minimum = sum((a * b for a, b in zip(lo, ps)))
    left = 16 - minimum
    extra = [left * a / b for a, b in zip(q, ps)]
    record('2018核后图中金额与数量', [minimum, left, *[i + j for i, j in zip(lo, extra)], s.prod((v ** r for v, r in zip(extra, q)))], [4, 12, 5, 4, 3, 3])
    record('财富存量和储蓄流量', [10 - 6, 20 + 10 - 6], [4, 24])
    saving = 10 - 6
    record('本题财富期初为零的例外', [saving, 20 + saving, 0 + saving], [4, 24, 4])
    Y, C, G, NX, T = (1200, 720, 180, -60, 240)
    I = Y - C - G - NX
    sp = Y - T - C
    sg = T - G
    record('储蓄和投资核算', [I, Y - T, sp, sg, sp + sg, sp + sg - I], [360, 960, 240, 60, 300, -60])
    pr = [Q('1.5'), Q('1.8'), Q('1.8')]
    real = [900 / v for v in pr]
    record('实际购买力与相邻涨幅', [*real, pr[1] / pr[0] - 1, pr[2] / pr[1] - 1], [600, 500, 500, Q(1, 5), 0])
    income, tax = s.symbols('Y T')
    cons = 30 + Q(4, 5) * (income - tax)
    record('固定产出时的减税', [s.simplify(cons.subs(tax, tax - 10) - cons)], [8])
    A, B, D, R = s.symbols('A B D R', positive=True)
    account = lambda alpha, ratio, basis: basis / (alpha + ratio * (1 - alpha))
    record('公开购债和两套加总', [20 + 80, 20 + 10, Q(20 + 80, 20 + 10)], [100, 30, Q(10, 3)])
    small = [account(Q(1, 4), r, 120) for r in (Q(1, 5), 1, 2)]
    big = [account(Q(1, 2), r, 120) for r in (Q(1, 5), 1, 2)]
    record('提高持现比例的三方向', [s.sign(v - u) for u, v in zip(small, big)], [-1, 0, 1])
    record('零存款边界', [0 + 10 - 10, 10 + 0, 10 + 3], [0, 10, 13])
    dep = Q(12000) / (2 + Q(1, 4))
    old = [2 * dep, dep, dep / 4]
    mon = old[0] + old[1]
    M = account(Q(3, 5), Q(1, 5), 12000)
    new = [M * Q(3, 5), M * Q(2, 5), M * Q(2, 25)]
    record('混合货币题初始账户', [old[0] / mon, old[0] / dep, mon / 12000, mon, *old], [Q(2, 3), 2, Q(4, 3), 16000, Q(32000, 3), Q(16000, 3), Q(4000, 3)])
    record('混合货币题新账户', [new[0] / new[1], M / 12000, M, new[0] + new[1], new[0] + new[2]], [Q(3, 2), Q(25, 17), Q(300000, 17), Q(300000, 17), 12000])
    record('参数不等式的三个解集', [s.Integer(a) * v <= 4 for a, v in [(2, 1), (2, 2), (2, 3), (-2, -3), (-2, -2), (-2, 0), (0, -100), (0, 100)]], [True, True, False, False, True, True, True, True])
    record('生产和成本的齐次次数', [8 ** (Q(1, 3) + Q(2, 3)), 8 ** Q(1, 3), Q(2, 3) + Q(1, 4)], [8, 2, Q(11, 12)])
    return output

_CHINESE_NUM = {'零':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}
_NUM = r'(?:-?\d+(?:\.\d+)?|[零一二两三四五六七八九十]+)'


def amount(token):
    if token in _CHINESE_NUM:
        return Fraction(_CHINESE_NUM[token])
    if '十' in token and token.count('十')==1:
        tens,ones=token.split('十')
        if (not tens or tens in _CHINESE_NUM) and (not ones or ones in _CHINESE_NUM):
            return Fraction(10*(_CHINESE_NUM[tens] if tens else 1)+(_CHINESE_NUM[ones] if ones else 0))
    return Fraction(token)


def counted_item(sentence,product,unit):
    pattern=rf'(?P<first>{_NUM})\s*{unit}\s*{product}|{product}\s*(?:共|为|买|购买)?\s*(?P<last>{_NUM})\s*{unit}'
    values=[]
    for match in re.finditer(pattern,sentence):
        try:
            values.append(amount(match['first'] or match['last']))
        except ValueError:
            continue
    return values


def paul_quantity_pairs(body):
    pairs = []
    # 在同一陈述内按商品和单位取值，允许数量前后换序和普通连接语。
    for sentence in re.split(r'[。；！？，]?\n|[。；！？]',body):
        cakes=counted_item(sentence,r'(?:奶油)?(?:小)?蛋糕','份')
        sodas=counted_item(sentence,r'(?:苏打水|汽水)','杯')
        if len(cakes)==len(sodas)==1:
            example=bool(re.search(r'(?:例如|比如|举例|假设|试买|可行例)',sentence)) and '最优' not in sentence
            pairs.append((cakes[0],sodas[0],None,example))
    cleaned = body.replace('\\(','').replace('\\)','').replace(' ','')
    patterns = (r'(?<![A-Za-z])t=(\d+(?:\.\d+)?)[,，、]s=(\d+(?:\.\d+)?)(?![\d.A-Za-z])',
                r'\(t,s\)=\((\d+(?:\.\d+)?),(\d+(?:\.\d+)?)\)')
    for pattern in patterns:
        for match in re.finditer(pattern,cleaned):
            follows = cleaned[match.end():match.end()+18].lstrip('）)')
            example=bool(re.match(r'(花|费用为|支出为|只需支付)',follows))
            pairs.append((amount(match[1]),amount(match[2]),match.end(),example))
    return pairs


def paul_constraints(body):
    compact = re.sub(r'\s+','',body).replace(r'\geq','≥').replace(r'\ge','≥')
    continuous = any(term in compact for term in ('连续','可分','可买半份','允许买半份'))
    nonnegative = any(term in compact for term in ('非负','不能为负','t,s≥0','t≥0,s≥0','t≥0，s≥0','两项数量均不小于零'))
    return continuous,nonnegative


def wealth_summary(body, case, root):
    """这一题先固定收支口径，再核存量加流量的等式及等于本年储蓄的条件。"""
    import hashlib
    import json
    ref = case['原题字段']
    path = (root / ref['file']).resolve()
    if not path.is_relative_to(root):
        raise ValueError('财富题源路径越界')
    prompt = json.loads(path.read_bytes().decode('utf-8-sig'))
    for key in ref['pointer'][1:].split('/'):
        key = key.replace('~1', '/').replace('~0', '~')
        prompt = prompt[int(key)] if isinstance(prompt, list) else prompt[key]
    if (hashlib.sha256(prompt.encode()).hexdigest() != ref['valueSHA256']
            or not all(anchor in prompt for anchor in case['原始题设核对'])):
        raise ValueError('财富原问题面或适用条件已改变')

    text = re.sub(r'\s+|\\(?:left|right)|\\[()[\]]', '', body)
    text = re.sub(r'\\text\{([^{}]+)\}',r'\1',text)
    start = r'(?:年初|期初)(?:的)?(?:财富|余额)'
    end = r'(?:年末|期末)(?:的)?(?:财富|余额)'
    flow = r'(?:本年|当年|全年|一年|本期|这一年|年)?(?:的)?储蓄'
    addition = r'(?:加上?|\+|＋)'
    equals = r'(?:等于|=|＝)'
    identity = bool(re.search(end+equals+'(?:'+start+addition+flow+'|'+flow+addition+start+')',text))
    zero = start+r'(?:数值)?(?:为|是|等于|=|＝)(?:零|0)'
    same = r'(?:相等|相同|一致|数值一样)'
    pair = '(?:'+end+r'(?:才)?(?:与|和)'+flow+'|'+flow+r'(?:才)?(?:与|和)'+end+')'
    same_value = '(?:'+pair+r'(?:的)?(?:数值)?'+same+'|'+end+r'(?:才)?'+equals+flow+'|'+flow+r'(?:才)?'+equals+end+')'
    conditional = bool(re.search(r'(?:只有|当且仅当)'+zero+r'[，,时]*'+same_value,text)
                       or re.search(same_value+r'[，,]?当且仅当'+zero,text))
    # 限定条件可以写在规则前的同一行，或先交代假设再分句写等式。
    assumptions = bool(re.search(r'(?:没有|不计|忽略|无)利息[、，,和与及或]*(?:资产价格变化|资产价变|资产重估)[、，,和与及或]*(?:其他|其它)收支',text))
    expansion = bool(re.search(r'(?:若|如果|当|有)利息.{0,30}(?:另加|另计|加回|计入收入)|已计入收入的利息|利息若已计入收入|资产涨跌带来的账面增减',text))
    contradicted = any(re.search(pattern,text) for pattern in (
        end+equals+start+r'(?:减去?|−|－|-)'+flow,
        start+r'(?:不为零|为非零|不等于零)[，,时]*(?:'+end+equals+flow+'|'+flow+equals+end+')',
        r'(?:'+flow+'|'+end+r')(?:总是|必然|一定|无条件)(?:等于|就是|=)(?:'+end+'|'+flow+')',
        r'不等于已有初值下的年末余额'))
    checks = {'断言':'原题限定下的财富存量与本年储蓄','题设口径齐全':assumptions,
              '期初加储蓄':identity,'等值限于零初值':conditional,'出现题外核算':expansion,'结论冲突':contradicted}
    failures = []
    if not assumptions or not identity or not conditional or contradicted:
        failures.append('本题须在给定收支口径下核期末财富等于期初财富加储蓄，财富与储蓄数值相等限于零初值')
    if expansion:
        failures.append('核后小结引入本题排除的利息或资产重估核算')
    return checks, failures


def validate_local(body, stage, source, typ, cases, root):
    """仅核正文确实提出的主张，未建模部分交给独立来源及题目级核验证据。"""
    references = reference_results()
    for case in cases:
        if references.get(case['id']) != case['预期量']:
            raise ValueError('受保护题簇与独立重算不符：'+case['id'])
    matching = [case for case in cases if source and source in (case['题面来源'],case['答卷来源'])]
    if not matching and stage:
        matching = [case for case in cases if stage in (case['题面阶段'],case['答卷阶段'])]
    errors,checks = [],[]
    pairs = paul_quantity_pairs(body)
    paul_stage = stage.startswith(('R5-FIRST:A1','R5-FIRST:A2','R5-FIRST:A3'))
    food_claim = bool(pairs and '蛋糕' in body and ('汽水' in body or '苏打水' in body))
    paul = (paul_stage or food_claim or ('保罗' in body and ('蛋糕' in body or '汽水' in body)))
    if paul and pairs and typ not in ('净题','接手题'):
        reference = next(c for c in cases if c['id']=='保罗的两商品选择')
        if reference not in matching:
            matching.append(reference)
        import hashlib,json
        for ref in reference['外部原题']:
            path=(root/ref['文件']).resolve()
            if not path.is_relative_to(root) or hashlib.sha256(path.read_bytes()).hexdigest()!=ref['SHA256']:
                raise ValueError('独立题源文件不存在或指纹变动')
        clean=json.loads((root/reference['外部原题'][0]['文件']).read_bytes())
        if clean['source']['lessonSha256']!=reference['外部原题'][1]['SHA256']:
            raise ValueError('题面与原教材定位的来源指纹不符')
        originals=''.join(x['text'] for x in clean['fullQuestion'])
        terms=re.search(r'蛋糕([0-9.]+)美元、每杯苏打水([0-9.]+)美元.{0,30}给他的([0-9.]+)美元',originals)
        if not terms:
            raise ValueError('独立题源缺原价格和收入')
        price_t,price_s,income = map(Fraction,terms.groups())
        # 单调平方根下，固定可支配支出时乘积在均分支出时达其唯一最大值。
        correct_t,correct_s = income/(2*price_t),income/(2*price_s)
        check_domain=False
        for t,soda,_,example in pairs:
            spent = price_t*t+price_s*soda
            if example:
                checks.append(dict(断言='预算内的可行例',蛋糕=str(t),汽水=str(soda),总费用=str(spent)))
                if spent>income or min(t,soda)<0:
                    errors.append('声称可行的消费例不满足预算或数量域')
                continue
            check_domain=True
            checks.append(dict(断言='最优消费束',蛋糕=str(t),汽水=str(soda),总费用=str(spent),预算=str(income),应得=[str(correct_t),str(correct_s)]))
            if (t,soda)!=(correct_t,correct_s) or spent!=income:
                errors.append('保罗题所称最优消费束不满足最优量或预算：'+str(t)+'、'+str(soda))
        continuous,nonnegative=paul_constraints(body)
        checks.append(dict(断言='最优解的数量域',连续=continuous,非负=nonnegative))
        if check_domain and (typ in ('答疑','规范答卷','纯判定','核答反馈') or not source) and (not continuous or not nonnegative):
            errors.append('保罗题给出最优解须交代连续购买、数量非负')
    if source=='材料 R5-FIRST:A1#TEACH::teacher-first-goal｜字段 1｜块 3-4':
        normalized=re.sub(r'\s+','',body).replace(r'\leq','≤').replace(r'\le','≤')
        match=re.search(r'(\d+(?:\.\d+)?)t\+(\d+(?:\.\d+)?)s≤(\d+(?:\.\d+)?)',normalized)
        if not match or tuple(map(Fraction,match.groups()))!=(Fraction(1,10),Fraction(1,4),Fraction(1)) or not paul_constraints(body)[1]:
            errors.append('保罗原题的两项价格、预算上界或非负域缺失或不符')
        checks.append(dict(断言='预算系数与上界',实际=list(match.groups()) if match else []))
    for case in matching:
        if case['id'] == '本题财富期初为零的例外' and typ == '小结':
            result, wealth_errors = wealth_summary(body, case, root)
            checks.append(result)
            errors.extend(wealth_errors)
    return dict(题簇=[c['id'] for c in matching],独立结果={c['id']:references[c['id']] for c in matching},
                逐项实算=checks,失败=list(dict.fromkeys(errors)))


def exact_arithmetic(expression):
    """把纯数值式转为精确有理数。跳过未实现语法，不执行草稿提供的代码。"""
    import ast
    text=expression.strip(' \n\t，。,.；;')
    text=text.replace(r'\times','*').replace(r'\cdot','*').replace('×','*').replace('÷','/').replace('−','-')
    text=text.replace(r'\left','').replace(r'\right','').replace(r'\,','').replace(r'\!','').replace(' ','')
    for _ in range(8):
        new=re.sub(r'\\(?:dfrac|tfrac|frac)\{([^{}]+)\}\{([^{}]+)\}',r'((\1)/(\2))',text)
        if new==text: break
        text=new
    text=text.replace('^','**').replace('{','(').replace('}',')')
    if not text or len(text)>160 or not re.fullmatch(r'[\d+*/.()\-]+',text):
        return None
    try:
        tree=ast.parse(text,mode='eval')
        if sum(1 for _ in ast.walk(tree))>60:
            return None
        def visit(node):
            if isinstance(node,ast.Constant) and type(node.value) in (int,float):
                return Fraction(ast.get_source_segment(text,node))
            if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
                value=visit(node.operand)
                return -value if isinstance(node.op,ast.USub) else value
            if not isinstance(node,ast.BinOp): raise ValueError
            left,right=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Add):value=left+right
            elif isinstance(node.op,ast.Sub):value=left-right
            elif isinstance(node.op,ast.Mult):value=left*right
            elif isinstance(node.op,ast.Div):value=left/right
            elif isinstance(node.op,ast.Pow) and right.denominator==1 and abs(right)<=12:value=left**int(right)
            else:raise ValueError
            if max(value.numerator.bit_length(),value.denominator.bit_length())>1024:raise ValueError
            return value
        return visit(tree.body)
    except (ArithmeticError,ValueError,SyntaxError,TypeError,RecursionError):
        return None


def arithmetic_claims(formulas):
    checks,errors=[],[]
    for _,expr in formulas:
        cleaned=re.sub(r'\\(?:begin|end)\{(?:aligned|gathered|align\*?)\}','',expr).replace('&','').replace(r'\\','')
        for line in re.split(r'[,，;；。\n](?!\s*=)',cleaned):
            tokens=line.strip().split('=')
            for left,right in zip(tokens,tokens[1:]):
                a,b=exact_arithmetic(left),exact_arithmetic(right)
                if a is None or b is None:
                    continue
                checks.append(dict(断言='确切数值等式',左式=left.strip(),右式=right.strip(),左值=str(a),右值=str(b)))
                if a!=b:
                    errors.append('正文数值等式不成立：'+left.strip()+'='+right.strip())
    return checks,errors

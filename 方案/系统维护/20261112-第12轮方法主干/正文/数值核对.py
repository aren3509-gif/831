"""第12轮新稿数值核对（仅标准库）。逐课把新主法答案与原答卷、直接数值最优比较。用法：python3 -I -B 本文件 [课号...]"""
import json
import math
import random
import sys

random.seed(20261112)
results = {}


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def grid_max_on_budget(f, prices, m, n=400000):
    """在预算线（花完）上随机+细化搜索最大值，作独立数值核对。"""
    k = len(prices)
    best, arg = -1, None
    for _ in range(n):
        w = [random.random() for _ in range(k)]
        s = sum(w)
        x = [w[i] / s * m / prices[i] for i in range(k)]
        v = f(x)
        if v > best:
            best, arg = v, x
    # 局部细化
    step = 0.05
    for _ in range(4000):
        i, j = random.sample(range(k), 2)
        d = (random.random() - 0.5) * step * m
        x = arg[:]
        x[i] += d / prices[i]
        x[j] -= d / prices[j]
        if min(x) < 0:
            continue
        v = f(x)
        if v > best:
            best, arg = v, x
        else:
            step *= 0.999
    return best, arg


def w_m01_l01():
    out = {}
    # B2 讲解题：第1天两商品，配方法原答案 t=5,s=2,U=√10
    f = lambda x: math.sqrt(max(x[0] * x[1], 0))
    pt, ps, m = 0.1, 0.25, 1.0
    s_over_t = pt / ps  # MU_t/MU_s=s/t=p_t/p_s
    t = m / (pt + ps * s_over_t)
    s = s_over_t * t
    best, arg = grid_max_on_budget(f, [pt, ps], m)
    out['B2讲解题'] = dict(newMethod=[t, s, f([t, s])], originalAnswer=[5, 2, math.sqrt(10)], numericSearch=[*arg, best],
                         passed=close(t, 5) and close(s, 2) and close(f([t, s]), math.sqrt(10)) and best <= f([t, s]) + 1e-9)
    # B2 接手题：U=x^(1/3)y^(2/3)，p=(1,2)，m=12
    f2 = lambda x: (x[0] ** (1 / 3)) * (x[1] ** (2 / 3))
    x = 12 / 3  # y=x, x+2y=12
    y = x
    best, arg = grid_max_on_budget(f2, [1, 2], 12)
    # 边际效用式子数值核对（中心差分）
    hstep = 1e-6
    mux = (f2([x + hstep, y]) - f2([x - hstep, y])) / (2 * hstep)
    muy = (f2([x, y + hstep]) - f2([x, y - hstep])) / (2 * hstep)
    out['B2接手题'] = dict(answer=[x, y, f2([x, y])], numericSearch=[*arg, best],
                         mu=[mux, (1 / 3) * x ** (-2 / 3) * y ** (2 / 3), muy, (2 / 3) * x ** (1 / 3) * y ** (-1 / 3)],
                         passed=close(f2([x, y]), 4) and best <= 4 + 1e-9 and close(mux, (1 / 3) * x ** (-2 / 3) * y ** (2 / 3), 1e-5)
                         and close(muy, (2 / 3) * x ** (1 / 3) * y ** (-1 / 3), 1e-5) and close(mux / 1, muy / 2, 1e-5))
    # B3：三商品一般式，与原答卷 x*=βm/px…，V=β^βγ^γη^η m/(px^β py^γ pz^η) 及 Km 逐项比
    ok = True
    cases = []
    for _ in range(25):
        a = [random.random() + 0.05 for _ in range(3)]
        sa = sum(a)
        b, g, e = [v / sa for v in a]
        p = [random.uniform(0.2, 5) for _ in range(3)]
        m = random.uniform(1, 50)
        U = lambda x: x[0] ** b * x[1] ** g * x[2] ** e
        # 新主法：p_i x_i / α_i = k，k=m
        new = [b * m / p[0], g * m / p[1], e * m / p[2]]
        Vnew = U(new)
        Vformula = b ** b * g ** g * e ** e / (p[0] ** b * p[1] ** g * p[2] ** e) * m
        K = (b / p[0]) ** b * (g / p[1]) ** g * (e / p[2]) ** e
        best, arg = grid_max_on_budget(U, p, m, n=60000)
        # 新主法的最优条件在解处成立
        mu = [b * Vnew / new[0] / p[0], g * Vnew / new[1] / p[1], e * Vnew / new[2] / p[2]]
        c = close(Vnew, Vformula) and close(Vnew, K * m) and best <= Vnew * (1 + 1e-9) and close(mu[0], mu[1]) and close(mu[1], mu[2]) \
            and close(sum(p[i] * new[i] for i in range(3)), m)
        ok &= c
        cases.append(dict(beta=b, gamma=g, eta=e, p=p, m=m, V=Vnew, numericBest=best, passed=c))
    out['B3三商品'] = dict(cases=len(cases), passed=ok, sample=cases[:3])
    out['passed'] = all(v['passed'] for v in out.values() if isinstance(v, dict))
    return out


LESSONS = {'W-M01-L01': w_m01_l01}

if __name__ == '__main__':
    want = sys.argv[1:] or list(LESSONS)
    for k in want:
        results[k] = LESSONS[k]()
    print(json.dumps({k: {'passed': v['passed'], **{kk: (vv['passed'] if isinstance(vv, dict) else vv) for kk, vv in v.items() if kk != 'passed'}}
                      for k, v in results.items()}, ensure_ascii=False))
    if len(sys.argv) > 1 and sys.argv[1] == '--json':
        pass

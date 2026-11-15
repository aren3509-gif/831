"""主控非作者核算：作者换数示范与保留的一般工具，不写任何学习事实。"""
import json
from pathlib import Path
import sympy as s


def main():
    x, w, y, z = s.symbols('x w y z', real=True)
    checks = {}
    f = s.log(5-x)/3
    g = -s.exp(-3*w)
    checks['换数对数一阶'] = s.simplify(s.diff(f,x) + 1/(3*(5-x))) == 0
    checks['换数对数二阶'] = s.simplify(s.diff(f,x,2) + 1/(3*(5-x)**2)) == 0
    checks['换数指数一阶'] = s.simplify(s.diff(g,w)-3*s.exp(-3*w)) == 0
    checks['换数指数二阶'] = s.simplify(s.diff(g,w,2)+9*s.exp(-3*w)) == 0
    # X~N(2,1), Y=2X-1 -> 均值3、方差4；指数合并后均值变-1。
    checks['换数正态均值方差'] = (2*2-1, 2**2*1) == (3,4)
    checks['换数正态配方'] = s.expand(-y-(y-3)**2/8 + (y+1)**2/8+1) == 0
    checks['换数密度常数与积分'] = s.simplify(s.integrate(
        s.exp(-(y+1)**2/8)/(2*s.sqrt(2*s.pi)),(y,-s.oo,s.oo))-1) == 0
    integral = s.integrate(s.exp(-y)*s.exp(-(y-3)**2/8)/(2*s.sqrt(2*s.pi)),(y,-s.oo,s.oo))
    checks['换数指数期望'] = s.simplify((integral-s.exp(-1)).rewrite(s.erf)) == 0
    checks['换数区间最大值'] = s.maximum(z**2,z,s.Interval(-1,2)) == 4
    checks['换数驻点反例'] = s.diff(z**2,z).subs(z,0) == 0 and 0**2 < 1**2
    # 留学生计算的接手题结果单独核于后台，不把终果放回讲解示范。
    checks['原乘积导数与点值'] = s.expand(s.diff((3*x*x+2)*(x-1),x)) == 9*x*x-6*x+2
    checks['原商导数与点值'] = s.simplify(s.diff((x*x+2)/(x+1),x)-(x*x+2*x-2)/(x+1)**2) == 0
    checks['原增长率'] = s.Rational('0.1')-s.Rational('0.02')-s.Rational('0.03') == s.Rational('0.05')
    t = s.symbols('t',nonnegative=True)
    path = s.exp(-t/10)*(1+t/5)
    checks['原微分方程和初值'] = s.simplify(s.diff(path,t)+path/10-s.exp(-t/10)/5) == 0 and path.subs(t,0) == 1
    r = s.symbols('r', real=True)
    checks['一般有限和与加权移位和'] = all(
        s.simplify(sum(r**n for n in range(1,N+1))-r*(r**N-1)/(r-1)) == 0 and
        s.simplify(sum(n*r**n for n in range(1,N+1))-
                   r*(1-(N+1)*r**N+N*r**(N+1))/(1-r)**2) == 0
        for N in (1,2,5,11))
    checks['三种加总原结果后台核'] = all(
        sum(s.Rational(1,2)**n for n in range(1,N+1)) == 1-s.Rational(1,2)**N and
        sum(s.Rational(3,2)**n for n in range(1,N+1)) == 3*(s.Rational(3,2)**N-1) and
        sum(n*s.Rational(1,2)**n for n in range(1,N+1)) == 2-(N+2)*s.Rational(1,2)**N
        for N in (1,2,5,11))
    best = lambda opponent: {a for a in (0,1) if a*(1-opponent) == max(b*(1-opponent) for b in (0,1))}
    equilibria = {(a,b) for a in (0,1) for b in (0,1) if a in best(b) and b in best(a)}
    checks['博弈全部最佳反应均衡后台核'] = equilibria == {(1,0),(0,1),(1,1)}
    result = dict(passed=all(checks.values()), nonAuthor=True,
                  scope='独立符号/积分/有限项加总核算；实际候选及发布字段的精确绑定另列审查', checks=checks)
    output = Path(__file__).with_name('首周数值独立核算.json')
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))


if __name__ == '__main__':
    main()

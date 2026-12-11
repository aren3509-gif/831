"""Gate 1 单位、量纲、精确数与代数复算。只解释受限的四则运算树。"""
import ast
import operator
import re
from collections import Counter
from fractions import Fraction


def checked(ok,msg):
    if not ok:
        raise ValueError(msg)


def tree(expr):
    if isinstance(expr,str):
        expr=expr.translate(str.maketrans({"−":"-","×":"*","÷":"/","（":"(","）":")","·":"*"}))
    checked(isinstance(expr,str) and 0<len(expr)<=190 and
            re.fullmatch(r"[a-zA-Z0-9_ .()+*/^\-]+",expr),"复算输入须使用有限的变量、有理数及四则和有界幂。")
    expr=expr.replace("^","**").strip()
    value=ast.parse(expr,mode="eval").body
    checked(len(list(ast.walk(value)))<=70,"复算式太长。")
    return expr,value


def expression(expr,symbolic):
    import sympy as sp
    expr,node=tree(expr)
    def walk(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):
            word=ast.get_source_segment(expr,n)
            checked(len(word)<40,"数值超出复算范围。")
            return sp.Rational(word) if symbolic else Fraction(word)
        if symbolic and isinstance(n,ast.Name) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,19}",n.id):
            return sp.Symbol(n.id, real=True)
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            return walk(n.operand)*(1 if isinstance(n.op,ast.UAdd) else -1)
        checked(isinstance(n,ast.BinOp) and type(n.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div,ast.Pow),"复算操作无效。")
        lhs,rhs=walk(n.left),walk(n.right)
        if isinstance(n.op,ast.Pow):
            if symbolic:
                checked(rhs.is_Integer is True,"符号恒等式的指数须是小整数。")
                checked(abs(int(rhs))<=8,"指数过大。")
            elif rhs.denominator!=1:
                order=rhs.denominator
                checked(order<=8 and abs(rhs.numerator)<=8,"分数幂的分子或分母超出精确复算范围。")
                checked(lhs!=0 or rhs>0,"零的负幂无定义。")
                checked(lhs>=0 or order%2==1,"负底数的偶次实根无定义。")
                numerator, n_exact=sp.integer_nthroot(abs(lhs.numerator),order)
                denominator, d_exact=sp.integer_nthroot(lhs.denominator,order)
                checked(n_exact and d_exact,"分数幂无法表示为精确有理数，须用可核的整数等式说明。")
                root=Fraction(-numerator if lhs<0 else numerator,denominator)
                return root**rhs.numerator
            else:
                checked(abs(int(rhs))<=8,"指数过大。")
        if isinstance(n.op,ast.Div):
            checked(rhs!=0,"复算式除零。")
        return {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.Pow:operator.pow}[type(n.op)](lhs,rhs)
    return walk(node)


def dimension(expr):
    expr,n=tree(expr)
    def walk(node):
        if isinstance(node,ast.Name):
            checked(re.fullmatch("[a-z][a-z0-9_]{0,18}",node.id),"量纲使用小写英文标识。")
            return Counter({node.id:1})
        if isinstance(node,ast.Constant) and type(node.value) is int and node.value==1:
            return Counter()
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            return walk(node.operand)
        checked(isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Mult,ast.Div,ast.Pow,ast.Add,ast.Sub)),
                "量纲只接受已定义单位的四则和有界有理幂。")
        left=walk(node.left)
        if isinstance(node.op,ast.Pow):
            power=expression(ast.get_source_segment(expr,node.right),False)
            checked(power.denominator<=8 and abs(power)<=8,"量纲指数超出精确复算范围。")
            return Counter({k:v*power for k,v in left.items()})
        right=walk(node.right)
        if isinstance(node.op,(ast.Add,ast.Sub)):
            checked(left==right,"加减项量纲不一致。")
            return left
        for k,v in right.items(): left[k]+=v if isinstance(node.op,ast.Mult) else -v
        return left
    return {k:int(v) if v==int(v) else v for k,v in sorted(walk(n).items()) if v}


def computed(body,report):
    import sympy as sp
    rows=[]
    ops={"=":operator.eq,"!=":operator.ne,"<":operator.lt,">":operator.gt,"<=":operator.le,">=":operator.ge}
    for k in ("numbers","identities","dimensions"):
        for row in report[k]:
            checked(isinstance(row,dict) and row["quote"] and row["quote"] in body,"复算须逐字指向候选正文。")
            if k=="numbers":
                lhs,rhs=expression(row["left"],False),expression(row["right"],False)
                valid=ops[row["op"]](lhs,rhs)
            elif k=="identities":
                lhs,rhs=expression(row["left"],True),expression(row["right"],True)
                valid=sp.cancel(lhs-rhs)==0
                required=set()
                for side in ("left","right"):
                    text,root=tree(row[side])
                    for node in ast.walk(root):
                        if not isinstance(node,ast.BinOp):
                            continue
                        factor=None
                        if isinstance(node.op,ast.Div):
                            factor=node.right
                        elif isinstance(node.op,ast.Pow) and expression(ast.get_source_segment(text,node.right),False)<0:
                            factor=node.left
                        if factor is not None:
                            src=ast.get_source_segment(text,factor)
                            if expression(src,True).free_symbols:
                                required.add(src)
                stated={str(expression(v,True)) for v in row.get("nonzero",[])}
                covered=all(str(expression(v,True)) in stated for v in required)
                rows.append({"type":k,"quote":row["quote"],"left":str(lhs),"right":str(rhs),
                             "requires_nonzero":sorted(required),"domain_evidence":row.get("domain_evidence",""),
                             "holds":bool(valid and covered and (not required or row.get("domain_evidence","").strip()))})
                continue
            else:
                lhs,rhs=dimension(row["left"]),dimension(row["right"])
                valid=lhs==rhs
            rows.append({"type":k,"quote":row["quote"],"left":str(lhs),"right":str(rhs),"holds":bool(valid)})
    return rows


def direct_equalities(body):
    """Recompute complete arithmetic equalities displayed as mathematics, before trusting a model's inventory."""
    from teacher_render import pieces
    rows=[]
    offset=0
    for kind,quote,formula in pieces(body):
        start=offset
        offset+=len(quote)
        if kind!="math":
            continue
        expr=formula.replace(r"\times","*").replace(r"\cdot","*").replace(r"\div","/").replace("×","*").replace("÷","/")
        if ("=" not in expr or not re.search(r"[0-9]",expr) or
                not re.fullmatch(r"[0-9\s.()+*/^=\-]+",expr)):
            continue
        sides=expr.split("=")
        if not all(s.strip() for s in sides):
            continue
        values=[expression(side,False) for side in sides]
        negated=bool(re.match(r"\s*(?:这个等式|的等式|这一步)?(?:是错误的|不成立|是错的)",body[offset:]) or
                     re.search(r"(?:错误写法|误写为|错写为)[：:\s]*$",body[:start]))
        equal=all(v==values[0] for v in values[1:])
        rows.append({"type":"direct_numeric_equality","quote":quote,"values":[str(v) for v in values],
                     "presented_as_incorrect":negated,"equal":equal,"holds":equal!=negated})
    return rows

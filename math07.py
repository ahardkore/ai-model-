"""Exact arithmetic and symbolic operations. Construct SymPy objects from an AST, never raw user code."""
import ast
import operator
import re
import sympy as sp

X=sp.Symbol('x',real=True)
NAMES={'x':X,'pi':sp.pi,'e':sp.E,'inf':sp.oo}
FUNCS={'sin':sp.sin,'cos':sp.cos,'tan':sp.tan,'sqrt':sp.sqrt,'exp':sp.exp,
       'asin':sp.asin,'acos':sp.acos,'atan':sp.atan,'abs':sp.Abs,'ln':sp.log,'log':sp.log,
       'sind':lambda x:sp.sin(sp.pi*x/180),'cosd':lambda x:sp.cos(sp.pi*x/180),
       'tand':lambda x:sp.tan(sp.pi*x/180)}
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}


def expr(text):
    text=text.strip().lower().replace('^','**').replace('×','*').replace('÷','/').replace('π','pi').replace('−','-')
    text=re.sub(r'(?<=\d)(?=x|pi|\()','*',text)
    # Decimal inputs are not Python octal literals. Preserve scientific notation.
    text=re.sub(r'(?<![\w.])0+(?=\d)', '', text)
    text=re.sub(r'(?<=\))\s*(?=\(|\d|x|pi)', '*', text)
    tree=ast.parse(text,mode='eval')
    if len(list(ast.walk(tree)))>120:
        raise ValueError('Expression too large')
    def visit(node):
        if isinstance(node,ast.Name) and node.id in NAMES:
            return NAMES[node.id]
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            token=ast.get_source_segment(text,node)
            if not re.fullmatch(r'(?:\d{1,64}(?:\.\d{0,64})?|\.\d{1,64})(?:e[+-]?\d{1,3})?',token):
                raise ValueError('Expected a decimal number')
            from fractions import Fraction
            number=Fraction(token)
            return sp.Rational(number.numerator,number.denominator)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            value=visit(node.operand)
            return -value if isinstance(node.op,ast.USub) else value
        if isinstance(node,ast.BinOp):
            a,b=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Pow):
                if b.is_number and (not b.is_Rational or abs(b)>1000 or b.q>1000):
                    raise ValueError('Use a smaller rational exponent')
                if a.is_Rational and b.is_number and max(int(a.p).bit_length(),int(a.q).bit_length())*abs(b)>10000:
                    raise ValueError('Power too large')
                return a**b
            if type(node.op) in OPS:
                return OPS[type(node.op)](a,b)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in FUNCS and len(node.args)==1 and not node.keywords:
            return FUNCS[node.func.id](visit(node.args[0]))
        raise ValueError('Use numbers, x, pi, arithmetic or a supported math function')
    value=visit(tree.body)
    if value.has(sp.zoo,sp.nan):
        raise ValueError('Undefined expression')
    return value


def numbers(arg):
    values=[expr(t) for t in arg.split(',')]
    if not all(v.is_real and v.is_number and v.is_finite for v in values):
        raise ValueError('Expected finite real numbers')
    return values


def matrix(arg):
    rows=[numbers(row) for row in arg.strip().split(';')]
    if max(len(rows),max(map(len,rows)))>10:
        raise ValueError('Use matrices up to 10 by 10')
    return sp.Matrix(rows)


def show(v):
    if isinstance(v,sp.MatrixBase):
        return '; '.join(', '.join(map(str,row)) for row in v.tolist())
    return str(v)


def solve(arg):
    a,_,b=arg.partition('=')
    lhs,rhs=expr(a),expr(b or '0')
    roots=sp.solveset(lhs-rhs,X,domain=sp.S.Reals)
    if roots==sp.S.EmptySet:
        return 'No real solutions'
    if not isinstance(roots,sp.FiniteSet):
        return f'Real solution set: {roots}'
    valid=[r for r in roots if sp.simplify(lhs.subs(X,r)-rhs.subs(X,r))==0]
    if len(valid)!=len(roots):
        return f'Candidate roots: {roots}; substitution inconclusive'
    return 'x = '+', '.join(map(str,valid))+' (verified by substitution)'


def calculate(text):
    op,_,arg=text.strip().lower().partition(' ')
    if op=='solve':
        return solve(arg)
    if op in ('simplify','expand','factor','decimal','derivative','differentiate'):
        f=expr(arg)
        return show({'simplify':sp.simplify,'expand':sp.expand,'factor':sp.factor,'decimal':lambda v:sp.N(v,12),
                     'derivative':lambda v:sp.diff(v,X),'differentiate':lambda v:sp.diff(v,X)}[op](f))
    if op=='verify':
        left,right=arg.split('=')
        diff=sp.simplify(expr(left)-expr(right))
        return 'Equivalent where defined' if diff==0 else f'Not verified; residual: {diff}'
    if op in ('integrate','integral'):
        f,*bounds=arg.split(',')
        f=expr(f)
        if len(bounds)==2:
            a,b=map(expr,bounds)
            return show(sp.integrate(f,(X,a,b)))
        if bounds:
            raise ValueError('Use integrate expression,lower,upper')
        anti=sp.integrate(f,X)
        check=not anti.has(sp.Integral) and sp.simplify(sp.diff(anti,X)-f)==0
        return show(anti)+' + C'+(' (verified by differentiation)' if check else '')
    if op=='limit':
        f,at=arg.split(',')
        f,at=expr(f),expr(at)
        left,right=(sp.limit(f,X,at,dir=d) for d in ('-','+'))
        return str(left) if left==right else f'No two-sided limit: left {left}, right {right}'
    if op in ('det','inverse','transpose','rank'):
        m=matrix(arg)
        if op=='inverse':
            result=m.inv()
            if (m*result-sp.eye(m.rows)).applyfunc(sp.simplify)!=sp.zeros(m.rows):
                raise ValueError('Inverse check failed')
            return show(result)
        return show({'det':m.det,'transpose':m.transpose,'rank':m.rank}[op]())
    if op=='system':
        a,b=map(matrix,arg.split('|'))
        if b.rows==1:
            b=b.T
        if b.cols!=1 or a.rows!=a.cols or b.rows!=a.rows:
            raise ValueError('Use square coefficient matrix | right-hand vector')
        values=a.LUsolve(b)
        if (a*values-b).applyfunc(sp.simplify)!=sp.zeros(a.rows,1):
            raise ValueError('Substitution failed')
        return show(values.T)+' (verified by substitution)'
    if op=='root':
        expression,guess=arg.split(',')
        f=expr(expression)
        root=sp.nsolve(f,X,expr(guess),prec=25)
        residual=abs(f.subs(X,root).evalf())
        if not residual.is_finite or residual>1e-10:
            raise ValueError('Residual exceeds tolerance')
        return f'{root.evalf(12)} (residual {residual:.2g})' if residual!=0 else f'{root.evalf(12)} (zero numerical residual)'
    if op in ('matmul','dot','cross'):
        a,b=map(matrix,arg.split('|'))
        return show(a*b if op=='matmul' else a.dot(b) if op=='dot' else a.cross(b))
    if op in ('mean','median','variance','stdev','stats'):
        values=sorted(numbers(arg),key=float)
        n=len(values)
        avg=sum(values)/n
        var=sum((x-avg)**2 for x in values)/n
        results=dict(mean=avg,median=(values[(n-1)//2]+values[n//2])/2,variance=var,stdev=sp.sqrt(var))
        return show(results[op]) if op!='stats' else 'Population: '+', '.join(f'{k}={v}' for k,v in results.items())
    if op in ('choose','binomial'):
        n,k,*rest=numbers(arg)
        if not (n.is_Integer and k.is_Integer and 0<=k<=n<=1000):
            raise ValueError('Require integers 0 <= k <= n <= 1000')
        count=sp.binomial(n,k)
        if op=='choose' and not rest:
            return str(count)
        if op!='binomial' or len(rest)!=1 or not 0<=rest[0]<=1:
            raise ValueError('Use binomial n,k,p or choose n,k')
        p=rest[0]
        return str(count*p**k*(1-p)**(n-k))
    if op=='ratio':
        a,b=numbers(arg)
        if not (a.is_Rational and b.is_Rational and b):
            raise ValueError('Use ratio a,b with rational numbers and nonzero b')
        v=a/b
        return f'{v.p}:{v.q}'
    if op in ('distance','slope','midpoint'):
        a,b,c,d=numbers(arg)
        if op=='midpoint':
            return f'({(a+c)/2}, {(b+d)/2})'
        if op=='slope':
            return show((d-b)/(c-a)) if a!=c else 'Undefined slope'
        return show(sp.sqrt((a-c)**2+(b-d)**2))
    if op in ('circle','sphere','hypotenuse','triangle'):
        vals=numbers(arg)
        if min(vals)<0:
            raise ValueError('Use nonnegative dimensions')
        if op in ('circle','sphere'):
            r,=vals
            return show(sp.pi*r*r if op=='circle' else 4*sp.pi*r**3/3)
        a,b=vals
        return show(a*b/2 if op=='triangle' else sp.sqrt(a*a+b*b))
    if m:=re.fullmatch(r'(.+?)\s*%\s*of\s+(.+)',text,re.I):
        return str(expr(m[1])*expr(m[2])/100)
    return str(expr(text))


if __name__=='__main__':
    import sys
    try:
        text=sys.stdin.read(4097)
        if len(text)>4096:
            raise ValueError('Use a shorter expression')
        answer=calculate(text)
        print(answer if len(answer)<=4096 else 'Result exceeds 4096 characters.')
    except Exception as error:
        print('Check the expression:',str(error)[:200])

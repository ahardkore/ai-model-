"""Curated regression checks and separate GSM8K coverage of the new text router."""
from pathlib import Path
import sys
import json
import hashlib
import math
import stem07
from math07 import calculate
import science07

# Literal reference values, not generated with the functions under test.
EXACT={
    '1/3+1/6':'1/2','0.2+0.1':'3/10','12.5% of 240':'30','ratio 45,60':'3:4',
    'factor x^2-16':'(x - 4)*(x + 4)','expand (x+1)^2':'x**2 + 2*x + 1',
    'solve x^2-5x+6=0':'x = 2, 3 (verified by substitution)','solve x^2+1=0':'No real solutions',
    'simplify sin(x)^2+cos(x)^2':'1','sind(30)':'1/2','cos(pi)':'-1','tand(45)':'1',
    'circle 5':'25*pi','triangle 7,8':'28','sphere 3':'36*pi','hypotenuse 5,12':'13',
    'distance 1,2,4,6':'5','midpoint 1,2,3,6':'(2, 4)','slope 2,3,4,9':'3',
    'derivative cos(x)':'-sin(x)','derivative x^4':'4*x**3','integrate 3*x^2,0,2':'8',
    'integrate 2*x':'x**2 + C (verified by differentiation)','limit sin(x)/x,0':'1',
    'det 1,2;3,4':'-2','rank 1,2;2,4':'1','inverse 2,0;0,4':'1/2, 0; 0, 1/4',
    'transpose 1,2;3,4':'1, 3; 2, 4','dot 1,2,3|4,5,6':'32','cross 1,0,0|0,1,0':'0, 0, 1',
    'system 2,1;1,-1|5,1':'2, 1 (verified by substitution)','matmul 1,2|3;4':'11',
    'median 3,7,1,9':'5','mean 10,20,30':'20','variance 2,4,6':'8/3','stdev 2,4':'1',
    'choose 8,2':'28','binomial 5,2,1/2':'5/16','verify (x-2)*(x+2)=x^2-4':'Equivalent where defined',
}
VALUES={
    'force 200 g,5 m/s^2':(1,'N'),'acceleration 18 N,6 kg':(3,'m/s^2'),
    'speed 1 km,100 s':(10,'m/s'),'distance 25 m/s,2 min':(3000,'m'),
    'momentum 3,7':(21,'kg*m/s'),'kinetic 4,5':(50,'J'),'potential 1,10':(98.0665,'J'),
    'work 5 N,30 cm':(1.5,'J'),'voltage 25 mA,1 kohm':(25,'V'),'current 12,6':(2,'A'),
    'resistance 5 V,20 mA':(250,'ohm'),'power 12 V,2 A':(24,'W'),
    'energy 1 kW,1 h':(3600000,'J'),'charge 2 A,1 min':(120,'C'),
    'divider 12,3,1':(3,'V'),'rc 1 kohm,100 uF':(.1,'s'),'parallel 10,15':(6,'ohm'),
    'series 1 kohm,250 ohm':(1250,'ohm'),'heat 0.5,4184,20':(41840,'J'),
    'conduction 2,3,4,0.5':(48,'W'),'density 1 kg,1 L':(1000,'kg/m^3'),
    'pressure 100,0.2':(500,'Pa'),'hydrostatic 1000,2':(19613.3,'Pa'),
    'flow 0.1,5':(.5,'m^3/s'),'gas 1 mol,300 K,1 m^3':(2494.3387854,'Pa'),
    'molarity 0.1 mol,250 mL':(.4,'mol/L'),'mass H2O':(18.015,'g/mol'),
    'mass Ca(OH)2':(74.092,'g/mol'),'moles H2O,36.03 g':(2,'mol'),
    'gravity 1,1,1':(6.67430e-11,'N'),'escape 5.972e24,6371000':(11186,'m/s'),
    'orbit 5.972e24,7000000':(5828.6,'s'),'lighttime 299792458 m':(1,'s'),
    'magnification 2 cm,1 mm':(20,'dimensionless'),'cardiac 70 mL,72 bpm':(5.04,'L/min'),
}
CONVERSIONS={'32 degF to degC':(0,'degC'),'1 mile to m':(1609.344,'m'),
             '72 km/h to m/s':(20,'m/s'),'2 L to mL':(2000,'mL'),'1 atm to Pa':(101325,'Pa')}


def run():
    rows=[]
    for category,items,fn in [('math',EXACT,calculate),('science',VALUES,science07.calculate),('conversion',CONVERSIONS,science07.convert)]:
        for q,expected in items.items():
            try:
                actual=fn(q)
                ok=actual==expected
                if isinstance(expected,tuple):
                    n,u=actual.split(' · ')[0].split(' ',1)
                    ok=u==expected[1] and math.isclose(float(n),expected[0],rel_tol=1e-4,abs_tol=1e-14)
            except Exception as error:
                actual,ok=str(error),False
            rows.append(dict(category=category,input=q,expected=expected,actual=actual,correct=ok))
    return dict(total=len(rows),correct=sum(r['correct'] for r in rows),cases=rows)


def gsm(path):
    data=path.read_bytes()
    matched=[]
    for i,line in enumerate(data.splitlines()[:1000]):
        case=json.loads(line)
        request=stem07.translate(case['question'])
        if request:
            answer=stem07.dispatch(request)
            matched.append(dict(index=i,correct=answer==case['answer'].split('#### ')[-1].replace(',','').strip()))
    return dict(dataset='GSM8K test',sha256=hashlib.sha256(data).hexdigest(),total=min(1000,len(data.splitlines())),
                recognized=len(matched),correct=sum(row['correct'] for row in matched),matched=matched)

if __name__=='__main__':
    folder=Path('releases/v0.7')
    folder.mkdir(exist_ok=True,parents=True)
    result=run()
    (folder/'formulae.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result['correct'],result['total'],[r for r in result['cases'] if not r['correct']])
    if len(sys.argv)>1:
        external=gsm(Path(sys.argv[1]))
        (folder/'word_problems.json').write_text(json.dumps(external,indent=2)+'\n')
        print(external)

"""Bounded textbook measurement tools; independent first-order uncertainties."""
import math
import re
import statistics

NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
HELP = '''/science uncertainty add 10 +/- 0.2 cm, 2 +/- 0.1 cm
/science uncertainty subtract 10 +/- 0.2 cm, 2 +/- 0.1 cm
/science uncertainty multiply 2 +/- 0.1 m, 3 +/- 0.2 m
/science uncertainty divide 10 +/- 0.2 m, 2 +/- 0.1 s
/science sample 1.1 m, 110 cm, 0.9 m
/science checkunit N -> kg*m/s^2
/science fit 0 s:1 m, 1 s:3 m, 2 s:5 m
/science weighted 10 +/- 1 cm, 12 +/- 2 cm
Uncertainties are absolute standard uncertainties in the stated unit, not percentages.
Assumes independent inputs and first-order propagation. No covariance or systematic-error inference.
Sample statistics use sample standard deviation (n-1) and standard error s/sqrt(n).
Offset temperature units are rejected; use kelvin with uncertainties in kelvin.'''


def linear_quantity(text):
    from science07 import quantity, registry
    value = quantity(text)
    # An absolute uncertainty is a difference, not an offset temperature value.
    # Reject all offset units generically rather than silently converting wrong.
    zero = registry().Quantity(0,value.units).to_base_units().magnitude
    if zero != 0:
        raise ValueError('Offset units are not supported here; use kelvin for temperature.')
    return value


def measurement(text):
    match = re.fullmatch(r'\s*('+NUMBER+r')\s*(?:\+/-|±)\s*('+NUMBER+r')\s+(.{1,80}?)\s*',text)
    if not match:
        raise ValueError('Use value +/- uncertainty unit, e.g. 2 +/- 0.1 m.')
    nominal, error, unit = match.groups()
    error_text = error
    error = float(error)
    if error == 0 and any(c in '123456789' for c in re.split('[eE]',error_text)[0]):
        raise ValueError('Nonzero uncertainty underflowed; rescale the units.')
    if not math.isfinite(error) or error < 0:
        raise ValueError('Uncertainty must be finite and nonnegative.')
    value = linear_quantity(nominal+' '+unit)
    return value, value.__class__(error,value.units)


def calculate(text):
    if len(text)>8000:
        raise ValueError('Measurement input is limited to 8000 characters.')
    command,_,argument = text.strip().partition(' ')
    if not argument or argument=='help':
        return HELP
    if command=='checkunit':
        from science07 import unit
        parts=argument.split('->')
        if len(parts)!=2 or any(len(part)>100 for part in parts):
            raise ValueError('Use checkunit N -> kg*m/s^2.')
        left,right=map(unit,parts)
        compatible=left.dimensionality==right.dimensionality
        return ('Compatible dimensions' if compatible else 'Incompatible dimensions')+f': {left.dimensionality} versus {right.dimensionality}. Dimension agreement alone does not verify a formula or numerical scale.'
    if command=='fit':
        return linear_fit(argument)
    if command=='weighted':
        return weighted_mean(argument)
    if command=='sample':
        parts=argument.split(',')
        if not 2<=len(parts)<=200:
            raise ValueError('Use 2–200 measurements, each with units.')
        values=[linear_quantity(part.strip()) for part in parts]
        target=values[0].units
        numbers=[value.to(target).magnitude for value in values]
        mean=statistics.mean(numbers); deviation=statistics.stdev(numbers)
        stderr=deviation/math.sqrt(len(numbers))
        if not all(math.isfinite(value) for value in (mean,deviation,stderr)):
            raise ValueError('No finite statistical result.')
        return (f'n = {len(numbers)}\nMean = {mean:.10g} {target}\n'
                f'Sample standard deviation (n-1) = {deviation:.10g} {target}\n'
                f'Standard error of mean = {stderr:.10g} {target}\n'
                'Assumes independent observations for the standard error. This does not measure systematic error or establish a confidence interval.')
    if command!='uncertainty':
        raise ValueError(HELP)
    operation,_,argument=argument.partition(' ')
    parts=argument.split(',')
    if len(parts)!=2 or operation not in ('add','subtract','multiply','divide'):
        raise ValueError(HELP)
    (a,ua),(b,ub)=map(measurement,parts)
    warning=''
    if operation in ('add','subtract'):
        b=b.to(a.units); ub=ub.to(a.units)
        result=a+b if operation=='add' else a-b
        uncertainty=a.__class__(math.hypot(ua.magnitude,ub.magnitude),a.units)
        rule='u = sqrt(ua^2 + ub^2)'
    elif operation=='multiply':
        result=a*b
        first=(b*ua).to(result.units).magnitude
        second=(a*ub).to(result.units).magnitude
        uncertainty=result.__class__(math.hypot(first,second),result.units)
        rule='u = sqrt((b*ua)^2 + (a*ub)^2)'
        if a.magnitude == 0 and b.magnitude == 0 and ua.magnitude > 0 and ub.magnitude > 0:
            warning='\nWarning: both nominal values are zero with nonzero uncertainty; first-order propagation vanishes and misses higher-order uncertainty.'
    else:
        if b.magnitude==0:
            raise ValueError('The denominator must be nonzero.')
        result=a/b
        first=(ua/b).to(result.units).magnitude
        second=((a/b)*(ub/b)).to(result.units).magnitude
        uncertainty=result.__class__(math.hypot(first,second),result.units)
        rule='u = sqrt((ua/b)^2 + (a*ub/b^2)^2)'
        if abs(b.magnitude)<=5*ub.magnitude:
            warning='\nWarning: denominator is within five standard uncertainties of zero; linear propagation may be unreliable.'
    result=result.to_base_units(); uncertainty=uncertainty.to(result.units)
    if not all(math.isfinite(value) for value in (result.magnitude,uncertainty.magnitude)):
        raise ValueError('No finite propagated result.')
    return (f'{result.magnitude:.10g} +/- {uncertainty.magnitude:.10g} {result.units}\n'
            f'Formula: {rule}\nIndependent absolute standard uncertainties; first-order propagation. '
            'No covariance, systematic errors or confidence interval is inferred.'+warning)


def finite(*values):
    if not all(math.isfinite(value) for value in values):
        raise ValueError('No finite numerical result; rescale the data or check inputs.')


def linear_fit(argument):
    """Ordinary least squares y=a+b*x, equal weights and negligible x error."""
    parts=argument.split(',')
    if not 3<=len(parts)<=200:
        raise ValueError('Use 3–200 x:y pairs, each coordinate with units.')
    pairs=[]
    for part in parts:
        fields=part.split(':')
        if len(fields)!=2:
            raise ValueError('Use x unit:y unit pairs, e.g. 0 s:1 m, 1 s:3 m, 2 s:5 m.')
        pairs.append(tuple(linear_quantity(field.strip()) for field in fields))
    xunit,yunit=pairs[0][0].units,pairs[0][1].units
    xs=[x.to(xunit).magnitude for x,y in pairs]
    ys=[y.to(yunit).magnitude for x,y in pairs]
    finite(*xs,*ys)
    mx,my=statistics.mean(xs),statistics.mean(ys)
    dx=[x-mx for x in xs]; dy=[y-my for y in ys]
    # Normalize deviations before summation, avoiding squared large magnitudes.
    sx=max(abs(value) for value in dx); sy=max(abs(value) for value in dy)
    if sx==0:
        raise ValueError('x values must vary; a slope cannot be estimated from identical x values.')
    finite(mx,my,sx,sy)
    nx=[value/sx for value in dx]
    ny=[value/sy for value in dy] if sy else [0.0]*len(dy)
    ratio=math.fsum(x*y for x,y in zip(nx,ny, strict=False))/math.fsum(x*x for x in nx)
    # Apply the normalized covariance before dividing scales. The old sy/sx
    # ordering could overflow even when the final slope is finite (or zero).
    slope=(ratio*sy)/sx
    if ratio != 0 and sy != 0 and (ratio*sy == 0 or slope == 0):
        raise ValueError('Slope calculation underflowed; rescale the data units.')
    intercept=my-slope*mx
    residuals=[(y-my)-slope*(x-mx) for x,y in zip(xs,ys, strict=False)]
    scale=max(abs(value) for value in residuals)
    norm=math.sqrt(math.fsum((value/scale)**2 for value in residuals)/len(xs)) if scale else 0
    rmse=scale*norm
    # R2 is undefined, rather than perfect, when the dependent variable is constant.
    if sy:
        relative_sse=math.fsum((value/sy)**2 for value in residuals)
        relative_sst=math.fsum(value*value for value in ny)
        r2=1-relative_sse/relative_sst
        finite(r2)
        r2text=f'{r2:.10g}'
    else:
        r2text='undefined (constant y)'
    finite(slope,intercept,rmse)
    return (f'Ordinary least squares: y = intercept + slope*x; n = {len(xs)}\n'
            f'Slope = {slope:.10g} {yunit / xunit}\n'
            f'Intercept = {intercept:.10g} {yunit}\n'
            f'Residual RMSE (divisor n) = {rmse:.10g} {yunit}\n'
            f'R^2 = {r2text}\n'
            'Residuals (y minus fitted y, input order; first 12): '+', '.join(f'{value:.6g}' for value in residuals[:12])+f' {yunit}'+(' [truncated]' if len(residuals)>12 else '')+'\n'
            'Assumptions: linear model, equal-weight observations, negligible x uncertainty. '
            'No confidence interval or causal conclusion is established. Inspect residuals and experimental conditions.')


def weighted_mean(argument):
    parts=argument.split(',')
    if not 2<=len(parts)<=200:
        raise ValueError('Use 2–200 values with strictly positive standard uncertainties.')
    measurements=[measurement(part) for part in parts]
    target=measurements[0][0].units
    values=[value.to(target).magnitude for value,error in measurements]
    errors=[error.to(target).magnitude for value,error in measurements]
    finite(*values,*errors)
    if any(error<=0 for error in errors):
        raise ValueError('Weighted means require strictly positive uncertainties; zero is not an infinite-weight measurement.')
    minimum=min(errors)
    weights=[(minimum/error)**2 for error in errors]
    total=math.fsum(weights)
    origin=values[errors.index(minimum)]
    mean=origin+math.fsum(w*(value-origin) for w,value in zip(weights,values, strict=False))/total
    uncertainty=minimum/math.sqrt(total)
    finite(mean,uncertainty)
    if uncertainty==0:
        raise ValueError('Combined uncertainty underflowed; rescale the units.')
    scaled=[(value-mean)/error for value,error in zip(values,errors, strict=False)]
    reduced_chi=math.fsum(value*value for value in scaled)/(len(values)-1)
    finite(reduced_chi)
    return (f'Inverse-variance weighted mean (n = {len(values)}) = {mean:.10g} +/- {uncertainty:.10g} {target}\n'
            f'Reduced chi-square (n-1) = {reduced_chi:.10g}\n'
            'Formula: weights = 1/u^2; combined u = 1/sqrt(sum(weights)). '
            'Assumes independent observations of one constant with known standard uncertainties. '
            'No covariance, uncertainty rescaling, confidence interval or systematic-error correction is applied. '
            'Large reduced chi-square can indicate disagreement or underestimated uncertainties; it is not an automatic rejection test.')

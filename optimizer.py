"""Muon and AdamW updates, ported from nanochat's mixed optimizer (optim.py:102-182)."""
import numpy as np

# Polar Express coefficients for the orthogonalizing iteration.
COEFFS = ((8.156554524902461, -22.48329292557795, 15.878769915207462),
          (4.042929935166739, -2.808917465908714, 0.5000178451051316),
          (3.8916678022926607, -2.772484153217685, 0.5060648178503393),
          (3.285753657755655, -2.3681294933425376, 0.46449024233003106),
          (2.3465413258596377, -1.7097828382687081, 0.42323551169305323))


def orthogonalize(grad, steps=5):
    """Replace a 2D update with its nearest semi-orthogonal factor."""
    if grad.ndim != 2:
        raise ValueError('Muon updates need 2D matrices')
    x = grad / (np.linalg.norm(grad)*1.01 + 1e-6)
    tall = x.shape[0] > x.shape[1]
    for a, b, c in COEFFS[:steps]:
        gram = x.T @ x if tall else x @ x.T
        delta = b*gram + c*(gram @ gram)
        x = a*x + (x @ delta if tall else delta @ x)
    # Muon+ renormalization: snap the Frobenius norm to sqrt(min(m, n)).
    return x * (min(grad.shape)**.5 / max(np.linalg.norm(x), 1e-6))


def second_moment(value):
    """Factored second-moment buffer shape for a 2D weight."""
    shape = (value.shape[0], 1) if value.shape[0] >= value.shape[1] else (1, value.shape[1])
    return np.zeros(shape, dtype='f')


def muon(w, grad, m, v, keys, rate, momentum=.95, beta2=.9, weight_decay=0., steps=5):
    """Nesterov momentum, orthogonalized step and factored second moment for 2D weights."""
    for key in keys:
        g = grad[key]
        # Wide matrices get their step scaled up so every shape moves at a similar rate.
        step_rate = rate*max(1., g.shape[0]/g.shape[1])**.5
        m[key] = momentum*m[key] + (1-momentum)*g
        g = (1-momentum)*g + momentum*m[key]
        # Row equilibration rescales each row to the mean row norm before orthogonalization.
        target = np.linalg.norm(g)/g.shape[0]**.5
        g = g*(target/np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-6))
        g = orthogonalize(g, steps)
        # Factored second moment along the shorter axis, then a variance-normalized step.
        axis = -1 if g.shape[0] >= g.shape[1] else -2
        mean = (g*g).mean(axis=axis, keepdims=True)
        size = g.shape[axis]
        if key not in v or v[key].shape != mean.shape:
            v[key] = np.zeros(mean.shape, dtype=g.dtype)
        v[key] = beta2*v[key] + (1-beta2)*mean
        step = np.maximum(v[key], 1e-10)**-.5
        fresh = np.sqrt(((mean*size)*step**2).sum())
        g = g*step*(np.sqrt(mean.sum()*size)/max(fresh, 1e-10))
        # Cautious weight decay only opposes the update where it agrees with the weight sign.
        w[key] = w[key] - step_rate*g - step_rate*weight_decay*w[key]*((g*w[key]) >= 0)


def adamw(w, grad, m, r, keys, rate, step, beta1=.9, beta2=.999, eps=1e-8, weight_decay=0.):
    """AdamW with decoupled weight decay."""
    for key in keys:
        g = grad[key]
        if weight_decay:
            w[key] *= 1 - rate*weight_decay
        m[key] = beta1*m[key] + (1-beta1)*g
        r[key] = beta2*r[key] + (1-beta2)*g*g
        w[key] -= rate*(m[key]/(1-beta1**step))/(np.sqrt(r[key]/(1-beta2**step))+eps)

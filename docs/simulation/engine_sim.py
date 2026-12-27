"""Simulator for the rules in TEST_ENGINE.md. Standard library only.

A state is the set of units that hold their failing value.
  working setup = empty set, failing setup = every unit (plus any hidden cause)
  break(X)  = state X            we look for T (target failure)
  repair(X) = every unit minus X we look for P (pass)
A Verified set X is FALSE if the true fault does not give T for break(X) and P for repair(X).
Every trial gets its own seed, so any run can be repeated exactly.
Rules were chosen with --seeds dev. The published numbers use --seeds final, which were not used for choosing.
"""
import argparse, random, statistics as st
from collections import Counter
from itertools import combinations
from multiprocessing import Pool

class Stop(Exception): pass

# --- made-up faults: f(state) -> P, T or U.  Returns f, units that cannot be changed, manual units, a right first guess
def fault(kind, n, rng):
    a, b, c = rng.sample(range(n), 3)
    if kind == 'one cause':        return (lambda S: 'T' if a in S else 'P'), (), (), {a}
    if kind == 'combined':         return (lambda S: 'T' if a in S and b in S else 'P'), (), (), {a, b}
    if kind == 'independent':      return (lambda S: 'T' if a in S or b in S else 'P'), (), (), {a, b}
    if kind == 'hidden by another':return (lambda S: 'T' if a in S and (b not in S or c in S) else 'P'), (), (), {a}
    if kind == 'half-changed':     return (lambda S: 'U' if (b in S) != (c in S) else 'T' if a in S else 'P'), (), (), {a}
    if kind == 'xor with fixed':   return (lambda S: 'T' if (a in S) ^ (b in S) ^ (c in S) else 'P'), (c,), (), {a}
    if kind == 'cause fixed':      return (lambda S: 'T' if a in S else 'P'), (a,), (), {b}
    if kind == 'auto and manual':  return (lambda S: 'T' if a in S and b in S else 'P'), (), (b,), {a, b}
    if kind == 'auto or manual':   return (lambda S: 'T' if a in S or b in S else 'P'), (), (b,), {a, b}
    if kind == 'random, never hides':                      # adding units never removes the failure
        cs = [frozenset(rng.sample(range(n), rng.randint(1, 3))) for _ in range(rng.randint(1, 4))]
        return (lambda S: 'T' if any(x <= S for x in cs) else 'P'), (), (), None
    if kind == 'random, any pattern':                      # the whole truth table is drawn before the search starts
        t = {frozenset(c): rng.choice('PPTU') for k in range(n + 1) for c in combinations(range(n), k)}
        t[frozenset()] = 'P'; t[frozenset(range(n))] = 'T'
        return t.__getitem__, (), (), None
    raise ValueError(kind)

class Engine:
    def __init__(s, f, n, rng, blocked=(), manual=(), server=0, noise='none', q=0.0, limit=600, base=3, lead=3, rounds=2, drift=None):
        s.f, s.n, s.rng, s.q, s.noise, s.limit, s.base, s.lead, s.rounds = f, n, rng, q, noise, limit, base, lead, rounds
        s.all = frozenset(range(n)); s.manual = [m for m in manual]
        s.auto = [u for u in range(n) if u not in blocked and u not in manual]; rng.shuffle(s.auto)
        s.server = set(rng.sample(s.auto, min(server, len(s.auto))))
        s.reads = s.requests = 0; s.cache = {}; s.labels = {}; s.burst = 0; s.drift = drift; s.partial = []
        s.verified = []
    # -- one reading
    def read(s, S):
        if s.requests >= s.limit: raise Stop('limit')
        s.reads += 1; s.requests += 1; t = s.f(S); r = s.rng.random()
        flip = {'P': 'T', 'T': 'P', 'U': s.rng.choice('PT')}[t]     # an unclear reading can also turn into P or T
        if s.drift and s.reads > s.drift: return s.rng.choice('PT')
        if s.noise == 'random': return flip if r < s.q else t
        if s.noise == 'unclear': return 'U' if r < s.q else t
        if s.noise == 'intermittent': return 'P' if t == 'T' and r < s.q else t
        if s.noise == 'bursts':
            if s.burst: s.burst -= 1; return s.kind
            if r < s.q: s.burst = s.rng.randint(4, 14); s.kind = s.rng.choice('PT'); return s.kind
        return t
    def settle(s, S, lead):
        c = Counter()
        for _ in range(max(9, 3*lead)):
            c[s.read(S)] += 1; o = c.most_common(2)
            if o[0][1] - (o[1][1] if len(o) > 1 else 0) >= lead: return o[0][0]
        return 'U'
    def baseline(s, S, want):
        if s.base == '7of8': return sum(s.read(S) == want for _ in range(8)) >= 7
        return s.settle(S, s.base) == want
    # -- making and undoing server changes: read original, apply, confirm, undo, confirm
    def change(s, X):
        cost = 5 * len(s.server & set(X))
        if s.requests + cost + 1 > s.limit: raise Stop('limit')
        s.requests += cost
    def state(s, side, X): return frozenset(X) if side == 'break' else s.all - frozenset(X)
    def start(s): return all([sum(s.read(S) == w for _ in range(8)) >= 7 for S, w in ((frozenset(), 'P'), (s.all, 'T'))])
    # -- search test: lead by 2, results reused for the same setup and changes only.
    #    Starts only if the most a full proof of this set could cost would still fit.
    def proof_cost(s, X): return 2 * s.rounds * (2 * 9 + max(9, 3*s.lead) + 5 * len(s.server & set(X)))
    def look(s, side, X):
        S = s.state(side, X); key = (side, S)
        if key not in s.cache:
            if s.limit - s.requests < s.proof_cost(list(X)[:2]): raise Stop('limit')
            s.change(X); s.cache[key] = s.settle(S, 2)
        return s.cache[key] == ('T' if side == 'break' else 'P')
    # -- one repair or break test, with the unchanged setup before and after
    def test(s, side, X):
        b, w = (s.all, 'T') if side == 'repair' else (frozenset(), 'P')
        if not s.baseline(b, w): raise Stop('drift')
        s.change(X); v = s.settle(s.state(side, X), s.lead)
        if not s.baseline(b, w): raise Stop('drift')
        return v
    # -- round 1 tests both directions. Only if both are as hoped, round 2 repeats both from the start.
    def proof(s, X):
        X = frozenset(X)
        if X in s.labels: return s.labels[X]
        begin = s.reads; a, b = s.test('repair', X), s.test('break', X); label = 'Unconfirmed'
        if (a, b) == ('T', 'P'): label = 'Ruled out'
        if (a, b) == ('P', 'T'):
            if all((s.test('repair', X), s.test('break', X)) == ('P', 'T') for _ in range(s.rounds - 1)):
                label = 'Verified'; s.verified.append((X, begin, s.reads))
            else: a = b = 'U'                                # the rounds disagree
        s.labels[X] = (label, a, b); return s.labels[X]
    def ddmin(s, side, items, fixed=frozenset()):
        ok = lambda Y: s.look(side, fixed | frozenset(Y)); c = list(items)
        if not c or not ok(c): return None
        k = 2
        while len(c) >= 2:
            z = [c[i*len(c)//k:(i+1)*len(c)//k] for i in range(k)]
            hit = next((p for p in z if ok(p)), None)
            if hit is not None: c, k = hit, 2; continue
            hit = next((r for p in z for r in [[x for x in c if x not in p]] if ok(r)), None) if k > 2 else None
            if hit is not None: c, k = hit, max(k-1, 2); continue
            if k >= len(c): break
            k = min(len(c), 2*k)
        return frozenset(c)
    def grow(s, X):
        X = frozenset(X); l = s.proof(X)
        if l[0] == 'Verified': return X
        if l[1] == 'P' or l[2] == 'T': s.partial.append(X)
        for side, good in (('repair', l[2] == 'T'), ('break', l[1] == 'P')):
            if good:
                e = s.ddmin(side, [u for u in s.auto if u not in X], X)
                if e and s.proof(X | e)[0] == 'Verified': return X | e
        return None
    def search(s, guess):
        if guess:
            r = s.grow(guess)
            if r: return r
        for side in ('break', 'repair'):
            c = s.ddmin(side, s.auto)
            r = s.grow(c) if c else None
            if r: return r
        tried = 0                                     # sets with manual units, at most 6
        for m in s.manual:
            for X in [frozenset((m,))] + [p | {m} for p in s.partial]:
                if tried < 6 and X not in s.labels:
                    tried += 1
                    if s.proof(X)[0] == 'Verified': return X
        pairs = sorted(combinations(range(len(s.auto)), 2), key=sum)
        for idx in [(i,) for i in range(len(s.auto))] + pairs + list(combinations(range(min(6, len(s.auto))), 3)):
            X = frozenset(s.auto[i] for i in idx)
            if X not in s.labels and s.look('break', X) and s.look('repair', X) and s.proof(X)[0] == 'Verified': return X
        return None
    # -- leave one unit out at a time; after a reduction, start again from the smaller set
    def reduce(s, X):
        try:
            again = len(X) > 1
            while again:
                again = unknown = False
                for u in sorted(X):
                    l = s.proof(X - {u})
                    if l[0] == 'Verified': X = X - {u}; again = len(X) > 1; break
                    unknown |= l[1] != 'T' and l[2] != 'P'
        except Stop as e: return X, 'not known', str(e)
        return X, 'not known' if len(X) > 1 and unknown else 'confirmed', 'finished'
    # returns: ending, final set, minimality.  The ending is kept even when a Verified set was already found.
    def run(s, guess=None):
        try:
            if not s.start(): return 'refused', None, ''
            X = s.search(guess)
        except Stop as e: return str(e), None, ''
        if not X: return 'finished', None, ''
        X, m, end = s.reduce(X); return end, X, m

def trial(a):
    kind, seed, o = a; rng = random.Random(seed); o = dict(o); g = o.pop('guess', None); n = o.pop('n', 20)
    f, blocked, manual, right = fault(kind, n, rng)
    if 'drift' in o: o['drift'] = rng.randint(17, 60)
    e = Engine(f, n, rng, blocked, manual, **o)
    guess = right if g == 'right' else {rng.choice([u for u in e.auto if u not in right])} if g == 'wrong' else None
    end, X, m = e.run(guess)
    good = lambda Y: f(frozenset(Y)) == 'T' and f(e.all - Y) == 'P'
    minimal = bool(X) and good(X) and not any(good(X - {u}) for u in X)
    late = [v for v in e.verified if e.drift and v[2] > e.drift]          # used readings from after the drift
    return dict(end=end, found=bool(X), false_final=bool(X) and not good(X), false_any=any(not good(v[0]) for v in e.verified),
                claimed=m == 'confirmed', minimal=minimal, false_min=m == 'confirmed' and not minimal, late=bool(late), reads=e.reads, req=e.requests)

HEAD = ('found%', 'refus%', 'drift%', 'limit%', 'F.final', 'F.label', 'F.share%', 'late', 'min.cl%', 'min.tr%', 'F.min', 'reads', 'req', 'p95', 'max')
def report(pool, name, kind, trials, seed0, **o):
    R = pool.map(trial, [(kind, seed0 + i, o) for i in range(trials)], chunksize=100)
    S = lambda k: sum(r[k] for r in R); E = lambda w: 100 * sum(r['end'] == w for r in R) / trials; v = S('found'); d = max(v, 1)
    q = sorted(r['req'] for r in R)
    row = (f"{100*v/trials:.1f}", f"{E('refused'):.1f}", f"{E('drift'):.1f}", f"{E('limit'):.1f}", S('false_final'), S('false_any'), f"{100*S('false_final')/d:.2f}" if v else 'n/a', S('late'),
           f"{100*S('claimed')/d:.1f}", f"{100*S('minimal')/d:.1f}", S('false_min'), f"{st.mean(r['reads'] for r in R):.0f}", f"{st.mean(q):.0f}", q[int(.95*trials)], q[-1])
    print(f"{name:27}{kind:20}{trials:7}" + ''.join(f"{str(x):>9}" for x in row), flush=True)

BASIC = ('one cause', 'combined', 'independent', 'hidden by another', 'half-changed')
SEEDS = dict(dev=1_000_000, final=9_000_000)
def main():
    p = argparse.ArgumentParser(); p.add_argument('--trials', type=int, default=2000); p.add_argument('--seeds', choices=SEEDS, default='final')
    p.add_argument('--part', choices=('exact', 'server', 'unstable', 'compare', 'baseline'), default='exact'); a = p.parse_args(); T = a.trials; runs = []
    noisy = [(f'{nz} {q:.0%}', dict(noise=nz, q=q)) for nz, q in (('random', .05), ('random', .1), ('unclear', .1), ('intermittent', .2), ('intermittent', .5))]
    noisy += [('bursts, start chance 2%', dict(noise='bursts', q=.02)), ('drift to 50/50', dict(drift=1))]
    if a.part == 'exact':
        for k in BASIC + ('xor with fixed', 'cause fixed', 'auto and manual', 'auto or manual'): runs.append(('exact', k, T, {}))
        for k in ('random, never hides', 'random, any pattern'): runs.append(('exact, 7 units', k, 2*T, dict(n=7)))
        for g in ('right', 'wrong'): runs.append((f'exact, {g} guess', 'one cause', T, dict(guess=g)))
    if a.part == 'server':
        for sv in (5, 10, 20):
            for L in (300, 600, 1000):
                for k in ('one cause', 'combined', 'independent'): runs.append((f'{sv} server, limit {L}', k, T, dict(server=sv, limit=L)))
    if a.part == 'unstable':
        for nm, o in noisy:
            for k in BASIC: runs.append((nm, k, 10*T, o))
    if a.part == 'compare':
        for lead, rounds in ((4, 1), (6, 1), (2, 2), (3, 2), (4, 2)):
            for nm, o in [('exact', {})] + noisy[1:2] + noisy[3:4] + noisy[5:]: 
                for k in ('combined', 'independent'): runs.append((f'{rounds}x lead {lead}, {nm}'[:26], k, T if nm == 'exact' else 5*T, dict(lead=lead, rounds=rounds, **o)))
    if a.part == 'baseline':
        for b in (2, 3, '7of8'):
            for nm, o in noisy[:2] + noisy[5:]: runs.append((f'unchanged {b}, {nm}'[:26], 'combined', 5*T, dict(base=b, **o)))
    print(f"part {a.part}, seeds {a.seeds} from {SEEDS[a.seeds]}\n{'setting':27}{'fault':20}{'trials':>7}" + ''.join(f'{h:>9}' for h in HEAD))
    with Pool(4) as pool:
        for n, k, t, o in runs: report(pool, n, k, t, SEEDS[a.seeds], **o)
if __name__ == '__main__': main()

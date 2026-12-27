"""Prototype of the rules in SECURITY.md section 4.3. Not the real implementation.

Checks, on every combination of difficult pieces, that hiding can be undone exactly.
If it can, two different raw texts can never give the same hidden text.
"""
import base64, itertools, json, re, sys, time
from multiprocessing import Pool
from urllib.parse import quote

ROLE_NAMES = ['CUSTOMER_A_ID', 'CUSTOMER_B_ID', 'CUSTOMER_A_TOKEN', 'CUSTOMER_B_TOKEN']
ANY_NAME = r'(?:%s|HIDDEN_\d+)(?::form-\d+)?' % '|'.join(ROLE_NAMES)
LOOKS_LIKE_NAME = re.compile(r'\[((?:literal:)*%s)\]' % ANY_NAME)

def forms(value, user=None):
    b = value.encode()
    out = [value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1], quote(value, safe=''), quote(value, safe='').replace('%20', '+'),
           base64.b64encode(b).decode(), base64.urlsafe_b64encode(b).decode()]
    out += [re.sub('%[0-9A-F]{2}', lambda m: m[0].lower(), quote(value, safe=''))]
    if user: out.append(base64.b64encode(f'{user}:{value}'.encode()).decode())
    return list(dict.fromkeys(out))

def unsafe(value):
    """True if a name or marker that we could write contains this value, or this value contains a name.
    A case has at most 99,999 numbered names, so a run of six or more digits is never part of a name."""
    short = lambda t: re.sub(r'(?<!\d)\d{1,5}(?!\d)', '0', t)
    samples = [f'[literal:{n}{f}]' for n in ROLE_NAMES + ['HIDDEN_0'] for f in ('', ':form-0')]
    return any(short(f) in s for f in forms(value) for s in samples) or bool(LOOKS_LIKE_NAME.search(value))

class Hider:
    def __init__(self, known):                       # known: {role name: value}
        for v in known.values():
            if len(v) < 6 or unsafe(v): raise ValueError('case refused')
        self.find = {}                               # exact spelling -> name
        for name, v in known.items():
            for i, f in enumerate(forms(v)): self.find.setdefault(f, name if i == 0 else f'{name}:form-{i + 1}')
        self.names = dict(self.find)                 # exact stretch -> name, one to one
        self.pattern = re.compile('(?=(%s))' % '|'.join(map(re.escape, sorted(self.find, key=len, reverse=True))))
    def hide(self, raw):
        stretches = []
        for m in self.pattern.finditer(raw):
            a, b = m.start(), m.start() + len(m[1])
            if stretches and a < stretches[-1][1]: stretches[-1][1] = max(b, stretches[-1][1])
            else: stretches.append([a, b])
        out, i = [], 0
        for a, b in stretches:
            s = raw[a:b]
            if s not in self.names: self.names[s] = f'HIDDEN_{len(self.names) + 1}'
            out += [self.mark(raw[i:a]), f'[{self.names[s]}]']; i = b
        return ''.join(out + [self.mark(raw[i:])])
    @staticmethod
    def mark(gap): return LOOKS_LIKE_NAME.sub(lambda m: f'[literal:{m[1]}]', gap)
    def undo(self, hidden):                          # only for this test
        back = {n: s for s, n in self.names.items()}
        return LOOKS_LIKE_NAME.sub(lambda m: f'[{m[1][8:]}]' if m[1].startswith('literal:') else back[m[1]], hidden)

KNOWN = {'CUSTOMER_A_TOKEN': 'ab]/[ab', 'CUSTOMER_B_TOKEN': '[x]/[y]', 'CUSTOMER_A_ID': 'abcdef'}
PIECES = ['ab]/[ab', ']/[ab', '[x]/[y]', '[x]', '[CUSTOMER_A_ID]', '[literal:CUSTOMER_A_ID]', 'abcdef', base64.b64encode(b'abcdef').decode(), quote('ab]/[ab', safe=''), '[HIDDEN_4]', '[', 'literal:']
def part(first):
    h, n, bad, left = Hider(KNOWN), 0, 0, 0
    for size in range(0, 6):
        for rest in itertools.product(PIECES, repeat=size):
            raw = first + ''.join(rest); hid = h.hide(raw); n += 1
            bad += h.undo(hid) != raw
            left += any(f in hid for f in h.find)
    return n, bad, left

if __name__ == '__main__':
    t = time.time()
    with Pool(4) as p: r = p.map(part, PIECES)
    print('texts', sum(x[0] for x in r), '| not undone exactly', sum(x[1] for x in r), '| known value visible', sum(x[2] for x in r), f'| {time.time() - t:.0f} s')
    for v in ('HIDDEN', 'literal', 'CUSTOMER', 'form-2', 'HIDDEN_1', '[HIDDEN_7]', 'abc', 'abcdef', '12345678'):
        try: Hider({'CUSTOMER_A_TOKEN': v}); print(repr(v), 'accepted')
        except ValueError as e: print(repr(v), e)
    h = Hider({'CUSTOMER_A_TOKEN': 'abcdef'}); print([h.hide(x) for x in ('abcdef', 'YWJjZGVm')])

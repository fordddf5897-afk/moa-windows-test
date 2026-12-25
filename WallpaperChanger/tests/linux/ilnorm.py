# monodis 출력 → 메서드·필드별로 정리해서 두 dll 을 비교 (컴파일러가 붙이는 번호는 지움)
import re, sys, subprocess, collections
GEN = [(re.compile(r'c__AnonStorey[0-9A-F]+'), 'c__AnonStorey#'), (re.compile(r'm__[0-9A-F]+'), 'm__#'),
       (re.compile(r'\$cache\d+'), '$cache#'), (re.compile(r'c__Iterator\d+'), 'c__Iterator#'),
       (re.compile(r'\$map[0-9A-F]+'), '$map#'), (re.compile(r'\$field-[0-9A-Fa-f]+'), '$field-#'),
       (re.compile(r'\$locvar\d+'), '$locvar#'), (re.compile(r'<>__\w+\d*'), '<>__#'), (re.compile(r'f__ref\$\d+'), 'f__ref$#')]
DATA_AT = re.compile(r' at D_[0-9a-f]+')   # 숫자 표가 dll 안에 놓인 자리
RAW = False
def norm(s):
    s = DATA_AT.sub('', s)
    if RAW: return s
    for r, t in GEN: s = r.sub(t, s)
    return s
def parse(dll):
    out = subprocess.run(['monodis', dll], capture_output=True, text=True).stdout.split('\n')
    stack, methods, fields = [], collections.defaultdict(list), collections.defaultdict(list)
    i = 0
    while i < len(out):
        l = out[i]; s = l.strip()
        if s.startswith('.class '):
            head = s
            j = i + 1
            # 인터페이스를 단 클래스는 '{' 가 implements 줄 끝에 붙어 나옴 (6.9.6 전에는 여기를 지나쳐서 그런 클래스 27개의 생성자와 필드를 못 읽었음)
            while not (out[j].strip().startswith('{') or head.endswith('{')): head += ' ' + out[j].strip(); j += 1
            if head.endswith('{') and not out[j].strip().startswith('{'): j -= 1
            name = re.sub(r'\s+extends.*|\s+implements.*', '', head).split()[-1]
            stack.append(name); i = j + 1; continue
        if s.startswith('} // end of class'):
            stack.pop(); i += 1; continue
        if s.startswith('.field '):
            fields[norm('/'.join(stack))].append(norm(s)); i += 1; continue
        if s.startswith('.method '):
            sig = s; j = i + 1
            while not out[j].strip().startswith('{'): sig += ' ' + out[j].strip(); j += 1
            body = []; j += 1
            while not out[j].strip().startswith('} // end of method'):
                t = out[j].strip()
                if t and not t.startswith('// Method begins at RVA') and not t.startswith('// method line'):
                    body.append(t)
                j += 1
            key = norm('/'.join(stack)) + ' :: ' + norm(re.sub(r'\s+', ' ', sig))
            methods[key].append(norm('\n'.join(body)))
            i = j + 1; continue
        i += 1
    seen = sum(len(v) for v in methods.values()) + sum(len(v) for v in fields.values())
    lines = sum(1 for l in out if l.strip().startswith(('.method ', '.field ')))
    if seen != lines: raise SystemExit('도구가 다 읽지 못했어요: %d / %d (%s)' % (seen, lines, dll))
    return methods, fields
def compare(a, b, show=40):
    ma, fa = parse(a); mb, fb = parse(b)
    diffs = []
    for k in sorted(set(ma) | set(mb)):
        x, y = sorted(ma.get(k, [])), sorted(mb.get(k, []))
        if x != y: diffs.append(('메서드', k, len(x), len(y)))
    for k in sorted(set(fa) | set(fb)):
        if sorted(fa.get(k, [])) != sorted(fb.get(k, [])): diffs.append(('필드', k, len(fa.get(k, [])), len(fb.get(k, []))))
    print('메서드 %d / %d, 다른 곳 %d' % (sum(len(v) for v in ma.values()), sum(len(v) for v in mb.values()), len(diffs)))
    for d in diffs[:show]: print('  ', d)
    return diffs

# 엄격한 비교: 컴파일러가 붙인 번호(람다·묶인 변수·switch 표)를 지우지 않고, 그 번호가 가리키는 내용의 지문으로 바꿔서 비교.
#  (번호만 지우면 같은 클래스의 람다 둘이 서로 바뀌어도 모름 — 6.9.6 에서 메뉴 두 개를 일부러 바꿔 보고 확인.
#   숫자 표 $field-… 는 이름이 내용의 지문이라 그대로 비교)
NAMED = re.compile(r"<[\w.]*>(?:m__|c__AnonStorey|c__Iterator)[0-9A-F]+|<>f__(?:am|mg|switch)\$(?:cache|map)[0-9A-F]+")
OWNER = re.compile(r"WallpaperChanger\.([^\s:`,()]+)::$")
def strict(a, b, rounds=10, show=12):
    import hashlib
    global RAW
    def load(dll):
        global RAW
        RAW = True
        try: m, f = parse(dll)
        finally: RAW = False
        clean = lambda t: re.sub(r'f__ref\$\d+', 'f__ref$#', re.sub(r'\$locvar\d+', '$locvar#', t.replace("'", '')))
        items = [('M', clean(k), clean(x)) for k, v in m.items() for x in v] + [('F', clean(k), clean(x)) for k, v in f.items() for x in v]
        items = [(k, n.split(' :: ')[0], n, x) for k, n, x in items]
        label, lost = {}, set()
        def sub(t, owner):
            def one(mm):
                w = mm.group(0); kind = re.sub(r'[0-9A-F]+$', '', w)
                if 'f__' in kind and '$' in kind: return kind + '#'      # 저장해 두는 자리: 채우는 곳의 람다·표 내용이 같은 메서드 안에서 비교됨
                c = OWNER.search(t[:mm.start()])
                up = owner.split('/')
                for o in ([c.group(1)] if c else []) + ['/'.join(up[:d]) for d in range(len(up), 0, -1)]:
                    if (o, w) in label: return kind + '@' + label[(o, w)]
                head = re.search(r'([\w.]+(?:/[^\s/]+)*)/$', t[:mm.start()])  # Class/<…>c__AnonStorey3 꼴
                if head:
                    o = head.group(1).replace('WallpaperChanger.', '', 1)
                    if (o, w) in label: return kind + '@' + label[(o, w)]
                if label: lost.add((owner, w))
                return kind + '?'
            return NAMED.sub(one, t)
        for _ in range(rounds):
            content = collections.defaultdict(list)
            for k, o, n, x in items:
                parts = o.split('/')
                for d in range(len(parts)):              # 묶인 변수 클래스: 그 안의 모든 것이 내용
                    if NAMED.fullmatch(parts[d]):
                        rest = n[len('/'.join(parts[:d + 1])):] if k == 'M' else '/'.join(parts[d + 1:])
                        content[('/'.join(parts[:d]), parts[d])].append(sub(rest, o) + '|' + sub(x, o))
                if k == 'M':
                    mm = re.search(r'(<[\w.]*>m__[0-9A-F]+) \(', n)
                    if mm: content[(o, mm.group(1))].append(sub(x, o))
            label = {key: hashlib.sha1('\n'.join(sorted(v)).encode()).hexdigest()[:12] for key, v in content.items()}
        lost.clear()
        res = collections.Counter((k, sub(n, o), sub(x, o)) for k, o, n, x in items)
        return res, len(label), lost
    A, la, xa = load(a); B, lb, xb = load(b)
    only_a, only_b = A - B, B - A
    print('엄격한 비교: %d / %d 개, 번호 대신 내용으로 본 것 %d / %d (못 찾은 것 %d / %d), 다른 것 %d / %d' %
          (sum(A.values()), sum(B.values()), la, lb, len(xa), len(xb), sum(only_a.values()), sum(only_b.values())))
    for x in list(xa)[:5]: print('   못 찾음', x)
    for side, c in (('옛', only_a), ('새', only_b)):
        for (k, n, x), v in list(c.items())[:show]: print('  ', side, k, n[:150], '|', x[:60].replace('\n', ' '))
    return only_a, only_b
if __name__ == '__main__':
    compare(sys.argv[1], sys.argv[2])
    strict(sys.argv[1], sys.argv[2])

# pc 가꾸기 공통 화면 규칙을 소스에서 확인 (6.9.8). 어긋난 것만 적고, 있으면 끝 코드 1
#  1) 목록(ListView·ListBox)은 드래그로 여러 줄 선택(PickRows.Attach)이 기본. 한 줄만 맞는 목록은 'MultiSelect = false;   // 한 줄만: 까닭'
#  2) 화면 글은 평소에 쓰는 한국어로 ('단추' 대신 '버튼', 선택/선택 해제, 드래그, 검색, 자동으로)
# 실행: python3 tests/linux/rules.py
import glob, re, sys

BAD = re.compile(r'단추|고르세요|골라 주세요|모두 고르기|모두 빼기|고르기\.\.\.|"안 보기 (목록|비우기)|끌어서|저절로|낱말|두 번 누르')
SKIP = ('EmojiData.cs', 'FxShaders.cs')


def literals(t):
    """(줄 번호, 문자열) — 주석과 글자 하나짜리는 건너뜀"""
    i, line, n = 0, 1, len(t)
    while i < n:
        c = t[i]
        if c == '\n':
            line += 1; i += 1
        elif t.startswith('//', i):
            j = t.find('\n', i); i = n if j < 0 else j
        elif t.startswith('/*', i):
            j = t.find('*/', i); line += t.count('\n', i, j); i = j + 2
        elif c == "'":
            j = i + 1
            while t[j] != "'": j += 2 if t[j] == '\\' else 1
            i = j + 1
        elif t.startswith('@"', i):
            j = i + 2
            while True:
                j = t.index('"', j)
                if not t.startswith('""', j): break
                j += 2
            yield line, t[i:j + 1]
            line += t.count('\n', i, j); i = j + 1
        elif c == '"':
            j = i + 1
            while t[j] != '"': j += 2 if t[j] == '\\' else 1
            yield line, t[i:j + 1]
            i = j + 1
        else:
            i += 1


bad = 0
for path in sorted(glob.glob('src/*.cs')):
    name, t = path[4:], open(path, encoding='utf-8-sig').read()
    for m in re.finditer(r'(\w+) = new (ListView|ListBox|CheckedListBox|DataGridView|TreeView)\(\)', t):
        v = m.group(1)
        if not re.search(r'PickRows\.Attach\(' + v + r'\b', t) and not re.search(v + r'\.MultiSelect = false;\s*// 한 줄만: ', t):
            print('드래그로 여러 줄 선택이 없는 목록: %s:%d %s' % (name, t.count('\n', 0, m.start()) + 1, v)); bad += 1
    if name in SKIP: continue
    for line, s in literals(t):
        if BAD.search(s): print('화면 글: %s:%d %s' % (name, line, s[:120])); bad += 1
sys.exit(1 if bad else 0)

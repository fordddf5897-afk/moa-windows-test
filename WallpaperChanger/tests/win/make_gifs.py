# 윈도우 시험용 GIF 만들기: python make_gifs.py <폴더>
#  - edge/ : 크기 읽기 시험 (멀쩡한 것 + 앞부분 읽기가 포기해야 하는 이상한 것)
#  - big/  : 사용자 GIF 와 비슷한 큰 GIF (640x1138·480x854, 장면 48~94장, 10~20MB) — 여는 시간 재기
import os, sys, struct, random
from PIL import Image, ImageDraw

out = sys.argv[1]
edge = os.path.join(out, 'edge'); big = os.path.join(out, 'big')
os.makedirs(edge, exist_ok=True); os.makedirs(big, exist_ok=True)

def frames(w, h, n):
    res = []
    for i in range(n):
        im = Image.new('RGB', (w, h), (i * 40 % 255, 80, 160))
        d = ImageDraw.Draw(im)
        d.rectangle([i, i, w // 2, h // 2], fill=(255, i * 20 % 255, 0))
        res.append(im)
    return res

def save(name, fr, **kw):
    p = os.path.join(edge, name)
    if len(fr) == 1: fr[0].save(p, **kw)
    else: fr[0].save(p, save_all=True, append_images=fr[1:], **kw)
    return p

save('still_portrait.gif', frames(320, 568, 1))
save('anim_portrait.gif', frames(480, 854, 6), loop=0, duration=80, comment=b'hello comment' * 30)
save('anim_landscape.gif', frames(1280, 720, 4), loop=0, duration=50)
save('anim_square.gif', frames(500, 500, 3), loop=2, duration=50)
save('Big_upper.GIF', frames(1080, 1920, 2), loop=0, duration=50)
im = Image.new('P', (37, 91)); im.putpalette([i % 256 for i in range(768)]); im.save(os.path.join(edge, 'g89.gif'))
b = bytearray(open(os.path.join(edge, 'g89.gif'), 'rb').read()); b[4] = ord('7')
open(os.path.join(edge, 'g87a.gif'), 'wb').write(bytes(b))

# 앞부분 읽기가 포기해야 하는 것 (bad_ 로 시작)
b = bytearray(open(os.path.join(edge, 'still_portrait.gif'), 'rb').read()); b[6:10] = b'\0\0\0\0'
open(os.path.join(edge, 'bad_zero_screen.gif'), 'wb').write(bytes(b))
b = bytearray(open(os.path.join(edge, 'still_portrait.gif'), 'rb').read()); b[6:8] = struct.pack('<H', 100)
open(os.path.join(edge, 'bad_frame_bigger.gif'), 'wb').write(bytes(b))
open(os.path.join(edge, 'bad_truncated.gif'), 'wb').write(open(os.path.join(edge, 'anim_portrait.gif'), 'rb').read()[:40])
open(os.path.join(edge, 'bad_notgif.gif'), 'wb').write(b'\x89PNG\r\n\x1a\n' + b'0' * 100)

# 손으로 짠 것: 10x10 장면을 큰 화면 안 여러 곳에, 전체 색 표 없이, 확장 블록 여러 개
im = Image.new('P', (10, 10)); im.putpalette([(i * 7) % 256 for i in range(768)])
ImageDraw.Draw(im).rectangle([2, 2, 7, 7], fill=5)
p10 = os.path.join(edge, 'base10.gif'); im.save(p10)
b = open(p10, 'rb').read()
flags = b[10]; gsz = 3 << ((flags & 7) + 1) if flags & 0x80 else 0
gct = b[13:13 + gsz]; rest = b[13 + gsz:]
i = 0
while rest[i] == 0x21:
    j = i + 2
    while rest[j] != 0: j += rest[j] + 1
    i = j + 1
exts = rest[:i]; desc = bytearray(rest[i:i + 10]); data = rest[i + 10:]
def build(sw, sh, left, top, gct_on=True, extra=b''):
    d = bytearray(desc); d[1:5] = struct.pack('<HH', left, top)
    if gct_on:
        return b'GIF89a' + struct.pack('<HH', sw, sh) + bytes([flags, b[11], b[12]]) + gct + extra + exts + bytes(d) + data
    d[9] = 0x80 | (flags & 7)
    return b'GIF89a' + struct.pack('<HH', sw, sh) + bytes([flags & 0x70, b[11], b[12]]) + extra + exts + bytes(d) + gct + data
open(os.path.join(edge, 'v_offset_ok.gif'), 'wb').write(build(64, 120, 54, 110))
open(os.path.join(edge, 'bad_offset_over.gif'), 'wb').write(build(64, 120, 55, 110))
open(os.path.join(edge, 'v_nogct.gif'), 'wb').write(build(10, 10, 0, 0, gct_on=False))
ext = b'\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00' + b'\x21\xfe' + b'\xff' + b'x' * 255 + b'\x10' + b'y' * 16 + b'\x00'
open(os.path.join(edge, 'v_exts.gif'), 'wb').write(build(200, 90, 5, 5, extra=ext))
open(os.path.join(edge, 'v_wide_screen.gif'), 'wb').write(build(1920, 1080, 0, 0))

# 첫 장면만 읽기(6.7.10) 시험용: 장면이 여럿이면서 첫 장면이 까다로운 것
def multi(name, w, h, n, **kw):
    fr = []
    for k in range(n):
        im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([k * 3, k * 2, w // 2 + k * 3, h // 2 + k * 2], fill=(250, 120 + k * 10, 40, 255))
        d.rectangle([w // 3, h // 3, w // 3 + 20 + k * 4, h // 3 + 30], fill=(30, 200, 90, 255))
        fr.append(im)
    p = os.path.join(edge, name)
    fr[0].save(p, save_all=True, append_images=fr[1:], loop=0, duration=70, **kw)
multi('m_transparent_dispose2.gif', 300, 420, 5, disposal=2, transparency=0)
multi('m_interlaced.gif', 260, 400, 4)
def set_interlace(name):   # Pillow 는 interlace 로 안 써서 첫 장면 표시만 켬 (줄 순서가 섞여 보이지만 두 길이 같은지만 봄)
    p = os.path.join(edge, name); g = bytearray(open(p, 'rb').read()); fl = g[10]
    i = 13 + ((3 << ((fl & 7) + 1)) if fl & 0x80 else 0)
    while g[i] == 0x21:
        j = i + 2
        while g[j] != 0: j += g[j] + 1
        i = j + 1
    g[i + 9] |= 0x40; open(p, 'wb').write(bytes(g))
set_interlace('m_interlaced.gif')
multi('m_not_interlaced.gif', 260, 400, 4, interlace=False)
multi('m_optimized_partial.gif', 320, 480, 6, optimize=True)
# 첫 장면이 화면 안 한쪽에 비켜 있고 뒤에 장면이 더 있는 것 (손으로 짬)
frame = exts + bytes(desc) + data[:-1]          # 끝 표시(0x3B) 뺀 첫 장면
d2 = bytearray(desc); d2[1:5] = struct.pack('<HH', 30, 40)
off = bytearray(desc); off[1:5] = struct.pack('<HH', 54, 110)
open(os.path.join(edge, 'm_offset_first.gif'), 'wb').write(
    b'GIF89a' + struct.pack('<HH', 64, 120) + bytes([flags, b[11], b[12]]) + gct
    + exts + bytes(off) + data[:-1] + exts + bytes(d2) + data)
# 장면 둘 사이에 설명 블록이 낀 것, 첫 장면에 자기 색 표가 있는 것
lct = bytearray(desc); lct[9] = 0x80 | (flags & 7)
open(os.path.join(edge, 'm_local_table_first.gif'), 'wb').write(
    b'GIF89a' + struct.pack('<HH', 10, 10) + bytes([flags & 0x70, b[11], b[12]])
    + exts + bytes(lct) + gct + data[:-1] + b'\x21\xfe\x03abc\x00' + exts + bytes(desc) + gct[:0] + data)

# 전체 색 표 없이 장면마다 자기 색 표가 있는 멀쩡한 GIF (첫 장면은 화면 전체) → 지금 규칙으로는 통째로 읽어야 함
full = bytearray(desc); full[5:9] = struct.pack('<HH', 10, 10); full[9] = 0x80 | (flags & 7)
open(os.path.join(edge, 'm_no_global_table.gif'), 'wb').write(
    b'GIF89a' + struct.pack('<HH', 10, 10) + bytes([flags & 0x70, b[11], b[12]])
    + exts + bytes(full) + gct + data[:-1] + exts + bytes(full) + gct + data)

# 큰 GIF: 영상에서 뽑은 것처럼 장면마다 조금씩 다른 그림 (잡티가 있어 잘 안 줄어듦)
random.seed(7)
def video_like(w, h, n, name):
    noise = Image.effect_noise((w, h), 48).convert('RGB')
    fr = []
    for k in range(n):
        im = Image.new('RGB', (w, h))
        d = ImageDraw.Draw(im)
        for y in range(0, h, 8):
            d.rectangle([0, y, w, y + 8], fill=((y + k * 3) % 256, (y // 3 + 90) % 256, (200 - y // 5 + k) % 256))
        cx, cy = w // 2 + int(80 * ((k % 20) - 10) / 10), h // 2
        d.ellipse([cx - 120, cy - 160, cx + 120, cy + 160], fill=(230, 190, 170))
        im = Image.blend(im, noise.rotate(k * 7), 0.22)
        fr.append(im.quantize(colors=200, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    p = os.path.join(big, name)
    fr[0].save(p, save_all=True, append_images=fr[1:], loop=0, duration=66)
    print(name, os.path.getsize(p) // 1024, 'KB')
video_like(640, 1138, 48, 'big_640_48.gif')
video_like(480, 854, 88, 'big_480_88.gif')
video_like(640, 1138, 53, 'big_640_53.gif')
print('done')

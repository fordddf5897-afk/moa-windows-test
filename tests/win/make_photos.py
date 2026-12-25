"""사진 고르기 시험에 쓸 지어낸 사진들 (방주 시험의 것과 같은 도구로): 연사, 흐린 사진, 여행(GPS), NovelAI·Stable Diffusion·ComfyUI 그림.
python tests/win/make_photos.py <만들 폴더>   — picks.mjs 가 방주의 파이썬(Pillow 가 있음)으로 부른다."""
import os
import pathlib
import sys
import time

here = pathlib.Path(__file__).resolve().parents[2] / "Bangju"
sys.path[:0] = [str(here), str(here / "tests")]
from test_120 import _make_library, _save, _scene  # noqa: E402

root = pathlib.Path(sys.argv[1])
_make_library(root)
scene = _scene(77, (1600, 1200))
for i, blur in enumerate((0, 1.5, 4)):
    _save(str(root / "연사 #1 & 봄" / f"B{i}.jpg"), scene, f"2024:06:01 10:00:0{i}", blur=blur, model="Pixel 8")
old = time.time() - 60 * 86400
for d, _ds, fs in os.walk(root):
    for f in fs:
        os.utime(os.path.join(d, f), (old, old))

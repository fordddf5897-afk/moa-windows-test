"""AI로 만든 그림의 정보 읽기 (1.2.0).

인터넷이나 AI 없이, 그림 파일 안에 생성 프로그램이 적어 둔 글만 읽는다.
  - NovelAI(NAI): PNG 글 조각(Title·Description·Software·Source·Comment JSON). 글 조각이 지워졌어도
    NAI는 투명도(알파) 채널의 가장 낮은 비트에 같은 정보를 숨겨 둔다(magic "stealth_pngcomp", gzip JSON).
    읽는 순서는 NovelAI가 공개한 nai_meta.py와 같다: 세로 줄(x)마다 위에서 아래로(y), 8비트씩 높은 비트부터.
  - Stable Diffusion WebUI·Forge: PNG 'parameters' 글, JPEG·WebP는 EXIF UserComment에 같은 글.
    (sd-webui-stealth-pnginfo의 'stealth_pnginfo'·'stealth_pngcomp'도 같은 방법으로 읽는다)
  - ComfyUI: PNG 'prompt'(실행한 노드 JSON)·'workflow'(화면 노드 JSON). 샘플러의 positive·negative를 따라가 글을 찾는다.
  - 그 밖: C2PA(콘텐츠 자격 증명)·IPTC 'trainedAlgorithmicMedia' 표시가 있으면 'AI로 만듦'과 도구 이름만.
화면·캡처·SNS로 주고받으면 이런 정보가 지워진다 → 정보가 없으면 'AI 아님'이 아니라 '모름'.

태그: 쉼표로 나눈 단부루식 태그를 기준으로, 강조 괄호({} [] ())·가중치(1.2::태그::, (태그:1.2))·LoRA(<lora:…>)를
걷어 내고 소문자·밑줄→빈칸으로 맞춘다. 'artist:이름'은 작가 태그. NAI의 그림 속 글 'text: (내용)'은 태그가 아니라 따로.
1.2.1: 'artist:' 없이 쓴 작가도 알아본다(analyze) — ① 다른 그림에서 'artist:'로 쓴 이름(배움) ② 앱에 든 단부루 태그 자료
(작가·캐릭터·작품, 그림 25장 넘는 약 11만 개, bangju/data/danbooru.tsv.gz) ③ 사용자가 직접 고친 목록.
흔한 낱말과 같은 작가 이름(garnet 등)은 앞말 없이는 작가로 안 본다.
"""

from __future__ import annotations

import gzip
import json
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass, field

HEAD_BYTES = 192 * 1024  # PNG C2PA 조각에서 읽는 최대 양


@dataclass
class AiInfo:
    tool: str  # NovelAI | Stable Diffusion | ComfyUI | (그 밖 도구 이름) | AI (도구 모름)
    model: str = ""
    prompt: str = ""
    negative: str = ""
    artists: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)  # 정리한 태그(작가 태그 포함), 프롬프트에 나온 순서
    loras: list[str] = field(default_factory=list)
    seed: str = ""
    steps: str = ""
    sampler: str = ""
    cfg: str = ""
    source: str = ""  # 어디서 읽었나: 'PNG 글' | '숨은 정보' | 'EXIF' | 'C2PA' | 'XMP'
    characters: list[str] = field(default_factory=list)  # NAI 4: 캐릭터별 프롬프트

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict | None) -> "AiInfo | None":
        if not d:
            return None
        try:
            return AiInfo(**d)
        except TypeError:
            return None

    def describe(self) -> str:
        parts = [self.tool]
        if self.model:
            parts.append(self.model)
        return " · ".join(parts)


# ---------- 태그 ----------
QUALITY = {
    "masterpiece", "best quality", "amazing quality", "very aesthetic", "aesthetic", "absurdres", "highres",
    "high resolution", "ultra detailed", "very detailed", "detailed", "high quality", "good quality",
    "normal quality", "newest", "recent", "no text", "location", "very awa", "official art", "4k", "8k", "hd",
    "sharp focus", "incredibly absurdres", "lowres", "score 9", "score 8 up", "score 7 up", "highly detailed",
}
_LORA = re.compile(r"<\s*(lora|lyco|hypernet|embedding)\s*:\s*([^:>]+)[^>]*>", re.I)
_ANGLE = re.compile(r"<[^>]*>")
_NAI_WEIGHT = re.compile(r"-?\d+(?:\.\d+)?::")
_SD_WEIGHT = re.compile(r":\s*-?\d*\.?\d+\s*(?=[)\]}])")
_SPLIT = re.compile(r"[,\n|]+|\bBREAK\b|\bAND\b")
_TEXT_HEAD = re.compile(r"(?i)(?:^|(?<=[,\n|{\[(]))\s*text\s*:\s*")


def split_texts(prompt: str) -> tuple[str, list[str]]:
    """NAI의 그림 속 글 'text: (내용)' / 'Text: 내용'(끝까지 또는 줄 끝까지)을 떼어 낸다 → (나머지, 글 목록)."""
    texts: list[str] = []
    out, pos = [], 0
    while True:
        m = _TEXT_HEAD.search(prompt, pos)
        if not m:
            break
        out.append(prompt[pos:m.start()])
        i = m.end()
        if i < len(prompt) and prompt[i] == "(":
            depth, j = 0, i
            while j < len(prompt):
                ch = prompt[j]
                if ch == "\\":
                    j += 2
                    continue
                depth += ch == "("
                depth -= ch == ")"
                j += 1
                if depth == 0:
                    break
            texts.append(prompt[i + 1:j - 1].strip())
            pos = j
        else:
            nl = prompt.find("\n", i)
            j = len(prompt) if nl < 0 else nl
            texts.append(prompt[i:j].strip().rstrip(","))
            pos = j
        out.append(",")
    out.append(prompt[pos:])
    return "".join(out), [t for t in texts if t]


def split_prompt(prompt: str) -> tuple[list[str], list[str]]:
    """프롬프트 → (태그 목록, LoRA 이름 목록). 같은 태그는 한 번만, 나온 순서대로."""
    if not prompt:
        return [], []
    prompt, _texts = split_texts(prompt)
    loras = [m.group(2).strip() for m in _LORA.finditer(prompt)]
    s = _LORA.sub(",", prompt)
    s = _ANGLE.sub(",", s)
    s = s.replace("\\(", "\x01").replace("\\)", "\x02")
    s = _NAI_WEIGHT.sub(",", s).replace("::", ",")
    s = _SD_WEIGHT.sub("", s)
    s = re.sub(r"[{}\[\]()]", "", s)
    s = s.replace("\x01", "(").replace("\x02", ")")
    out: list[str] = []
    seen = set()
    for raw in _SPLIT.split(s):
        t = re.sub(r"\s+", " ", raw.replace("_", " ")).strip().strip(".").strip().lower()
        if not t or t.replace(".", "").replace("-", "").isdigit():
            continue
        if t.startswith("artist :"):
            t = "artist:" + t[8:].strip()
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out, list(dict.fromkeys(loras))


def artists_of(tags: list[str]) -> list[str]:
    return [t.split(":", 1)[1].strip() for t in tags if t.startswith("artist:") and t.split(":", 1)[1].strip()]


def content_tags(tags: list[str]) -> set[str]:
    """비슷한 프롬프트를 견줄 때 쓰는 태그: 품질·연도·등급 태그는 뺀다."""
    out = set()
    for t in tags:
        if t in QUALITY or t.startswith(("year ", "rating:", "rating ", "score ")):
            continue
        out.add(t)
    return out


# ---------- 읽기 ----------
def _decode_user_comment(raw) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw.replace("\x00", "")
    b = bytes(raw)
    head, body = b[:8], b[8:]
    if head.startswith(b"UNICODE"):
        if len(body) >= 2 and body[0] == 0 and body[1] != 0:
            return body.decode("utf-16-be", "replace").replace("\x00", "")
        if len(body) >= 2 and body[1] == 0 and body[0] != 0:
            return body.decode("utf-16-le", "replace").replace("\x00", "")
        return body.decode("utf-16-be", "replace").replace("\x00", "")
    if head.startswith(b"ASCII") or head == b"\x00" * 8:
        return body.decode("utf-8", "replace").replace("\x00", "")
    return b.decode("utf-8", "replace").replace("\x00", "")


def _texts(im) -> dict[str, str]:
    """PIL이 읽은 글 조각(PNG tEXt·iTXt·zTXt, WebP·JPEG의 일부)과 EXIF 설명."""
    out: dict[str, str] = {}
    for k, v in (getattr(im, "info", None) or {}).items():
        if isinstance(v, str) and isinstance(k, str):
            out[k] = v
        elif isinstance(v, bytes) and k in ("xmp", "XML:com.adobe.xmp", "parameters", "prompt", "workflow"):
            out[k] = v.decode("utf-8", "replace")
    try:
        exif = im.getexif()
    except Exception:  # noqa: BLE001
        exif = None
    if exif:
        try:
            sub = exif.get_ifd(0x8769)
            uc = _decode_user_comment(sub.get(0x9286))
            if uc.strip():
                out.setdefault("UserComment", uc)
        except Exception:  # noqa: BLE001
            pass
        desc = exif.get(0x010E)
        if isinstance(desc, str) and desc.strip():
            out.setdefault("ImageDescription", desc.replace("\x00", ""))
        soft = exif.get(0x0131)
        if isinstance(soft, str) and soft.strip():
            out.setdefault("ExifSoftware", soft.replace("\x00", ""))
    return out


def _lsb_bytes(alpha_col_major: bytes, start: int, n: int) -> bytes:
    """세로 줄 순서로 늘어놓은 알파 값에서 start번째 바이트부터 n바이트 (8비트씩, 높은 비트부터)."""
    out = bytearray()
    a = alpha_col_major
    base = start * 8
    for i in range(n):
        j = base + i * 8
        if j + 8 > len(a):
            break
        out.append(((a[j] & 1) << 7) | ((a[j + 1] & 1) << 6) | ((a[j + 2] & 1) << 5) | ((a[j + 3] & 1) << 4)
                   | ((a[j + 4] & 1) << 3) | ((a[j + 5] & 1) << 2) | ((a[j + 6] & 1) << 1) | (a[j + 7] & 1))
    return bytes(out)


def read_stealth(im) -> dict | str | None:
    """알파 채널에 숨긴 정보(NAI 'stealth_pngcomp', WebUI 확장 'stealth_pnginfo'). 없으면 None."""
    from PIL import Image

    if "A" not in im.getbands():
        return None
    w, h = im.size
    if w * h < 400:
        return None
    try:
        alpha = im.getchannel("A")
    except Exception:  # noqa: BLE001
        return None

    def cols(k: int) -> bytes:  # 앞 k개 세로 줄을 위에서 아래로 이어 붙인 값
        k = max(1, min(w, k))
        return alpha.crop((0, 0, k, h)).transpose(Image.Transpose.TRANSPOSE).tobytes()

    head = cols(-(-(19 * 8) // h))
    magic = _lsb_bytes(head, 0, 15)
    if magic not in (b"stealth_pngcomp", b"stealth_pnginfo"):
        return None
    nbits = int.from_bytes(_lsb_bytes(head, 15, 4), "big")
    nbytes = nbits // 8
    if nbytes <= 0 or nbytes > w * h // 8:
        return None
    data = _lsb_bytes(cols(-(-((19 + nbytes) * 8) // h)), 19, nbytes)
    if len(data) < nbytes:
        return None
    try:
        if magic == b"stealth_pngcomp":
            data = gzip.decompress(data)
        text = data.decode("utf-8", "replace")
    except (OSError, EOFError, ValueError):
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else text
    except ValueError:
        return text


def _clean_model(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"\s+[0-9A-Fa-f]{8}$", "", s)  # NAI 'Source' 끝의 모델 해시
    return s


def _parse_nai(texts: dict, source: str) -> AiInfo:
    comment = texts.get("Comment")
    c: dict = {}
    if isinstance(comment, dict):
        c = comment
    elif isinstance(comment, str):
        try:
            c = json.loads(comment)
        except ValueError:
            c = {}
    prompt = c.get("prompt") or texts.get("Description") or ""
    chars: list[str] = []

    def newest(kind: str) -> dict:  # v4_prompt, (V5라면) v5_prompt … 가운데 가장 새 것
        keys = [k for k in c if re.fullmatch(rf"v(\d+)_{kind}", str(k))]
        keys.sort(key=lambda k: int(re.match(r"v(\d+)", k).group(1)))
        return c.get(keys[-1]) or {} if keys else {}

    v4 = newest("prompt")
    cap = v4.get("caption") if isinstance(v4, dict) else None
    if isinstance(cap, dict):
        base = cap.get("base_caption") or ""
        if base:
            prompt = base
        for ch in cap.get("char_captions") or []:
            if isinstance(ch, dict) and ch.get("char_caption"):
                chars.append(str(ch["char_caption"]))
    neg = c.get("uc") or ""
    v4n = newest("negative_prompt")
    ncap = v4n.get("caption") if isinstance(v4n, dict) else None
    if isinstance(ncap, dict) and ncap.get("base_caption"):
        neg = ncap["base_caption"]
    info = AiInfo("NovelAI", _clean_model(texts.get("Source", "")), str(prompt), str(neg), source=source,
                  characters=chars)
    info.seed = str(c.get("seed", "")) if c.get("seed") is not None else ""
    info.steps = str(c.get("steps", "")) if c.get("steps") is not None else ""
    info.sampler = str(c.get("sampler", "") or "")
    info.cfg = str(c.get("scale", "")) if c.get("scale") is not None else ""
    tags, _ = split_prompt(", ".join([info.prompt] + chars))
    info.tags, info.artists = tags, artists_of(tags)
    return info


_KV = re.compile(r'\s*([A-Za-z][\w /\-]*?):\s*("(?:\\.|[^"\\])*"|[^,]*)(?:,|$)')


def parse_parameters(text: str, source: str) -> AiInfo | None:
    """Stable Diffusion WebUI의 'parameters' 글."""
    lines = text.strip().splitlines()
    if not lines:
        return None
    settings_i = None
    for i in range(len(lines) - 1, -1, -1):
        if re.match(r"\s*Steps:\s*\d+", lines[i]):
            settings_i = i
            break
    if settings_i is None:
        return None
    body = lines[:settings_i]
    prompt_lines, neg_lines, in_neg = [], [], False
    for ln in body:
        if ln.startswith("Negative prompt:"):
            in_neg = True
            neg_lines.append(ln[len("Negative prompt:"):].strip())
        elif in_neg:
            neg_lines.append(ln)
        else:
            prompt_lines.append(ln)
    kv = {}
    for m in _KV.finditer(lines[settings_i]):
        kv[m.group(1).strip()] = m.group(2).strip().strip('"')
    tool = "Stable Diffusion"
    ver = kv.get("Version", "")
    if ver.startswith("f") or "forge" in ver.lower():
        tool = "Stable Diffusion (Forge)"
    info = AiInfo(tool, kv.get("Model", ""), "\n".join(prompt_lines).strip(), "\n".join(neg_lines).strip(),
                  source=source)
    info.seed, info.steps, info.sampler, info.cfg = kv.get("Seed", ""), kv.get("Steps", ""), \
        kv.get("Sampler", ""), kv.get("CFG scale", "")
    tags, loras = split_prompt(info.prompt)
    lh = kv.get("Lora hashes", "")
    for part in lh.split(","):
        name = part.split(":")[0].strip()
        if name and name not in loras:
            loras.append(name)
    info.tags, info.loras, info.artists = tags, loras, artists_of(tags)
    return info


# ---------- ComfyUI ----------
_SAMPLERS = ("KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced", "KSampler (Efficient)",
             "KSampler Adv. (Efficient)", "FaceDetailer", "UltimateSDUpscale")
_TEXT_KEYS = ("text", "text_g", "text_l", "prompt", "string", "value", "positive", "Text", "STRING")


def _comfy_text(graph: dict, ref, depth: int = 0) -> list[str]:
    """노드 연결 [노드 id, 출력 번호] 또는 노드 id를 따라가 글을 모은다."""
    if depth > 12:
        return []
    nid = ref[0] if isinstance(ref, list) and ref else ref
    node = graph.get(str(nid))
    if not isinstance(node, dict):
        return []
    inputs = node.get("inputs") or {}
    out: list[str] = []
    for k in _TEXT_KEYS:
        v = inputs.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v)
        elif isinstance(v, list) and len(v) == 2 and isinstance(v[1], int):
            out += _comfy_text(graph, v, depth + 1)
    if out:
        return out
    for k, v in inputs.items():  # 조건 합치기(ConditioningCombine 등): 연결된 조건을 따라간다
        if isinstance(v, list) and len(v) == 2 and isinstance(v[1], int) and \
                ("cond" in k.lower() or k.lower() in ("positive", "conditioning_1", "conditioning_2")):
            out += _comfy_text(graph, v, depth + 1)
    return out


def parse_comfy(texts: dict, source: str) -> AiInfo | None:
    graph = None
    try:
        g = json.loads(texts.get("prompt", "") or "null")
        if isinstance(g, dict) and any(isinstance(v, dict) and "class_type" in v for v in g.values()):
            graph = g
    except ValueError:
        pass
    info = AiInfo("ComfyUI", source=source)
    if graph:
        pos: list[str] = []
        neg: list[str] = []
        for node in graph.values():
            if not isinstance(node, dict):
                continue
            ct = str(node.get("class_type", ""))
            inputs = node.get("inputs") or {}
            if ct in _SAMPLERS or ct.startswith("KSampler"):
                if not pos and "positive" in inputs:
                    pos = _comfy_text(graph, inputs["positive"])
                if not neg and "negative" in inputs:
                    neg = _comfy_text(graph, inputs["negative"])
                for k in ("seed", "noise_seed"):
                    if not info.seed and isinstance(inputs.get(k), (int, str)):
                        info.seed = str(inputs[k])
                if not info.steps and isinstance(inputs.get("steps"), (int, str)):
                    info.steps = str(inputs["steps"])
                if not info.sampler and isinstance(inputs.get("sampler_name"), str):
                    info.sampler = inputs["sampler_name"]
                if not info.cfg and isinstance(inputs.get("cfg"), (int, float, str)):
                    info.cfg = str(inputs["cfg"])
            for k in ("ckpt_name", "unet_name", "model_name"):
                if not info.model and isinstance(inputs.get(k), str) and "loader" in ct.lower():
                    info.model = os.path.splitext(os.path.basename(inputs[k].replace("\\", "/")))[0]
            if "lora" in ct.lower() and isinstance(inputs.get("lora_name"), str):
                info.loras.append(os.path.splitext(os.path.basename(inputs["lora_name"].replace("\\", "/")))[0])
        if not pos:  # 샘플러를 못 찾으면 글 넣는 노드 중 가장 긴 글
            cands = [n.get("inputs", {}).get("text") for n in graph.values()
                     if isinstance(n, dict) and "CLIPTextEncode" in str(n.get("class_type", ""))]
            cands = [c for c in cands if isinstance(c, str) and c.strip()]
            if cands:
                pos = [max(cands, key=len)]
        info.prompt = "\n".join(dict.fromkeys(p.strip() for p in pos if p.strip()))
        info.negative = "\n".join(dict.fromkeys(p.strip() for p in neg if p.strip()))
    else:
        try:
            wf = json.loads(texts.get("workflow", "") or "null")
        except ValueError:
            wf = None
        if not isinstance(wf, dict) or not isinstance(wf.get("nodes"), list):
            return None
        cands = []
        for n in wf["nodes"]:
            if not isinstance(n, dict):
                continue
            t = str(n.get("type", ""))
            wv = n.get("widgets_values")
            if "CLIPTextEncode" in t and isinstance(wv, list) and wv and isinstance(wv[0], str):
                cands.append(wv[0])
            if "Checkpoint" in t and isinstance(wv, list) and wv and isinstance(wv[0], str) and not info.model:
                info.model = os.path.splitext(os.path.basename(wv[0].replace("\\", "/")))[0]
        if cands:
            info.prompt = max(cands, key=len)
    info.loras = list(dict.fromkeys(info.loras))
    tags, loras = split_prompt(info.prompt)
    info.tags, info.artists = tags, artists_of(tags)
    info.loras = list(dict.fromkeys(info.loras + loras))
    return info if (info.prompt or info.model) else None


# ---------- 그 밖 (C2PA·IPTC) ----------
_KNOWN = (
    (b"ChatGPT", "ChatGPT"), (b"DALL", "DALL-E"), (b"OpenAI", "OpenAI"), (b"Adobe Firefly", "Adobe Firefly"),
    (b"Firefly", "Adobe Firefly"), (b"Microsoft Designer", "Microsoft Designer"), (b"Bing Image Creator", "Bing"),
    (b"Midjourney", "Midjourney"), (b"Gemini", "Gemini"), (b"Imagen", "Imagen"), (b"Google", "Google"),
    (b"Meta AI", "Meta AI"), (b"Stable Diffusion", "Stable Diffusion"), (b"NovelAI", "NovelAI"),
)


def _png_c2pa(path: str) -> bytes:
    """PNG의 C2PA 조각(caBX) 앞부분. 그림 데이터(IDAT) 앞까지 조각 머리만 훑어서 가볍다."""
    import struct

    try:
        with open(path, "rb") as f:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                return b""
            for _ in range(64):
                head = f.read(8)
                if len(head) < 8:
                    return b""
                n, kind = struct.unpack(">I4s", head)
                if kind == b"caBX":
                    return f.read(min(n, HEAD_BYTES))
                if kind in (b"IDAT", b"IEND"):
                    return b""
                f.seek(n + 4, 1)
    except OSError:
        return b""
    return b""


def _generic(path: str, texts: dict, im=None) -> AiInfo | None:
    """C2PA(콘텐츠 자격 증명)·XMP 'AI로 만듦' 표시. 파일을 통째로 읽지 않는다:
    JPEG는 PIL이 이미 읽은 APP 조각, PNG는 조각 머리만 훑고, 그 밖은 XMP 글만 본다."""
    xmp = (texts.get("xmp") or texts.get("XML:com.adobe.xmp") or "").encode("utf-8", "replace")
    c2pa = b""
    for marker, data in (getattr(im, "applist", None) or []):
        if marker == "APP11" and (b"jumb" in data or b"c2pa" in data):
            c2pa += data
        elif marker == "APP1" and b"http://ns.adobe.com/xap/1.0/" in data[:40]:
            xmp += data
    if not c2pa and path.lower().endswith(".png"):
        c2pa = _png_c2pa(path)
    blob = c2pa + xmp
    marked = b"trainedAlgorithmicMedia" in blob or b"compositeWithTrainedAlgorithmicMedia" in blob
    soft = texts.get("ExifSoftware", "") + " " + texts.get("Software", "")
    if not marked and not (c2pa and any(k in blob for k, _n in _KNOWN)) and \
            not any(n.lower() in soft.lower() for _k, n in _KNOWN):
        return None
    name = next((n for k, n in _KNOWN if k in blob), "")
    if not name:
        name = next((n for _k, n in _KNOWN if n.lower() in soft.lower()), "")
    return AiInfo(name or "AI", source="C2PA" if c2pa else ("XMP" if marked else "EXIF"))


def read_ai(im, path: str = "", with_pixels: bool = True) -> AiInfo | None:
    """열린 그림(PIL)에서 AI 정보. 없으면 None. with_pixels=False면 알파에 숨긴 정보는 안 본다."""
    texts = _texts(im)
    src = "EXIF" if "UserComment" in texts and "parameters" not in texts else "PNG 글"
    if texts.get("Software", "").startswith("NovelAI") or "NovelAI" in texts.get("Source", "") or \
            ("Comment" in texts and ('"uc"' in texts["Comment"] or "v4_prompt" in texts["Comment"])):
        return _parse_nai(texts, "PNG 글")
    params = texts.get("parameters") or (texts.get("UserComment") if "Steps:" in texts.get("UserComment", "") else "")
    if params:
        got = parse_parameters(params, src)
        if got:
            return got
    if "prompt" in texts or "workflow" in texts:
        got = parse_comfy(texts, "PNG 글")
        if got:
            return got
    if with_pixels:
        st = read_stealth(im)
        if isinstance(st, dict):
            if st.get("Software", "").startswith("NovelAI") or "Comment" in st:
                return _parse_nai(st, "숨은 정보")
            if "parameters" in st:
                got = parse_parameters(str(st["parameters"]), "숨은 정보")
                if got:
                    return got
        elif isinstance(st, str) and "Steps:" in st:
            got = parse_parameters(st, "숨은 정보")
            if got:
                return got
    return _generic(path, texts, im)


def read_file(path: str) -> AiInfo | None:
    from PIL import Image

    from bangju.core import winfs

    try:
        with Image.open(winfs.long_path(path)) as im:
            return read_ai(im, winfs.long_path(path))
    except Exception:  # noqa: BLE001
        return None


# ---------- 작가·캐릭터·작품 알아보기 (1.2.1) ----------
class TagDB:
    """단부루 태그 자료 (작가 a · 작품 s · 캐릭터 c). 처음 쓸 때 한 번 읽는다(약 0.3초)."""

    _inst: "TagDB | None" = None

    def __init__(self):
        from bangju.paths import data_file

        self.kind: dict[str, str] = {}
        self.ambiguous: set[str] = set()
        self.alias: dict[str, str] = {}
        try:
            raw = gzip.decompress(data_file("danbooru.tsv.gz").read_bytes()).decode("utf-8")
        except OSError:
            return
        for line in raw.splitlines():
            if not line or line.startswith("#"):
                continue
            name, _, k = line.partition("\t")
            if k.startswith("="):
                self.alias[name] = k[1:]
            elif k:
                self.kind[name] = k[0]
                if k.endswith("?"):
                    self.ambiguous.add(name)

    @classmethod
    def get(cls) -> "TagDB":
        if cls._inst is None:
            cls._inst = TagDB()
        return cls._inst

    def canonical(self, tag: str) -> str:
        return self.alias.get(tag, tag)

    def lookup(self, tag: str) -> tuple[str, str, bool] | None:
        """(종류 a·s·c, 본 이름, 헷갈리는 이름인지). 없으면 None."""
        n = self.canonical(tag)
        k = self.kind.get(n)
        return (k, n, n in self.ambiguous) if k else None


@dataclass
class Tagged:
    tags: list[str]  # 태그 (그림 속 글은 뺌)
    artists: list[str]
    artist_src: dict  # 이름 → 'artist:' | 'by' | '단부루' | '배움' | '직접'
    characters: list[str]
    series: list[str]
    loras: list[str]
    texts: list[str]  # 그림 속 글 (text: …)


_BY = ("by ", "in the style of ", "style of ")


def prefixed_artists(info: AiInfo) -> list[str]:
    """'artist:'로 쓴 작가 이름 (배움 목록을 만들 때)."""
    db = TagDB.get()
    tags, _ = split_prompt(", ".join([info.prompt] + list(info.characters)))
    return [db.canonical(a) for a in artists_of(tags)]


def analyze(info: AiInfo, learned=frozenset(), add=frozenset(), remove=frozenset()) -> Tagged:
    """프롬프트에서 작가·캐릭터·작품·LoRA·그림 속 글. learned: 다른 그림에서 'artist:'로 쓴 이름,
    add·remove: 사용자가 직접 작가로 넣은/뺀 이름."""
    db = TagDB.get()
    full = ", ".join([info.prompt] + list(info.characters))
    _rest, texts = split_texts(full)
    tags, loras = split_prompt(full)
    artists: list[str] = []
    src: dict[str, str] = {}
    chars: list[str] = []
    series: list[str] = []

    def put(name: str, how: str):
        if name and name not in src and name not in remove:
            src[name] = how
            artists.append(name)

    for t in tags:
        if t.startswith("artist:"):
            put(db.canonical(t[7:].strip()), "artist:")
            continue
        low = next((t[len(b):].strip() for b in _BY if t.startswith(b)), None)
        if low:
            n = db.canonical(low)
            hit = db.lookup(low)
            if n in add or n in learned or (hit and hit[0] == "a"):
                put(n, "by")
                continue
        n = db.canonical(t)
        if n in remove:
            continue
        if n in add:
            put(n, "직접")
            continue
        if n in learned:
            put(n, "배움")
            continue
        hit = db.lookup(t)
        if not hit:
            continue
        kind, name, amb = hit
        if kind == "a" and not amb:
            put(name, "단부루")
        elif kind == "c" and name not in chars:
            chars.append(name)
        elif kind == "s" and name not in series:
            series.append(name)
    loras = list(dict.fromkeys(list(info.loras) + loras))
    return Tagged(tags, artists, src, chars, series, loras, texts)


# ---------- 묶기 ----------
def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass
class AiGroup:
    key: frozenset  # 기준(대표) 태그 묶음
    members: list[int]  # 넣은 목록의 번호
    title: str = ""


def cluster(sets: list[frozenset], threshold: float, index_rare: int = 0) -> list[AiGroup]:
    """비슷한 태그 묶음끼리. 가장 흔한 조합부터 대표가 되고, 나머지는 유사도(자카드)가 threshold 이상인
    가장 닮은 대표에 붙는다(줄줄이 이어 붙지 않게 대표와만 견준다). 빈 묶음은 빠진다.
    index_rare: 0이면 모든 태그로 후보 대표를 찾고, N이면 드문 태그 N개로만(프롬프트처럼 태그가 많을 때 빠르게)."""
    exact: dict[frozenset, list[int]] = {}
    for i, s in enumerate(sets):
        if s:
            exact.setdefault(s, []).append(i)
    df = Counter(t for s in exact for t in s)
    order = sorted(exact, key=lambda s: (-len(exact[s]), -len(s), sorted(s)))
    leaders: list[AiGroup] = []
    index: dict[str, list[int]] = {}
    for s in order:
        keys = sorted(s, key=lambda t: (df[t], t))
        if index_rare:
            keys = keys[:index_rare]
        cand = {gi for t in keys for gi in index.get(t, ())}
        best, best_sim = None, threshold - 1e-9
        for gi in cand:
            sim = jaccard(s, leaders[gi].key)
            if sim > best_sim:
                best, best_sim = gi, sim
        if best is None:
            gi = len(leaders)
            leaders.append(AiGroup(s, list(exact[s])))
            for t in s:
                index.setdefault(t, []).append(gi)
        else:
            leaders[best].members.extend(exact[s])
    return leaders


def group_title(sets: list[frozenset], members: list[int], n: int = 5, global_df: Counter | None = None) -> list[str]:
    """묶음 이름에 쓸 태그: 묶음 안에 많이 나오고 전체에서는 드문 것부터."""
    cnt = Counter(t for i in members for t in sets[i])
    total = max(1, len(sets))

    def score(t):
        g = (global_df or {}).get(t, cnt[t])
        return cnt[t] / len(members) - 0.5 * g / total

    return [t for t, _c in sorted(cnt.items(), key=lambda kv: (-score(kv[0]), kv[0]))[:n]]

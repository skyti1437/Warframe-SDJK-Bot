"""字体选择、双字重、覆盖校验和字形缓存。未安装 Pillow 时允许纯文本运行。"""

from __future__ import annotations
from typing import Optional

import io
import json
import os
import struct
import threading
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from . import i18n
from .card_document import _POL_MARK_RE, _SEG_MARK_RE, _TENT_SPLIT_RE

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = ImageDraw = ImageFont = None  # type: ignore[assignment]


FONT_DIR = Path(__file__).resolve().parent / "data" / "fonts"  # core/data/fonts


# 超采样倍率（抗锯齿）。3 倍画布 3360 宽再缩到 1120，像素操作量是 2 倍方案的
# 2.25 倍 —— 测试宿主只有 **2 核**，且常与其它插件（分词 / LLM 调用）抢 CPU，
# 实测单张渲染会被拖到 30 s+（2026-09-17）。降到 2 倍，
# 像素量降 56%，仍是「先放大再缩」的抗锯齿路径（振铃远比 1 倍方案轻）。
SS = 2


# 字形覆盖探测（2026-10-16：原先 _probe 只认 Noto/雅黑/苹方/文泉驿的族名，用户导入的
# 霞鹜文楷、思源宋体等一律选不中）。改为「这些字都有字形」才算能用：
FONT_PROBE_HANZI = "国的一是战甲紫卡遗物仲裁蹲赏金"  # 必须全有（卡片正文最常见的字）
FONT_PROBE_SYMBOLS = "◆※·★▲▼▣"  # 卡片符号；缺了只提示（会显示成方块），不拒用
_NOTDEF_PROBE = "\U0010fffd"  # 私用区末位：任何字体都不会有 ⇒ 拿它画出来的就是 .notdef


def _glyph_missing(font, ch: str, notdef) -> bool:
    """该字符是否缺字形：画出来是空的，或与 .notdef 位图完全一样。"""
    try:
        m = font.getmask(ch)
    except Exception:  # noqa: BLE001
        return True
    if not m.getbbox():
        return True
    return notdef is not None and m.size == notdef[0] and bytes(m) == notdef[1]


def font_face_coverage(font) -> dict:
    """单个字体面的覆盖情况：{hanzi_missing, symbol_missing, ok}。"""
    try:
        nd = font.getmask(_NOTDEF_PROBE)
        notdef = (nd.size, bytes(nd)) if nd.getbbox() else None
    except Exception:  # noqa: BLE001
        notdef = None
    hz = [c for c in FONT_PROBE_HANZI if _glyph_missing(font, c, notdef)]
    sy = [c for c in FONT_PROBE_SYMBOLS if _glyph_missing(font, c, notdef)]
    return {"hanzi_missing": hz, "symbol_missing": sy, "ok": not hz}


_PREFERRED_FACE = ("Noto Sans CJK SC", "YaHei", "PingFang", "WenQuanYi")


def pick_cjk_face(path) -> Optional[dict]:
    """在字体文件（ttc 多面）里挑能用的中文面：已知简中族名优先，否则取第一个覆盖达标的面。

    返回 {index, name, coverage} 或 None（没有可用面 / 打不开）。
    """
    if ImageFont is None:
        return None
    first_ok = None
    for idx in range(12):
        try:
            f = ImageFont.truetype(str(path), 24, index=idx)
        except Exception:  # noqa: BLE001
            break
        try:
            name = " ".join(x for x in f.getname() if x)
        except Exception:  # noqa: BLE001
            name = ""
        preferred = any(k in name for k in _PREFERRED_FACE) and "Mono" not in name
        if preferred or first_ok is None:
            cov = font_face_coverage(f)
            if cov["ok"]:
                if preferred:
                    return {"index": idx, "name": name, "coverage": cov}
                first_ok = {"index": idx, "name": name, "coverage": cov}
    return first_ok


def _face_weight(stream, index: int) -> int:
    """读所选 SFNT 面的 OS/2 字重。TTC 的表偏移从整个文件的起点计算。"""
    try:
        stream.seek(0)
        signature = stream.read(4)
        offset = 0
        if signature == b"ttcf":
            stream.seek(8)
            count = struct.unpack(">I", stream.read(4))[0]
            if index >= count:
                return 0
            stream.seek(12 + 4 * index)
            offset = struct.unpack(">I", stream.read(4))[0]
        elif index or signature not in (b"OTTO", b"\0\1\0\0", b"true"):
            return 0
        stream.seek(offset + 4)
        tables = struct.unpack(">H", stream.read(2))[0]
        stream.seek(offset + 12)
        for _ in range(min(tables, 256)):
            tag, _, position, length = struct.unpack(">4sIII", stream.read(16))
            if tag == b"OS/2" and length >= 6:
                stream.seek(position + 4)
                return struct.unpack(">H", stream.read(2))[0]
    except (OSError, struct.error, ValueError):
        return 0
    return 0


class _ReadOnlyFace:
    """为同一代的各字号提供同一份不可改写的字库，不重新打开可替换的资源包路径。"""

    def __init__(self, raw: bytes):
        import fcntl

        flags = os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING | getattr(os, "MFD_NOEXEC_SEAL", 0)
        fd = os.memfd_create("card-font", flags)
        self.close = weakref.finalize(self, os.close, fd)
        try:
            if os.write(fd, raw) != len(raw):
                raise OSError("short font write")
            os.lseek(fd, 0, os.SEEK_SET)
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SEAL
            fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
            self.path = str(Path("/proc/self/fd") / str(fd))
            if not os.path.samestat(os.fstat(fd), os.stat(self.path)):
                raise OSError("font descriptor unavailable")
        except BaseException:
            self.close()
            raise

    def open(self, raw, size, index):
        # 直开指定面，禁止按文件名搜索系统字体。变体和字形审计沿用字节快照。
        font = ImageFont.FreeTypeFont(self.path, size, index=index)
        font.path = io.BytesIO(raw)
        font.font_bytes = raw
        return font


class _FontSizeCache(OrderedDict):
    """每代字体共用有限个 FreeType 字号实例，同一字体面与字号只打开一次。"""

    LIMIT = 24

    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()
        self._faces: dict[bytes, _ReadOnlyFace] = {}
        self._share = hasattr(os, "memfd_create")

    def _open(self, path, raw, index, size):
        if raw is None:
            return ImageFont.truetype(path, size, index=index)
        # 仅限资源包已校验的大字库。两个字重各一份，跟随本代缓存释放。
        if self._share and isinstance(raw, bytes) and len(raw) >= 1024 * 1024:
            try:
                face = self._faces.get(raw)
                if face is None and len(self._faces) < 2:
                    face = self._faces[raw] = _ReadOnlyFace(raw)
                if face is not None:
                    return face.open(raw, size, index)
            except (AttributeError, ImportError, NotImplementedError, OSError):
                # 部分容器禁用匿名文件、封印或 /proc。降级一次，不对每个字号重试。
                self._share = False
                self._faces.clear()
        return ImageFont.truetype(io.BytesIO(raw), size, index=index)

    def load(self, key, owner, path, raw, index, size):
        with self.lock:
            if key in self:
                self.move_to_end(key)
                return self[key]
            font = self._open(path, raw, index, size * SS)
            font._wf_fonts = weakref.ref(owner)
            self[key] = font
            if len(self) > self.LIMIT:
                self.popitem(last=False)
            return font


class _Fonts:
    """依次填补用户、已核验增强包、系统简中双档与随包 Regular。"""

    PACKED = [FONT_DIR / "NotoSansCJKsc-Subset-Regular.otf"]
    SHIPPED_FONTS = frozenset(p.name for p in PACKED)
    LEGACY_DISTRIBUTED_FONTS = SHIPPED_FONTS | {"NotoSansCJKsc-Subset-Bold.otf"}
    SYSTEM = [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf"),
        Path("/usr/local/share/fonts/NotoSansCJK-Regular.ttc"),
        Path("/usr/local/share/fonts/NotoSansCJK-Bold.ttc"),
        Path("/Library/Fonts/NotoSansCJK-Regular.ttc"),
        Path("/Library/Fonts/NotoSansCJK-Bold.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
    ]
    CANDIDATES = PACKED + SYSTEM
    ENHANCED = "fonts-sc-enhanced"
    _FONT_SUFFIXES = (".ttc", ".ttf", ".otf")

    def __init__(
        self,
        user_dirs: Optional[list[Path]] = None,
        prefer_regular: Optional[Path] = None,
        prefer_bold: Optional[Path] = None,
        *,
        enhanced=None,
        system=True,
    ):
        self.regular = self.bold = None
        self._sc_index = 0
        self._idx = {}
        self._slots = {}
        self._cache = _FontSizeCache()
        self.enhanced = enhanced
        for path, slot in ((prefer_regular, "regular"), (prefer_bold, "bold")):
            face = pick_cjk_face(path) if path and path.is_file() else None
            if face:
                self._set(slot, path, face["index"], "user")
        for path in self._user_fonts(user_dirs or []):
            face = pick_cjk_face(path)
            if face:
                font = ImageFont.truetype(str(path), 24, index=face["index"])
                slot = "bold" if "bold" in font.getname()[1].casefold() else "regular"
                self._set(slot, path, face["index"], "user")
        if enhanced:
            version, faces = enhanced
            for slot, (name, raw) in faces.items():
                self._set(slot, Path(name), 0, "enhanced", version, raw)
        if system and len(self._slots) < 2:
            for slot, (path, index) in self._system_pair().items():
                self._set(slot, path, index, "system")
        self.has_pair = len(self._slots) == 2
        for path in self.PACKED:
            if self.has_pair:
                break
            if not path.is_file():
                continue
            face = pick_cjk_face(path)
            if face:
                for slot in ("regular", "bold"):
                    self._set(slot, path, face["index"], "subset")
                break
        for slot, other in (("regular", "bold"), ("bold", "regular")):
            if slot not in self._slots and other in self._slots:
                self._set(slot, *self._slots[other])

    def _set(self, slot, path, index, source, version="", raw=None):
        if slot not in self._slots:
            self._slots[slot] = path, index, source, version, raw
            self._idx[str(path)] = index
            setattr(self, slot, path)

    @classmethod
    def _system_pair(cls):
        families = {}
        for path in cls.SYSTEM:
            if not path.is_file() or not pick_cjk_face(path):
                continue
            for index in range(24):
                try:
                    font = ImageFont.truetype(str(path), 24, index=index)
                except OSError:
                    break
                family, style = font.getname()
                identity = family.casefold()
                if identity not in {
                    "noto sans cjk sc",
                    "noto sans sc",
                    "source han sans sc",
                    "pingfang sc",
                    "microsoft yahei",
                    "微软雅黑",
                }:
                    continue
                slot = {"regular": "regular", "normal": "regular", "bold": "bold"}.get(
                    style.casefold()
                )
                if not slot or not font_face_coverage(font)["ok"]:
                    continue
                try:
                    with path.open("rb") as file:
                        weight = _face_weight(file, index)
                except OSError:
                    continue
                if weight == (700 if slot == "bold" else 400):
                    pair = families.setdefault(identity, {})
                    pair.setdefault(slot, (path, index))
                    if len(pair) == 2:
                        return pair
        return {}

    @staticmethod
    def decode_enhanced(snapshot):
        faces = {}
        profile_name = "font-profile.txt"
        profile = {
            "family": "Noto Sans CJK SC",
            "regular": "NotoSansCJKsc-Regular.otf",
            "bold": "NotoSansCJKsc-Bold.otf",
        }
        optional = set()
        if profile_name in snapshot.members:
            profile = json.loads(snapshot.read_bytes(profile_name))
            optional.add(profile_name)
            if (
                not isinstance(profile, dict)
                or set(profile) != {"family", "regular", "bold"}
                or not all(isinstance(value, str) and value for value in profile.values())
                or profile["regular"] == profile["bold"]
            ):
                raise ValueError("font profile")
        if set(snapshot.members) != {"OFL.txt", profile["regular"], profile["bold"], *optional}:
            raise ValueError("增强字体成员不完整")
        for slot, style, weight in (("regular", "Regular", 400), ("bold", "Bold", 700)):
            name = profile[slot]
            raw = snapshot.read_bytes(name)
            try:
                font = ImageFont.truetype(io.BytesIO(raw), 24)
                valid = (
                    font.getname() == (profile["family"], style)
                    and _face_weight(io.BytesIO(raw), 0) == weight
                    and font_face_coverage(font)["ok"]
                )
            except OSError:
                valid = False
            if not valid:
                raise ValueError("增强资产字体面不符合简中双档规格")
            faces[slot] = name, raw
        return snapshot.version, faces

    def slot_info(self, slot):
        if slot not in self._slots:
            return {}
        path, index, origin, version, raw = self._slots[slot]
        font = self.get(slot, 24)
        family, style = font.getname() if font else ("", "")
        return {
            "file": path.name,
            "index": index,
            "origin": origin,
            "version": version,
            "family": family,
            "style": style,
            "weight": {"regular": 400, "normal": 400, "bold": 700}.get(style.casefold()),
            "size_mb": round(len(raw) / 1048576, 1) if raw else 0,
        }

    @classmethod
    def _user_fonts(cls, entries: list[Path]) -> list[Path]:
        """展开用户字体入口：文件直接用；目录按名排序取全部字体文件。"""
        out: list[Path] = []
        for e in entries:
            try:
                p = Path(e)
                if p.is_file() and p.suffix.lower() in cls._FONT_SUFFIXES:
                    out.append(p)
                elif p.is_dir():
                    out.extend(
                        sorted(
                            q
                            for q in p.iterdir()
                            if q.is_file() and q.suffix.lower() in cls._FONT_SUFFIXES
                        )
                    )
            except OSError:
                continue
        return out

    def _probe(self, path: Path) -> bool:
        """选到含简体中文的字体面并记下下标；已知简中族名优先，其次按字形覆盖判断（见 pick_cjk_face）。"""
        try:
            face = pick_cjk_face(path)
        except Exception:  # noqa: BLE001
            return False
        if face is None:
            return False
        self._idx[str(path)] = face["index"]
        self._sc_index = face["index"]
        return True

    def get(self, which: str, size: int):
        face = self._slots.get(which)
        if face is None:
            return None
        path, index, source, version, raw = face
        key = (source, version, str(path), index, size)
        try:
            return self._cache.load(key, self, str(path), raw or None, index, size)
        except (OSError, ValueError):
            return None


def _tc_cmap(raw):
    """读取固定 OTF 的 Unicode format 12 映射，排除 glyph 0。"""
    (count,) = struct.unpack_from(">H", raw, 4)
    for i in range(count):
        tag, _, offset, length = struct.unpack_from(">4sIII", raw, 12 + i * 16)
        if tag == b"cmap":
            break
    else:
        raise ValueError("cmap")
    table = memoryview(raw)[offset : offset + length]
    (_, count) = struct.unpack_from(">HH", table)
    for i in range(count):
        platform, encoding, start = struct.unpack_from(">HHI", table, 4 + i * 8)
        if (platform, encoding) not in {(0, 4), (3, 10)}:
            continue
        fmt, _, size, _, groups = struct.unpack_from(">HHIII", table, start)
        if fmt != 12 or size != 16 + groups * 12 or start + size > len(table):
            continue
        covered = set()
        last = -1
        for lo, hi, glyph in struct.iter_unpack(">III", table[start + 16 : start + size]):
            if not last < lo <= hi <= 0x10FFFF:
                raise ValueError("cmap range")
            covered.update(range(lo + (glyph == 0), hi + 1))
            last = hi
        return frozenset(covered)
    raise ValueError("Unicode cmap")


class _MissingTCGlyph(ValueError):
    pass


@dataclass(frozen=True)
class _TCFonts:
    """同一活动字体包的双档数据及字形索引。"""

    version: str
    regular: bytes
    bold: bytes
    regular_cmap: frozenset[int]
    bold_cmap: frozenset[int]
    _cache: _FontSizeCache = field(default_factory=_FontSizeCache, compare=False, repr=False)

    PACK = "fonts-tc"
    FAMILY = "Noto Sans CJK TC"
    PROFILE = MappingProxyType(
        {
            "family": FAMILY,
            "regular": "NotoSansCJKtc-Regular.otf",
            "bold": "NotoSansCJKtc-Bold.otf",
        }
    )

    @classmethod
    def decode(cls, snapshot, *, legacy=True):
        if ImageFont is None:
            raise ValueError("Pillow")
        profile = json.loads(
            snapshot.read_bytes("font-profile.txt"), object_pairs_hook=i18n._unique_object
        )
        if (
            not isinstance(profile, dict)
            or profile.keys() != cls.PROFILE.keys()
            or any(not isinstance(value, str) or not value.strip() for value in profile.values())
            or profile["regular"] == profile["bold"]
            or (legacy and profile != cls.PROFILE)
        ):
            raise ValueError("locale font profile")
        if set(snapshot.members) != {
            "OFL.txt",
            "font-profile.txt",
            profile["regular"],
            profile["bold"],
        }:
            raise ValueError("locale font members")
        faces, cmaps = [], []
        for slot, style, weight in (("regular", "Regular", 400), ("bold", "Bold", 700)):
            raw = snapshot.read_bytes(profile[slot])
            font = ImageFont.truetype(io.BytesIO(raw), 24)
            if (
                font.getname() != (profile["family"], style)
                or _face_weight(io.BytesIO(raw), 0) != weight
            ):
                raise ValueError("TC font face")
            try:
                cmap = _tc_cmap(raw)
            except struct.error as exc:
                raise ValueError("TC font cmap") from exc
            if not cmap or (legacy and len(cmap) != 44810):
                raise ValueError("TC font coverage")
            faces.append(raw)
            cmaps.append(cmaps[0] if cmaps and cmap == cmaps[0] else cmap)
        return cls(snapshot.version, *faces, *cmaps)

    def get(self, which, size):
        key = (which, size)
        return self._cache.load(key, self, None, getattr(self, which), 0, size)

    def covers_card(self, title, lines, footer):
        if any(ord(ch) not in self.bold_cmap for ch in title if ch not in "\r\n\t"):
            return False
        # 檢查原文與兩種字重。顏色、圖標和點位分隔標記由排版器解析。
        for text in lines:
            # 赏金档位行的首字符由图形标记绘制。
            if text.startswith("　▸ "):
                text = text.removeprefix("　▸ ")
            text = _TENT_SPLIT_RE.sub("", _POL_MARK_RE.sub("", _SEG_MARK_RE.sub("", text)))
            if not self._covers_body(text):
                return False
        return self._covers_body(footer)

    def _covers_body(self, text):
        return all(
            ord(ch) in self.regular_cmap and ord(ch) in self.bold_cmap
            for ch in text
            if ch not in "\r\n\t"
        )

    def guard_draw(self, image):
        fonts = self

        class CheckedDraw(ImageDraw.ImageDraw):
            def text(self, xy, text, fill=None, font=None, *args, **kwargs):
                if font is None or getattr(font, "_wf_fonts", lambda: None)() is not fonts:
                    raise _MissingTCGlyph
                cmap = fonts.bold_cmap if font.getname()[1] == "Bold" else fonts.regular_cmap
                if any(ord(ch) not in cmap and ch != "\n" for ch in text):
                    raise _MissingTCGlyph
                return super().text(xy, text, fill, font, *args, **kwargs)

        return CheckedDraw(image)


def locale_fonts(manager, pack_id):
    if manager is not None and Image is not None and pack_id:
        return manager.snapshot_value(
            pack_id,
            lambda snap: _TCFonts.decode(snap, legacy=pack_id == _TCFonts.PACK),
        )
    return None


def font_notice(state):
    if i18n.uses_tc_pack():
        if state == "coverage":
            return i18n.format_ui("font.tc_coverage")
        if state in ("not_installed", "downloading"):
            return i18n.format_ui("font.tc_missing")
        return i18n.format_ui("font.tc_invalid")
    if state == "coverage":
        return i18n.format_ui("font.pack_coverage")
    if state in ("not_installed", "downloading"):
        return i18n.format_ui("font.pack_missing")
    return i18n.format_ui("font.pack_invalid")


def migrate_legacy_user_fonts(
    user_dir: Path, legacy_dir: Path = FONT_DIR
) -> list[tuple[Path, Path]]:
    """把插件目录里的**用户自带字体**搬进插件数据目录（一次性、幂等、只移不抄）。

    依据 AstrBot 开发原则（官方插件文档「开发原则」）：**持久化数据请存储于 data
    目录下，而非插件自身目录，防止更新/重装插件时数据被覆盖**。用户按旧 README
    把手放字体放进 ``core/data/fonts/`` 后，市场更新整包替换即丢（issue #1 报告者
    正是这种情形）——本函数在启动时把它们搬到 ``plugin_data/<插件>/fonts/``。

    · 随包子集 otf（``_Fonts.SHIPPED_FONTS``）是**分发资产**，留在原地不动；
    · 目标已有同名文件时跳过（不覆盖用户已有字体）；
    · 只处理 ``.ttc/.ttf/.otf``；移动而非复制（避免同一字体被加载两次）。
    返回 [(源, 目标)] 迁移清单（空 = 无旧字体或已迁完）。
    """
    moved: list[tuple[Path, Path]] = []
    if not legacy_dir.is_dir():
        return moved
    # 护栏：开发树 / git 克隆（插件根有 .git）不迁移 —— 那里的完整字库是**仓库
    # 跟踪的资产**，搬走会弄脏工作树；git 用户更新走 pull，不会删未跟踪文件，
    # 手放字体本来就安全。只有「市场安装」这种整包替换的场景才需要迁移。
    plugin_root = legacy_dir.parents[2]  # <插件>/core/data/fonts → <插件>
    if (plugin_root / ".git").exists():
        return moved
    for src in sorted(legacy_dir.iterdir()):
        try:
            if not src.is_file() or src.name in _Fonts.LEGACY_DISTRIBUTED_FONTS:
                continue
            if src.suffix.lower() not in _Fonts._FONT_SUFFIXES:
                continue
            dst = user_dir / src.name
            if dst.exists():
                continue
            user_dir.mkdir(parents=True, exist_ok=True)
            src.replace(dst)
            moved.append((src, dst))
        except OSError:
            continue
    return moved

"""字幕字型：优先使用 resource/fonts 里的字型，没有时改用系统已安装的字型。"""

import os
import re
import sys
from functools import lru_cache

from loguru import logger
from PIL import ImageFont

from app.utils import file_security, utils

FONT_EXTENSIONS = (".ttf", ".ttc", ".otf")

# 依优先顺序排列；都是各系统自带或常见的字型，前面的含中日韩文字。
_WINDOWS_FONTS = (
    "msjhbd.ttc", "msyhbd.ttc", "msjh.ttc", "msyh.ttc", "simhei.ttf", "simsun.ttc",
    "malgunbd.ttf", "YuGothB.ttc", "msgothic.ttc", "tahomabd.ttf", "arialbd.ttf", "arial.ttf",
)
_MACOS_FONTS = (
    "PingFang.ttc", "STHeiti Medium.ttc", "Hiragino Sans GB.ttc", "Arial Unicode.ttf",
    "AppleSDGothicNeo.ttc", "Arial Bold.ttf", "Helvetica.ttc",
)
_LINUX_FONTS = (
    "NotoSansCJK-Bold.ttc", "NotoSansCJK-Medium.ttc", "NotoSansCJK-Regular.ttc",
    "NotoSansCJKtc-Bold.otf", "NotoSansCJKsc-Bold.otf", "NotoSansTC-Bold.otf", "NotoSansSC-Bold.otf",
    "NotoSansTC-Bold.ttf", "NotoSansSC-Bold.ttf", "SourceHanSansTC-Bold.otf", "SourceHanSansSC-Bold.otf",
    "wqy-zenhei.ttc", "wqy-microhei.ttc", "DroidSansFallbackFull.ttf",
    "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans.ttf",
)

# 字符位置放的是图案，或不适合当字幕的字型
_UNSUITABLE = re.compile(r"wingding|webding|symbol|emoji|icon|marlett|mdl2|italic|oblique|mono", re.IGNORECASE)


class FontNotFoundError(RuntimeError):
    pass


def list_project_fonts() -> list[str]:
    return sorted(
        file
        for _, _, files in os.walk(utils.font_dir())
        for file in files
        if file.lower().endswith(FONT_EXTENSIONS)
    )


def _system_font_locations() -> tuple[tuple[str, ...], list[str]]:
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        return _WINDOWS_FONTS, [
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", home), "Microsoft", "Windows", "Fonts"),
        ]
    if sys.platform == "darwin":
        return _MACOS_FONTS, ["/System/Library/Fonts", "/Library/Fonts", os.path.join(home, "Library", "Fonts")]
    return _LINUX_FONTS, [
        "/usr/share/fonts", "/usr/local/share/fonts",
        os.path.join(home, ".local", "share", "fonts"), os.path.join(home, ".fonts"),
    ]


@lru_cache(maxsize=1)
def _system_fonts() -> tuple[str, ...]:
    """系统上的字型：先是常见的候选字型，依优先顺序；再来是其他已安装的字型。"""
    names, directories = _system_font_locations()
    found: dict[str, str] = {}
    for directory in directories:
        for root, _, files in os.walk(directory):
            for file in files:
                if file.lower().endswith(FONT_EXTENSIONS):
                    found.setdefault(file.lower(), os.path.join(root, file))
    preferred = [found.pop(name.lower()) for name in names if name.lower() in found]
    others = [found[name] for name in sorted(found) if not _UNSUITABLE.search(name)]
    return tuple(preferred + others)


def _missing_characters(font_path: str, text: str) -> int | None:
    """字型画不出来的字数；字型打不开时返回 None。"""
    try:
        font = ImageFont.truetype(font_path, 24)
        # U+10FFFF 不会有字形，画出来就是该字型的“缺字”方块
        placeholder = bytes(font.getmask("\U0010ffff"))
        return sum(
            bytes(font.getmask(char)) == placeholder
            for char in sorted({c for c in text if c.isalnum()})
        )
    except Exception as exc:
        logger.warning(f"failed to read font: {font_path}, error: {exc}")
        return None


def _project_font(font_name: str | None) -> str:
    if not font_name:
        return ""
    try:
        return file_security.resolve_path_within_directory(utils.font_dir(), font_name)
    except ValueError:
        pass
    # WebUI 只列出文件名，字型可能放在子目录
    for root, _, files in os.walk(utils.font_dir()):
        if font_name in files:
            return os.path.join(root, font_name)
    return ""


def resolve_subtitle_font(font_name: str | None, text: str = "") -> str:
    """
    返回字幕要用的字型路径。

    指定的字型存在就用它；不存在时（本 repo 不随附字型，默认值必定不存在）从
    resource/fonts 与系统字型里挑能显示 text 最多字的一个。
    完全找不到字型时抛出 FontNotFoundError。
    """
    font_path = _project_font(font_name)
    if font_path:
        missing = _missing_characters(font_path, text)
        if missing:
            logger.warning(f"subtitle font {font_name} cannot display {missing} character(s) of the script")
        return _normalize(font_path)

    candidates = [_project_font(name) for name in list_project_fonts()] + list(_system_fonts())
    best, best_missing = "", None
    for candidate in candidates:
        missing = _missing_characters(candidate, text)
        if missing is not None and (best_missing is None or missing < best_missing):
            best, best_missing = candidate, missing
        if best_missing == 0:
            break
    if not best:
        raise FontNotFoundError(
            "no subtitle font available. Put a .ttf/.ttc/.otf font into resource/fonts, "
            "or disable subtitles."
        )
    logger.info(f"subtitle font: {best}")
    if best_missing:
        logger.warning(
            f"no installed font can display every character, {best_missing} character(s) will show as boxes. "
            "Put a font for this language into resource/fonts."
        )
    return _normalize(best)


def _normalize(font_path: str) -> str:
    return font_path.replace("\\", "/") if os.name == "nt" else font_path

"""測試用字型。

本 repo 不隨附字型，測試也不應依賴使用者自備的檔案。Pillow 內建一份可自由
散布的 Aileron 字型，這裡把它寫成暫存檔，讓需要字型路徑的測試在全新 clone
後就能執行。內建字型沒有中文字形，缺字會以固定寬度的方框計算，足以驗證換行。
"""

import os

from PIL import ImageFont


def write_test_font(directory: str) -> str:
    font_path = os.path.join(directory, "test-font.ttf")
    with open(font_path, "wb") as fp:
        fp.write(ImageFont.load_default(size=30).font_bytes)
    return font_path

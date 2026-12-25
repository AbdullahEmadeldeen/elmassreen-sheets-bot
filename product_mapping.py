"""Product-to-column mapping and Arabic text normalization for Khairelmasreen orders."""

from __future__ import annotations

import re

# Column indices (0-based) matching Sheet9 columns A..T (20 columns total).
COL_NOTES = 0       # A: ملاحظات (items without a dedicated column)
COL_BASTERMA = 1    # B: بسطرمه
COL_CHEDDAR = 2     # C: شيدر
COL_ROMI = 3        # D: رومى
COL_SAMN_2K = 4     # E: سمن2ك
COL_BLOCK_GAM = 5   # F: بلوك جاموسى
COL_BLOCK_BAQ = 6   # G: بلوك بقرى
COL_ADDRESS = 7     # H: header = scraped date, rows = {address} / {phone}
COL_INDEX = 8       # I: م
COL_TOTAL = 9       # J: اجمالي
COL_BAQARY = 10     # K: بقرى
COL_BAQARY_KHAIR = 11  # L: بقرى خير المصريين
COL_GAMOUSY = 12    # M: جاموسى
COL_GAMOUSY_KHAIR = 13  # N: جاموسى خير
COL_MOZZ = 14       # O: موزاريلا
COL_MOZZ_KG = 15    # P: موزاريلا كيلو
COL_MIX = 16        # Q: مكس
COL_MIX_KG = 17     # R: مكس كيلو
COL_FINGERS = 18    # S: صوابع
COL_ORDER_CODE = 19 # T: رقم الطلب

TOTAL_COLUMNS = 20


def build_header_row(date_label: str) -> list[str]:
    """Return the 20-column header row with the scraped date in Column H."""
    return [
        "ملاحظات",
        "بسطرمه",
        "شيدر",
        "رومى",
        "سمن2ك",
        "بلوك جاموسى",
        "بلوك بقرى",
        date_label,
        "م",
        "اجمالي",
        "بقرى",
        "بقرى خير المصريين",
        "جاموسى",
        "جاموسى خير",
        "موزاريلا",
        "موزاريلا كيلو",
        "مكس",
        "مكس كيلو",
        "صوابع",
        "رقم الطلب",
    ]


def normalize_arabic(text: str) -> str:
    """Normalize Arabic letters, dashes, and whitespace for resilient matching."""
    s = text.strip()
    s = s.replace("\u0640", "")  # tatweel
    s = re.sub(r"[أإآ]", "ا", s)
    s = s.replace("ى", "ي").replace("ة", "ه")
    s = re.sub(r"[–—−]", "-", s)
    s = re.sub(r"\s*-\s*", " - ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


# Exact product names from khairelmasreen.tech -> dedicated sheet column index.
_RAW_DEDICATED_PRODUCTS: dict[str, int] = {
    "جبن كريمي طبيعي بقطع البسطرمة 500 جم": COL_BASTERMA,
    "جبنه كريمي شيدر - 500 جم": COL_CHEDDAR,
    "جبنه كريمي رومي - 500 جم": COL_ROMI,
    "سمن بقري خير المصريين - 1.8 كجم": COL_SAMN_2K,
    "بلوك زبدة جاموسي خير المصريين -5 كجم": COL_BLOCK_GAM,
    "بلوك زبدة بقري خير المصريين -5 كجم": COL_BLOCK_BAQ,
    "بلوك زبدة بقري خير المصريين بديل النيوزلاندي -5 كجم": COL_BLOCK_BAQ,
    "زبدة بقري المصريين - 1 كجم": COL_BAQARY,
    "زبدة بقري بديل النيوزلاندي - 1 كجم": COL_BAQARY_KHAIR,
    "زبدة بقري خير المصريين بديل النيوزلاندي - 1 كجم": COL_BAQARY_KHAIR,
    "زبدة جاموسي المصريين - 1 كجم": COL_GAMOUSY,
    "زبدة جاموسي خير المصريين - كيلو": COL_GAMOUSY_KHAIR,
    "موزاريلا مبشور - 500جم": COL_MOZZ,
    "موزاريلا مبشور - 1كجم": COL_MOZZ_KG,
    "مكس جبن ثلاثى مبشور - 500جم": COL_MIX,
    "مكس جبن ثلاثى مبشور - 1كجم": COL_MIX_KG,
    "موزاريلا صوابع طبيعي سادة - 500جم": COL_FINGERS,
}

# Products without a dedicated column -> short label written in Column A (ملاحظات).
_RAW_NOTES_PRODUCTS: dict[str, str] = {
    "جبنة رومي قديمة بطارخ – 200 جرام (شرائح)": "رومي شرايح",
    "كريمة لباني للطهي - 500 جم": "لباني",
    "مورتة سمن - 500 جم": "مورته",
    "سمن بقري خير المصريين - 500 جم": "سمن500",
    "سمن بقري خير المصريين - 900 جم": "سمن900",
    "زبدة بقري خير المصريين بديل النيوزلاندي - 400 جم": "زبده400",
    "جبن خير المصريين ملح خفيف طبيعي – 500 جم": "ملح خفيف",
    "جبنة فيتا سادة خير المصريين طبيعي - 500 جم": "فيتا",
    "جبنة فيتا شهية نباتي الدهن - 2.5كجم": "شهيه",
    "صوص شيدر كريمي - 500 جم": "صوص",
    "طحينة خير المصريين سمسم طبيعي - 500 جم": "طحينه",
    "لهاليبوا جبنة دمياطي حار - 500 جم": "لهاليبو",
}

DEDICATED_PRODUCT_MAP: dict[str, int] = {
    normalize_arabic(k): col for k, col in _RAW_DEDICATED_PRODUCTS.items()
}

NOTES_PRODUCT_MAP: dict[str, str] = {
    normalize_arabic(k): label for k, label in _RAW_NOTES_PRODUCTS.items()
}

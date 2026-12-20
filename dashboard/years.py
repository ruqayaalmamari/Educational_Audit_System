"""العام الدراسي: صيغة العرض الموحدة 2026\\2027م، ومفتاح المقارنة 2026/2027."""

import re


def ar_year(value, suffix=True):
    """2026/2027م أو 2026/2027 أو 2026\\2027 ← 2026\\2027م"""
    text = "" if value is None else str(value)
    nums = re.findall(r"\d{4}", text)
    if len(nums) >= 2:
        return f"{nums[0]}\\{nums[1]}" + ("م" if suffix else "")
    return text


def year_key(value):
    """مفتاح موحد للمقارنة: 2026/2027م و 2026\\2027م و 2026/2027 عام واحد."""
    nums = re.findall(r"\d{4}", value or "")
    if len(nums) >= 2:
        return f"{nums[0]}/{nums[1]}"
    return re.sub(r"[^0-9/]", "", value or "")


DEFAULT_YEAR = "2026\\2027م"

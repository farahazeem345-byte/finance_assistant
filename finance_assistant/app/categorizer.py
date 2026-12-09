import re

DEFAULT_RULES: dict[str, list[str]] = {
    "Groceries": ["walmart", "kroger", "safeway", "trader joe", "whole foods", "aldi", "costco", "grocery"],
    "Dining": ["restaurant", "mcdonald", "starbucks", "cafe", "pizza", "burger", "doordash", "ubereats", "chipotle"],
    "Transport": ["uber", "lyft", "shell", "chevron", "exxon", "gas station", "metro", "parking", "transit"],
    "Utilities": ["electric", "water bill", "internet", "comcast", "verizon", "at&t", "utility", "phone bill"],
    "Rent": ["rent", "landlord", "mortgage"],
    "Entertainment": ["netflix", "spotify", "hulu", "cinema", "steam", "disney+", "youtube premium"],
    "Shopping": ["amazon", "target", "ebay", "ikea", "best buy"],
    "Health": ["pharmacy", "cvs", "walgreens", "clinic", "dental", "hospital", "gym"],
    "Travel": ["airline", "airbnb", "hotel", "delta", "united air", "expedia"],
    "Income": ["salary", "payroll", "paycheck", "direct deposit", "freelance", "dividend", "interest paid"],
}


def categorize(description: str, rules: dict[str, list[str]] | None = None) -> str:
    """First matching rule wins (dict order). Whole-word/phrase match, case-insensitive."""
    text = description.lower()
    for cat, kws in (rules or DEFAULT_RULES).items():
        for kw in kws:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text):
                return cat
    return "Uncategorized"

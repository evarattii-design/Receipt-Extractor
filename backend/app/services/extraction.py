import re
from datetime import datetime
from typing import Any, Optional

CURRENCY_SYMBOLS = r"\$|₹|Rs\.?|INR|EUR|€|GBP|£"

# Matches amounts like 1,234.56 or 12.50 (strict, requires 2 decimal places)
MONEY_RE = re.compile(
    rf"(?P<sign>-?)\s*(?:{CURRENCY_SYMBOLS})?\s*(?P<num>\d{{1,3}}(?:,\d{{3}})*(?:\.\d{{2}})|\d+\.\d{{2}})"
)
# Flexible fallback: matches 12.50 or 12,50
FLEX_MONEY_RE = re.compile(
    rf"(?P<sign>-?)\s*(?:{CURRENCY_SYMBOLS})?\s*(?P<num>\d+(?:[.,]\d{{2}}))"
)

# Line-item price: handles 1,234.56 (Indian thousand-comma format) in the price position
_ITEM_PRICE_RE = re.compile(
    rf"(?P<price>-?\s*(?:{CURRENCY_SYMBOLS})?\s*(?:\d{{1,3}}(?:,\d{{3}})+\.\d{{2}}|\d+\.\d{{2}}|\d+,\d{{2}}))"
)

DATE_PATTERNS: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b"), ["%Y-%m-%d", "%Y/%m/%d"]),
    (
        re.compile(r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b"),
        ["%m/%d/%Y", "%m-%d-%Y", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%y", "%m-%d-%y"],
    ),
    (
        re.compile(r"\b([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b"),
        ["%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%B %d %Y"],
    ),
    (
        re.compile(r"\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b"),
        ["%d %b %Y", "%d %B %Y"],
    ),
]

# Lines that are clearly NOT a merchant name
NON_MERCHANT_HINTS = (
    "receipt",
    "tax invoice",
    "invoice",
    "customer copy",
    "merchant copy",
    "duplicate",
    "welcome",
    "thank you",
    "order #",
    "order no",
    "tel:",
    "phone",
    "www.",
    "http",
    "gstin",
    "gst no",
    "gst:",
    "pan:",
    "pan no",
    "mob:",
    "mobile:",
    "pack no",
    "batch no",
    "bill no",
    "bill date",
    "station #",
    "station#",
    "pump",
    "auth",
    "serving",
    "cashier",
    "operator",
    "manager",
)

# Pattern to detect metadata/label lines that should NOT be a merchant
_METADATA_LINE_RE = re.compile(
    r"^\s*(?:pack|batch|bill|inv|gstin|gst|mob|mobile|phone|tel|station|pump|auth|"
    r"order|table|server|cashier|operator|customer|store|branch|reg|hsn|cin|pan)\b",
    re.IGNORECASE,
)

# Keywords that definitively exclude a line from being a purchased item
SUMMARY_EXCLUDE_FROM_ITEMS = (
    "subtotal",
    "sub total",
    "sub-total",
    "taxable",
    "taxable amount",
    "taxable value",
    "sales tax",
    "tax included",
    "non-fuel tax",
    "sgst",
    "cgst",
    "igst",
    "vat",
    "gst",
    "hst",
    "pst",
    "tax",
    "tip",
    "gratuity",
    "grand total",
    "amount due",
    "balance due",
    "total due",
    "total paid",
    "total amount",
    "total",
    "savings",
    "you save",
    "your savings",
    "discount",
    "change",
    "cash",
    "visa",
    "mastercard",
    "amex",
    "discover",
    "debit",
    "credit card",
    "card",
    "payment",
    "tender",
    "auth",
    "balance",
    "sum",
)

QTY_PREFIX_RE = re.compile(r"^\s*(\d+)\s*[xX*]\s+(.+)$")

# Numbered list prefix like "1." or "2." at start of item line
_NUMBERED_PREFIX_RE = re.compile(r"^\d+\.\s+")


def parse_money(text: str) -> Optional[float]:
    """Extract the last well-formed monetary amount from a text snippet."""
    matches = list(MONEY_RE.finditer(text))
    if not matches:
        matches = list(FLEX_MONEY_RE.finditer(text))
    if not matches:
        return None
    m = matches[-1]
    raw_num = m.group("num")
    # Indian format: 1,234.56 → remove commas as thousands separator
    if re.match(r"\d{1,3}(?:,\d{3})+\.\d{2}", raw_num):
        raw_num = raw_num.replace(",", "")
    elif "," in raw_num and "." not in raw_num:
        # European-style: comma as decimal separator
        raw_num = raw_num.replace(",", ".")
    else:
        raw_num = raw_num.replace(",", "")
    try:
        value = float(raw_num)
    except ValueError:
        return None
    if m.group("sign") == "-":
        value = -value
    return round(value, 2)


def _extract_merchant_name(lines: list[str]) -> Optional[str]:
    """Identify the most likely store/merchant name from top receipt lines."""
    for line in lines[:10]:
        cleaned = re.sub(r"\s+", " ", line).strip(" *#-_=:")
        if len(cleaned) < 2 or len(cleaned) > 80:
            continue
        lower = cleaned.lower()
        if any(hint in lower for hint in NON_MERCHANT_HINTS):
            continue
        if _METADATA_LINE_RE.match(cleaned):
            continue
        # Skip purely numeric / symbol lines
        if re.fullmatch(r"[\d\W]+", cleaned):
            continue
        # Skip lines that are clearly just a money amount
        if parse_money(cleaned) is not None and len(re.sub(r"[\d.$€£₹Rs,\s\-]", "", cleaned)) < 3:
            continue
        if any(p.search(cleaned) for p, _ in DATE_PATTERNS):
            continue
        # Skip pure street-address lines
        if re.match(r"^\d+\s+[A-Za-z0-9.\s]+(st|street|ave|avenue|rd|road|blvd|ln|lane|dr|drive)\b", lower):
            continue
        return cleaned
    return None


def _extract_date(lines: list[str]) -> Optional[str]:
    """Extract and normalize receipt date to ISO YYYY-MM-DD when unambiguously parseable."""
    for line in lines:
        for pattern, formats in DATE_PATTERNS:
            match = pattern.search(line)
            if not match:
                continue
            candidate = re.sub(r"\s+", " ", match.group(1)).strip()
            for fmt in formats:
                try:
                    parsed = datetime.strptime(candidate, fmt)
                    if 1990 <= parsed.year <= 2100:
                        return parsed.strftime("%Y-%m-%d")
                except ValueError:
                    continue
    return None


def _amount_from_line_or_next(lines: list[str], idx: int) -> Optional[float]:
    """Read money amount from the current line or the immediate next line if split."""
    val = parse_money(lines[idx])
    if val is not None:
        return val
    if idx + 1 < len(lines):
        next_line = lines[idx + 1].strip()
        if len(next_line) <= 20:
            return parse_money(next_line)
    return None


def _extract_totals(lines: list[str]) -> dict[str, Optional[float]]:
    """Extract subtotal, tax, tip, and grand total without confusing labels.

    Handles:
    - GST receipts with separate SGST and CGST lines (summed into tax)
    - Quick-Mart style where TOTAL PAID amount is on a separate next line
    - Standard US receipts with single Tax line
    """
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    tip: Optional[float] = None
    grand_total: Optional[float] = None

    # Accumulate individual GST components (SGST, CGST, IGST)
    gst_components: list[float] = []

    for idx, line in enumerate(lines):
        lower = line.lower()

        # --- Subtotal ---
        if any(k in lower for k in ("subtotal", "sub-total", "sub total", "net amount", "merchandise total")):
            val = _amount_from_line_or_next(lines, idx)
            if val is not None:
                subtotal = val
            continue

        # --- Individual GST components (SGST / CGST / IGST) — sum them ---
        if re.search(r"\b(sgst|cgst|igst)\b", lower):
            val = _amount_from_line_or_next(lines, idx)
            if val is not None:
                gst_components.append(val)
            continue

        # --- Tax (generic) — skip lines about tax inclusion or identifiers ---
        if any(k in lower for k in ("sales tax", "tax", "vat", "hst", "pst")) and not any(
            skip in lower
            for skip in ("tax id", "tax invoice", "taxable", "before tax", "pre-tax", "tax included", "tax no", "tax #")
        ):
            val = _amount_from_line_or_next(lines, idx)
            if val is not None:
                tax = val
            continue

        # --- Tip / Gratuity ---
        if any(k in lower for k in ("tip", "gratuity")):
            val = _amount_from_line_or_next(lines, idx)
            if val is not None:
                tip = val
            continue

        # --- Grand total (most specific label wins by taking last match) ---
        if any(
            k in lower
            for k in ("grand total", "total due", "amount due", "balance due", "total paid", "total amount", "total")
        ) and not any(excl in lower for excl in ("subtotal", "sub-total", "sub total", "items", "qty", "taxable")):
            val = _amount_from_line_or_next(lines, idx)
            if val is not None:
                grand_total = val

    # If we found discrete GST components, use their sum as the tax (overrides generic tax)
    if gst_components:
        tax = round(sum(gst_components), 2)

    # Fallback: calculate grand total from subtotal+tax+tip ONLY when subtotal is known.
    # (When only tax is present and no subtotal, leave total=None so the caller can use
    # the line-item sum instead — avoids returning just the tax as the total.)
    if grand_total is None and subtotal is not None:
        t = tax or 0.0
        tp = tip or 0.0
        grand_total = round(subtotal + t + tp, 2)

    return {
        "subtotal": subtotal,
        "tax": tax,
        "tip": tip,
        "total_amount": grand_total,
    }


def _extract_line_items(lines: list[str]) -> list[dict[str, Any]]:
    """Parse item rows containing a product description followed by a monetary price.

    Handles:
    - Comma-thousands prices: Rs. 1,499.50 / ₹2,815.05
    - Numbered prefixes: "1. Wireless Mouse  24.99"
    - Quantity prefixes: "2x Caesar Salad  $ 22.00"
    - Excludes summary/tax/discount lines
    """
    items: list[dict[str, Any]] = []

    # Regex: description (lazy) + whitespace + price (with optional currency, commas in thousands)
    item_re = re.compile(
        rf"^(?P<desc>.+?)\s+(?P<price>-?\s*(?:{CURRENCY_SYMBOLS})?\s*"
        rf"(?:\d{{1,3}}(?:,\d{{3}})+\.\d{{2}}|\d+\.\d{{2}}|\d+,\d{{2}}))\s*[A-Za-z]?$"
    )

    for line in lines:
        lower = line.lower()
        if any(keyword in lower for keyword in SUMMARY_EXCLUDE_FROM_ITEMS):
            continue
        if any(p.search(line) for p, _ in DATE_PATTERNS):
            continue

        match = item_re.match(line)
        if not match:
            continue

        desc = match.group("desc").strip(" .:-")
        price_str = match.group("price")
        price = parse_money(price_str)
        if not desc or price is None or len(desc) < 2:
            continue
        if re.fullmatch(r"[\d\W]+", desc):
            continue
        # Skip lines that are just metadata (e.g. "Pack No: LST1004  12.00")
        if _METADATA_LINE_RE.match(desc):
            continue

        # Strip numbered list prefix: "1. Wireless Mouse" → "Wireless Mouse"
        desc = _NUMBERED_PREFIX_RE.sub("", desc).strip()
        if not desc or len(desc) < 2:
            continue

        quantity: Optional[float] = None
        qty_match = QTY_PREFIX_RE.match(desc)
        if qty_match:
            quantity = float(qty_match.group(1))
            desc = qty_match.group(2).strip()

        item: dict[str, Any] = {"name": desc, "price": price}
        if quantity is not None:
            item["quantity"] = quantity
        items.append(item)

    return items


def _detect_currency(lines: list[str], raw_text: str) -> Optional[str]:
    """Detect original currency (INR, USD, EUR, GBP) without guessing if absent."""
    full_text = "\n".join(lines) + "\n" + raw_text
    has_inr = bool(re.search(r"(?:₹|\bRs\.?|\bINR\b)", full_text, re.IGNORECASE))
    has_usd = bool(re.search(r"\$|\bUSD\b", full_text))
    has_eur = bool(re.search(r"€|\bEUR\b", full_text))
    has_gbp = bool(re.search(r"£|\bGBP\b", full_text))

    found = []
    if has_inr:
        found.append("INR")
    if has_usd:
        found.append("USD")
    if has_eur:
        found.append("EUR")
    if has_gbp:
        found.append("GBP")

    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        counts = {
            "INR": len(re.findall(r"(?:₹|\bRs\.?|\bINR\b)", full_text, re.IGNORECASE)),
            "USD": len(re.findall(r"\$|\bUSD\b", full_text)),
            "EUR": len(re.findall(r"€|\bEUR\b", full_text)),
            "GBP": len(re.findall(r"£|\bGBP\b", full_text)),
        }
        return max(counts, key=lambda k: counts[k])
    return None


def parse_receipt_text(lines: list[str], raw_text: str) -> dict[str, Any]:
    """Parse OCR or embedded PDF text into structured receipt fields."""
    clean_lines = [line.strip() for line in lines if line and line.strip()]
    if not clean_lines and raw_text:
        clean_lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

    merchant_name = _extract_merchant_name(clean_lines)
    receipt_date = _extract_date(clean_lines)
    line_items = _extract_line_items(clean_lines)
    totals = _extract_totals(clean_lines)
    currency = _detect_currency(clean_lines, raw_text)

    grand_total = totals["total_amount"]
    subtotal = totals["subtotal"]
    tax = totals["tax"]
    tip = totals["tip"]

    # Secondary fallback: if grand total is still None, sum priced line items + tax + tip.
    # This handles receipts (e.g. Quick-Mart) where the total label exists but OCR missed
    # the amount (split across two boxes or on a distant column).
    if grand_total is None and line_items:
        priced = [item["price"] for item in line_items if item.get("price") is not None]
        if priced:
            items_sum = round(sum(priced), 2)
            t = tax or 0.0
            tp = tip or 0.0
            grand_total = round(items_sum + t + tp, 2)

    return {
        "merchant_name": merchant_name,
        "date": receipt_date,
        "line_items": line_items,
        "subtotal": subtotal,
        "tax": tax,
        "tip": tip,
        "total_amount": grand_total,
        "currency": currency,
    }

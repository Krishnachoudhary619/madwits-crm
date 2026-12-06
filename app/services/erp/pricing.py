"""Line pricing. amount = max(0, qty x rate x area - discount). See docs/01 section 6.2."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.services.erp.common import Invalid

INCHES_PER_UNIT = {
    "mm": Decimal(1) / Decimal("25.4"),
    "cm": Decimal(1) / Decimal("2.54"),
    "inch": Decimal(1),
    "ft": Decimal(12),
}
AREA_RATE_TYPES = ("SQ_FT", "SQ_IN")
CENT = Decimal("0.01")


def _dec(value, default: str = "0") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    if isinstance(value, float):
        value = repr(value)
    return Decimal(str(value))


def area(width, height, unit: str, rate_type: str) -> Decimal:
    if rate_type not in AREA_RATE_TYPES:
        return Decimal(1)
    if unit not in INCHES_PER_UNIT:
        raise Invalid(f"Unknown unit {unit!r}.")
    with localcontext() as ctx:
        ctx.prec = 34
        factor = INCHES_PER_UNIT[unit]
        square_inches = _dec(width) * _dec(height) * factor * factor
        return square_inches / Decimal(144) if rate_type == "SQ_FT" else square_inches


def line_amount(*, quantity, rate, width=None, height=None, unit="inch",
                rate_type="PIECE", discount=0) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 34
        gross = _dec(quantity) * _dec(rate) * area(width, height, unit, rate_type)
        value = max(Decimal(0), gross - _dec(discount))
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def gross_amount(line: "LineInput") -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 34
        g = line.quantity * line.rate * area(line.width, line.height, line.unit, line.rate_type)
    return g.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class LineInput:
    description: str
    quantity: Decimal
    rate: Decimal
    unit: str = "inch"
    rate_type: str = "PIECE"
    width: Decimal | None = None
    height: Decimal | None = None
    discount: Decimal = Decimal(0)
    design_charge: Decimal = Decimal(0)
    size_text: str | None = None
    material: str | None = None
    finish: str | None = None


def size_label(width, height, unit: str, size_text: str | None) -> str | None:
    w, h = _dec(width), _dec(height)
    if w > 0 and h > 0:
        return f"{w.normalize():f} × {h.normalize():f} {unit}"
    return (size_text or "").strip() or None


def validate_line(line: LineInput, product_rate_type: str | None) -> None:
    if not line.description.strip():
        raise Invalid("Every line needs a description.")
    if line.quantity <= 0:
        raise Invalid(f"Quantity must be positive for {line.description!r}.")
    if line.rate < 0 or line.discount < 0 or line.design_charge < 0:
        raise Invalid(f"Rate, discount and design charge cannot be negative for {line.description!r}.")
    has_dims = bool(line.width and line.height and line.width > 0 and line.height > 0)
    if line.rate_type in AREA_RATE_TYPES and not has_dims:
        raise Invalid(f"{line.description!r} is priced per area; enter width and height.")
    if has_dims and product_rate_type in AREA_RATE_TYPES and line.rate_type not in AREA_RATE_TYPES:
        raise Invalid(
            f"{line.description!r} is an area product with dimensions; use Sq.ft or Sq.in pricing."
        )


def _norm(value) -> str:
    return " ".join(str(value or "").strip().lower().split())


def spec_key(*, description, size_text=None, width=None, height=None, unit="inch",
             rate_type="PIECE", quantity=None, material=None, finish=None,
             include_qty: bool = True) -> str:
    parts = [
        _norm(description), _norm(size_text),
        f"{_dec(width).normalize():f}", f"{_dec(height).normalize():f}",
        _norm(unit), _norm(rate_type), _norm(material), _norm(finish),
    ]
    if include_qty:
        parts.append(f"{_dec(quantity).normalize():f}")
    return json.dumps(parts, ensure_ascii=False)


def fingerprint(lines: list[dict]) -> str:
    canonical = json.dumps(lines, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()

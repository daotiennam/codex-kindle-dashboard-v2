from __future__ import annotations

import json
import argparse
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1072, 1448
STATUSBAR_HEIGHT = 64
SCALE = 2
MARGIN = 40
BLACK, DARK, MID, LIGHT, PALE, WHITE = 12, 48, 110, 190, 232, 255
_FONT_CANDIDATES = [
    (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
]
FONT_REG, FONT_BOLD = next(((regular,bold) for regular,bold in _FONT_CANDIDATES if regular.exists() and bold.exists()), _FONT_CANDIDATES[-1])
_FONT_ITALIC_CANDIDATES = [
    Path(r"C:\Windows\Fonts\arialnbi.ttf"),
    Path(r"C:\Windows\Fonts\arialbi.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-BoldOblique.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
]
FONT_BOLD_ITALIC = next((candidate for candidate in _FONT_ITALIC_CANDIDATES if candidate.exists()), FONT_BOLD)
ACCENT = 82  # muted red in RGB maps to a dark, readable gray on the Kindle


def font(size: int, bold: bool = False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REG), (size + 4) * SCALE)


def italic_font(size: int):
    return ImageFont.truetype(str(FONT_BOLD_ITALIC), size * SCALE)


def text(draw, xy, value, size=30, bold=False, fill=BLACK, anchor=None):
    draw.text((xy[0] * SCALE, xy[1] * SCALE), str(value), font=font(size, bold), fill=fill, anchor=anchor)


def rule(draw, xy, fill=BLACK, width=2):
    draw.line(tuple(int(v * SCALE) for v in xy), fill=fill, width=width * SCALE)


def bar(draw, x, y, w, h, pct):
    pct = max(0, min(100, int(pct)))
    draw.rectangle((x*SCALE, y*SCALE, (x+w)*SCALE, (y+h)*SCALE), fill=PALE)
    fill_w = max(0, min(w, round(w * pct / 100)))
    if fill_w:
        draw.rectangle((x*SCALE, y*SCALE, (x+fill_w)*SCALE, (y+h)*SCALE), fill=BLACK)


def text_fit(draw, value, max_width, size, bold=False):
    value = str(value)
    f = font(size, bold)
    if draw.textlength(value, font=f) <= max_width * SCALE:
        return value
    while value and draw.textlength(value + "…", font=f) > max_width * SCALE:
        value = value[:-1]
    return value.rstrip() + "…"


def section_text(draw, xy, value, size=30, bold=False, fill=BLACK, anchor=None):
    """Render selected body sections 20% larger, including the existing size offset."""
    larger_size = round((size + 4) * 1.2) - 4
    text(draw, xy, value, larger_size, bold, fill, anchor)


def section_text_fit(draw, value, max_width, size, bold=False):
    larger_size = round((size + 4) * 1.2) - 4
    return text_fit(draw, value, max_width, larger_size, bold)


def wrap_section_text(draw, value, max_width, size, bold=False):
    """Wrap enlarged body text without dropping the end of a task title."""
    larger_size = round((size + 4) * 1.2) - 4
    f = font(larger_size, bold)
    lines, current = [], ""
    for word in str(value).split():
        candidate = f"{current} {word}".strip()
        if current and draw.textlength(candidate, font=f) > max_width * SCALE:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def brand_logo(draw, y, max_width):
    """Draw a proportional, centered wordmark below the Kindle status icons."""
    size = 85
    labels = (("KingCar", BLACK), ("Auto", ACCENT), (" GLOBAL ", BLACK), ("2027", ACCENT))
    while size > 30:
        f = italic_font(size)
        if sum(draw.textlength(label, font=f) for label, _ in labels) <= max_width * SCALE:
            break
        size -= 1
    total_width = sum(draw.textlength(label, font=f) for label, _ in labels)
    cursor = (WIDTH * SCALE - total_width) / 2
    baseline = y * SCALE
    for label, color in labels:
        draw.text((cursor, baseline), label, font=f, fill=color, anchor="ls")
        cursor += draw.textlength(label, font=f)


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _window(codex, names):
    for window in codex.get("windows", []):
        if str(window.get("name", "")).lower() in names:
            return window
    return {}


def normalize_usage(data, provider="codex"):
    usage = data.get("usage", {})
    provider_data = data.get(provider) or {}
    if provider == "codex" and not provider_data:
        provider_data = data.get("codex_usage") or data.get("codexUsage") or {}
    if not isinstance(provider_data, dict):
        provider_data = {}
    five = _window(provider_data, {"5h", "five_hour"})
    seven = _window(provider_data, {"7d", "seven_day"})
    weekly_raw = seven.get("pct", seven.get("percent"))
    five_raw = five.get("pct", five.get("percent"))
    # Older snapshots only stored Codex values at the root-level usage key.
    if provider == "codex" and not five and not seven and "weekly_percent" in usage:
        weekly_raw = usage.get("weekly_percent")
        five_raw = usage.get("session_5h_percent")
    weekly_pct = float(weekly_raw) if weekly_raw is not None else None
    five_pct = float(five_raw) if five_raw is not None else None
    # Vietnam has used UTC+07:00 without daylight-saving transitions.
    # A fixed offset also keeps rendering self-contained on Windows, where
    # `zoneinfo` needs an extra tzdata package.
    tz = timezone(timedelta(hours=7))

    def formatted_reset(window):
        reset = _parse_time(window.get("resets_at"))
        return reset.astimezone(tz).strftime("%d/%m · %H:%M") if reset else "—"

    result = {
        "weekly_percent": round(weekly_pct) if weekly_pct is not None else None,
        "session_5h_percent": round(five_pct) if five_pct is not None else None,
        "session_5h_reset": formatted_reset(five),
        "seven_day_percent": round(weekly_pct) if weekly_pct is not None else None,
        "seven_day_reset": formatted_reset(seven),
        "session_5h_reset_at": five.get("resets_at"),
        "seven_day_reset_at": seven.get("resets_at"),
    }
    return result


def _remaining(raw_used):
    try:
        return max(0, min(100, 100 - round(float(raw_used))))
    except (TypeError, ValueError):
        return 0


def _claude_extra_usage(data):
    claude = data.get("claude", {})
    extra = claude.get("extra_usage", {}) if isinstance(claude, dict) else {}
    if not isinstance(extra, dict):
        return None
    cents = extra.get("used_credits")
    # Claude reports null credits when extra usage is disabled; that means no
    # extra-use balance has been consumed, so render a concrete zero.
    if cents is None and extra.get("is_enabled") is False:
        return "0"
    try:
        amount = float(cents) / 100
    except (TypeError, ValueError):
        return None
    if amount < 0:
        return None
    if abs(amount) < 0.005:
        return "0"
    return f"{amount:,.2f}" if abs(amount-round(amount)) >= 0.005 else f"{amount:,.0f}"


def _minutes_until(reset):
    parsed = _parse_time(reset)
    if not parsed:
        return None
    return max(0, round((parsed - datetime.now(timezone.utc)).total_seconds() / 60))


def _reset_caption(reset, reset_at=None):
    mins = _minutes_until(reset_at or reset)
    if mins is None:
        return f"Đặt lại: {reset or '—'}"
    return f"Đặt lại sau {mins // 60} giờ {mins % 60:02d} phút  ·  {reset}"


def account_credit(data):
    """Return an explicitly supplied account credit balance; never guess one."""
    sources = [data, data.get("account", {}), data.get("codex", {})]
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in ("credit", "credits", "credit_balance", "creditBalance"):
            value = source.get(key)
            if isinstance(value, dict):
                if value.get("unlimited"):
                    return "∞"
                value = value.get("balance", value.get("remaining"))
            if isinstance(value, (int, float, str)) and str(value).strip():
                try:
                    return str(int(float(value) + 0.5))
                except (TypeError, ValueError, OverflowError):
                    return str(value).strip()
    return None


def _pos_time(value):
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        # Pancake order timestamps are UTC; some API responses omit the Z suffix.
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return "—"
    local = parsed.astimezone(timezone(timedelta(hours=7)))
    now = datetime.now(timezone(timedelta(hours=7)))
    if local.date() == now.date():
        return local.strftime("%H:%M")
    if local.date() == (now.date() - timedelta(days=1)):
        return local.strftime("%H:%M") + " hôm qua"
    return local.strftime("%H:%M %d/%m")


def _money_vnd(value):
    if value is None:
        return "— đ"
    try:
        return f"{int(Decimal(str(value))):,}".replace(",", ".") + " đ"
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        return "— đ"


def _pos_sales(pos, orders, visible_count):
    """Use the bridge's aggregate; fall back to sample order values for previews."""
    if pos.get("total_sales") is not None:
        try:
            return Decimal(str(pos["total_sales"]))
        except (InvalidOperation, TypeError, ValueError):
            return None
    values = []
    for order in orders[:visible_count]:
        raw = order.get("total_price")
        if raw is None:
            continue
        try:
            values.append(Decimal(str(raw)))
        except (InvalidOperation, TypeError, ValueError):
            continue
    return sum(values, Decimal(0)) if values else None


def _carrier(order):
    value = str(order.get("carrier", "") or "").lower()
    if "ghn" in value or "giao hàng nhanh" in value:
        return "GHN"
    if "shopee" in value or "spx" in value:
        return "SPX"
    if "viettel" in value or "vtp" in value:
        return "VTP"
    if "j&t" in value or "jt express" in value:
        return "J&T"
    if "ghtk" in value or "tiết kiệm" in value:
        return "GHTK"
    return value.upper()[:6] if value else "—"


def _status(order):
    localized = {
        0: "Mới", 17: "Chờ xác nhận", 11: "Chờ hàng", 12: "Chờ in",
        13: "Đã in", 20: "Đã đặt hàng", 1: "Đã xác nhận",
        8: "Đang đóng hàng", 9: "Chờ chuyển hàng", 2: "Đã gửi hàng",
        3: "Đã nhận", 16: "Đã thu tiền", 4: "Đang hoàn",
        15: "Hoàn một phần", 5: "Đã hoàn", 6: "Đã hủy", 7: "Đã xóa",
    }
    try:
        status_code = int(order.get("status"))
    except (TypeError, ValueError):
        status_code = None
    if status_code in localized:
        return localized[status_code]
    return str(order.get("status_name", "") or "Không rõ").strip()


def render(data, output):
    """Render the reference layout below the untouched native Kindle status bar."""
    image = Image.new("L", (WIDTH*SCALE, HEIGHT*SCALE), WHITE)
    d = ImageDraw.Draw(image)
    usage = normalize_usage(data)
    orders = data.get("pos", {}).get("orders", data.get("pos_orders", []))
    orders = orders if isinstance(orders, list) else []
    provider_usage = {
        "CLAUDE": normalize_usage(data, "claude"),
        "CODEX": normalize_usage(data, "codex"),
    }

    # Reference layout: leave the first 64 px for Kindle's native status bar.
    left, right = 8, WIDTH - 8
    credit = account_credit(data)
    extra_credit = _claude_extra_usage(data)
    credit_x, credit_y, credit_w, credit_h = 880, 207, 180, 129

    # Claude is intentionally first; Codex follows in the second row.
    # Each provider row pairs its 5-hour and 7-day remaining limits.
    meter_xs, meter_w = 182, 330
    for row, provider in enumerate(("CLAUDE", "CODEX")):
        info = provider_usage[provider]
        y = 78 + row*142
        if row:
            rule(d, (10, y-12, 868, y-12), 210, 1)
        text(d, (12, y+5), provider, 23, True)
        for col, (key, label, reset_key) in enumerate((
            ("session_5h_percent", "5 GIỜ", "session_5h_reset"),
            ("seven_day_percent", "7 NGÀY", "seven_day_reset"),
        )):
            x = meter_xs + col*346
            raw = info.get(key)
            if raw is not None and provider == "CLAUDE":
                display_pct = max(0, min(100, round(float(raw))))
                percentage_label = f"ĐÃ DÙNG {display_pct}%"
            else:
                display_pct = _remaining(raw) if raw is not None else None
                percentage_label = f"CÒN {display_pct}%" if display_pct is not None else "CÒN —"
            text(d, (x, y+2), label, 21, True)
            text(d, (x+meter_w, y+2), percentage_label, 20, True, DARK, anchor="rt")
            bar(d, x, y+40, meter_w, 27, display_pct if display_pct is not None else 0)
            reset = info.get(reset_key, "—")
            text(d, (x, y+82), f"Đặt lại: {reset}", 20, False, DARK)

    # Claude's extra-usage amount sits directly above the separate Credit balance.
    extra_x, extra_y, extra_w, extra_h = 880, 78, 180, 120
    d.rounded_rectangle((extra_x*SCALE, extra_y*SCALE, (extra_x+extra_w)*SCALE,
                         (extra_y+extra_h)*SCALE), radius=12*SCALE,
                        outline=BLACK, width=2*SCALE)
    text(d, (extra_x+extra_w/2, extra_y+16), "US$", 28, True, anchor="mt")
    text(d, (extra_x+extra_w/2, extra_y+78), extra_credit if extra_credit is not None else "—",
         46, True, anchor="mm")

    d.rounded_rectangle((credit_x*SCALE, credit_y*SCALE, (credit_x+credit_w)*SCALE,
                         (credit_y+credit_h)*SCALE), radius=12*SCALE,
                        outline=BLACK, width=3*SCALE)
    text(d, (credit_x+credit_w/2, credit_y+15), "Credit", 25, True, anchor="mt")
    text(d, (credit_x+credit_w/2, credit_y+83), credit if credit is not None else "—",
         56, True, anchor="mm")

    # POS order table below the quota meters; creation time replaces amount.
    pos = data.get("pos", {}) if isinstance(data.get("pos", {}), dict) else {}
    row_y, row_h = 474, 64
    max_rows = max(0, (HEIGHT - row_y - 12) // row_h)
    visible_orders = orders[:max_rows]
    total_sales = _pos_sales(pos, orders, max_rows)
    section_text(d, (left+2, 340), "DOANH SỐ:", 39, True)
    section_text(d, (825, 340), _money_vnd(total_sales), 39, True, anchor="rt")
    rule(d, (left+8, 398, right-8, 398), 110, 3)
    header_y, header_h = 410, 54
    # Keep order IDs and carrier on the left, creation time in the center, and status on the right.
    x1, x2, x3 = 500, 508, 770
    d.rectangle((14*SCALE, header_y*SCALE, 1058*SCALE, (header_y+header_h)*SCALE), fill=240)
    text(d, (42, header_y+17), "ID", 18, True)
    text(d, (438, header_y+17), "VC", 18, True, anchor="mt")
    text(d, ((x2+x3)/2, header_y+17), "Thời gian tạo", 24, True, anchor="mt")
    text(d, (1046, header_y+17), "Trạng thái", 24, True, anchor="rt")

    if not orders:
        err = pos.get("error") or data.get("pos_error")
        label = "Lỗi đồng bộ POS — kiểm tra Apps Script" if err else "Chưa có đơn hàng POS."
        section_text(d, (left+12, row_y+14), label, 24, False, MID)
    for index, order in enumerate(visible_orders):
        y = row_y + index*row_h
        row_fill = 248 if index % 2 == 0 else WHITE
        d.rectangle((14*SCALE, y*SCALE, x1*SCALE, (y+row_h-2)*SCALE), fill=row_fill)
        d.rectangle((x2*SCALE, y*SCALE, 1058*SCALE, (y+row_h-2)*SCALE), fill=row_fill)
        order_id = text_fit(d, order.get("id", "—"), 320, 25, False)
        text(d, (42, y+14), order_id, 25, False, 48)
        carrier = _carrier(order)
        badge_fill = 128 if carrier in {"GHN", "GHTK"} else 48
        badge_width = max(72, min(112, int(d.textlength(carrier, font=font(22, True))/SCALE)+28))
        bx, by = 382, y+12
        d.rounded_rectangle((bx*SCALE, by*SCALE, (bx+badge_width)*SCALE, (by+45)*SCALE),
                            radius=7*SCALE, fill=badge_fill)
        text(d, (bx+badge_width/2, by+22), carrier, 21, True, WHITE, anchor="mm")
        text(d, ((x2+x3)/2, y+15), _pos_time(order.get("inserted_at")), 22, False, BLACK, anchor="mt")
        status = text_fit(d, _status(order), 220, 21, True)
        sw = min(240, max(108, int(d.textlength(status, font=font(21, True))/SCALE)+30))
        sx = 1058-sw-4
        st = status.lower()
        status_fill = 48 if "xác nhận" in st or "đã nhận" in st else 128 if "gửi hàng" in st or "đóng hàng" in st else 178 if "mới" in st or "chờ" in st else 82 if "hủy" in st or "xóa" in st else 110
        d.rounded_rectangle((sx*SCALE, (y+8)*SCALE, (sx+sw)*SCALE, (y+54)*SCALE),
                            radius=7*SCALE, fill=status_fill)
        text(d, (sx+sw/2, y+31), status, 20, True, WHITE, anchor="mm")
        rule(d, (14, y+row_h-2, x1, y+row_h-2), 225, 1)
        rule(d, (x2, y+row_h-2, 1058, y+row_h-2), 225, 1)

    # Calendar sections are intentionally omitted from this Kindle dashboard.

    # FBInk places this cropped content at y=STATUSBAR_HEIGHT, leaving the
    # native Kindle status area intact and updating its clock/battery itself.
    displayed = image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    displayed.crop((0, STATUSBAR_HEIGHT, WIDTH, HEIGHT)).save(output, format="PNG", optimize=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", nargs="?", help="JSON input file; defaults to sample-data.json")
    parser.add_argument("output_pos", nargs="?", help="output PNG when using positional sample mode")
    parser.add_argument("--url", default=os.environ.get("GAS_WEBAPP_URL"), help="Apps Script Web App URL")
    parser.add_argument("--token", default=os.environ.get("GAS_READ_TOKEN"), help="Apps Script read token")
    parser.add_argument("--output", help="output PNG path")
    args = parser.parse_args()
    if args.url:
        if not args.token:
            parser.error("--token is required with --url")
        url = args.url + "?" + urllib.parse.urlencode({"token":args.token})
        with urllib.request.urlopen(url, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        if not data.get("ok", True):
            raise RuntimeError("Apps Script returned an error response")
        secret_path = os.environ.get("PAGES_SECRET_PATH", "")
        if not secret_path or "/" in secret_path or "\\" in secret_path or secret_path in {".", ".."}:
            raise RuntimeError("PAGES_SECRET_PATH must be one non-empty URL path segment")
        output_path = Path(args.output or (Path("site") / secret_path / "dash.png"))
    else:
        data_path = Path(args.input) if args.input else Path(__file__).with_name("sample-data.json")
        output_path = Path(args.output or args.output_pos or Path(__file__).with_name("dashboard-demo.png"))
        data = json.loads(data_path.read_text(encoding="utf-8-sig"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    render(data, output_path)
    print("Live dashboard rendered successfully." if args.url else output_path.resolve())


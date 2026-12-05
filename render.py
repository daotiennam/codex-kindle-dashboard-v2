from __future__ import annotations

import json
import argparse
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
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


def normalize_usage(data):
    usage = data.get("usage", {})
    if "weekly_percent" in usage:
        return dict(usage)
    codex = data.get("codex") or data.get("codex_usage") or data.get("codexUsage") or {}
    if not isinstance(codex, dict):
        return {}
    five = _window(codex, {"5h", "five_hour"})
    seven = _window(codex, {"7d", "seven_day"})
    weekly_pct = float(seven.get("pct", seven.get("percent", 0)) or 0)
    five_pct = float(five.get("pct", five.get("percent", 0)) or 0)
    # Vietnam has used UTC+07:00 without daylight-saving transitions.
    # A fixed offset also keeps rendering self-contained on Windows, where
    # `zoneinfo` needs an extra tzdata package.
    tz = timezone(timedelta(hours=7))

    def formatted_reset(window):
        reset = _parse_time(window.get("resets_at"))
        return reset.astimezone(tz).strftime("%d/%m · %H:%M") if reset else "—"

    result = {
        "weekly_percent": round(weekly_pct),
        "session_5h_percent": round(five_pct),
        "session_5h_reset": formatted_reset(five),
        "seven_day_percent": round(weekly_pct),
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


def render(data, output):
    """Render the reference layout below the untouched native Kindle status bar."""
    image = Image.new("L", (WIDTH*SCALE, HEIGHT*SCALE), WHITE)
    d = ImageDraw.Draw(image)
    usage = normalize_usage(data)
    calendar = data.get("calendar", {})
    today = calendar.get("today", []) or []
    tomorrow = calendar.get("tomorrow", []) or []
    tasks = [task for task in data.get("tasks", []) if not task.get("completed", False)]
    today_label = data.get("calendar_today_label", "LỊCH HÔM NAY")
    tomorrow_label = data.get("tomorrow_label", "NGÀY MAI")
    five_left = _remaining(usage.get("session_5h_percent", 0))
    week_left = _remaining(usage.get("seven_day_percent", usage.get("weekly_percent", 0)))
    five_reset = usage.get("session_5h_reset", "—")
    week_reset = usage.get("seven_day_reset", "—")
    now = datetime.now(timezone(timedelta(hours=7)))

    # Reserve the first 64 px for the Kindle's own time, Wi-Fi, and battery bar.
    left, right = 24, WIDTH - 24
    credit = account_credit(data)
    credit_x, credit_w = WIDTH - 180, 156

    # Quotas follow the supplied two-row composition; remaining means quota left.
    text(d, (left, 76), "PHIÊN 5 GIỜ", 37, True)
    text(d, (right-180, 76), f"CÒN {five_left}%", 37, True, DARK, anchor="ra")
    bar(d, left, 126, right - left, 26, five_left)
    text(d, (left, 186), f"Đặt lại: {five_reset}", 27, False, DARK)

    text(d, (left, 246), "TUẦN 7 NGÀY", 37, True)
    text(d, (credit_x - 24, 246), f"CÒN {week_left}%", 37, True, DARK, anchor="ra")
    bar(d, left, 296, credit_x - left - 8, 26, week_left)
    text(d, (left, 356), f"Đặt lại: {week_reset}", 27, False, DARK)

    # Keep the requested account-credit slot, but do not invent a balance if
    # the connected Codex account does not provide one in its usage response.
    rule(d, (credit_x, 222, WIDTH-8, 222), BLACK, 1)
    rule(d, (WIDTH-8, 222, WIDTH-8, 336), BLACK, 1)
    rule(d, (credit_x, 336, WIDTH-8, 336), BLACK, 1)
    rule(d, (credit_x, 222, credit_x, 336), BLACK, 1)
    text(d, (credit_x + credit_w/2, 258), "SỐ DƯ TÀI KHOẢN", 11, True, anchor="mt")
    text(d, (credit_x+78, 306), f"{credit} credit" if credit is not None else "— credit",
         19, True, anchor="mm")

    rule(d, (0, 398, WIDTH, 398), LIGHT, 2)

    # Tasks use full-width rows with legible type and generous touch-like spacing.
    overdue = sum(1 for task in tasks if task.get("overdue"))
    count = f"{len(tasks)} việc" + (f" · {overdue} quá hạn" if overdue else "")
    section_text(d, (left+4, 450), "VIỆC CẦN LÀM", 34, True)
    section_text(d, (right-4, 456), count, 22, False, DARK, anchor="ra")
    rule(d, (left+4, 497, right-4, 497), BLACK, 2)
    task_y = 518
    if not tasks:
        section_text(d, (left+6, task_y), "Không có việc đang mở.", 27, False, MID)
    for task in tasks[:4]:
        title_lines = wrap_section_text(d, task.get("title", ""), right-left-64, 27)
        row_height = max(68, len(title_lines) * 44 + 24)
        checkbox_size = 30
        checkbox_x = left + 8
        checkbox_y = task_y + (row_height-checkbox_size)//2
        d.rectangle((checkbox_x*SCALE, checkbox_y*SCALE,
                     (checkbox_x+checkbox_size)*SCALE, (checkbox_y+checkbox_size)*SCALE),
                    outline=BLACK, width=2*SCALE)
        for line_number, title_line in enumerate(title_lines):
            section_text(d, (left+52, task_y+line_number*44), title_line, 27)
        if task.get("overdue"):
            section_text(d, (right-4, task_y), "QUÁ HẠN", 17, True, BLACK, anchor="ra")
        rule(d, (left+4, task_y+row_height-14, right-4, task_y+row_height-14), LIGHT, 1)
        task_y += row_height

    tasks_divider_y = max(692, task_y+22)
    rule(d, (0, tasks_divider_y, WIDTH, tasks_divider_y), LIGHT, 2)
    section_text(d, (left+6, 850), "LỊCH HÔM NAY", 34, True)
    section_text(d, (right-4, 858), today_label, 23, True, DARK, anchor="ra")
    rule(d, (left+6, 896, right-4, 896), BLACK, 2)
    if today:
        y = 918
        for event in today[:4]:
            event_time = str(event.get("time", ""))
            section_text(d, (left+6, y), event_time, 25, True)
            section_text(d, (left+112, y), section_text_fit(d, event.get("title", ""), WIDTH-left-132, 25), 25)
            rule(d, (left+6, y+48, right-4, y+48), LIGHT, 1)
            y += 58
    else:
        section_text(d, (left+6, 918), "Không có sự kiện nào.", 27, False, MID)

    next_day_heading = tomorrow_label.upper()
    if not next_day_heading.startswith("NGÀY MAI"):
        next_day_heading = f"NGÀY MAI · {next_day_heading}"
    section_text(d, (left+6, 1320), next_day_heading, 28, True, MID)
    rule(d, (left+6, 1362, right-4, 1362), MID, 2)
    if tomorrow:
        event = tomorrow[0]
        value = f"{event.get('time', '')}  {event.get('title', '')}".strip()
        section_text(d, (left+6, 1370), section_text_fit(d, value, WIDTH-left-40, 25), 25, False, MID)
    else:
        section_text(d, (left+6, 1370), "Chưa có lịch.", 25, False, MID)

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


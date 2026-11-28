"""Render the profile cards from the contribution calendar visible to the public."""

import re
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen


CALENDAR = "https://github.com/users/mmdbazooka/contributions"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
DAY = timedelta(days=1)
WINDOW = 365
THEMES = {
    "dark": ("#10141C", "#171F2C", "#30384A", "#F3F3EE", "#AEB9CA", "#91A1FF"),
    "light": ("#F0F1EE", "#FAFBF9", "#CFD2D8", "#151922", "#505C70", "#334CE0"),
}


class ContributionCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}
        self.labels = {}
        self.tooltip = None

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "td" and "ContributionCalendar-day" in attrs.get("class", "").split():
            day = date.fromisoformat(attrs["data-date"])
            if day in self.days:
                raise ValueError(f"Duplicate calendar date: {day}")
            self.days[day] = (attrs["id"], int(attrs["data-level"]))
        if tag == "tool-tip":
            self.tooltip = attrs.get("for")
            if self.tooltip:
                self.labels[self.tooltip] = ""

    def handle_data(self, data):
        if self.tooltip:
            self.labels[self.tooltip] += data

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.tooltip = None


def read_calendar(html, today):
    parser = ContributionCalendar()
    parser.feed(html)
    end = max(parser.days, default=today - 2 * DAY)
    if end not in (today, today - DAY):
        raise ValueError("The public contribution calendar is missing or stale")

    counts = {}
    for offset in range(WINDOW - 1, -1, -1):
        day = end - offset * DAY
        if day not in parser.days:
            raise ValueError(f"Missing calendar date: {day}")
        element_id, level = parser.days[day]
        label = parser.labels.get(element_id, "").strip()
        match = re.match(r"^(No|[0-9][0-9,]*)\s+contributions?\s+on\b", label)
        if not match:
            raise ValueError(f"Missing contribution count for {day}")
        value = match[1]
        count = 0 if value == "No" else int(value.replace(",", ""))
        if level not in range(5) or (level == 0) != (count == 0):
            raise ValueError(f"Contribution count disagrees with the calendar for {day}")
        counts[day] = count
    return counts


def streaks(counts):
    end = max(counts)
    current_end = end if counts[end] else end - DAY
    current_start = current_end
    while counts.get(current_start, 0):
        current_start -= DAY
    current_days = (current_end - current_start).days

    longest_days = run_days = 0
    longest_end = end
    for day, count in counts.items():
        run_days = run_days + 1 if count else 0
        if run_days and run_days >= longest_days:
            longest_days, longest_end = run_days, day

    return (current_days, current_end), (longest_days, longest_end)


def streak_details(streak):
    length, end = streak
    if not length:
        return "0 days", "No active days"
    start = end - (length - 1) * DAY
    start_label = f"{start:%b} {start.day}"
    end_label = f"{end:%b} {end.day}"
    if start.year != end.year:
        start_label += f", {start.year}"
        end_label += f", {end.year}"
    period = start_label if start == end else f"{start_label} – {end_label}"
    unit = "day" if length == 1 else "days"
    return f"{length} {unit}", period


def render_svg(theme, mobile, counts):
    background, panel, border, text, muted, accent = THEMES[theme]
    width, height, inset = (600, 590, 36) if mobile else (1200, 344, 44)
    panel_width = width - 2 * inset if mobile else (width - 2 * inset - 40) / 3
    current, longest = streaks(counts)
    metrics = [
        ("CONTRIBUTIONS", f"{sum(counts.values()):,}", "Last 365 days"),
        ("CURRENT STREAK", *streak_details(current)),
        ("LONGEST STREAK", *streak_details(longest)),
    ]
    description = (
        f"{metrics[0][1]} contributions in the last 365 days. "
        f"Current streak: {metrics[1][1]}. Longest streak: {metrics[2][1]}."
    )
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" fill="none" role="img" aria-labelledby="title desc">',
        "  <title id=\"title\">Contribution streak</title>",
        f'  <desc id="desc">{description}</desc>',
        '  <defs>',
        '    <radialGradient id="glow">',
        '      <stop stop-color="#425BFF" stop-opacity=".12"/>',
        '      <stop offset="1" stop-color="#425BFF" stop-opacity="0"/>',
        '    </radialGradient>',
        f'    <clipPath id="clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="22"/></clipPath>',
        '  </defs>',
        '  <style>text{font-family:Arial,Helvetica,sans-serif}</style>',
        f'  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="22" fill="{background}" stroke="{border}"/>',
        '  <g clip-path="url(#clip)">',
        f'    <circle cx="{width - 40}" cy="0" r="330" fill="url(#glow)"/>',
        f'    <text x="{inset}" y="{43 if mobile else 45}" fill="{accent}" font-size="{20 if mobile else 18}" font-weight="700" letter-spacing="1">GITHUB ACTIVITY</text>',
        f'    <text x="{inset}" y="99" fill="{text}" font-size="{34 if mobile else 36}" font-weight="700">Contribution streak</text>',
    ]
    panel_height = 126 if mobile else 150
    for index, (label, value, detail) in enumerate(metrics):
        x = inset if mobile else inset + index * (panel_width + 20)
        y = 138 + index * (panel_height + 18) if mobile else 158
        svg.extend([
            f'    <rect x="{x:.2f}" y="{y}" width="{panel_width:.2f}" height="{panel_height}" rx="15" fill="{panel}" stroke="{border}"/>',
            f'    <text x="{x + 24:.2f}" y="{y + 34}" fill="{accent}" font-size="20" font-weight="700">{label}</text>',
            f'    <text x="{x + 24:.2f}" y="{y + 78}" fill="{text}" font-size="36" font-weight="700">{value}</text>',
            f'    <text x="{x + 24:.2f}" y="{y + (109 if mobile else 117)}" fill="{muted}" font-size="{24 if mobile else 23}">{detail}</text>',
        ])
    svg.extend(["  </g>", "</svg>", ""])
    return "\n".join(svg)


def main():
    today = datetime.now(timezone.utc).date()
    request = Request(CALENDAR, headers={
        "Accept-Language": "en",
        "User-Agent": "mmdbazooka-profile-streak",
    })
    with urlopen(request, timeout=25) as response:
        counts = read_calendar(response.read().decode("utf-8"), today)
    for theme in THEMES:
        for mobile in (False, True):
            size = "-mobile" if mobile else ""
            (ASSETS / f"streak{size}-{theme}.svg").write_text(
                render_svg(theme, mobile, counts), encoding="utf-8", newline="\n"
            )


if __name__ == "__main__":
    main()

"""
BMS Ticket Checker — CI/Headless mode for GitHub Actions.
Runs once, checks all configured watches, emails on changes.
State is persisted via a JSON artifact.

Configure via environment variables or edit the CONFIG below.
"""

import os
import re
import sys
import json
from html import escape
from datetime import datetime
from dataclasses import dataclass, field
from urllib.parse import urlparse
import requests
import smtplib
from email.message import EmailMessage

# ──────────────────────────────────────────────────────────────────────
# CONFIGURATION — edit these or set via env vars
# ──────────────────────────────────────────────────────────────────────
CONFIG = {
    "url": os.getenv(
        "BMS_URL",
        "https://in.bookmyshow.com/movies/kasaragod/avengers-doomsday-3d-kasaragod/buytickets/ET00526289"
    ),
    "dates": os.getenv(
        "BMS_DATES",
        "20261217,20261218,20261219,20261220,20261221,20261222,20261223"
    ),          # comma-separated YYYYMMDD, empty = from URL
    "theatre": os.getenv("BMS_THEATRE", "MovieMax"),  # MovieMax-only substring filter
    "time_period": os.getenv("BMS_TIME", ""),      # e.g. "evening,night", empty = all
}

ICLOUD_EMAIL = os.getenv("ICLOUD_EMAIL", "").strip()
ICLOUD_APP_PASSWORD = os.getenv("ICLOUD_APP_PASSWORD", "").strip()
ICLOUD_SMTP_HOST = "smtp.mail.me.com"
ICLOUD_SMTP_PORT = 587

STATE_FILE = "bms_state.json"

# ──────────────────────────────────────────────────────────────────────
# CONSTANTS
# ──────────────────────────────────────────────────────────────────────
AVAIL_STATUS_MAP = {
    "0": ("SOLD OUT",    "🔴"),
    "1": ("ALMOST FULL", "🟡"),
    "2": ("FILLING FAST","🟠"),
    "3": ("AVAILABLE",   "🟢"),
}

DATE_STYLE_MAP = {
    "date-selected": "BOOKABLE",
    "date-disabled": "NOT_OPEN",
    "date-default":  "AVAILABLE",
}

TIME_PERIODS = {
    "morning":   (600, 1200),
    "afternoon": (1200, 1600),
    "evening":   (1600, 1900),
    "night":     (1900, 2400),
}

REGION_MAP = {
    # Candidate API region header for the /kasa/ city route.
    # A successful live response is still required to validate it.
    "kasaragod":  ("KASA", "kasaragod", "12.49838", "74.98959", "tdjr47mb2"),
    "chennai":    ("CHEN",   "chennai",    "13.056", "80.206", "tf3"),
    "mumbai":     ("MUMBAI", "mumbai",     "19.076", "72.878", "te7"),
    "delhi-ncr":  ("NCR",    "delhi-ncr",  "28.613", "77.209", "ttn"),
    "delhi":      ("NCR",    "delhi-ncr",  "28.613", "77.209", "ttn"),
    "bengaluru":  ("BANG",   "bengaluru",  "12.972", "77.594", "tdr"),
    "bangalore":  ("BANG",   "bengaluru",  "12.972", "77.594", "tdr"),
    "hyderabad":  ("HYD",    "hyderabad",  "17.385", "78.487", "tep"),
    "kolkata":    ("KOLK",   "kolkata",    "22.573", "88.364", "tun"),
    "pune":       ("PUNE",   "pune",       "18.520", "73.856", "te2"),
    "kochi":      ("KOCH",   "kochi",      "9.932",  "76.267", "t9z"),
}


# ─────────────────────────────────────���────────────────────────────────
# DATA
# ──────────────────────────────────────────────────────────────────────
@dataclass
class CatInfo:
    name: str
    price: str
    status: str

@dataclass
class ShowInfo:
    venue_code: str
    venue_name: str
    session_id: str
    date_code: str
    time: str
    time_code: str
    screen_attr: str
    categories: list[CatInfo] = field(default_factory=list)

@dataclass
class DateInfo:
    date_code: str
    status: str


# ──────────────────────────────────────────────────────────────────────
# URL PARSER + REGION RESOLVER
# ──────────────────────────────────────────────────────────────────────
def parse_bms_url(url):
    path = urlparse(url).path.strip("/")
    parts = path.split("/")
    result = {"event_code": None, "date_code": None, "region_slug": None}
    for p in parts:
        if re.match(r"^ET\d{8,}$", p):
            result["event_code"] = p
        elif re.match(r"^\d{8}$", p):
            result["date_code"] = p
    if "movies" in parts:
        idx = parts.index("movies")
        if idx + 1 < len(parts):
            result["region_slug"] = parts[idx + 1]
    return result


def resolve_region(slug):
    key = (slug or "").lower().strip()
    if key not in REGION_MAP:
        raise ValueError(
            f"Unsupported BookMyShow region '{key}'. "
            "Add a verified region code and coordinates before monitoring it."
        )
    return REGION_MAP[key]


# ──────────────────────────────────────────────────────────────────────
# BMS API
# ──────────────────────────────────────────────────────────────────────
API_URL = (
    "https://in.bookmyshow.com/api/movies-data/v4/"
    "showtimes-by-event/primary-dynamic"
)


def fetch_bms(event_code, date_code, region_code, region_slug,
              lat, lon, geohash):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/145.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": (
            f"https://in.bookmyshow.com/movies/"
            f"{region_slug}/buytickets/{event_code}/"
        ),
        "sec-ch-ua": '"Chromium";v="145", "Not:A-Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"macOS"',
        "x-app-code": "WEB",
        "x-region-code": region_code,
        "x-region-slug": region_slug,
        "x-geohash": geohash,
        "x-latitude": lat,
        "x-longitude": lon,
        "x-location-selection": "manual",
        "x-lsid": "",
    }
    params = {
        "eventCode": event_code,
        "dateCode": date_code or "",
        "isDesktop": "true",
        "regionCode": region_code,
        "xLocationShared": "false",
        "memberId": "", "lsId": "", "subCode": "",
        "lat": lat, "lon": lon,
    }
    try:
        resp = requests.get(API_URL, headers=headers,
                            params=params, timeout=15)
        if resp.status_code == 200:
            return resp.json()
        print(f"  HTTP {resp.status_code}")
    except requests.RequestException as e:
        print(f"  Request failed: {e}")
    return None


# ──────────────────────────────────────────────────────────────────────
# PARSERS
# ──────────────────────────────────────────────────────────────────────
def parse_movie_info(data):
    info = {"name": "Unknown Movie", "language": ""}
    for w in data.get("data", {}).get("topStickyWidgets", []):
        if w.get("type") == "horizontal-text-list":
            for item in w.get("data", []):
                for row in item.get("leftText", {}).get("data", []):
                    for c in row.get("components", []):
                        if "•" in c.get("text", ""):
                            info["language"] = c["text"].strip()
    bs = data.get("data", {}).get("bottomSheetData", {})
    for w in bs.get("format-selector", {}).get("widgets", []):
        if w.get("type") == "vertical-text-list":
            for d in w.get("data", []):
                if d.get("styleId") == "bottomsheet-subtitle":
                    info["name"] = d.get("text", info["name"])
    return info


def parse_dates(data):
    dates = []
    for w in data.get("data", {}).get("topStickyWidgets", []):
        if w.get("type") != "horizontal-block-list":
            continue
        for item in w.get("data", []):
            texts = item.get("data", [])
            if len(texts) >= 3:
                style = item.get("styleId", "")
                dates.append(DateInfo(
                    date_code=item.get("id", ""),
                    status=DATE_STYLE_MAP.get(style, "UNKNOWN"),
                ))
    return dates


def parse_shows(data):
    shows = []
    for w in data.get("data", {}).get("showtimeWidgets", []):
        if w.get("type") != "groupList":
            continue
        for g in w.get("data", []):
            if g.get("type") != "venueGroup":
                continue
            for card in g.get("data", []):
                if card.get("type") != "venue-card":
                    continue
                addl = card.get("additionalData", {})
                vname = addl.get("venueName", "Unknown")
                vcode = addl.get("venueCode", "")

                for st in card.get("showtimes", []):
                    sa = st.get("additionalData", {})
                    date_code = str(
                        sa.get("showDateCode", "")
                        or sa.get("dateCode", "")
                    ).strip()
                    if not date_code and re.match(
                            r"^\d{8}", sa.get("cutOffDateTime", "")):
                        date_code = sa["cutOffDateTime"][:8]

                    show = ShowInfo(
                        venue_code=vcode,
                        venue_name=vname,
                        session_id=sa.get("sessionId", ""),
                        date_code=date_code,
                        time=st.get("title", ""),
                        time_code=sa.get("showTimeCode", ""),
                        screen_attr=(st.get("screenAttr", "")
                                     or sa.get("attributes", "")),
                    )
                    for cat in sa.get("categories", []):
                        ca = str(cat.get("availStatus", ""))
                        lbl, _ = AVAIL_STATUS_MAP.get(ca, ("UNKNOWN", ""))
                        show.categories.append(CatInfo(
                            name=cat.get("priceDesc", ""),
                            price=cat.get("curPrice", "0"),
                            status=ca,
                        ))
                    shows.append(show)
    return shows


# ──────────────────────────────────────────────────────────────────────
# FILTERING
# ──────────────────────────────────────────────────────────────────────
def filter_shows(shows, theatre_filter, time_periods, date_codes):
    result = []
    kws = [k.strip().lower() for k in theatre_filter.split(",")
           if k.strip()] if theatre_filter else []
    periods = [p.strip().lower() for p in time_periods.split(",")
               if p.strip()] if time_periods else []
    dates_set = set(d.strip() for d in date_codes.split(",")
                    if d.strip()) if date_codes else set()

    for s in shows:
        # Theatre filter
        if kws:
            name_lower = s.venue_name.lower()
            if not any(k in name_lower for k in kws):
                continue

        # Date filter
        if dates_set and s.date_code and s.date_code not in dates_set:
            continue

        # Time period filter
        if periods:
            try:
                tc = int(s.time_code)
            except ValueError:
                tc = 0
            matched = False
            for p in periods:
                if p in TIME_PERIODS:
                    lo, hi = TIME_PERIODS[p]
                    if lo <= tc < hi:
                        matched = True
                        break
            if not matched:
                continue

        result.append(s)
    return result


# ──────────────────────────────────────────────────────────────────────
# STATE (for change detection between runs)
# ──────────────────────────────────────────────────────────────────────
def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def build_state(shows, dates):
    """Build a comparable state dict."""
    show_state = {}
    for s in shows:
        for c in s.categories:
            key = f"{s.venue_code}|{s.session_id}|{s.date_code}|{c.name}"
            show_state[key] = {
                "venue": s.venue_name,
                "venue_code": s.venue_code,
                "session_id": s.session_id,
                "time": s.time,
                "time_code": s.time_code,
                "date": s.date_code,
                "cat": c.name,
                "price": c.price,
                "status": c.status,
                "screen_attr": s.screen_attr,
                "booking_url": CONFIG["url"],
            }

    date_state = {
        d.date_code: d.status for d in dates
    }

    return {"shows": show_state, "dates": date_state}


def detect_changes(old_state, new_state):
    changes = []

    old_dates = old_state.get("dates", {})
    new_dates = new_state.get("dates", {})
    for dc, status in sorted(new_dates.items()):
        if old_dates.get(dc) == "NOT_OPEN" and status in ("BOOKABLE", "AVAILABLE"):
            changes.append(f"NEW DATE OPENED: {dc}")

    old_shows = old_state.get("shows", {})
    new_shows = new_state.get("shows", {})

    # Alert on new categories only when the category is bookable.
    for key in sorted(set(new_shows) - set(old_shows)):
        show = new_shows[key]
        if show.get("status") in ("1", "2", "3"):
            changes.append(
                f"NEW BOOKABLE SHOW: {show['venue']} {show['time']} "
                f"[{show['date']}] — {show['cat']} Rs.{show['price']}"
            )

    # Detect material changes to a previously known show/category.
    for key in sorted(set(old_shows) & set(new_shows)):
        old_show, new_show = old_shows[key], new_shows[key]

        if old_show.get("time") != new_show.get("time"):
            changes.append(
                f"SHOWTIME CHANGED: {new_show['venue']} "
                f"{old_show.get('time', '?')} → {new_show['time']} "
                f"[{new_show['date']}]"
            )

        if old_show.get("screen_attr", "") != new_show.get("screen_attr", ""):
            changes.append(
                f"SCREEN/FORMAT CHANGED: {new_show['venue']} "
                f"{new_show['time']} [{new_show['date']}] — "
                f"{old_show.get('screen_attr') or 'not stated'} → "
                f"{new_show.get('screen_attr') or 'not stated'}"
            )

        if old_show.get("price") != new_show.get("price"):
            changes.append(
                f"PRICE CHANGED: {new_show['venue']} {new_show['time']} "
                f"[{new_show['date']}] — {new_show['cat']} "
                f"Rs.{old_show.get('price')} → Rs.{new_show.get('price')}"
            )

        if old_show.get("status") == "0" and new_show.get("status") in ("1", "2", "3"):
            label, _ = AVAIL_STATUS_MAP.get(new_show["status"], ("AVAILABLE", ""))
            changes.append(
                f"BOOKING AVAILABLE AGAIN: {new_show['venue']} "
                f"{new_show['time']} [{new_show['date']}] — "
                f"{new_show['cat']} ({label})"
            )

    return changes

# ──────────────────────────────────────────────────────────────────────
# EMAIL NOTIFICATION (Resend)
# ──────────────────────────────────────────────────────────────────────
def _cat_status_label(status):
    return AVAIL_STATUS_MAP.get(status, ("UNKNOWN", ""))[0]


def send_email(subject, changes, shows, movie_info):
    if not ICLOUD_EMAIL or not ICLOUD_APP_PASSWORD:
        print(
            "  ERROR: Add ICLOUD_EMAIL and ICLOUD_APP_PASSWORD "
            "to GitHub Actions secrets. The state was not saved."
        )
        sys.exit(1)

    now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
    movie_name = movie_info.get("name", "Avengers: Doomsday")

    changes_html = ""
    if changes:
        rows = "".join(
            f'<li style="padding:3px 0;font-size:14px;">{escape(c)}</li>'
            for c in changes
        )
        changes_html = f"""
        <h3 style="margin:0 0 8px 0;font-size:15px;font-weight:bold;color:#333;">
            Changes Detected
        </h3>
        <ul style="margin:0 0 20px 0;padding-left:20px;line-height:1.6;color:#333;">
            {rows}
        </ul>"""

    venue_groups = {}
    for show in shows:
        venue_groups.setdefault(show.venue_name, []).append(show)

    shows_html = ""
    for venue_name, venue_shows in venue_groups.items():
        show_rows = ""
        for show in venue_shows:
            cats = " | ".join(
                f"{escape(c.name)} Rs.{escape(c.price)} ({_cat_status_label(c.status)})"
                for c in show.categories
            )
            fmt = f" [{escape(show.screen_attr)}]" if show.screen_attr else ""
            show_rows += (
                "<tr>"
                '<td style="padding:5px 8px;border-bottom:1px solid #ddd;'
                'font-size:13px;vertical-align:top;">'
                f"{escape(show.time)}{fmt}</td>"
                '<td style="padding:5px 8px;border-bottom:1px solid #ddd;'
                'font-size:13px;vertical-align:top;">'
                f"{cats}</td>"
                "</tr>"
            )
        shows_html += f"""
        <p style="margin:14px 0 4px 0;font-size:14px;font-weight:bold;color:#333;">
            {escape(venue_name)}
        </p>
        <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <tr style="background:#f5f5f5;">
                <th style="padding:5px 8px;text-align:left;border-bottom:1px solid #ddd;">Time</th>
                <th style="padding:5px 8px;text-align:left;border-bottom:1px solid #ddd;">Categories</th>
            </tr>
            {show_rows}
        </table>"""

    event_url = escape(CONFIG["url"])
    html = f"""<!doctype html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;font-family:Arial,Helvetica,sans-serif;
             font-size:14px;color:#333;background:#fff;">
    <h2 style="margin:0 0 4px 0;font-size:18px;color:#111;">
        BMS Alert: {escape(movie_name)}
    </h2>
    <p style="margin:0 0 20px 0;font-size:13px;color:#666;">
        {escape(now_str)}
    </p>
    <hr style="border:none;border-top:1px solid #ddd;margin:0 0 20px 0;">
    {changes_html}
    <p style="margin:0 0 16px 0;font-size:13px;">
        <a href="{event_url}">Open BookMyShow listing</a>
    </p>
    <h3 style="margin:0 0 8px 0;font-size:15px;font-weight:bold;color:#333;">
        Current Showtimes
    </h3>
    {shows_html}
    <p style="margin:24px 0 0 0;font-size:12px;color:#999;">
        This is an automated MovieMax alert from BMS Ticket Notifier.
    </p>
</body>
</html>"""

    plain_lines = [
        subject, "", f"Checked at: {now_str}",
        f"BookMyShow page: {CONFIG['url']}", ""
    ]
    if changes:
        plain_lines.append("Changes Detected:")
        plain_lines.extend(f"  - {change}" for change in changes)
        plain_lines.append("")
    plain_lines.append("Current Showtimes:")
    for venue_name, venue_shows in venue_groups.items():
        plain_lines.append(f"\n{venue_name}")
        for show in venue_shows:
            cats = " | ".join(
                f"{c.name} Rs.{c.price} ({_cat_status_label(c.status)})"
                for c in show.categories
            )
            fmt = f" [{show.screen_attr}]" if show.screen_attr else ""
            plain_lines.append(f"  {show.time}{fmt} - {cats}")
    plain_lines.extend(["", "This is an automated MovieMax alert from BMS Ticket Notifier."])

    message = EmailMessage()
    message["From"] = ICLOUD_EMAIL
    message["To"] = ICLOUD_EMAIL
    message["Subject"] = subject
    message.set_content("\n".join(plain_lines))
    message.add_alternative(html, subtype="html")

    try:
        with smtplib.SMTP(ICLOUD_SMTP_HOST, ICLOUD_SMTP_PORT, timeout=25) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(ICLOUD_EMAIL, ICLOUD_APP_PASSWORD)
            server.send_message(message)
        print(f"  Email sent successfully to {ICLOUD_EMAIL}")
    except (smtplib.SMTPException, OSError) as e:
        print(f"  ERROR: iCloud email delivery failed: {e}")
        sys.exit(1)


# ──────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────
def main():
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now_str}] BMS Ticket Checker — CI mode")

    if os.getenv("BMS_TEST_EMAIL", "").strip().lower() == "true":
        send_email(
            "Test email — MovieMax Doomsday alerts",
            ["This is a test of the iCloud email connection. "
             "MovieMax, Kasaragod is the cinema being monitored. "
             "No tickets have been booked."],
            [],
            {"name": "Avengers: Doomsday"},
        )
        print("  Test email completed. No BookMyShow check was run.")
        return

    # Parse config
    parsed = parse_bms_url(CONFIG["url"])
    event_code = parsed["event_code"]
    region_slug = parsed["region_slug"]
    url_date = parsed.get("date_code", "")

    if not event_code or not region_slug:
        print("  ❌ Invalid BMS_URL. Could not extract event/region.")
        sys.exit(1)

    try:
        region_code, region_slug_r, lat, lon, geohash = resolve_region(
            region_slug
        )
    except ValueError as e:
        print(f"  ERROR: {e}")
        sys.exit(1)

    # Determine dates to check
    raw_dates = CONFIG["dates"].strip()
    if raw_dates:
        date_list = [d.strip() for d in raw_dates.split(",") if d.strip()]
    elif url_date:
        date_list = [url_date]
    else:
        date_list = [""]

    print(f"  Event: {event_code}  Region: {region_code}  "
          f"Dates: {date_list}")

    # Fetch data for each date
    all_shows = []
    all_dates = []
    movie_info = {"name": "Unknown", "language": ""}

    successful_fetches = 0
    english_in_response = False
    for dc in date_list:
        data = fetch_bms(event_code, dc, region_code,
                         region_slug_r, lat, lon, geohash)
        if not data:
            print(f"  ERROR: No response for date {dc or '(default)'}")
            continue

        successful_fetches += 1
        english_in_response = english_in_response or (
            "english" in json.dumps(data).lower()
        )
        if movie_info["name"] == "Unknown":
            movie_info = parse_movie_info(data)

        all_dates.extend(parse_dates(data))
        all_shows.extend(parse_shows(data))

    if successful_fetches == 0:
        print("  ERROR: BookMyShow returned no usable data; state unchanged.")
        sys.exit(1)

    if (
        "english" not in movie_info.get("language", "").lower()
        and not english_in_response
    ):
        print(
            "  ERROR: Could not verify English in the BookMyShow response; "
            "state unchanged."
        )
        sys.exit(1)
    if "english" not in movie_info.get("language", "").lower():
        movie_info["language"] = "English (found in BookMyShow response)"

    print(f"  MOVIE: {movie_info['name']}  {movie_info['language']}")

    if not all_shows:
        print("  No showtimes published yet.")
        date_only_state = build_state([], all_dates)
        if date_only_state.get("dates"):
            save_state(date_only_state)
            print("  Saved date availability baseline.")
        else:
            print("  No date data to save; state unchanged.")
        sys.exit(0)

    # Apply filters
    filtered = filter_shows(
        all_shows,
        CONFIG["theatre"],
        CONFIG["time_period"],
        CONFIG["dates"],
    )
    print(f"  📊 {len(filtered)} showtime(s) after filters")

    # Build state & detect changes
    new_state = build_state(filtered, all_dates)
    old_state = load_state()

    changes = []
    if old_state:
        changes = detect_changes(old_state, new_state)
    else:
        # On the first successful run, notify if MovieMax is already showing
        # a bookable screening; do not silently absorb an existing listing.
        for show in new_state.get("shows", {}).values():
            if show.get("status") in ("1", "2", "3"):
                changes.append(
                    f"FIRST CHECK BOOKABLE LISTING: {show['venue']} "
                    f"{show['time']} [{show['date']}] — "
                    f"{show['cat']} Rs.{show['price']}"
                )

    if changes:
        print(f"\n  {len(changes)} change(s) detected:")
        for c in changes:
            print(f"     {c}")
        send_email(
            f"BMS Alert: {movie_info['name']} - {len(changes)} change(s)",
            changes, filtered, movie_info,
        )
    else:
        print("  No changes since last check.")

    # Do not advance the baseline until any required alert has been delivered.
    save_state(new_state)

    # Print current status
    print(f"\n  Current status ({len(filtered)} shows):")
    for s in filtered:
        cats = ", ".join(
            f"{c.name}=₹{c.price}({AVAIL_STATUS_MAP.get(c.status, ('?',''))[0]})"
            for c in s.categories
        )
        fmt = f"|{s.screen_attr}" if s.screen_attr else ""
        print(f"    {s.venue_name} — {s.time}{fmt} [{s.date_code}] — {cats}")

    print("\n  Done.")


if __name__ == "__main__":
    main()
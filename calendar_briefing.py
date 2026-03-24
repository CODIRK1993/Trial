#!/usr/bin/env python3
"""
Daily calendar briefing script using Google Calendar API.

Setup (one-time):
  1. Go to https://console.cloud.google.com
  2. Create a project, enable the Google Calendar API
  3. Create OAuth 2.0 credentials (Desktop app) and download as credentials.json
  4. Place credentials.json in the same directory as this script
  5. pip install google-auth-oauthlib google-auth-httplib2 google-api-python-client
  6. Run the script — a browser window will open to authorise access
     (token.json is saved so you only do this once)
"""

import datetime
import os
import sys

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
except ImportError:
    sys.exit(
        "Missing dependencies. Run:\n"
        "  pip install google-auth-oauthlib google-auth-httplib2 google-api-python-client"
    )

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
CREDENTIALS_FILE = os.path.join(os.path.dirname(__file__), "credentials.json")
TOKEN_FILE = os.path.join(os.path.dirname(__file__), "token.json")

# Keywords that suggest prep is needed (case-insensitive)
PREP_KEYWORDS = [
    "interview", "review", "presentation", "demo", "standup", "sync",
    "1:1", "one on one", "planning", "retro", "retrospective", "kickoff",
    "board", "client", "investor", "pitch", "workshop", "training",
]

GAP_THRESHOLD_MINUTES = 15  # gaps <= this are flagged as back-to-back
FREE_BLOCK_MINIMUM_MINUTES = 45  # minimum gap to count as a usable free block


def authenticate():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                sys.exit(
                    f"credentials.json not found at {CREDENTIALS_FILE}\n"
                    "Download it from Google Cloud Console (OAuth 2.0 > Desktop app)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
    return creds


def get_tomorrow_events(service):
    local_tz = datetime.datetime.now().astimezone().tzinfo
    today = datetime.date.today()
    tomorrow = today + datetime.timedelta(days=1)

    start = datetime.datetime.combine(tomorrow, datetime.time.min).replace(tzinfo=local_tz)
    end = datetime.datetime.combine(tomorrow, datetime.time.max).replace(tzinfo=local_tz)

    result = service.events().list(
        calendarId="primary",
        timeMin=start.isoformat(),
        timeMax=end.isoformat(),
        singleEvents=True,
        orderBy="startTime",
    ).execute()

    return result.get("items", []), tomorrow


def parse_event_times(event):
    """Return (start_dt, end_dt) as aware datetimes, or None for all-day events."""
    start = event.get("start", {})
    end = event.get("end", {})
    if "dateTime" in start:
        s = datetime.datetime.fromisoformat(start["dateTime"])
        e = datetime.datetime.fromisoformat(end["dateTime"])
        return s, e
    return None, None  # all-day event


def fmt_time(dt):
    return dt.strftime("%H:%M") if dt else "all-day"


def find_back_to_back(timed_events):
    """Return list of (event_a_title, event_b_title) pairs with tiny gaps."""
    flagged = []
    for i in range(len(timed_events) - 1):
        _, end_a = timed_events[i][1]
        _, start_b = timed_events[i + 1][1]
        if end_a and start_b:
            gap = (start_b - end_a).total_seconds() / 60
            if gap <= GAP_THRESHOLD_MINUTES:
                flagged.append((timed_events[i][0], timed_events[i + 1][0], int(gap)))
    return flagged


def find_free_blocks(timed_events, tomorrow):
    """Return list of (block_start, block_end) free windows >= FREE_BLOCK_MINIMUM_MINUTES."""
    local_tz = datetime.datetime.now().astimezone().tzinfo
    work_start = datetime.datetime.combine(tomorrow, datetime.time(8, 0)).replace(tzinfo=local_tz)
    work_end = datetime.datetime.combine(tomorrow, datetime.time(18, 0)).replace(tzinfo=local_tz)

    busy = [(s, e) for _, (s, e) in timed_events if s and e]
    busy.sort()

    free = []
    cursor = work_start
    for s, e in busy:
        if s > cursor:
            gap_mins = (s - cursor).total_seconds() / 60
            if gap_mins >= FREE_BLOCK_MINIMUM_MINUTES:
                free.append((cursor, s))
        if e > cursor:
            cursor = e
    if cursor < work_end:
        gap_mins = (work_end - cursor).total_seconds() / 60
        if gap_mins >= FREE_BLOCK_MINIMUM_MINUTES:
            free.append((cursor, work_end))
    return free


def suggest_prep(title):
    title_lower = title.lower()
    for kw in PREP_KEYWORDS:
        if kw in title_lower:
            return kw
    return None


def build_briefing(events, tomorrow):
    date_str = tomorrow.strftime("%A, %B %d %Y")
    lines = [f"Tomorrow's Briefing — {date_str}", "=" * 45]

    if not events:
        lines.append("No events scheduled. Clear day.")
        return "\n".join(lines)

    # Separate timed vs all-day
    timed = []
    all_day = []
    for ev in events:
        title = ev.get("summary", "(No title)")
        s, e = parse_event_times(ev)
        if s:
            timed.append((title, (s, e)))
        else:
            all_day.append(title)

    # Total events
    lines.append(f"\nTotal events: {len(events)}"
                 + (f" ({len(all_day)} all-day)" if all_day else ""))

    # All-day events
    if all_day:
        lines.append("\nAll-day:")
        for t in all_day:
            lines.append(f"  • {t}")

    # Timed schedule
    if timed:
        lines.append("\nSchedule:")
        for title, (s, e) in timed:
            duration_mins = int((e - s).total_seconds() / 60)
            lines.append(f"  {fmt_time(s)} – {fmt_time(e)}  ({duration_mins}m)  {title}")

    # First meeting
    if timed:
        first_title, (first_start, _) = timed[0]
        lines.append(f"\nFirst meeting: {fmt_time(first_start)} — {first_title}")

    # Back-to-back
    b2b = find_back_to_back(timed)
    lines.append("\nBack-to-back blocks:")
    if b2b:
        for a, b, gap in b2b:
            gap_str = "no gap" if gap == 0 else f"{gap}m gap"
            lines.append(f"  ⚠  {a}  →  {b}  ({gap_str})")
    else:
        lines.append("  None — you have breathing room between meetings.")

    # Prep suggestions
    prep_needed = [(title, suggest_prep(title)) for title, _ in timed if suggest_prep(title)]
    lines.append("\nPrep recommended:")
    if prep_needed:
        for title, reason in prep_needed:
            lines.append(f"  •  {title}  [{reason}]")
    else:
        lines.append("  Nothing flagged — looks like a low-prep day.")

    # Free blocks
    free = find_free_blocks(timed, tomorrow)
    lines.append("\nFree blocks for focused work (08:00–18:00 window):")
    if free:
        for fs, fe in free:
            mins = int((fe - fs).total_seconds() / 60)
            lines.append(f"  ✓  {fmt_time(fs)} – {fmt_time(fe)}  ({mins}m)")
    else:
        lines.append("  None — heavily booked day, guard your energy.")

    lines.append("")
    return "\n".join(lines)


def main():
    creds = authenticate()
    service = build("calendar", "v3", credentials=creds)
    events, tomorrow = get_tomorrow_events(service)
    print(build_briefing(events, tomorrow))


if __name__ == "__main__":
    main()

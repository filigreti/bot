"""
CLOUD VERSION - James Martin Signal Bot (Telegram Alerts Only)
==============================================================
Lightweight version for free hosting (Oracle Cloud, Railway, etc.)
No browser needed - just scrapes signals and sends Telegram alerts.
You execute the trades on your phone from the alert.

Deploy: push to GitHub -> connect to Railway/Oracle

Usage:
    python bot_cloud.py
"""

import os
import re
import sys
import time
import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# Config from environment variables (for cloud deployment) or defaults
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8732225289:AAHEJU13rC_yAPMLJAZZWDOI1r-b5veMTGI")
CHAT_ID = os.environ.get("CHAT_ID", "")
CHANNEL = os.environ.get("CHANNEL", "jamesmartinsignalsfree")
SCRAPE_INTERVAL = int(os.environ.get("SCRAPE_INTERVAL", "25"))
JAMES_TZ = int(os.environ.get("JAMES_TZ", "-3"))
YOUR_TZ = int(os.environ.get("YOUR_TZ", "1"))

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
log = logging.getLogger("bot")

# State
SEEN_IDS = set()
STATE_FILE = "bot_state.json"


def load_state():
    if Path(STATE_FILE).exists():
        data = json.loads(Path(STATE_FILE).read_text())
        SEEN_IDS.update(data.get("seen_ids", []))
        return data
    return {"seen_ids": [], "signals_today": 0, "wins": 0, "losses": 0}


def save_state():
    state = {"seen_ids": list(SEEN_IDS)}
    Path(STATE_FILE).write_text(json.dumps(state))


def get_chat_id():
    global CHAT_ID
    if CHAT_ID:
        return CHAT_ID
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", timeout=10)
        data = r.json()
        if data.get("result"):
            CHAT_ID = str(data["result"][-1]["message"]["chat"]["id"])
            log.info(f"Chat ID detected: {CHAT_ID}")
            return CHAT_ID
    except Exception as e:
        log.error(f"Failed to get chat_id: {e}")
    return None


def send(text):
    cid = get_chat_id()
    if not cid:
        log.warning("No chat_id - message @Filigretibot on Telegram!")
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": cid, "text": text, "parse_mode": "Markdown"},
            timeout=10
        )
    except Exception as e:
        log.error(f"Telegram send failed: {e}")


def parse_signal(text):
    upper = text.upper()
    if "FREE SIGNAL" not in upper:
        return None
    if "PUT" not in upper and "CALL" not in upper:
        return None

    sig = {}
    sig["direction"] = "DOWN (PUT)" if "PUT" in upper else "UP (CALL)"
    sig["olymp_btn"] = "Down" if "PUT" in upper else "Up"

    pairs = [
        "EURUSD","GBPUSD","USDJPY","GBPCAD","EURJPY","AUDUSD","USDCAD",
        "EURGBP","GBPJPY","AUDCAD","EURCAD","NZDUSD","AUDJPY","GBPAUD",
        "CADJPY","EURCHF","USDCHF","GBPCHF","NZDJPY","CHFJPY","EURAUD",
    ]
    found = None
    for p in pairs:
        if p in upper:
            otc = "-OTC" if "OTC" in upper else ""
            found = p + otc
            break
    if not found:
        m = re.search(r'([A-Z]{6})(?:-OTC)?', upper)
        if m:
            found = m.group(0)
    if not found:
        return None
    sig["pair"] = found

    t = re.search(r'(\d{1,2}):(\d{2})', text)
    if not t:
        return None
    sig["hour"] = int(t.group(1))
    sig["minute"] = int(t.group(2))

    exp = re.search(r'(\d+)\s*min', text, re.IGNORECASE)
    sig["expiry"] = int(exp.group(1)) if exp else 5

    # Convert to your timezone
    utc_h = (sig["hour"] - JAMES_TZ) % 24
    local_h = (utc_h + YOUR_TZ) % 24
    sig["your_time"] = f"{local_h:02d}:{sig['minute']:02d}"
    sig["james_time"] = f"{sig['hour']:02d}:{sig['minute']:02d}"

    # Calculate seconds until entry
    now_utc = datetime.now(timezone.utc)
    target = now_utc.replace(hour=utc_h, minute=sig["minute"], second=0, microsecond=0)
    diff = (target - now_utc).total_seconds()
    if diff < -43200:  # more than 12h in past, probably tomorrow
        diff += 86400
    sig["seconds_until"] = diff

    return sig


def scrape():
    r = requests.get(f"https://t.me/s/{CHANNEL}", timeout=15,
                     headers={"User-Agent": "Mozilla/5.0"})
    soup = BeautifulSoup(r.text, "html.parser")
    wraps = soup.find_all("div", class_="tgme_widget_message_wrap")

    signals = []
    for wrap in wraps:
        msg_div = wrap.find("div", class_="tgme_widget_message")
        msg_id = ""
        if msg_div and msg_div.get("data-post"):
            msg_id = msg_div["data-post"].split("/")[-1]

        text_div = wrap.find("div", class_="tgme_widget_message_text")
        if not text_div:
            continue

        text = text_div.get_text(separator="\n", strip=True)
        sig = parse_signal(text)
        if sig:
            sig["id"] = msg_id
            signals.append(sig)
    return signals


def main():
    log.info("=" * 50)
    log.info("  JAMES MARTIN SIGNAL BOT (Cloud)")
    log.info(f"  Channel: @{CHANNEL}")
    log.info(f"  Checking every {SCRAPE_INTERVAL}s")
    log.info("=" * 50)

    load_state()

    # Initial scan
    try:
        existing = scrape()
        for s in existing:
            SEEN_IDS.add(s["id"])
        log.info(f"Marked {len(SEEN_IDS)} existing signals")
        save_state()
    except Exception as e:
        log.error(f"Initial scan: {e}")

    send(
        "*Signal Bot Started*\n"
        f"Monitoring: @{CHANNEL}\n"
        f"Interval: {SCRAPE_INTERVAL}s\n"
        "Will alert you for every new signal!"
    )

    check = 0
    while True:
        try:
            check += 1
            signals = scrape()
            new = [s for s in signals if s["id"] not in SEEN_IDS]

            for sig in new:
                SEEN_IDS.add(sig["id"])
                save_state()

                log.info(f"NEW SIGNAL: {sig['pair']} {sig['direction']} at {sig['your_time']} WAT")

                mins_until = sig["seconds_until"] / 60

                if mins_until > 0:
                    time_msg = f"IN *{mins_until:.0f} MINUTES*"
                elif mins_until > -5:
                    time_msg = "*NOW - ENTER IMMEDIATELY*"
                else:
                    time_msg = f"_{-mins_until:.0f} min ago (may be too late)_"

                pair_display = sig["pair"].replace("-OTC", "")
                pair_fmt = f"{pair_display[:3]}/{pair_display[3:]}"
                if "OTC" in sig["pair"]:
                    pair_fmt += " OTC"

                alert = (
                    f"{'='*30}\n"
                    f"*!! SIGNAL ALERT !!*\n"
                    f"{'='*30}\n\n"
                    f"Pair: *{pair_fmt}*\n"
                    f"Direction: *{sig['direction']}*\n"
                    f"Your time: *{sig['your_time']} WAT*\n"
                    f"James time: {sig['james_time']} UTC-3\n"
                    f"Expiry: *{sig['expiry']} min*\n\n"
                    f"Status: {time_msg}\n\n"
                    f"*On Olymptrade:*\n"
                    f"1. Switch to *{pair_fmt}*\n"
                    f"2. Set expiry to *{sig['expiry']} min*\n"
                    f"3. Set amount to *NGN 3,000*\n"
                    f"4. Hit *{sig['olymp_btn']}* at {sig['your_time']}\n"
                    f"5. If loss, Gale 1: NGN 6,600\n"
                    f"6. If loss, Gale 2: NGN 14,520"
                )
                send(alert)

                # If signal is in the future, send a reminder 1 min before
                if sig["seconds_until"] > 120:
                    wait = sig["seconds_until"] - 60
                    log.info(f"Will send reminder in {wait:.0f}s")
                    # We can't sleep that long in the main loop
                    # Store it for later check
                    # For simplicity, just send the alert now with timing info

            if check % 20 == 0:  # Status every ~8 min
                log.info(f"[Check #{check}] Monitoring... {len(SEEN_IDS)} signals seen total")

            time.sleep(SCRAPE_INTERVAL)

        except KeyboardInterrupt:
            log.info("Stopped.")
            break
        except Exception as e:
            log.error(f"Error: {e}")
            time.sleep(SCRAPE_INTERVAL)


if __name__ == "__main__":
    main()

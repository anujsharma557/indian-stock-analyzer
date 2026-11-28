"""FII / DII daily flow plugs.

Two ways in, both returning the same rows (see FiiDiiSource in base.py):

  NseFiiDiiSource   reads the numbers NSE publishes on its FII/DII page. This is an
                    unofficial route: NSE sometimes blocks automated requests, and the
                    layout can change. When it fails, the report still works without
                    this section.
  CsvFiiDiiSource   reads a CSV you fill in yourself (see examples/fii_dii_template.csv).
                    Slower to maintain, but it always works.

Amounts are rupees crore.
"""

import csv
import gzip
import http.cookiejar
import io
import json
import urllib.error
import urllib.request
from datetime import datetime

from .base import FiiDiiSource

HOME_URL = "https://www.nseindia.com/reports/fii-dii"
API_URL = "https://www.nseindia.com/api/fiidiiTradeReact"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
DATE_FORMATS = ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y")
FIELDS = ("fii_buy", "fii_sell", "fii_net", "dii_buy", "dii_sell", "dii_net")


def parse_number(value):
    if value is None:
        return None
    text = str(value).replace(",", "").replace("₹", "").strip()
    if text in ("", "-", "--", "NA", "N/A"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_date(value):
    text = str(value or "").strip()
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def _complete(row):
    """Work out any net figure that is missing but has its buy and sell."""
    for side in ("fii", "dii"):
        buy, sell, net = row.get(side + "_buy"), row.get(side + "_sell"), row.get(side + "_net")
        if net is None and buy is not None and sell is not None:
            row[side + "_net"] = buy - sell
    return row


def _blank(day):
    row = {field: None for field in FIELDS}
    row["date"] = day
    return row


def rows_from_nse_json(data):
    """Turn NSE's FII/DII answer into rows. Understands the list-of-categories layout
    and the flat one-row layout, because the site has used both."""
    if isinstance(data, dict):
        for key in ("data", "Data", "result"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    by_date = {}
    for record in data if isinstance(data, list) else []:
        if not isinstance(record, dict):
            continue
        lowered = {str(key).lower(): value for key, value in record.items()}
        day = parse_date(lowered.get("date"))
        if day is None:
            continue
        row = by_date.setdefault(day, _blank(day))
        category = str(lowered.get("category", "")).upper()
        if category:
            side = "fii" if ("FII" in category or "FPI" in category) else "dii" if "DII" in category else None
            if side:
                row[side + "_buy"] = parse_number(lowered.get("buyvalue"))
                row[side + "_sell"] = parse_number(lowered.get("sellvalue"))
                row[side + "_net"] = parse_number(lowered.get("netvalue"))
        else:
            for field in FIELDS:
                compact = field.replace("_", "")  # fii_buy -> fiibuy
                if compact in lowered:
                    row[field] = parse_number(lowered[compact])
    rows = [_complete(row) for row in by_date.values()]
    return sorted((row for row in rows if any(row[f] is not None for f in FIELDS)), key=lambda row: row["date"])


def rows_from_csv_text(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    by_date = {}
    for raw in reader:
        lowered = {(key or "").strip().lower().replace(" ", "_"): value for key, value in raw.items()}
        day = parse_date(lowered.get("date"))
        if day is None:
            continue
        row = _blank(day)
        for field in FIELDS:
            row[field] = parse_number(lowered.get(field))
        by_date[day] = _complete(row)
    rows = [row for row in by_date.values() if any(row[f] is not None for f in FIELDS)]
    return sorted(rows, key=lambda row: row["date"])


class CsvFiiDiiSource(FiiDiiSource):
    name = "fii_dii_csv"

    def __init__(self, path):
        self.path = path

    def fetch_flows(self):
        try:
            with open(self.path, "r", encoding="utf-8-sig") as handle:
                rows = rows_from_csv_text(handle.read())
        except OSError as error:
            raise RuntimeError("Could not read the FII/DII file ({}).".format(error))
        if not rows:
            raise RuntimeError(
                "The FII/DII file had no usable rows. It needs a 'date' column and some of: "
                "fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net."
            )
        return rows


class NseFiiDiiSource(FiiDiiSource):
    name = "nse_fii_dii"

    def __init__(self, timeout=20):
        self.timeout = timeout

    def fetch_flows(self):
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": HOME_URL,
        }
        try:
            opener.open(urllib.request.Request(HOME_URL, headers=headers), timeout=self.timeout).read(2048)  # gets the session cookie
            body = opener.open(urllib.request.Request(API_URL, headers=headers), timeout=self.timeout).read()
        except (urllib.error.URLError, OSError) as error:
            raise RuntimeError(
                "Could not download FII/DII data from NSE ({}). NSE often blocks automated "
                "requests. You can supply the numbers in a CSV instead.".format(error)
            )
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        try:
            data = json.loads(body.decode("utf-8"))
        except ValueError:
            raise RuntimeError("NSE did not return FII/DII data. It may be blocking automated requests.")
        rows = rows_from_nse_json(data)
        if not rows:
            raise RuntimeError("NSE answered, but the FII/DII data was in a layout this tool does not recognise.")
        return rows

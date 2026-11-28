"""Stock universe plug: the list of companies in an NSE index (default Nifty 100).

NSE publishes each index as a CSV with the columns:
Company Name, Industry, Symbol, Series, ISIN Code

You can either let this plug download the CSV from a web address, or download
the file yourself from NSE's website and pass its path (csv_file). The second
way always works, even if the web address changes or NSE blocks automated
downloads.
"""

import csv
import io
import urllib.error
import urllib.request

from .base import UniverseSource

DEFAULT_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv"
USER_AGENT = "Mozilla/5.0 (compatible; indian-stock-analyzer/0.1)"


def parse_constituents_csv(text, index_name):
    """Turn NSE's CSV text into rows shaped like the UniverseSource contract."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows = []
    for raw in reader:
        row = {(key or "").strip().lower(): (value or "").strip() for key, value in raw.items()}
        symbol = row.get("symbol", "")
        name = row.get("company name", "")
        if not symbol or not name:
            continue
        if symbol.upper().startswith("DUMMY"):  # NSE placeholder rows
            continue
        rows.append(
            {
                "symbol": symbol,
                "name": name,
                "sector": row.get("industry") or None,
                "index_name": index_name,
            }
        )
    return rows


class NseIndexUniverse(UniverseSource):
    name = "nse_index_csv"

    def __init__(self, url=DEFAULT_URL, csv_file=None, index_name="NIFTY 100", timeout=30):
        self.url = url
        self.csv_file = csv_file
        self.index_name = index_name
        self.timeout = timeout

    def _read_text(self):
        if self.csv_file:
            with open(self.csv_file, "r", encoding="utf-8-sig") as handle:
                return handle.read()
        request = urllib.request.Request(self.url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8-sig")
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(
                "Could not download the index list ({}). Download the CSV from "
                "NSE's website yourself and run again with --csv-file <path>.".format(error)
            )

    def fetch_companies(self):
        rows = parse_constituents_csv(self._read_text(), self.index_name)
        if not rows:
            raise RuntimeError(
                "The index list had no usable rows. Check that the file has the "
                "columns 'Company Name' and 'Symbol'."
            )
        return rows

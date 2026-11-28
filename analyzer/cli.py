"""Command-line tool.

    python -m analyzer.cli load-universe
    python -m analyzer.cli load-universe --csv-file ~/Downloads/ind_nifty100list.csv
    python -m analyzer.cli load-prices --days 365 --limit 5
    python -m analyzer.cli load-fundamentals --limit 5
    python -m analyzer.cli score
    python -m analyzer.cli top --n 5 --profile balanced
    python -m analyzer.cli market-report
    python -m analyzer.cli market-report --fii-dii-file examples/fii_dii_template.csv
    python -m analyzer.cli serve          (then open http://127.0.0.1:8000)
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta

from .db import Company, get_session_factory, init_db
from .loaders import load_fundamentals, load_prices, load_universe
from .market.report import build_market_report, render_text, save_report
from .report import format_top
from .scoring import WEIGHT_PRESETS
from .scoring_runner import save_scores, score_all
from .sources.fii_dii import CsvFiiDiiSource, NseFiiDiiSource
from .sources.nse_universe import DEFAULT_URL, NseIndexUniverse
from .sources.yahoo_fundamentals import YahooFundamentalsSource
from .sources.yahoo_prices import YahooPriceSource


def _add_company_filters(parser):
    parser.add_argument("--limit", type=int, help="Only the first N companies (good for a quick test)")
    parser.add_argument("--symbols", help="Comma-separated symbols, e.g. RELIANCE,TCS")


def build_parser():
    parser = argparse.ArgumentParser(prog="analyzer.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    universe = commands.add_parser("load-universe", help="Load the stock list (default: Nifty 100)")
    universe.add_argument("--csv-file", help="Path to an NSE index CSV you downloaded yourself")
    universe.add_argument("--url", default=DEFAULT_URL, help="Web address of the NSE index CSV")
    universe.add_argument("--index-name", default="NIFTY 100", help="Label saved with each company")

    prices = commands.add_parser("load-prices", help="Load daily prices for saved companies")
    prices.add_argument("--days", type=int, default=365, help="How many days back to fetch")
    _add_company_filters(prices)

    fundamentals = commands.add_parser(
        "load-fundamentals", help="Load yearly financials (revenue, profit, debt, ROE, P/E)"
    )
    _add_company_filters(fundamentals)

    profiles = sorted(WEIGHT_PRESETS)
    score = commands.add_parser("score", help="Score and rank all companies and save the result")
    score.add_argument("--profile", default="balanced", choices=profiles, help="Which weights to use")

    top = commands.add_parser("top", help="Show the top-ranked companies with reasons")
    top.add_argument("--n", type=int, default=5, help="How many to show")
    top.add_argument("--profile", default="balanced", choices=profiles, help="Which weights to use")

    market = commands.add_parser("market-report", help="Build the daily market report (7 sections)")
    market.add_argument("--fii-dii-file", help="CSV of FII/DII numbers, if NSE's download is blocked")
    market.add_argument("--json", action="store_true", help="Print JSON instead of text")
    market.add_argument("--no-save", action="store_true", help="Do not save the report under data/reports")

    serve = commands.add_parser("serve", help="Start the web app")
    serve.add_argument("--host", default="127.0.0.1", help="Keep 127.0.0.1 so only this computer can open it")
    serve.add_argument("--port", type=int, default=8000)
    return parser


def _market_report(args, session):
    flow_file = args.fii_dii_file or os.getenv("FII_DII_FILE")
    flow_source = CsvFiiDiiSource(flow_file) if flow_file else NseFiiDiiSource()
    print("Fetching live market data. This can take 10 to 30 seconds...", file=sys.stderr)
    report = build_market_report(YahooPriceSource(suffix=""), flow_source, session=session)
    print(json.dumps(report, indent=2, default=str) if args.json else render_text(report))
    if not args.no_save:
        try:
            json_path, text_path = save_report(report)
            print("\nSaved:\n  {}\n  {}".format(json_path, text_path), file=sys.stderr)
        except OSError as error:
            print("\nCould not save the report: {}".format(error), file=sys.stderr)
    return 0


def _serve(args):
    try:
        import uvicorn

        from .web import create_app
        app = create_app()
    except ImportError:
        print("The web app needs two more packages. Run:  pip install -r requirements.txt")
        return 1
    print("Open http://{}:{} in your browser. Press Ctrl+C to stop.".format(args.host, args.port))
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def _select_companies(session, args):
    query = session.query(Company).order_by(Company.symbol)
    if args.symbols:
        wanted = [item.strip().upper() for item in args.symbols.split(",") if item.strip()]
        query = query.filter(Company.symbol.in_(wanted))
    companies = query.all()
    if args.limit:
        companies = companies[: args.limit]
    return companies


def _print_problems(result):
    if result["empty"]:
        print("No data returned for: " + ", ".join(result["empty"]))
    for symbol, error in result["failed"]:
        print("Failed {}: {}".format(symbol, error))


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        return _serve(args)
    init_db()
    session = get_session_factory()()
    try:
        if args.command == "load-universe":
            source = NseIndexUniverse(url=args.url, csv_file=args.csv_file, index_name=args.index_name)
            result = load_universe(session, source)
            print("Companies added: {added}, updated: {updated}".format(**result))
            return 0

        if args.command == "market-report":
            return _market_report(args, session)

        if args.command in ("score", "top"):
            results = score_all(session, args.profile)
            if not results:
                print("No financials found. Run load-universe and load-fundamentals first.")
                return 1
            if args.command == "score":
                saved = save_scores(session, results)
                ranked = sum(1 for result in results if result["rank"] is not None)
                print("Scored {} companies ({} ranked). Saved to the scores table.".format(saved, ranked))
                print("Run 'python -m analyzer.cli top' to see the best ones.")
            else:
                print(format_top(results, args.n, args.profile))
            return 0

        companies = _select_companies(session, args)
        if not companies:
            print("No companies found. Run load-universe first.")
            return 1

        if args.command == "load-prices":
            end = date.today()
            start = end - timedelta(days=args.days)
            result = load_prices(session, YahooPriceSource(), companies, start, end, log=print)
            print(
                "Done. New price rows: {}, no data: {}, failed: {}".format(
                    result["inserted"], len(result["empty"]), len(result["failed"])
                )
            )
            _print_problems(result)
        elif args.command == "load-fundamentals":
            result = load_fundamentals(session, YahooFundamentalsSource(), companies, log=print)
            print(
                "Done. Yearly rows saved: {}, no data: {}, failed: {}".format(
                    result["saved"], len(result["empty"]), len(result["failed"])
                )
            )
            _print_problems(result)
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

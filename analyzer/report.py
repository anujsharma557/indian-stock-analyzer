"""Turns ranking results into readable text."""

from .scoring import CATEGORIES, DISCLAIMER, explain


def _score_text(value):
    return "n/a" if value is None else "{:.0f}".format(value)


def format_pick(result):
    lines = [
        "#{} {} - {} ({})".format(result["rank"], result["symbol"], result["name"], result["sector"] or "no sector"),
        "   Score {:.1f} / 100 (data coverage {:.0f}%)".format(result["total"], result["coverage"] * 100),
        "   " + " | ".join("{} {}".format(name.capitalize(), _score_text(result["scores"][name])) for name in CATEGORIES),
    ]
    reasons = explain(result)
    if reasons["strengths"]:
        lines.append("   Strengths:")
        lines.extend("     - " + text for text in reasons["strengths"])
    if reasons["risks"]:
        lines.append("   Risks to know:")
        lines.extend("     - " + text for text in reasons["risks"])
    return "\n".join(lines)


def format_top(results, count=5, profile="balanced"):
    ranked = [result for result in results if result["rank"] is not None]
    skipped = len(results) - len(ranked)
    header = "Top {} by the '{}' profile ({} companies ranked".format(min(count, len(ranked)), profile, len(ranked))
    header += ", {} skipped for too little data)".format(skipped) if skipped else ")"
    blocks = [header, ""]
    blocks.extend(format_pick(result) + "\n" for result in ranked[:count])
    blocks.append(DISCLAIMER)
    return "\n".join(blocks)

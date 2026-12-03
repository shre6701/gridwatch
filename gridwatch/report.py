"""Monthly report + complaint draft. Numbers are computed in code; the LLM only writes
the wording, and its text is rejected if it drops or changes any key number."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .llm import complete


def _fmt(ts, tz):
    return datetime.fromtimestamp(ts, ZoneInfo(tz)).strftime("%d %b %Y %H:%M")


def _n(x):
    return int(x) if isinstance(x, float) and x.is_integer() else x


def key_facts(site, summary, tz):
    summary = {k: _n(v) for k, v in summary.items()}
    evs = [e for e in summary["events"] if e["type"] in ("outage", "low_voltage", "high_voltage")]
    return {
        "consumer_name": site["name"],
        "address": site["address"] or "(address)",
        "discom": site["discom"] or "(DISCOM name)",
        "consumer_no": site["consumer_no"] or "(consumer number)",
        "period": f"{_fmt(summary['period_start'], tz)} to {_fmt(summary['period_end'], tz)}",
        "outage_count": summary["outage_count"],
        "outage_minutes": summary["outage_minutes"],
        "outages_over_1h": summary["outages_over_1h"],
        "longest_outage_min": summary["longest_outage_min"],
        "low_voltage_minutes": summary["low_voltage_minutes"],
        "high_voltage_minutes": summary["high_voltage_minutes"],
        "min_voltage": summary["min_voltage"],
        "data_coverage_pct": summary["data_coverage_pct"],
        "incidents": [
            f"{e['type'].replace('_', ' ')}: {_fmt(e['start'], tz)} to {_fmt(e['end'], tz)}"
            f" ({_n(e['duration_min'])} min"
            + (f", lowest {e['min_voltage']} V" if e["type"] == "low_voltage" and e["min_voltage"] else "")
            + (f", highest {e['max_voltage']} V" if e["type"] == "high_voltage" and e["max_voltage"] else "")
            + ")"
            for e in evs[:25]
        ],
        "more_incidents": max(0, len(evs) - 25),
    }


def template_complaint(f):
    lines = [
        "To,",
        f"The Assistant Engineer / Sub-Divisional Officer, {f['discom']}",
        "",
        f"Subject: Complaint regarding frequent supply interruptions and voltage problems - Consumer No. {f['consumer_no']}",
        "",
        "Sir/Madam,",
        "",
        f"I, {f['consumer_name']}, consumer no. {f['consumer_no']}, at {f['address']}, wish to report poor"
        f" quality of supply during {f['period']}, as recorded by a voltage monitoring device installed at my premises:",
        "",
        f"- Number of supply interruptions: {f['outage_count']} (total {f['outage_minutes']} minutes;"
        f" {f['outages_over_1h']} lasting more than 1 hour; longest {f['longest_outage_min']} minutes)",
        f"- Low voltage (below the permitted limit): {f['low_voltage_minutes']} minutes"
        + (f", lowest recorded {f['min_voltage']} V" if f["min_voltage"] else ""),
        f"- High voltage (above the permitted limit): {f['high_voltage_minutes']} minutes",
        "",
        "Recorded incidents:",
        *[f"  {i+1}. {x}" for i, x in enumerate(f["incidents"])],
    ]
    if f["more_incidents"]:
        lines.append(f"  ... and {f['more_incidents']} more (full log attached).")
    lines += [
        "",
        "I request you to kindly investigate and resolve the cause, and to provide compensation, if applicable,"
        " under the Standards of Performance regulations of the State Electricity Regulatory Commission and the"
        " Electricity (Rights of Consumers) Rules, 2020. Kindly provide a complaint/docket number for reference.",
        "",
        "Yours faithfully,",
        f"{f['consumer_name']}",
    ]
    return "\n".join(lines)


SYSTEM = (
    "You write formal electricity supply complaints for Indian consumers. Use ONLY the facts given. "
    "Never invent numbers, dates, laws, or amounts. Copy every number exactly as given. "
    "Keep it under 350 words. Plain, polite, firm. Output only the letter."
)


def _numbers_ok(text, f):
    must = [f["outage_count"], f["outage_minutes"], f["low_voltage_minutes"]]
    for n in must:
        s = str(n).removesuffix(".0")
        if not re.search(rf"(?<![\d.]){re.escape(s)}(?:\.0)?(?![\d])", text):
            return False
    return True


def complaint(site, summary, settings, language="English"):
    """Returns (text, source) where source is 'llm' or 'template'."""
    f = key_facts(site, summary, settings.timezone)
    base = template_complaint(f)
    if not settings.nvidia_api_key:
        return base, "template"
    prompt = (
        f"Rewrite this complaint letter in clear {language}. Keep the incident list and every number exactly. "
        f"Do not add facts.\n\n{base}"
    )
    text = complete(SYSTEM, prompt, settings)
    if text and _numbers_ok(text, f):
        return text.strip(), "llm"
    return base, "template"


def plain_summary(site, summary, settings, language="English"):
    """Short WhatsApp/Telegram-style monthly message."""
    f = key_facts(site, summary, settings.timezone)
    base = (
        f"{f['consumer_name']} - power report ({f['period']})\n"
        f"Power cuts: {f['outage_count']} (total {f['outage_minutes']} min, longest {f['longest_outage_min']} min)\n"
        f"Low voltage: {f['low_voltage_minutes']} min | High voltage: {f['high_voltage_minutes']} min\n"
        f"Data coverage: {f['data_coverage_pct']}%"
    )
    if not settings.nvidia_api_key or language == "English":
        return base, "template"
    text = complete(
        "Translate the message for a shop owner. Keep all numbers exactly. Output only the message.",
        f"Translate to {language}:\n{base}", settings,
    )
    if text and _numbers_ok(text, f):
        return text.strip(), "llm"
    return base, "template"

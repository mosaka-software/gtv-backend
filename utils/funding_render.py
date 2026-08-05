"""Greenlight - newsletter issue renderer.

Pure, deterministic rendering of one filmmaker's issue from their approved
opportunities. No I/O, no network — takes plain dicts, returns (subject, html) —
so it is trivially testable and the same HTML can be reviewed and then sent.

Kept separate from utils/email.py (transport) on purpose: this is CONTENT.
"""
from html import escape

from utils.runway import RUNWAY_LABEL, runway_category

# Badge colors per runway category (inline styles for email clients).
_RUNWAY_STYLE = {
    "tight": ("#3a2317", "#F0B27A"),      # amber-ish: move fast
    "moderate": ("#1f2a33", "#C4D8E8"),   # cool neutral: plan ahead
    "ample": ("#16281c", "#8FD19E"),      # green: plenty of time
    "rolling": ("#26241f", "#B8B2A5"),    # muted: no deadline
}


def _runway_badge(opp, now):
    if not now:
        return ""                          # no clock passed → skip the time-based badge
    cat = runway_category(
        opp.get("deadline_ts"), opp.get("application_burden"), opp.get("recurring"), now
    )
    if not cat or cat == "expired":
        return ""
    bg, fg = _RUNWAY_STYLE.get(cat, ("#26241f", "#B8B2A5"))
    label = escape(RUNWAY_LABEL.get(cat, cat))
    return (
        f'<span style="display:inline-block;margin-top:8px;padding:3px 10px;border-radius:999px;'
        f'background:{bg};color:{fg};font-size:11px;font-weight:600;letter-spacing:0.02em;">'
        f'{label}</span>'
    )


def _fmt_amount(amount_cents):
    """'{min,max}' cents -> a human range like '$5,000–$25,000'. Tolerant of missing halves."""
    if not amount_cents:
        return None
    lo, hi = amount_cents.get("min"), amount_cents.get("max")
    def dollars(c):
        return f"${c // 100:,}"
    if lo and hi and lo != hi:
        return f"{dollars(lo)}–{dollars(hi)}"
    one = lo or hi
    return dollars(one) if one else None


def _fmt_deadline(deadline_ts, recurring):
    import datetime
    if recurring == "rolling" or not deadline_ts:
        return "Rolling deadline"
    d = datetime.datetime.fromtimestamp(int(deadline_ts), datetime.timezone.utc)
    return "Deadline " + d.strftime("%b ") + str(d.day) + d.strftime(", %Y")


def _opp_card(opp, now):
    name = escape(str(opp.get("name") or "Untitled opportunity"))
    org = escape(str(opp.get("org") or ""))
    url = opp.get("url") or ""
    desc = escape(str(opp.get("description") or "").strip())
    otype = escape(str(opp.get("type") or "opportunity"))
    amount = _fmt_amount(opp.get("amount_cents"))
    deadline = _fmt_deadline(opp.get("deadline_ts"), opp.get("recurring"))
    warm = opp.get("warm_path")
    runway = _runway_badge(opp, now)

    meta_bits = [b for b in (otype.upper(), amount, deadline) if b]
    meta = "  ·  ".join(escape(str(b)) for b in meta_bits)

    cta = ""
    if url:
        safe_url = escape(str(url), quote=True)
        cta = (
            f'<a href="{safe_url}" style="display:inline-block;margin-top:14px;padding:10px 22px;'
            'background:transparent;border:1px solid rgba(196,216,232,0.4);border-radius:999px;'
            'color:#C4D8E8;font-size:13px;font-weight:500;text-decoration:none;">View & apply →</a>'
        )
    warm_line = ""
    if warm:
        warm_line = (
            f'<p style="margin:10px 0 0;font-size:12px;color:#C4D8E8;">'
            f'Warm path: {escape(str(warm))}</p>'
        )
    org_line = f'<p style="margin:0 0 6px;font-size:12px;color:#8A8578;">{org}</p>' if org else ""
    desc_line = (
        f'<p style="margin:8px 0 0;font-size:14px;color:#8A8578;line-height:1.6;">{desc}</p>'
        if desc else ""
    )
    return f"""
      <table width="100%" style="margin:0 0 16px;background:#111111;border:1px solid #1C1C1C;border-radius:14px;padding:22px 24px;">
        <tr><td>
          <p style="margin:0 0 4px;font-size:11px;letter-spacing:0.08em;color:#8A8578;">{meta}</p>
          <h2 style="margin:0 0 2px;font-size:18px;font-weight:700;color:#F0ECE5;line-height:1.3;">{name}</h2>
          {org_line}
          {desc_line}
          {warm_line}
          <div>{runway}</div>
          {cta}
        </td></tr>
      </table>"""


def render_issue(profile, opportunities, unsubscribe_url=None, now=0):
    """Return (subject, html) for one filmmaker's issue.

    profile: dict with at least name/email. opportunities: ordered list of opportunity dicts
    (already filtered to this filmmaker's approved picks, best first). unsubscribe_url: optional
    tokenized link placed in the footer. now: epoch seconds used for the runway badge (pass
    int(time.time()); 0 renders no time-based badge for opportunities with a deadline).
    """
    name = str(profile.get("name") or "there").strip()
    first = escape(name.split()[0] if name else "there")
    n = len(opportunities)
    subject = (
        f"{n} funding {'match that fits' if n == 1 else 'matches that fit'} your work"
        if n else "A quick funding update"
    )

    cards = "".join(_opp_card(o, now) for o in opportunities)
    if not opportunities:
        cards = (
            '<p style="margin:0;font-size:15px;color:#8A8578;line-height:1.6;">'
            "No new matches cleared review this cycle. We'd rather send you nothing than junk. "
            "More soon.</p>"
        )

    intro = (
        f"Here {'is' if n == 1 else 'are'} {n} funding "
        f"{'opportunity' if n == 1 else 'opportunities'} matched to your work. "
        "A real person on our team looked at each one before this went out."
    ) if n else "A quick note from the Greenlight team."

    unsub = ""
    if unsubscribe_url:
        safe = escape(str(unsubscribe_url), quote=True)
        unsub = (
            f' · <a href="{safe}" style="color:#8A8578;text-decoration:underline;">unsubscribe</a>'
        )

    html = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#000000;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#F0ECE5;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#000000;padding:40px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:560px;">
        <tr><td style="padding:0 4px 20px;">
          <p style="margin:0 0 8px;font-size:12px;letter-spacing:0.1em;text-transform:uppercase;color:#C4D8E8;font-weight:600;">Greenlight</p>
          <h1 style="margin:0 0 10px;font-size:22px;font-weight:700;color:#F0ECE5;line-height:1.25;">hey {first},</h1>
          <p style="margin:0;font-size:15px;color:#8A8578;line-height:1.6;">{escape(intro)}</p>
        </td></tr>
        <tr><td>{cards}</td></tr>
        <tr><td style="padding:20px 4px 0;">
          <p style="margin:0;font-size:12px;color:#8A8578;line-height:1.6;">
            You're receiving this because you signed up at dory.world/funding.{unsub}
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    return subject, html

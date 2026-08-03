import os
import resend

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")
_FROM = os.getenv("RESEND_FROM_EMAIL", "Guillotine <no-reply@guillotinefilm.com>")


def _client():
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        raise RuntimeError("RESEND_API_KEY is not set")
    resend.api_key = api_key
    return resend


def send_video_ready_email(to_email: str, video_title: str, series_slug: str | None = None):
    project_url = f"{FRONTEND_URL}/series/{series_slug}" if series_slug else FRONTEND_URL
    _client().Emails.send({
        "from": _FROM,
        "to": to_email,
        "subject": f'"{video_title}" is ready to play',
        "html": f"""
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#000000;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#F0ECE5;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#000000;padding:48px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:520px;background:#111111;border:1px solid #1C1C1C;border-radius:16px;padding:40px 36px;">
        <tr><td>
          <p style="margin:0 0 8px;font-size:12px;letter-spacing:0.1em;text-transform:uppercase;color:#C4D8E8;font-weight:600;">Guillotine</p>
          <h1 style="margin:0 0 16px;font-size:24px;font-weight:700;color:#F0ECE5;line-height:1.25;">Your video is ready</h1>
          <p style="margin:0 0 28px;font-size:15px;color:#8A8578;line-height:1.6;">
            <strong style="color:#F0ECE5;">{video_title}</strong> has finished processing and is now ready to play.
          </p>
          <a href="{project_url}"
             style="display:inline-block;padding:12px 28px;background:transparent;border:1px solid rgba(196,216,232,0.4);border-radius:999px;color:#C4D8E8;font-size:14px;font-weight:500;text-decoration:none;">
            View project →
          </a>
          <p style="margin:32px 0 0;font-size:12px;color:#8A8578;">You're receiving this because you uploaded a video to Guillotine.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
""",
    })


def send_funding_confirmation_email(to_email: str, confirm_url: str):
    """Double-opt-in confirmation for the Sow Fund Radar funding newsletter."""
    _client().Emails.send({
        "from": _FROM,
        "to": to_email,
        "subject": "Confirm your Sow Fund Radar signup",
        "html": f"""
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#000000;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#F0ECE5;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#000000;padding:48px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:520px;background:#111111;border:1px solid #1C1C1C;border-radius:16px;padding:40px 36px;">
        <tr><td>
          <p style="margin:0 0 8px;font-size:12px;letter-spacing:0.1em;text-transform:uppercase;color:#C4D8E8;font-weight:600;">Sow Fund Radar</p>
          <h1 style="margin:0 0 16px;font-size:24px;font-weight:700;color:#F0ECE5;line-height:1.25;">Confirm your signup</h1>
          <p style="margin:0 0 28px;font-size:15px;color:#8A8578;line-height:1.6;">
            One tap and we'll start sending you the funding you should actually apply for — matched to your work.
          </p>
          <a href="{confirm_url}"
             style="display:inline-block;padding:12px 28px;background:transparent;border:1px solid rgba(196,216,232,0.4);border-radius:999px;color:#C4D8E8;font-size:14px;font-weight:500;text-decoration:none;">
            Confirm my email →
          </a>
          <p style="margin:32px 0 0;font-size:12px;color:#8A8578;">You're receiving this because you signed up at dory.world/funding. If that wasn't you, ignore this email.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
""",
    })


def send_funding_issue_email(to_email: str, subject: str, html: str) -> str | None:
    """Send one pre-rendered Sow Fund Radar issue. Returns the Resend message id
    (for the send log) or None if the provider didn't return one. Raises on transport
    failure so the caller can mark the draft failed and keep going."""
    resp = _client().Emails.send({
        "from": _FROM,
        "to": to_email,
        "subject": subject,
        "html": html,
    })
    if isinstance(resp, dict):
        return resp.get("id")
    return getattr(resp, "id", None)


def send_video_failed_email(to_email: str, video_title: str):
    _client().Emails.send({
        "from": _FROM,
        "to": to_email,
        "subject": f'Video processing failed — "{video_title}"',
        "html": f"""
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#000000;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#F0ECE5;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#000000;padding:48px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:520px;background:#111111;border:1px solid #1C1C1C;border-radius:16px;padding:40px 36px;">
        <tr><td>
          <p style="margin:0 0 8px;font-size:12px;letter-spacing:0.1em;text-transform:uppercase;color:#C4D8E8;font-weight:600;">Guillotine</p>
          <h1 style="margin:0 0 16px;font-size:24px;font-weight:700;color:#F0ECE5;line-height:1.25;">Video processing failed</h1>
          <p style="margin:0 0 28px;font-size:15px;color:#8A8578;line-height:1.6;">
            Unfortunately <strong style="color:#F0ECE5;">{video_title}</strong> couldn't be processed. Please try uploading again — if the problem persists, reach out to us.
          </p>
          <a href="{FRONTEND_URL}/studio"
             style="display:inline-block;padding:12px 28px;background:transparent;border:1px solid rgba(196,216,232,0.4);border-radius:999px;color:#C4D8E8;font-size:14px;font-weight:500;text-decoration:none;">
            Go to Studio →
          </a>
          <p style="margin:32px 0 0;font-size:12px;color:#8A8578;">You're receiving this because you uploaded a video to Guillotine.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
""",
    })

import logging, os, smtplib, ssl
from email.message import EmailMessage
LOG = logging.getLogger('fvg.mail')
FROM = os.getenv('MAIL_FROM', 'FeedVisualGuard <feedvisual@mail.decisionmodels.io>')

def send(to: str, subject: str, body: str) -> bool:
    user, pw = os.getenv('SES_SMTP_USER'), os.getenv('SES_SMTP_PASSWORD')
    if not user or not pw or any(c in to for c in '\r\n,;'): LOG.warning('mail_not_sent'); return False
    m = EmailMessage(); m['From'] = FROM; m['To'] = to; m['Reply-To'] = 'info@decisionmodels.io'; m['Subject'] = subject.replace('\n', ' '); m.set_content(body)
    try:
        with smtplib.SMTP(os.getenv('SES_SMTP_HOST', 'email-smtp.eu-central-1.amazonaws.com'), 587, timeout=20) as s:
            s.starttls(context=ssl.create_default_context()); s.login(user, pw); s.send_message(m)
        return True
    except (smtplib.SMTPException, OSError) as e:
        LOG.warning('mail_failed %s', type(e).__name__); return False

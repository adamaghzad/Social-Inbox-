"""Internal staff alerts; separate from customer reply approval and delivery."""
import smtplib
import ssl
from email.message import EmailMessage
import httpx
from ..config import settings
from .channels import ProviderFailure


class AlertProvider:
    def send(self, channel, recipient, text):
        cfg = settings()
        if channel == "email":
            message = EmailMessage()
            message["From"], message["To"], message["Subject"] = cfg.smtp_from, recipient, "Social Inbox — alerte critique"
            message.set_content(text)
            smtp_class = smtplib.SMTP_SSL if cfg.smtp_tls_mode == "ssl" else smtplib.SMTP
            try:
                with smtp_class(cfg.smtp_host, cfg.smtp_port, timeout=20) as smtp:
                    if cfg.smtp_tls_mode == "starttls":
                        smtp.starttls(context=ssl.create_default_context())
                    if cfg.smtp_user:
                        smtp.login(cfg.smtp_user, cfg.smtp_password)
                    smtp.send_message(message)
            except smtplib.SMTPRecipientsRefused as exc:
                raise ProviderFailure("alert_recipient_refused") from exc
            except (smtplib.SMTPException, OSError) as exc:
                raise ProviderFailure("alert_delivery_unknown", ambiguous=True) from exc
        elif channel == "sms":
            try:
                headers = {"Authorization": "Bearer " + cfg.sms_gateway_token} if cfg.sms_gateway_token else {}
                response = httpx.post(cfg.sms_gateway_url, json={"to": recipient, "message": text}, headers=headers, timeout=20, follow_redirects=False)
                if response.status_code == 429:
                    raise ProviderFailure("alert_rate_limited", retryable=True)
                if response.status_code >= 500:
                    raise ProviderFailure("alert_delivery_unknown", ambiguous=True)
                response.raise_for_status()
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise ProviderFailure("alert_unreachable", retryable=True) from exc
            except httpx.HTTPError as exc:
                raise ProviderFailure("alert_delivery_unknown", ambiguous=True) from exc
        else:
            raise ProviderFailure("unsupported_alert_channel")

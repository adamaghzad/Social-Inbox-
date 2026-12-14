import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from html import unescape
from urllib.parse import urlsplit
import httpx
from ..config import settings
from ..security import decrypt


class ProviderFailure(Exception):
    def __init__(self, code, retryable=False, ambiguous=False):
        super().__init__(code)
        self.code, self.retryable, self.ambiguous = code, retryable, ambiguous


@dataclass
class Incoming:
    provider_id: str
    thread_id: str
    sender: str
    name: str
    text: str
    received_at: datetime
    metadata: dict = field(default_factory=dict)
    attachments: list[dict] = field(default_factory=list)


def decode64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def timestamp(value):
    return datetime.fromtimestamp(float(value), tz=timezone.utc)


def telegram_messages(payload):
    value = payload.get("message")
    if not value or value.get("from", {}).get("is_bot"):
        return []
    chat = str(value["chat"]["id"])
    # Group chats are deliberately unsupported: sending may disclose a private reply to a group.
    if value["chat"].get("type") != "private":
        return []
    sender = value.get("from", {})
    files = []
    photo = value.get("photo", [])
    if photo:
        files.append({"file_id": photo[-1]["file_id"], "filename": "photo.jpg", "mime": "image/jpeg"})
    for kind in ("document", "voice", "audio", "video"):
        if kind in value:
            media = value[kind]
            files.append({"file_id": media["file_id"], "filename": media.get("file_name", kind + ".ogg"), "mime": media.get("mime_type", "application/octet-stream")})
    return [Incoming(str(value["message_id"]), chat, chat, " ".join(filter(None, [sender.get("first_name"), sender.get("last_name")])),
                     value.get("text", value.get("caption", "")), timestamp(value["date"]), attachments=files)]


def meta_messages(channel, payload, external_id):
    result = []
    for entry in payload.get("entry", []):
        if channel == "facebook":
            if str(entry.get("id")) != external_id:
                continue
            for event in entry.get("messaging", []):
                msg = event.get("message", {})
                if not msg or msg.get("is_echo") or str(event.get("recipient", {}).get("id")) != external_id:
                    continue
                sender = str(event["sender"]["id"])
                files = [{"url": a["payload"]["url"], "filename": "messenger_" + a["type"], "mime": "application/octet-stream"} for a in msg.get("attachments", []) if a.get("payload", {}).get("url")]
                result.append(Incoming(msg["mid"], sender, sender, sender, msg.get("text", ""), timestamp(event["timestamp"] / 1000), attachments=files))
        else:
            for change in entry.get("changes", []):
                value = change.get("value", {})
                if str(value.get("metadata", {}).get("phone_number_id")) != external_id:
                    continue
                names = {c["wa_id"]: c.get("profile", {}).get("name", c["wa_id"]) for c in value.get("contacts", [])}
                for msg in value.get("messages", []):
                    sender = msg["from"]
                    kind = msg["type"]
                    text = msg.get("text", {}).get("body", "")
                    files = []
                    if kind in {"image", "audio", "document", "video", "sticker"}:
                        media = msg[kind]
                        text = media.get("caption", text)
                        files.append({"media_id": media["id"], "filename": media.get("filename", "whatsapp_" + kind), "mime": media.get("mime_type", "application/octet-stream")})
                    result.append(Incoming(msg["id"], sender, sender, names.get(sender, sender), text, timestamp(msg["timestamp"]), attachments=files))
    return result


def gmail_message(payload):
    headers = {h["name"].lower(): h["value"] for h in payload.get("payload", {}).get("headers", [])}
    name, sender = parseaddr(headers.get("from", ""))
    texts, html, files = [], [], []
    def walk(part, path=None):
        path = path or []
        body = part.get("body", {})
        filename = part.get("filename")
        mime = part.get("mimeType", "application/octet-stream")
        if filename:
            files.append({"filename": filename, "mime": mime, "message_id": payload["id"],
                          "attachment_id": body.get("attachmentId"), "part_path": path})
        elif body.get("data"):
            decoded = decode64(body["data"]).decode("utf8", errors="replace")
            if mime == "text/plain":
                texts.append(decoded)
            elif mime == "text/html":
                html.append(unescape(re.sub(r"<[^>]+>", " ", decoded)))
        for index, child in enumerate(part.get("parts", [])):
            walk(child, path + [index])
    walk(payload.get("payload", {}))
    return Incoming(payload["id"], payload["threadId"], sender, name or sender, "\n".join(texts or html),
                    timestamp(int(payload.get("internalDate", "0")) / 1000),
                    metadata={"headers": headers, "subject": headers.get("subject", ""), "rfc_message_id": headers.get("message-id", "")}, attachments=files)


def verify_webhook(account, headers, body):
    credentials = decrypt(account.credentials)
    if account.channel == "telegram":
        actual = headers.get("x-telegram-bot-api-secret-token", "")
        expected = credentials.get("webhook_secret", "")
        return bool(expected) and hmac.compare_digest(actual.encode(), expected.encode())
    if account.channel in {"whatsapp", "facebook"}:
        return verify_meta_signature(credentials.get("app_secret", ""), headers, body)
    if account.channel == "email":
        from google.oauth2 import id_token
        from google.auth.transport.requests import Request
        token = headers.get("authorization", "").removeprefix("Bearer ")
        try:
            claims = id_token.verify_oauth2_token(token, Request(), settings().gmail_push_audience)
            return bool(settings().gmail_push_audience and settings().gmail_push_service_account
                        and claims.get("email_verified") and claims.get("email") == settings().gmail_push_service_account)
        except Exception:
            # Google verification errors are deliberately not exposed to webhook callers.
            return False
    return False


def verify_meta_signature(secret, headers, body):
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(headers.get("x-hub-signature-256", "").encode(), expected.encode())


class ChannelProvider:
    def __init__(self, account, client=None):
        self.account = account
        self.credentials = decrypt(account.credentials)
        self.client = client or httpx.Client(timeout=httpx.Timeout(30, connect=5), follow_redirects=False)

    def require_credentials(self):
        key = "bot_token" if self.account.channel == "telegram" else "access_token"
        if self.account.channel != "email" and not self.credentials.get(key):
            raise ProviderFailure("credentials_missing")

    def request(self, method, url, delivery=False, **kwargs):
        try:
            response = self.client.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderFailure("provider_unreachable", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderFailure("delivery_unknown" if delivery else "provider_io", retryable=not delivery, ambiguous=delivery) from exc
        if response.status_code == 429:
            raise ProviderFailure("provider_rate_limited", retryable=True)
        if response.status_code >= 500:
            raise ProviderFailure("provider_server_error", retryable=not delivery, ambiguous=delivery)
        if response.status_code >= 400:
            raise ProviderFailure("provider_rejected_" + str(response.status_code))
        return response

    def gmail_headers(self):
        if self.credentials.get("refresh_token"):
            response = self.request("POST", "https://oauth2.googleapis.com/token", data={
                "client_id": settings().gmail_client_id, "client_secret": settings().gmail_client_secret,
                "refresh_token": self.credentials["refresh_token"], "grant_type": "refresh_token"})
            token = response.json()["access_token"]
        else:
            token = self.credentials.get("access_token", "")
        if not token:
            raise ProviderFailure("credentials_missing")
        return {"Authorization": "Bearer " + token}

    def send(self, recipient, text, key, metadata=None, template=None):
        self.require_credentials()
        channel = self.account.channel
        metadata = metadata or {}
        if channel == "telegram":
            if len(text.encode("utf-16-le")) // 2 > 4096:
                raise ProviderFailure("telegram_text_limit")
            result = self.request("POST", f"https://api.telegram.org/bot{self.credentials['bot_token']}/sendMessage",
                                  delivery=True, json={"chat_id": recipient, "text": text, "link_preview_options": {"is_disabled": True}}).json()
            if not result.get("ok"):
                raise ProviderFailure("telegram_rejected")
            return str(result["result"]["message_id"])
        base = "https://graph.facebook.com/" + settings().meta_api_version
        if channel == "whatsapp":
            body = {"messaging_product": "whatsapp", "to": recipient, "biz_opaque_callback_data": key}
            if template:
                body.update(type="template", template={"name": template["name"], "language": {"code": template["language"]}, "components": template.get("components", [])})
            else:
                if len(text) > 4096:
                    raise ProviderFailure("whatsapp_text_limit")
                body.update(type="text", text={"body": text, "preview_url": False})
            result = self.request("POST", f"{base}/{self.account.external_id}/messages", delivery=True,
                                  headers={"Authorization": "Bearer " + self.credentials["access_token"]}, json=body).json()
            return result["messages"][0]["id"]
        if channel == "facebook":
            if len(text) > 2000:
                raise ProviderFailure("messenger_text_limit")
            result = self.request("POST", f"{base}/{self.account.external_id}/messages", delivery=True,
                                  headers={"Authorization": "Bearer " + self.credentials["access_token"]},
                                  json={"recipient": {"id": recipient}, "messaging_type": "RESPONSE", "message": {"text": text, "metadata": key}}).json()
            return result["message_id"]
        if channel == "email":
            msg = EmailMessage()
            msg["To"], msg["From"] = recipient, self.account.external_id
            msg["Subject"] = "Re: " + metadata.get("subject", "")[:200]
            msg["Message-ID"] = f"<{key}@social-inbox.local>"
            if metadata.get("rfc_message_id"):
                msg["In-Reply-To"] = msg["References"] = metadata["rfc_message_id"]
            msg.set_content(text)
            body = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
            if metadata.get("thread_id"):
                body["threadId"] = metadata["thread_id"]
            result = self.request("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", delivery=True,
                                  headers=self.gmail_headers(), json=body).json()
            return result["id"]
        raise ProviderFailure("unsupported_channel")

    def probe(self):
        self.require_credentials()
        channel = self.account.channel
        if channel == "telegram":
            result = self.request("GET", f"https://api.telegram.org/bot{self.credentials['bot_token']}/getWebhookInfo").json()
            if not result.get("ok"):
                raise ProviderFailure("telegram_rejected")
            info = result["result"]
            return {"ok": bool(info.get("url")), "pending": info.get("pending_update_count", 0), "configured": bool(info.get("url"))}
        if channel == "email":
            self.request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=self.gmail_headers())
        else:
            # /me verifies the Page bound to a Messenger Page token, not public Page visibility.
            identity = "me" if channel == "facebook" else self.account.external_id
            result = self.request("GET", f"https://graph.facebook.com/{settings().meta_api_version}/{identity}", params={"fields": "id"},
                                  headers={"Authorization": "Bearer " + self.credentials["access_token"]}).json()
            if str(result.get("id", "")) != self.account.external_id:
                raise ProviderFailure("connected_identity_mismatch")
            return {"ok": True, "configured": True, "identity_verified": True}
        return {"ok": True, "configured": True}

    def configure_webhook(self, url):
        self.require_credentials()
        if self.account.channel == "telegram":
            result = self.request("POST", f"https://api.telegram.org/bot{self.credentials['bot_token']}/setWebhook",
                                json={"url": url, "secret_token": self.credentials["webhook_secret"], "allowed_updates": ["message"]}).json()
            if result.get("ok") is not True:
                raise ProviderFailure("webhook_subscription_rejected")
            return result
        if self.account.channel == "email":
            return self.request("POST", "https://gmail.googleapis.com/gmail/v1/users/me/watch", headers=self.gmail_headers(),
                                json={"topicName": self.account.config["pubsub_topic"], "labelIds": ["INBOX"]}).json()
        base = "https://graph.facebook.com/" + settings().meta_api_version
        headers = {"Authorization": "Bearer " + self.credentials["access_token"]}
        if self.account.channel == "whatsapp":
            business, application = self.account.config.get("waba_id"), self.account.config.get("app_id")
            token = self.credentials.get("verify_token")
            if not business or not application or not token:
                raise ProviderFailure("whatsapp_waba_app_id_and_verify_token_required")
            if not url.startswith("https://") or len(url) > 200:
                raise ProviderFailure("public_https_callback_required")
            subscriptions = self.request("GET", f"{base}/{business}/subscribed_apps", headers=headers).json()
            subscribed = any(str(value.get("whatsapp_business_api_data", {}).get("id")) == str(application) for value in subscriptions.get("data", []))
            if not subscribed:
                result = self.request("POST", f"{base}/{business}/subscribed_apps", headers=headers).json()
                if result.get("success") is not True:
                    raise ProviderFailure("webhook_subscription_rejected")
            # Phone-level override preserves other numbers' app/WABA callback configuration.
            result = self.request("POST", f"{base}/{self.account.external_id}", headers=headers,
                                  json={"webhook_configuration": {"override_callback_uri": url, "verify_token": token}}).json()
        elif self.account.channel == "facebook":
            result = self.request("POST", f"{base}/{self.account.external_id}/subscribed_apps", headers=headers,
                                  data={"subscribed_fields": "messages,message_deliveries,message_reads,message_echoes"}).json()
        else:
            raise ProviderFailure("unsupported_channel")
        if result.get("success") is not True:
            raise ProviderFailure("webhook_subscription_rejected")
        return {"ok": True, "dashboard_setup_required": self.account.channel == "facebook"}

    def approved_templates(self):
        if self.account.channel != "whatsapp" or not self.account.config.get("waba_id"):
            raise ProviderFailure("whatsapp_business_account_id_required")
        url = f"https://graph.facebook.com/{settings().meta_api_version}/{self.account.config['waba_id']}/message_templates"
        templates, after = [], None
        while True:
            params = {"fields": "name,language,status,components", "limit": 100}
            if after:
                params["after"] = after
            data = self.request("GET", url, headers={"Authorization": "Bearer " + self.credentials["access_token"]}, params=params).json()
            for template in data.get("data", []):
                from ..services.templates import normalize_template
                definition = normalize_template(template)
                if definition:
                    templates.append(definition)
            paging = data.get("paging", {})
            if not paging.get("next"):
                break
            after = paging["cursors"]["after"]
        return templates

    def sync_gmail(self):
        base = "https://gmail.googleapis.com/gmail/v1/users/me"
        headers = self.gmail_headers()
        profile = self.request("GET", base + "/profile", headers=headers).json()
        cursor = profile["historyId"]
        ids, page = set(), None
        while True:
            params = {"maxResults": 100}
            if page:
                params["pageToken"] = page
            if self.account.sync_cursor:
                params.update(startHistoryId=self.account.sync_cursor, historyTypes="messageAdded")
                try:
                    response = self.request("GET", base + "/history", headers=headers, params=params).json()
                except ProviderFailure as exc:
                    if exc.code != "provider_rejected_404":
                        raise
                    # Expired history cursors require a full sync. Unique provider keys absorb repeats.
                    self.account.sync_cursor = None
                    return self.sync_gmail()
                for history in response.get("history", []):
                    for item in history.get("messagesAdded", []):
                        if "INBOX" in item["message"].get("labelIds", []):
                            ids.add(item["message"]["id"])
            else:
                params["labelIds"] = "INBOX"
                response = self.request("GET", base + "/messages", headers=headers, params=params).json()
                ids.update(item["id"] for item in response.get("messages", []))
            page = response.get("nextPageToken")
            if not page:
                break
        messages = [gmail_message(self.request("GET", base + "/messages/" + identity, headers=headers).json()) for identity in sorted(ids)]
        return messages, cursor

    def download(self, reference):
        self.require_credentials()
        channel = self.account.channel
        if channel == "email":
            if reference.get("attachment_id"):
                data = self.request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages/" + reference["message_id"] + "/attachments/" + reference["attachment_id"], headers=self.gmail_headers()).json()["data"]
            else:
                part = self.request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages/" + reference["message_id"], headers=self.gmail_headers()).json()["payload"]
                for index in reference.get("part_path", []):
                    part = part["parts"][index]
                data = part["body"]["data"]
            content = decode64(data)
            if len(content) > settings().max_attachment_bytes:
                raise ProviderFailure("attachment_too_large")
            return content
        headers = {}
        if channel == "telegram":
            response = self.request("GET", f"https://api.telegram.org/bot{self.credentials['bot_token']}/getFile", params={"file_id": reference["file_id"]}).json()
            path = response["result"]["file_path"]
            url = f"https://api.telegram.org/file/bot{self.credentials['bot_token']}/{path}"
        elif channel == "whatsapp":
            headers = {"Authorization": "Bearer " + self.credentials["access_token"]}
            response = self.request("GET", f"https://graph.facebook.com/{settings().meta_api_version}/{reference['media_id']}", headers=headers).json()
            if response.get("file_size", 0) > settings().max_attachment_bytes:
                raise ProviderFailure("attachment_too_large")
            url = response["url"]
        else:
            url = reference["url"]
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        allowed = hostname == "api.telegram.org" or any(hostname.endswith("." + suffix) or hostname == suffix for suffix in ("fbcdn.net", "fbsbx.com", "facebook.com", "whatsapp.net"))
        if parsed.scheme != "https" or parsed.port not in (None, 443) or parsed.username or not allowed:
            raise ProviderFailure("unsafe_media_url")
        try:
            with self.client.stream("GET", url, headers=headers) as response:
                response.raise_for_status()
                if int(response.headers.get("content-length", "0")) > settings().max_attachment_bytes:
                    raise ProviderFailure("attachment_too_large")
                chunks, size = [], 0
                for chunk in response.iter_bytes(65536):
                    size += len(chunk)
                    if size > settings().max_attachment_bytes:
                        raise ProviderFailure("attachment_too_large")
                    chunks.append(chunk)
                return b"".join(chunks)
        except httpx.HTTPError as exc:
            raise ProviderFailure("attachment_download_failed", retryable=True) from exc


def get_provider(account):
    return ChannelProvider(account)

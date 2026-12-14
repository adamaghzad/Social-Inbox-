"""Optional comparison; the remote verdict never changes the local result."""
import httpx
from ..config import settings

VERDICTS = {'quarantine', 'spam', 'automatic', 'newsletters', 'suspects', 'legitimate'}
HEADER_NAMES = {'auto-submitted', 'precedence', 'list-unsubscribe'}

def compare_spam(text, sender, metadata, blocked, allowed, unsafe, ml_score, local, client=None):
    config = settings()
    if not config.spam_shadow_url or len(config.spam_service_token) < 32:
        return 'disabled'
    if len(text) > 500000 or len(blocked) > 5000 or len(allowed) > 5000:
        return 'input_too_large'
    headers = {str(k): str(v) for k,v in (metadata or {}).get('headers', {}).items() if str(k).casefold() in HEADER_NAMES}
    payload = {'text':text, 'sender':sender, 'headers':headers, 'blocked':list(blocked), 'allowed':list(allowed), 'unsafe':unsafe, 'ml_score':ml_score}
    auth = {'Authorization':'Bearer ' + config.spam_service_token}
    try:
        if client is not None:
            response = client.post(config.spam_shadow_url.rstrip('/') + '/v1/check', json=payload, headers=auth)
        else:
            with httpx.Client(timeout=httpx.Timeout(2, connect=1), follow_redirects=False) as connection:
                response = connection.post(config.spam_shadow_url.rstrip('/') + '/v1/check', json=payload, headers=auth)
        response.raise_for_status()
        result = response.json()
        if (not isinstance(result, dict) or result.get('contract_version') != '1' or result.get('verdict') not in VERDICTS
                or type(result.get('reply_allowed')) is not bool):
            return 'invalid_response'
        return 'matched' if result['verdict'] == local.verdict and result['reply_allowed'] == local.reply_allowed else 'mismatch'
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return 'unavailable'

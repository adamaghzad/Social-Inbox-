"""Optional shadow comparison: service output never controls a safety decision."""
import httpx
from ..config import settings
from ..services.engine import hard_risk

def compare_risk(text, rules, vip, client=None):
    config = settings()
    if not config.risk_shadow_url or len(config.risk_service_token) < 32:
        return 'disabled'
    local, _ = hard_risk(text, rules, {'vip': vip})
    try:
        if client is not None:
            response = client.post(config.risk_shadow_url.rstrip('/') + '/v1/assess', json={'text': text, 'rules': rules, 'vip': vip}, headers={'Authorization': 'Bearer ' + config.risk_service_token})
        else:
            with httpx.Client(timeout=httpx.Timeout(2, connect=1), follow_redirects=False) as conn:
                response = conn.post(config.risk_shadow_url.rstrip('/') + '/v1/assess', json={'text': text, 'rules': rules, 'vip': vip}, headers={'Authorization': 'Bearer ' + config.risk_service_token})
        response.raise_for_status()
        result = response.json()
        if result.get('contract_version') != '1' or type(result.get('level')) is not int or result['level'] not in range(4):
            return 'invalid_response'
        return 'matched' if result['level'] == local else 'mismatch'
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        return 'unavailable'

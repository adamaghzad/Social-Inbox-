"""Remote document extractor. Errors never fall back to unchecked extraction."""
import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ..config import settings
from .files import FileFailure

REJECTED = {413, 415, 422}

class Page(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page: int | None
    text: str = Field(max_length=100000)
    kind: str | None = None

class Extraction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    contract_version: str
    text: str = Field(max_length=100000)
    provenance: list[Page] = Field(max_length=50)

class RemoteExtractor:
    def __init__(self, client=None):
        self.client = client

    def extract(self, data, mime):
        config = settings()
        if not config.document_service_url or len(config.document_service_token) < 32:
            raise FileFailure('document_service_not_configured')
        headers = {'Authorization':'Bearer ' + config.document_service_token, 'X-Document-Mime':mime, 'Content-Type':'application/octet-stream'}
        try:
            if self.client:
                response = self.client.post(config.document_service_url.rstrip('/') + '/v1/extract', headers=headers, content=data)
            else:
                with httpx.Client(timeout=httpx.Timeout(300, connect=5), follow_redirects=False) as client:
                    response = client.post(config.document_service_url.rstrip('/') + '/v1/extract', headers=headers, content=data)
            if response.status_code in REJECTED:
                # The service refused the file itself (too large, wrong type, unsafe or unreadable): not an outage.
                raise FileFailure('document_rejected')
            response.raise_for_status()
            result = Extraction.model_validate(response.json())
            if result.contract_version != '1': raise ValueError('Invalid contract version')
            return result.text, [page.model_dump(exclude_none=True) | ({'page': None} if page.page is None else {}) for page in result.provenance]
        except (httpx.HTTPError, ValidationError, ValueError, TypeError):
            raise FileFailure('document_service_unavailable') from None

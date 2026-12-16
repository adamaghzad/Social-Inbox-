import importlib.util
from pathlib import Path
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "stack_e2e.py"


@pytest.fixture
def runner():
    if not SCRIPT.exists():
        pytest.skip("scripts/ is not part of the backend image")
    spec = importlib.util.spec_from_file_location("stack_e2e", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runner_reports_services_disabled_by_empty_env_values(runner):
    environment = {"RISK_SHADOW_URL": "", "SPAM_SHADOW_URL": "http://spam-service:8012", "DOCUMENT_SERVICE_URL": None}
    assert runner.disabled_services(environment) == ["RISK_SHADOW_URL", "DOCUMENT_SERVICE_URL"]


def test_runner_accepts_configured_services(runner):
    environment = {"RISK_SHADOW_URL": "http://risk-service:8011", "SPAM_SHADOW_URL": "http://spam-service:8012",
                   "DOCUMENT_SERVICE_URL": "http://document-service:8013"}
    assert runner.disabled_services(environment) == []

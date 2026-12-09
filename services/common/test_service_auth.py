from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.service_auth import (
    ServiceAuthConfigurationError,
    require_unique_service_tokens,
    service_principal_for_token,
)


def test_service_tokens_must_be_distinct_by_destination():
    with pytest.raises(ServiceAuthConfigurationError, match="must use distinct"):
        require_unique_service_tokens({
            "AETHERSTACK_ROUTER_TOKEN": "r" * 48,
            "AETHERSTACK_GUARDRAILS_TOKEN": "r" * 48,
        })


def test_unset_optional_tokens_are_not_compared():
    require_unique_service_tokens({
        "AETHERSTACK_ROUTER_TOKEN": None,
        "AETHERSTACK_GUARDRAILS_TOKEN": "g" * 48,
    })


def test_service_tokens_resolve_distinct_caller_identity():
    tokens = {"workbench": "w" * 48, "guardrails": "g" * 48}
    assert service_principal_for_token(tokens, "w" * 48) == "workbench"
    assert service_principal_for_token(tokens, "g" * 48) == "guardrails"
    assert service_principal_for_token(tokens, "x" * 48) is None
    assert service_principal_for_token(tokens, None) is None

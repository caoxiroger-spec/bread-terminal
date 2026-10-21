from types import SimpleNamespace

import pytest

from app.schemas.dcf import CrossCheckRequest
from app.services import ai_service, company_service, dcf_service


def test_unconfigured_ai_does_not_wait_for_external_context(monkeypatch):
    monkeypatch.setattr(ai_service, 'get_llm_provider', lambda: SimpleNamespace(name='mock'))
    def forbidden(*args):
        raise AssertionError('Unconfigured AI must not fetch external context')
    monkeypatch.setattr(ai_service, '_gather_context', forbidden)
    assert ai_service.research('NVDA', 'What changed?')['ai_configured'] is False


def test_cross_check_even_count_uses_arithmetic_median_and_model_currency():
    result = dcf_service.cross_check(CrossCheckRequest(
        ticker='PDD', currency='CNY', current_price=100,
        forward_eps=10, pe_multiple=10, dcf_intrinsic=200,
    ))
    assert result.currency == 'CNY'
    assert result.median_implied_price == pytest.approx(150)
    assert result.consensus_implied_price == pytest.approx(150)


def test_search_no_matches_keeps_list_contract(monkeypatch):
    monkeypatch.setattr(company_service, 'get_company_profile_provider', lambda: SimpleNamespace(name='mock', search=lambda query: []))
    assert company_service.search('not-a-ticker') == []

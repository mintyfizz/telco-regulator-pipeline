import pytest
from pydantic import ValidationError
from telco_generator.config import SUPPORTED_DOMAINS, GeneratorConfig, get_default_config


def test_default_config_selects_all_supported_domains() -> None:
    config = get_default_config()

    assert config.domains == list(SUPPORTED_DOMAINS)
    assert config.start_year <= config.end_year


def test_default_domains_are_not_shared_between_instances() -> None:
    first = GeneratorConfig()
    first.domains.append("subscribers")

    assert GeneratorConfig().domains == list(SUPPORTED_DOMAINS)


def test_single_year_range_is_allowed() -> None:
    config = GeneratorConfig(start_year=2022, end_year=2022)

    assert config.start_year == config.end_year == 2022


def test_inverted_year_range_is_rejected() -> None:
    with pytest.raises(ValidationError, match="start_year"):
        GeneratorConfig(start_year=2024, end_year=2020)


def test_unknown_domain_is_rejected_with_helpful_message() -> None:
    with pytest.raises(ValidationError, match="unknown domain\\(s\\): trafic_sms"):
        GeneratorConfig(domains=["subscribers", "trafic_sms"])


def test_empty_domain_list_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one domain"):
        GeneratorConfig(domains=[])


def test_duplicate_domains_are_collapsed_preserving_order() -> None:
    config = GeneratorConfig(domains=["qos", "subscribers", "qos"])

    assert config.domains == ["qos", "subscribers"]


@pytest.mark.parametrize("period", ["2025-00", "2025-13", "25-01", "2025-1"])
def test_malformed_period_is_rejected(period: str) -> None:
    with pytest.raises(ValidationError):
        GeneratorConfig(period=period)

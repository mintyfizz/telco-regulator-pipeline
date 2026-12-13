"""Behavioural tests for controlled anomaly injection.

Each anomaly code is meant to create a specific data-quality condition that the
silver validation and dbt tests are expected to catch. These tests run each
domain over many seeds and assert that the condition named by the injected
code actually holds, and that every code in the domain is reachable.
"""

import copy
import json

import numpy as np
import pytest
from telco_generator.anomalies import apply_controlled_anomalies

Record = dict[str, object]

SEEDS = range(200)


def _inject(domain: str, base: Record, seed: int) -> tuple[Record, str]:
    record = copy.deepcopy(base)
    changed = apply_controlled_anomalies(
        domain=domain,
        records=[record],
        rng=np.random.default_rng(seed),
        anomaly_rate=1.0,
    )
    assert changed == 1
    payload = json.loads(str(record["_raw_payload"]))
    marker = payload["_synthetic_anomaly"]
    assert marker["domain"] == domain
    assert marker["changed_fields"] == sorted(marker["changed_fields"])
    for field in marker["changed_fields"]:
        assert payload[field] == record[field]
    return record, str(marker["code"])


def _codes_seen(domain: str, base: Record) -> set[str]:
    return {_inject(domain, base, seed)[1] for seed in SEEDS}


SUBSCRIBERS: Record = {
    "service_segment": "mobile",
    "total_subscribers": 1_000,
    "active_subscribers_30d": 900,
    "new_activations": 50,
    "churn_count": 20,
    "arpu_xaf": 1_500.0,
    "_raw_payload": "{}",
}


def test_subscriber_anomalies_create_their_named_condition() -> None:
    for seed in SEEDS:
        record, code = _inject("subscribers", SUBSCRIBERS, seed)
        if code == "active_exceeds_total":
            assert _int(record["active_subscribers_30d"]) > _int(record["total_subscribers"])
        elif code == "subscriber_spike":
            for field in ("total_subscribers", "active_subscribers_30d", "new_activations"):
                assert _int(record[field]) >= 1.8 * _int(SUBSCRIBERS[field]) - 1
        elif code == "arpu_spike":
            assert float(record["arpu_xaf"]) >= 2.2 * float(SUBSCRIBERS["arpu_xaf"])
        else:
            pytest.fail(f"unexpected subscriber anomaly {code}")

    assert _codes_seen("subscribers", SUBSCRIBERS) == {
        "active_exceeds_total",
        "subscriber_spike",
        "arpu_spike",
    }


VOICE_MOBILE: Record = {
    "service_segment": "mobile",
    "voice_minutes_outgoing_onnet": 10_000,
    "voice_minutes_outgoing_offnet": 4_000,
    "voice_minutes_fixed_local": 0,
    "_raw_payload": "{}",
}


def test_voice_anomalies_spike_or_leak_into_other_segment() -> None:
    for seed in SEEDS:
        record, code = _inject("traffic_voice", VOICE_MOBILE, seed)
        if code == "voice_traffic_spike":
            assert _int(record["voice_minutes_outgoing_onnet"]) >= 30_000
            # Zero-valued fields must stay zero: spikes never invent cross-segment traffic.
            assert record["voice_minutes_fixed_local"] == 0
        elif code == "voice_segment_metric_leak":
            assert record["voice_minutes_fixed_local"] == 500
        else:
            pytest.fail(f"unexpected voice anomaly {code}")

    assert _codes_seen("traffic_voice", VOICE_MOBILE) == {
        "voice_traffic_spike",
        "voice_segment_metric_leak",
    }


def test_voice_leak_on_fixed_segment_populates_mobile_metric() -> None:
    fixed: Record = {
        "service_segment": "fixed_voice",
        "voice_minutes_fixed_local": 2_000,
        "voice_minutes_outgoing_onnet": 0,
        "_raw_payload": "{}",
    }
    leaks = [
        record
        for record, code in (_inject("traffic_voice", fixed, seed) for seed in SEEDS)
        if code == "voice_segment_metric_leak"
    ]
    assert leaks
    assert all(record["voice_minutes_outgoing_onnet"] == 100 for record in leaks)


SMS: Record = {
    "service_segment": "mobile",
    "sms_count_outgoing_onnet": 5_000,
    "sms_count_outgoing_offnet": 1_000,
    "sms_count_outgoing_international": 50,
    "sms_count_incoming_national": 4_000,
    "_raw_payload": "{}",
}


def test_sms_anomalies_spike_or_zero_out() -> None:
    sms_fields = [field for field in SMS if field.startswith("sms_count_")]
    for seed in SEEDS:
        record, code = _inject("traffic_sms", SMS, seed)
        if code == "sms_traffic_spike":
            for field in sms_fields:
                assert _int(record[field]) >= 4 * _int(SMS[field])
        elif code == "sms_zero_outage":
            assert all(record[field] == 0 for field in sms_fields)
        else:
            pytest.fail(f"unexpected sms anomaly {code}")

    assert _codes_seen("traffic_sms", SMS) == {"sms_traffic_spike", "sms_zero_outage"}


INTERNET_MOBILE: Record = {
    "service_segment": "mobile",
    "data_consumed_mb_4g": 50_000.0,
    "data_consumed_mb_3g": 8_000.0,
    "data_consumed_mb_fiber": 0.0,
    "data_consumed_mb_5g": None,
    "_raw_payload": "{}",
}


def test_internet_anomalies_spike_or_leak() -> None:
    for seed in SEEDS:
        record, code = _inject("traffic_internet", INTERNET_MOBILE, seed)
        assert record["data_consumed_mb_5g"] is None
        if code == "internet_traffic_spike":
            assert float(record["data_consumed_mb_4g"]) >= 150_000.0
            assert record["data_consumed_mb_fiber"] == 0.0
        elif code == "internet_segment_metric_leak":
            assert record["data_consumed_mb_fiber"] == 500.0
        else:
            pytest.fail(f"unexpected internet anomaly {code}")

    assert _codes_seen("traffic_internet", INTERNET_MOBILE) == {
        "internet_traffic_spike",
        "internet_segment_metric_leak",
    }


QOS_MOBILE: Record = {
    "service_segment": "mobile",
    "network_availability_pct": 99.2,
    "call_drop_rate_pct": 1.4,
    "call_setup_success_rate_pct": 97.5,
    "qos_related_complaints": 30,
    "avg_latency_ms": 60,
    "fixed_service_repair_time_hours": None,
    "_raw_payload": "{}",
}


def test_qos_anomalies_create_their_named_condition() -> None:
    for seed in SEEDS:
        record, code = _inject("qos", QOS_MOBILE, seed)
        # Mobile records have no repair-time metric; anomalies must not invent one.
        assert record["fixed_service_repair_time_hours"] is None
        if code == "qos_perfect_report":
            assert record["network_availability_pct"] == 100.0
            assert record["call_drop_rate_pct"] == 0.0
            assert record["call_setup_success_rate_pct"] == 100.0
        elif code == "qos_degradation":
            assert float(record["network_availability_pct"]) < 99.2
            assert record["qos_related_complaints"] == 240
            assert record["avg_latency_ms"] == 180
        elif code == "complaint_spike":
            assert record["qos_related_complaints"] == 360
        else:
            pytest.fail(f"unexpected qos anomaly {code}")

    assert _codes_seen("qos", QOS_MOBILE) == {
        "qos_perfect_report",
        "qos_degradation",
        "complaint_spike",
    }


def test_qos_degradation_never_drops_availability_below_floor() -> None:
    low = dict(QOS_MOBILE, network_availability_pct=45.0)
    for seed in SEEDS:
        record, code = _inject("qos", low, seed)
        if code == "qos_degradation":
            assert record["network_availability_pct"] == 40.0


REVENUE: Record = {
    "service_segment": "mobile",
    "revenue_voice_xaf": 600_000,
    "revenue_data_xaf": 400_000,
    "total_revenue_xaf": 1_000_000,
    "usf_contribution_xaf": 20_000,
    "_raw_payload": "{}",
}


def test_revenue_anomalies_create_their_named_condition() -> None:
    for seed in SEEDS:
        record, code = _inject("revenue", REVENUE, seed)
        components = _int(record["revenue_voice_xaf"]) + _int(record["revenue_data_xaf"])
        total = _int(record["total_revenue_xaf"])
        if code == "component_sum_mismatch":
            assert total > components
            assert components == 1_000_000
        elif code == "usf_rate_high":
            assert _int(record["usf_contribution_xaf"]) / total >= 0.12
        elif code == "revenue_spike":
            assert total >= 2_000_000
            # A spike scales everything together, so components still reconcile.
            assert abs(total - components) <= 2
        else:
            pytest.fail(f"unexpected revenue anomaly {code}")

    assert _codes_seen("revenue", REVENUE) == {
        "component_sum_mismatch",
        "usf_rate_high",
        "revenue_spike",
    }


def test_zero_rate_and_empty_input_leave_records_untouched() -> None:
    record = copy.deepcopy(SUBSCRIBERS)
    rng = np.random.default_rng(0)
    assert apply_controlled_anomalies("subscribers", [record], rng, anomaly_rate=0.0) == 0
    assert record == SUBSCRIBERS
    assert apply_controlled_anomalies("subscribers", [], rng, anomaly_rate=1.0) == 0


def test_unknown_domain_is_not_counted_or_mutated() -> None:
    record = copy.deepcopy(SUBSCRIBERS)
    changed = apply_controlled_anomalies(
        "not_a_domain", [record], np.random.default_rng(0), anomaly_rate=1.0
    )
    assert changed == 0
    assert record == SUBSCRIBERS


@pytest.mark.parametrize("raw_payload", ["not json", "[1, 2]", None])
def test_unusable_raw_payload_is_replaced_with_valid_json(raw_payload: object) -> None:
    record = dict(SUBSCRIBERS, _raw_payload=raw_payload)
    apply_controlled_anomalies(
        "subscribers", [record], np.random.default_rng(1), anomaly_rate=1.0
    )
    payload = json.loads(str(record["_raw_payload"]))
    assert payload["_synthetic_anomaly"]["domain"] == "subscribers"


def test_existing_raw_payload_fields_are_preserved() -> None:
    record = dict(SUBSCRIBERS, _raw_payload=json.dumps({"operator_code": "OP1"}))
    apply_controlled_anomalies(
        "subscribers", [record], np.random.default_rng(1), anomaly_rate=1.0
    )
    payload = json.loads(str(record["_raw_payload"]))
    assert payload["operator_code"] == "OP1"


def _int(value: object) -> int:
    return int(float(str(value)))

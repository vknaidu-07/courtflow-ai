"""
CourtFlow AI — Phase 6 Precedent Module Unit Tests
Reference: Master Prompt v3, Section 10 & Section 15 (Phase 6 Exit Gate: Reviewed sample)

Tests:
1. Authority level classification (Apex binding, AP High Court binding, other High Courts persuasive)
2. Bench strength determination from judge list (Single, Division, Full, Constitution Bench, and UNKNOWN fallback)
3. Precedent treatment default to UNKNOWN and non-exhaustive disclaimer
4. Subsequent treatment registration with verified citing authority
"""

import pytest

from app.legal_intelligence.precedent.authority_classifier import (
    AuthorityHierarchyClassifier,
    AuthorityLevel,
    BenchStrength,
)
from app.legal_intelligence.precedent.treatment_tracker import (
    PrecedentTreatmentRecord,
    TreatmentStatus,
    TreatmentTracker,
)


def test_authority_hierarchy_classifier_apex():
    classifier = AuthorityHierarchyClassifier()

    # 1. Supreme Court 5-judge Constitution Bench
    sc_profile = classifier.classify_precedent(
        "Supreme Court of India",
        judges_list=["P.B. Gajendragadkar, C.J.", "K.N. Wanchoo, J.", "M. Hidayatullah, J.", "J.C. Shah, J.", "S.M. Sikri, J."],
    )
    assert sc_profile.authority_level == AuthorityLevel.BINDING_APEX
    assert sc_profile.is_binding_in_ap is True
    assert sc_profile.bench_strength == BenchStrength.CONSTITUTION_BENCH
    assert sc_profile.judges_count == 5
    assert "Article 141" in sc_profile.hierarchy_note

    # 2. Supreme Court with unknown judges
    sc_unknown = classifier.classify_precedent("Supreme Court of India", judges_list=[])
    assert sc_unknown.authority_level == AuthorityLevel.BINDING_APEX
    assert sc_unknown.bench_strength == BenchStrength.UNKNOWN
    assert sc_unknown.judges_count is None


def test_authority_hierarchy_classifier_ap_high_court():
    classifier = AuthorityHierarchyClassifier()

    # AP High Court Division Bench
    ap_profile = classifier.classify_precedent(
        "High Court of Andhra Pradesh at Amaravati",
        judges_list=["Dhiraj Singh Thakur, C.J.", "R. Raghunandan Rao, J."],
    )
    assert ap_profile.authority_level == AuthorityLevel.BINDING_STATE_HIGH_COURT
    assert ap_profile.is_binding_in_ap is True
    assert ap_profile.bench_strength == BenchStrength.DIVISION_BENCH
    assert ap_profile.judges_count == 2
    assert "Binding on all District Courts" in ap_profile.hierarchy_note


def test_authority_hierarchy_classifier_other_high_court_persuasive():
    classifier = AuthorityHierarchyClassifier()

    # High Court of Bombay (Persuasive in AP)
    bombay_profile = classifier.classify_precedent(
        "High Court of Judicature at Bombay",
        judges_list=["Devendra Kumar Upadhyaya, C.J."],
    )
    assert bombay_profile.authority_level == AuthorityLevel.PERSUASIVE_OTHER_HIGH_COURT
    assert bombay_profile.is_binding_in_ap is False
    assert bombay_profile.bench_strength == BenchStrength.SINGLE_JUDGE
    assert "Persuasive Authority" in bombay_profile.hierarchy_note


def test_treatment_tracker_defaults_to_unknown():
    tracker = TreatmentTracker()

    # Unqueried / unindexed precedent must return UNKNOWN
    treatment = tracker.get_treatment("AIR 1953 SC 394")
    assert treatment.treatment_status == TreatmentStatus.UNKNOWN
    assert "non-exhaustive" in treatment.disclaimer


def test_treatment_tracker_registered_status():
    tracker = TreatmentTracker()

    # Register verified subsequent treatment
    record = PrecedentTreatmentRecord(
        cited_case_id="(2010) 2 SCC 114",
        treatment_status=TreatmentStatus.OVERRULED,
        subsequent_case_citation="(2024) 4 SCC 1",
        subsequent_court="Supreme Court of India",
        subsequent_date="2024-03-12",
        treatment_quote="We hold that the ratio in (2010) 2 SCC 114 does not lay down good law and is hereby overruled.",
    )
    tracker.register_treatment(record)

    fetched = tracker.get_treatment("(2010) 2 SCC 114")
    assert fetched.treatment_status == TreatmentStatus.OVERRULED
    assert fetched.subsequent_case_citation == "(2024) 4 SCC 1"
    assert "hereby overruled" in fetched.treatment_quote


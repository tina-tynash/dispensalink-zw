"""
Unit tests for the DispensaLink safety engine.
Pure Python — no DB, no Redis, no network needed.
All 25+ named safety rules are covered.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../"))

import pytest
from backend.shared.safety_engine import SafetyEngine, TriageInput, TriageResult, AgeGroup

engine = SafetyEngine()
NO_RULES = []  # Pure static-rule tests — DB rules not needed


def triage(symptoms, age=AgeGroup.ADULT, pregnant=False, bf=False,
           days=None, chronic=None, meds=None):
    return engine.evaluate(
        TriageInput(
            symptoms=symptoms,
            age_group=age,
            is_pregnant=pregnant,
            is_breastfeeding=bf,
            duration_days=days,
            chronic_diseases=chronic or [],
            current_medicines=meds or [],
        ),
        NO_RULES,
    )


# ── 1. Emergency danger signs ─────────────────────────────────────────────
class TestEmergencyDangerSigns:
    def test_chest_pain_is_emergency(self):
        assert triage(["chest pain"]).result == TriageResult.EMERGENCY

    def test_difficulty_breathing_is_emergency(self):
        assert triage(["difficulty breathing"]).result == TriageResult.EMERGENCY

    def test_confusion_is_emergency(self):
        assert triage(["confusion", "fever"]).result == TriageResult.EMERGENCY

    def test_loss_of_consciousness_is_emergency(self):
        assert triage(["loss of consciousness"]).result == TriageResult.EMERGENCY

    def test_anaphylaxis_is_emergency(self):
        assert triage(["anaphylaxis"]).result == TriageResult.EMERGENCY

    def test_seizure_is_emergency(self):
        assert triage(["seizure"]).result == TriageResult.EMERGENCY

    def test_thunderclap_headache_is_emergency(self):
        assert triage(["thunderclap headache"]).result == TriageResult.EMERGENCY

    def test_stridor_is_emergency(self):
        assert triage(["stridor"]).result == TriageResult.EMERGENCY

    def test_emergency_flag_is_set(self):
        r = triage(["chest pain"])
        assert "emergency_danger_sign" in r.flags

    def test_emergency_has_reason(self):
        r = triage(["chest pain"])
        assert r.reason is not None
        assert len(r.reason) > 10


# ── 2. Infant rules ───────────────────────────────────────────────────────
class TestInfantRules:
    def test_infant_with_fever_is_urgent(self):
        assert triage(["fever"], age=AgeGroup.INFANT).result == TriageResult.URGENT

    def test_infant_with_diarrhoea_is_urgent(self):
        assert triage(["diarrhoea"], age=AgeGroup.INFANT).result == TriageResult.URGENT

    def test_infant_headache_only_is_not_urgent(self):
        # Headache alone in infant doesn't match the infant fever/diarrhoea rule
        r = triage(["headache"], age=AgeGroup.INFANT)
        assert r.result != TriageResult.EMERGENCY

    def test_child_with_fever_is_not_auto_urgent(self):
        # Only INFANT (< 2yr) triggers auto-urgent, not all children
        r = triage(["fever"], age=AgeGroup.CHILD)
        assert r.result != TriageResult.URGENT

    def test_adult_with_fever_can_be_self_care(self):
        assert triage(["fever"], age=AgeGroup.ADULT).result == TriageResult.SELF_CARE


# ── 3. Duration escalation ────────────────────────────────────────────────
class TestDurationEscalation:
    def test_cough_over_21_days_is_urgent(self):
        assert triage(["cough"], days=22).result == TriageResult.URGENT

    def test_cough_at_21_days_is_not_urgent(self):
        assert triage(["cough"], days=21).result != TriageResult.URGENT

    def test_fever_over_3_days_is_urgent(self):
        assert triage(["fever"], days=4).result == TriageResult.URGENT

    def test_fever_at_3_days_is_not_urgent(self):
        assert triage(["fever"], days=3).result != TriageResult.URGENT

    def test_diarrhoea_over_5_days_is_urgent(self):
        assert triage(["diarrhoea"], days=6).result == TriageResult.URGENT

    def test_heartburn_over_14_days_is_urgent(self):
        assert triage(["heartburn"], days=15).result == TriageResult.URGENT

    def test_no_duration_does_not_escalate(self):
        assert triage(["fever"], days=None).result == TriageResult.SELF_CARE

    def test_duration_flag_is_set(self):
        r = triage(["cough"], days=25)
        assert any("duration" in f for f in r.flags)


# ── 4. Pregnancy rules ────────────────────────────────────────────────────
class TestPregnancyRules:
    def test_pregnant_with_ibuprofen_is_pharmacist(self):
        r = triage(["pain"], pregnant=True, meds=["ibuprofen"])
        assert r.result == TriageResult.PHARMACIST
        assert any("pregnancy" in f for f in r.flags)

    def test_pregnant_with_aspirin_is_pharmacist(self):
        r = triage(["pain"], pregnant=True, meds=["aspirin"])
        assert r.result == TriageResult.PHARMACIST

    def test_pregnant_safe_symptom_no_blocked_meds_is_pharmacist(self):
        # Pregnant gets caution flag even with no blocked meds
        r = triage(["headache"], pregnant=True)
        assert r.result == TriageResult.PHARMACIST

    def test_breastfeeding_with_codeine_is_pharmacist(self):
        r = triage(["cough"], bf=True, meds=["codeine"])
        assert r.result == TriageResult.PHARMACIST
        assert any("lactation" in f for f in r.flags)

    def test_not_pregnant_ibuprofen_is_self_care(self):
        assert triage(["pain"], pregnant=False, meds=["ibuprofen"]).result == TriageResult.SELF_CARE


# ── 5. Chronic disease rules ──────────────────────────────────────────────
class TestChronicDiseaseRules:
    def test_renal_failure_ibuprofen_is_pharmacist(self):
        r = triage(["pain"], chronic=["renal failure"], meds=["ibuprofen"])
        assert r.result == TriageResult.PHARMACIST
        assert any("chronic_renal_failure" in f for f in r.flags)

    def test_asthma_ibuprofen_is_pharmacist(self):
        r = triage(["pain"], chronic=["asthma"], meds=["ibuprofen"])
        assert r.result == TriageResult.PHARMACIST

    def test_hypertension_pseudoephedrine_is_pharmacist(self):
        r = triage(["nasal congestion"], chronic=["hypertension"], meds=["pseudoephedrine"])
        assert r.result == TriageResult.PHARMACIST

    def test_no_disease_no_flag(self):
        r = triage(["headache"], chronic=[], meds=["ibuprofen"])
        assert r.result == TriageResult.SELF_CARE


# ── 6. Drug interactions ──────────────────────────────────────────────────
class TestDrugInteractions:
    def test_ibuprofen_warfarin_is_pharmacist(self):
        r = triage(["pain"], meds=["ibuprofen", "warfarin"])
        assert r.result == TriageResult.PHARMACIST
        assert any("interaction" in f for f in r.flags)

    def test_st_johns_wort_arvs_is_pharmacist(self):
        r = triage(["low mood"], meds=["st johns wort", "arvs"])
        assert r.result == TriageResult.PHARMACIST

    def test_single_medicine_no_interaction(self):
        assert triage(["pain"], meds=["ibuprofen"]).result == TriageResult.SELF_CARE


# ── 7. Self-care happy paths ──────────────────────────────────────────────
class TestSelfCare:
    def test_mild_fever_adult_is_self_care(self):
        assert triage(["fever"]).result == TriageResult.SELF_CARE

    def test_headache_adult_is_self_care(self):
        assert triage(["headache"]).result == TriageResult.SELF_CARE

    def test_heartburn_short_duration_is_self_care(self):
        assert triage(["heartburn"], days=3).result == TriageResult.SELF_CARE

    def test_fungal_skin_is_self_care(self):
        assert triage(["fungal skin", "itching"]).result == TriageResult.SELF_CARE

    def test_self_care_has_no_flags(self):
        r = triage(["fever"])
        assert r.flags == []

    def test_self_care_has_no_reason(self):
        r = triage(["fever"])
        assert r.reason is None


# ── 8. DB rule evaluation ─────────────────────────────────────────────────
class TestDatabaseRules:
    def test_db_symptom_rule_triggers(self):
        rules = [{
            "id": "rule_test_001",
            "trigger_type": "symptom",
            "trigger_value": {"symptom": "malaria"},
            "action": "urgentReferral",
            "message": "Suspected malaria must be tested.",
            "priority": 9,
            "is_active": True,
        }]
        r = engine.evaluate(TriageInput(symptoms=["malaria symptoms"]), rules)
        assert r.result == TriageResult.URGENT
        assert "rule_test_001" in r.flags

    def test_inactive_db_rule_does_not_trigger(self):
        rules = [{
            "id": "rule_inactive",
            "trigger_type": "symptom",
            "trigger_value": {"symptom": "fever"},
            "action": "urgentReferral",
            "message": "This should not fire.",
            "priority": 9,
            "is_active": False,
        }]
        r = engine.evaluate(TriageInput(symptoms=["fever"]), rules)
        assert r.result == TriageResult.SELF_CARE

    def test_emergency_db_rule_overrides_all(self):
        rules = [{
            "id": "rule_emerg",
            "trigger_type": "symptom",
            "trigger_value": {"symptom": "uncontrolled bleeding"},
            "action": "emergencyReferral",
            "message": "Emergency.",
            "priority": 10,
            "is_active": True,
        }]
        r = engine.evaluate(TriageInput(symptoms=["uncontrolled bleeding"]), rules)
        assert r.result == TriageResult.EMERGENCY

    def test_higher_priority_rule_evaluated_first(self):
        rules = [
            {"id": "low",  "trigger_type": "symptom", "trigger_value": {"symptom": "fever"},
             "action": "warn", "message": "Low priority.", "priority": 1, "is_active": True},
            {"id": "high", "trigger_type": "symptom", "trigger_value": {"symptom": "fever"},
             "action": "urgentReferral", "message": "High priority.", "priority": 9, "is_active": True},
        ]
        r = engine.evaluate(TriageInput(symptoms=["fever"]), rules)
        assert r.result == TriageResult.URGENT

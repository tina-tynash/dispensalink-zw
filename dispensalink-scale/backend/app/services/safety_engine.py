"""
Rule-based safety engine — Python implementation.
Evaluates triage input against referral rules, returns a result state.
Runs in-process (no I/O) so it adds < 1ms to response time.
All 10M users share the same stateless engine instances across pods.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class TriageResultState(str, Enum):
    SELF_CARE           = "self_care"
    PHARMACIST_REVIEW   = "pharmacist_review"
    URGENT_REFERRAL     = "urgent_referral"
    EMERGENCY_REFERRAL  = "emergency_referral"


@dataclass
class EngineResult:
    result: TriageResultState
    triggered_rule_ids: List[str] = field(default_factory=list)
    referral_reason: Optional[str] = None
    counselling_points: List[str] = field(default_factory=list)


# Hard-coded emergency danger signs — highest priority, always block OTC
EMERGENCY_SIGNS = frozenset([
    "chest pain", "difficulty breathing", "stridor", "confusion",
    "loss of consciousness", "seizure", "anaphylaxis",
    "throat swelling", "thunderclap headache", "stiff neck with fever",
    "bloody vomit", "collapse",
])

# Infant (under 2) high-risk symptoms
INFANT_ESCALATION_SYMPTOMS = frozenset(["fever", "diarrhoea", "cough", "rash"])

# Pregnancy-blocked OTC medicines
PREGNANCY_BLOCKED = frozenset([
    "ibuprofen", "aspirin", "pseudoephedrine", "phenylephrine",
    "bisacodyl", "naproxen",
])

# Lactation-blocked medicines
LACTATION_BLOCKED = frozenset(["codeine", "diphenhydramine"])

# Chronic disease → blocked medicine classes
CHRONIC_BLOCKS: dict[str, frozenset] = {
    "renal failure":  frozenset(["ibuprofen", "naproxen", "aspirin", "magnesium hydroxide"]),
    "liver disease":  frozenset(["paracetamol_high_dose"]),
    "asthma":         frozenset(["ibuprofen", "aspirin", "naproxen"]),
    "hypertension":   frozenset(["pseudoephedrine", "phenylephrine"]),
    "peptic ulcer":   frozenset(["ibuprofen", "aspirin", "naproxen"]),
    "heart failure":  frozenset(["ibuprofen", "naproxen", "high_sodium_antacids"]),
}

# Symptom → max duration in days before escalation
DURATION_LIMITS: dict[str, int] = {
    "cough":       21,    # > 3 weeks → TB/pneumonia risk
    "fever":        3,    # > 3 days → malaria/typhoid risk
    "diarrhoea":    5,
    "heartburn":   14,
    "sore throat":  7,
}

# Severe drug interactions (medicine_a, medicine_b) → message
SEVERE_INTERACTIONS: dict[tuple, str] = {
    ("warfarin", "ibuprofen"):    "NSAIDs severely increase bleeding risk in warfarin patients. Use paracetamol.",
    ("warfarin", "aspirin"):      "Aspirin increases bleeding risk in warfarin patients. Use paracetamol.",
    ("warfarin", "naproxen"):     "NSAIDs severely increase bleeding risk. Use paracetamol.",
    ("arvs", "st_johns_wort"):    "St John's Wort reduces ARV levels — risk of virological failure.",
    ("arvs", "rifampicin"):       "Rifampicin reduces ARV levels. Refer to prescriber.",
    ("ace_inhibitor", "ibuprofen"): "NSAIDs reduce antihypertensive effect and worsen renal function.",
}


class SafetyEngine:
    """
    Stateless rule engine — safe to share across async coroutines.
    Evaluate() is synchronous (CPU-bound, < 1ms) — no await needed.
    FastAPI runs this in the async event loop without blocking.
    """

    def evaluate(
        self,
        symptoms: List[str],
        age_group: str,
        is_pregnant: bool,
        is_breastfeeding: bool,
        current_medicines: List[str],
        chronic_diseases: List[str],
        symptom_duration_days: Optional[int],
        db_rules: List[dict],           # Loaded from Redis cache / DB
    ) -> EngineResult:

        triggered: List[str] = []
        symptoms_lower = [s.lower() for s in symptoms]
        meds_lower     = [m.lower() for m in current_medicines]
        diseases_lower = [d.lower() for d in chronic_diseases]

        # ── Priority 10: Emergency danger signs ──────────────────────────
        for sign in EMERGENCY_SIGNS:
            if any(sign in s for s in symptoms_lower):
                return EngineResult(
                    result=TriageResultState.EMERGENCY_REFERRAL,
                    triggered_rule_ids=["emergency_danger_sign"],
                    referral_reason=f"Danger sign detected: {sign}. Seek emergency care immediately.",
                )

        # ── Priority 9: Infant escalation ────────────────────────────────
        if age_group == "infant":
            for sym in INFANT_ESCALATION_SYMPTOMS:
                if sym in symptoms_lower:
                    return EngineResult(
                        result=TriageResultState.URGENT_REFERRAL,
                        triggered_rule_ids=["infant_escalation"],
                        referral_reason="Infants with fever, diarrhoea, cough, or rash require urgent clinical assessment.",
                    )

        # ── Priority 8: Duration escalation ─────────────────────────────
        if symptom_duration_days is not None:
            for symptom, max_days in DURATION_LIMITS.items():
                if any(symptom in s for s in symptoms_lower):
                    if symptom_duration_days > max_days:
                        triggered.append(f"duration_{symptom}")
                        return EngineResult(
                            result=TriageResultState.URGENT_REFERRAL,
                            triggered_rule_ids=triggered,
                            referral_reason=f"{symptom.capitalize()} lasting more than {max_days} days requires clinical review.",
                        )

        # ── Priority 7: Pregnancy blocks ─────────────────────────────────
        if is_pregnant:
            for med in meds_lower:
                if med in PREGNANCY_BLOCKED:
                    triggered.append(f"pregnancy_block_{med}")

        if is_breastfeeding:
            for med in meds_lower:
                if med in LACTATION_BLOCKED:
                    triggered.append(f"lactation_block_{med}")

        # ── Priority 7: Severe drug interactions ─────────────────────────
        for (drug_a, drug_b), message in SEVERE_INTERACTIONS.items():
            if drug_a in meds_lower and drug_b in meds_lower:
                triggered.append(f"interaction_{drug_a}_{drug_b}")

        # ── Priority 6: Chronic disease contraindications ────────────────
        for disease in diseases_lower:
            blocked = CHRONIC_BLOCKS.get(disease, frozenset())
            for med in meds_lower:
                if med in blocked:
                    triggered.append(f"chronic_{disease.replace(' ', '_')}_{med}")

        # ── Priority 5: DB-driven rules ───────────────────────────────────
        sorted_rules = sorted(db_rules, key=lambda r: r.get("priority", 5), reverse=True)
        for rule in sorted_rules:
            if not rule.get("is_active", True):
                continue
            if self._rule_matches(rule, symptoms_lower, age_group, is_pregnant, symptom_duration_days):
                triggered.append(rule["id"])
                action = rule.get("action", "warn")
                if action == "emergencyReferral":
                    return EngineResult(
                        result=TriageResultState.EMERGENCY_REFERRAL,
                        triggered_rule_ids=triggered,
                        referral_reason=rule["message"],
                    )
                if action == "urgentReferral":
                    return EngineResult(
                        result=TriageResultState.URGENT_REFERRAL,
                        triggered_rule_ids=triggered,
                        referral_reason=rule["message"],
                    )

        # ── Pharmacist review if soft flags triggered ─────────────────────
        if triggered:
            return EngineResult(
                result=TriageResultState.PHARMACIST_REVIEW,
                triggered_rule_ids=triggered,
                referral_reason="One or more cautions identified. Pharmacist review recommended before dispensing.",
            )

        # ── All clear — self care appropriate ────────────────────────────
        return EngineResult(result=TriageResultState.SELF_CARE)

    def _rule_matches(
        self, rule: dict, symptoms: List[str],
        age_group: str, pregnant: bool, duration: Optional[int],
    ) -> bool:
        tv = rule.get("trigger_value", {})
        t  = rule.get("trigger_type", "")
        if t == "symptom":
            s = tv.get("symptom", "").lower()
            return any(s in sym for sym in symptoms)
        if t == "age":
            return tv.get("age_group") == age_group
        if t == "pregnancy":
            return tv.get("pregnant") is True and pregnant
        if t == "duration":
            s = tv.get("symptom", "").lower()
            max_d = tv.get("max_days")
            if duration is None or max_d is None:
                return False
            return any(s in sym for sym in symptoms) and duration > max_d
        return False


# Module-level singleton — shared across all async coroutines
safety_engine = SafetyEngine()

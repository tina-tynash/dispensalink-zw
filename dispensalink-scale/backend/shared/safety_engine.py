"""
DispensaLink ZW — Safety Engine (pure Python, zero I/O dependencies)
Can be imported by triage_service, tests, SDK, or any other consumer.
"""
import json
from typing import Optional, List
from enum import Enum
from dataclasses import dataclass, field


class TriageResult(str, Enum):
    SELF_CARE  = "self_care"
    PHARMACIST = "pharmacist_review"
    URGENT     = "urgent_referral"
    EMERGENCY  = "emergency_referral"


class AgeGroup(str, Enum):
    INFANT  = "infant"
    CHILD   = "child"
    ADULT   = "adult"
    ELDERLY = "elderly"


@dataclass
class TriageInput:
    symptoms: List[str]
    age_group: AgeGroup = AgeGroup.ADULT
    is_pregnant: bool = False
    is_breastfeeding: bool = False
    current_medicines: List[str] = field(default_factory=list)
    chronic_diseases: List[str] = field(default_factory=list)
    allergies: List[str] = field(default_factory=list)
    duration_days: Optional[int] = None
    severity: Optional[str] = None


@dataclass
class EngineResult:
    result: TriageResult
    flags: List[str]
    reason: Optional[str] = None


class SafetyEngine:
    """
    Stateless, pure-Python rule evaluator.
    No DB, no Redis, no network. Runs in < 1ms per call.
    """

    EMERGENCY_SIGNS = frozenset({
        "chest pain", "difficulty breathing", "stridor", "confusion",
        "loss of consciousness", "seizure", "anaphylaxis", "throat swelling",
        "thunderclap headache", "bloody vomit", "collapse",
        "stiff neck with fever",
    })

    DURATION_LIMITS = {
        "cough": 21,       # > 3 weeks → TB / pneumonia risk
        "fever": 3,        # > 3 days  → malaria / typhoid
        "diarrhoea": 5,
        "heartburn": 14,
    }

    CHRONIC_BLOCKS = {
        "renal failure":  frozenset(["ibuprofen", "naproxen", "magnesium hydroxide"]),
        "asthma":         frozenset(["ibuprofen", "aspirin"]),
        "hypertension":   frozenset(["pseudoephedrine", "phenylephrine"]),
        "peptic ulcer":   frozenset(["ibuprofen", "aspirin"]),
        "liver disease":  frozenset(["paracetamol_high_dose"]),
    }

    PREGNANCY_BLOCKED  = frozenset(["ibuprofen", "aspirin", "pseudoephedrine", "bisacodyl"])
    LACTATION_BLOCKED  = frozenset(["codeine", "diphenhydramine"])

    SEVERE_INTERACTIONS = {
        ("ibuprofen",        "warfarin"):       "NSAIDs increase bleeding risk with warfarin. Use paracetamol.",
        ("aspirin",          "warfarin"):       "Aspirin increases bleeding risk with warfarin.",
        ("miconazole",       "warfarin"):       "Even topical miconazole raises INR. Refer to prescriber.",
        ("st johns wort",    "arvs"):           "St John's Wort reduces ARV levels. Never recommend to HIV patients.",
        ("ibuprofen",        "ace inhibitor"):  "NSAIDs reduce ACE inhibitor effect and worsen renal function.",
    }

    def evaluate(self, inp: TriageInput, db_rules: list) -> EngineResult:
        flags: List[str] = []
        syms_lower = [s.lower() for s in inp.symptoms]

        # ── 1. Emergency danger signs ─────────────────────────────────────
        for es in self.EMERGENCY_SIGNS:
            if any(es in s for s in syms_lower):
                return EngineResult(
                    result=TriageResult.EMERGENCY,
                    flags=["emergency_danger_sign"],
                    reason="Emergency danger sign detected. Seek immediate medical care now.",
                )

        # ── 2. Infant with fever or diarrhoea ─────────────────────────────
        if inp.age_group == AgeGroup.INFANT:
            if any(s in syms_lower for s in ["fever", "diarrhoea"]):
                return EngineResult(
                    result=TriageResult.URGENT,
                    flags=["infant_fever_diarrhoea"],
                    reason="Infants with fever or diarrhoea require urgent clinical assessment.",
                )

        # ── 3. Duration escalation ────────────────────────────────────────
        if inp.duration_days is not None:
            for symptom, max_days in self.DURATION_LIMITS.items():
                if any(symptom in s for s in syms_lower) and inp.duration_days > max_days:
                    flags.append(f"duration_{symptom}")
                    return EngineResult(
                        result=TriageResult.URGENT,
                        flags=flags,
                        reason=f"{symptom.capitalize()} lasting more than {max_days} days requires clinical review.",
                    )

        # ── 4. Pregnancy / lactation flags ────────────────────────────────
        meds_lower = [m.lower() for m in inp.current_medicines]
        if inp.is_pregnant:
            blocked = self.PREGNANCY_BLOCKED & frozenset(meds_lower)
            if blocked:
                flags.append("pregnancy_blocked_medicine")
            else:
                flags.append("pregnancy_caution")

        if inp.is_breastfeeding:
            blocked = self.LACTATION_BLOCKED & frozenset(meds_lower)
            if blocked:
                flags.append("lactation_blocked_medicine")
            else:
                flags.append("lactation_caution")

        # ── 5. Chronic disease contraindications ─────────────────────────
        for disease in inp.chronic_diseases:
            d_lower = disease.lower()
            if d_lower in self.CHRONIC_BLOCKS:
                blocked = self.CHRONIC_BLOCKS[d_lower] & frozenset(meds_lower)
                if blocked:
                    flags.append(f"chronic_{d_lower.replace(' ', '_')}_blocked")

        # ── 6. Drug interactions ──────────────────────────────────────────
        for (med_a, med_b), reason in self.SEVERE_INTERACTIONS.items():
            if med_a in meds_lower and med_b in meds_lower:
                flags.append(f"interaction_{med_a}_{med_b}".replace(" ", "_"))

        # ── 7. Database-driven rules ─────────────────────────────────────
        for rule in sorted(db_rules, key=lambda r: r.get("priority", 5), reverse=True):
            if not rule.get("is_active", True):
                continue
            if self._rule_matches(rule, inp, syms_lower):
                flags.append(rule["id"])
                action = rule.get("action", "")
                if action == "emergencyReferral":
                    return EngineResult(
                        result=TriageResult.EMERGENCY,
                        flags=flags,
                        reason=rule.get("message"),
                    )
                if action == "urgentReferral":
                    return EngineResult(
                        result=TriageResult.URGENT,
                        flags=flags,
                        reason=rule.get("message"),
                    )

        # ── 8. Soft flags → pharmacist review ────────────────────────────
        if flags:
            return EngineResult(
                result=TriageResult.PHARMACIST,
                flags=flags,
                reason="One or more cautions identified. Pharmacist review recommended.",
            )

        # ── 9. All clear ──────────────────────────────────────────────────
        return EngineResult(result=TriageResult.SELF_CARE, flags=[])

    def _rule_matches(self, rule: dict, inp: TriageInput, syms_lower: list) -> bool:
        tv = rule.get("trigger_value", {})
        if isinstance(tv, str):
            try:
                tv = json.loads(tv)
            except Exception:
                return False
        tt = rule.get("trigger_type", "")
        if tt == "symptom":
            sym = tv.get("symptom", "").lower()
            return any(sym in s for s in syms_lower)
        if tt == "age":
            return inp.age_group.value == tv.get("age_group")
        if tt == "pregnancy":
            return tv.get("pregnant") is True and inp.is_pregnant
        if tt == "duration":
            sym = tv.get("symptom", "").lower()
            max_days = tv.get("max_days", 9999)
            return (inp.duration_days is not None
                    and any(sym in s for s in syms_lower)
                    and inp.duration_days > max_days)
        return False

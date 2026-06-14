-- DispensaLink ZW — PostgreSQL schema
-- Runs automatically when the postgres container first starts.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ── Users & roles ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL DEFAULT '',
    role          TEXT NOT NULL DEFAULT 'dispensary_assistant'
                      CHECK (role IN ('dispensary_assistant','pharmacist','admin','content_editor')),
    facility_id   UUID,
    full_name     TEXT NOT NULL,
    is_active     BOOLEAN DEFAULT TRUE,
    last_login    TIMESTAMPTZ,
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);

-- ── Medicines ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS medicines (
    id                  TEXT PRIMARY KEY,
    generic_name        TEXT NOT NULL,
    brand_names         JSONB DEFAULT '[]',
    category            TEXT NOT NULL,
    dosage_form         TEXT NOT NULL,
    strength            TEXT,
    indications         JSONB DEFAULT '[]',
    contraindications   JSONB DEFAULT '[]',
    age_restrictions    JSONB,
    pregnancy_caution   TEXT,
    lactation_caution   TEXT,
    side_effects        JSONB DEFAULT '[]',
    interactions        JSONB DEFAULT '[]',
    adult_dose          TEXT,
    child_dose          TEXT,
    counselling_notes   JSONB DEFAULT '[]',
    storage             TEXT,
    otc_legal_zw        BOOLEAN DEFAULT TRUE,
    is_active           BOOLEAN DEFAULT TRUE,
    content_version     INTEGER DEFAULT 1,
    recommended_meds    JSONB DEFAULT '[]',
    synced_at           TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_medicines_category     ON medicines(category);
CREATE INDEX IF NOT EXISTS idx_medicines_generic_name ON medicines(generic_name);
CREATE INDEX IF NOT EXISTS idx_medicines_active       ON medicines(is_active, otc_legal_zw);

-- ── Conditions ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS conditions (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    body_system         TEXT NOT NULL,
    definition          TEXT NOT NULL,
    symptoms            JSONB DEFAULT '[]',
    red_flags           JSONB DEFAULT '[]',
    otc_manageable      BOOLEAN DEFAULT TRUE,
    recommended_meds    JSONB DEFAULT '[]',
    counselling_points  JSONB DEFAULT '[]',
    referral_criteria   JSONB DEFAULT '[]',
    severity_level      TEXT DEFAULT 'mild' CHECK (severity_level IN ('mild','moderate','severe')),
    content_version     INTEGER DEFAULT 1,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_conditions_body_system ON conditions(body_system);
CREATE INDEX IF NOT EXISTS idx_conditions_otc         ON conditions(otc_manageable);

-- ── Referral rules ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS referral_rules (
    id              TEXT PRIMARY KEY,
    rule_name       TEXT NOT NULL,
    trigger_type    TEXT NOT NULL
                        CHECK (trigger_type IN ('symptom','age','pregnancy','interaction','duration','severity','chronicDisease')),
    trigger_value   JSONB NOT NULL,
    action          TEXT NOT NULL
                        CHECK (action IN ('blockOtc','warn','urgentReferral','emergencyReferral')),
    message         TEXT NOT NULL,
    priority        INTEGER DEFAULT 5,
    is_active       BOOLEAN DEFAULT TRUE,
    content_version INTEGER DEFAULT 1,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rules_active   ON referral_rules(is_active, priority DESC);
CREATE INDEX IF NOT EXISTS idx_rules_trigger  ON referral_rules(trigger_type);

-- ── Interactions ──────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS interactions (
    id              TEXT PRIMARY KEY,
    medicine_a_id   TEXT NOT NULL REFERENCES medicines(id),
    medicine_b_id   TEXT NOT NULL REFERENCES medicines(id),
    severity        TEXT NOT NULL CHECK (severity IN ('minor','moderate','severe')),
    description     TEXT NOT NULL,
    management      TEXT NOT NULL,
    content_version INTEGER DEFAULT 1,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- ── Triage sessions (audit log) ───────────────────────────────────────────
CREATE TABLE IF NOT EXISTS triage_sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id),
    facility_id         UUID,
    symptoms_selected   JSONB NOT NULL DEFAULT '[]',
    patient_age_group   TEXT,
    patient_pregnant    BOOLEAN DEFAULT FALSE,
    patient_bf          BOOLEAN DEFAULT FALSE,
    current_medicines   JSONB DEFAULT '[]',
    chronic_diseases    JSONB DEFAULT '[]',
    allergies           JSONB DEFAULT '[]',
    triage_result       TEXT NOT NULL,
    conditions_matched  JSONB DEFAULT '[]',
    medicines_dispensed JSONB DEFAULT '[]',
    referral_issued     BOOLEAN DEFAULT FALSE,
    referral_reason     TEXT,
    safety_flags        JSONB DEFAULT '[]',
    synced              BOOLEAN DEFAULT FALSE,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_triage_user    ON triage_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_triage_created ON triage_sessions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_triage_result  ON triage_sessions(triage_result);

-- ── Alerts ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS alerts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title       TEXT NOT NULL,
    message     TEXT NOT NULL,
    severity    TEXT DEFAULT 'info' CHECK (severity IN ('info','warning','danger')),
    is_active   BOOLEAN DEFAULT TRUE,
    created_by  UUID REFERENCES users(id),
    expires_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ── Favourites ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS favourites (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    item_id     TEXT NOT NULL,
    item_type   TEXT NOT NULL CHECK (item_type IN ('medicine','condition')),
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (user_id, item_id, item_type)
);

-- ── Content versions ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS content_versions (
    id          SERIAL PRIMARY KEY,
    table_name  TEXT NOT NULL,
    version     INTEGER NOT NULL,
    updated_by  UUID REFERENCES users(id),
    notes       TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ── Seed: test users ──────────────────────────────────────────────────────
-- Password for all seed users: "TestPass123!"
-- Hash generated with bcrypt cost 12
INSERT INTO users (id, email, password_hash, role, full_name) VALUES
    ('00000000-0000-0000-0000-000000000001',
     'assistant@dispensalink.test',
     '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBPj4oZ.V9pqHa',
     'dispensary_assistant', 'Test Assistant'),
    ('00000000-0000-0000-0000-000000000002',
     'pharmacist@dispensalink.test',
     '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBPj4oZ.V9pqHa',
     'pharmacist', 'Test Pharmacist'),
    ('00000000-0000-0000-0000-000000000003',
     'admin@dispensalink.test',
     '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBPj4oZ.V9pqHa',
     'admin', 'Test Admin')
ON CONFLICT (email) DO NOTHING;

-- ── Seed: core medicines ──────────────────────────────────────────────────
INSERT INTO medicines (id, generic_name, brand_names, category, dosage_form, strength,
    indications, contraindications, adult_dose, child_dose, counselling_notes,
    side_effects, otc_legal_zw, content_version) VALUES
('med_001','Paracetamol',
 '["Panado","Calpol","Panadol"]','analgesic_antipyretic','tablet','500mg',
 '["mild to moderate pain","fever","headache","dysmenorrhoea"]',
 '["liver disease","alcohol dependence"]',
 '500mg-1g every 4-6h. Max 4g/day.',
 '10-15mg/kg every 4-6h.',
 '["Take with water","Do not exceed 8 tablets/day","Return if no improvement in 2 days"]',
 '["rare at standard doses","liver failure in overdose"]',
 TRUE, 3),
('med_002','Ibuprofen',
 '["Brufen","Nurofen","Advil"]','analgesic_antipyretic','tablet','200mg',
 '["pain","fever","dysmenorrhoea","inflammation"]',
 '["peptic ulcer","renal failure","3rd trimester pregnancy","asthma (NSAID-sensitive)"]',
 '200-400mg every 6-8h with food. Max 1200mg/day OTC.',
 '5-10mg/kg every 6-8h (min age 6 months).',
 '["ALWAYS take with food","Avoid if stomach ulcers or kidney problems","Do not use in late pregnancy"]',
 '["GI upset","stomach ulcer","fluid retention"]',
 TRUE, 2),
('med_003','Cetirizine',
 '["Zyrtec","Cetrine","Rigix"]','antihistamine','tablet','10mg',
 '["allergic rhinitis","urticaria","insect bites","itching"]',
 '["severe renal impairment"]',
 '10mg once daily (evening).','5mg once daily (6-12 years).',
 '["May cause drowsiness","Avoid driving","Avoid alcohol"]',
 '["drowsiness","dry mouth","headache"]',
 TRUE, 1),
('med_004','Oral Rehydration Salts',
 '["Electrolade","Rehidrat"]','GI','sachet','WHO formula',
 '["diarrhoea","dehydration","gastroenteritis"]',
 '["severe dehydration requiring IV fluids"]',
 '200-400mL after each loose stool.','50-100mL after each stool.',
 '["Mix 1 sachet in EXACTLY 1 litre of clean boiled cooled water","Small sips frequently","Discard after 24h"]',
 '["nausea if given too fast"]',
 TRUE, 4),
('med_005','Aluminium Hydroxide / Magnesium Hydroxide',
 '["Gelusil","Maalox"]','GI','suspension','various',
 '["heartburn","indigestion","acid reflux"]',
 '["renal failure (Mg-containing)"]',
 '10-20mL 20-60min after meals and at bedtime.',
 'Consult pharmacist.',
 '["Take 20-60min after meals","Do not take within 2h of other medicines","See doctor if symptoms persist 2+ weeks"]',
 '["constipation (Al)","diarrhoea (Mg)"]',
 TRUE, 2),
('med_006','Clotrimazole',
 '["Canesten","Clotri"]','antifungal','cream','1%',
 '["athlete''s foot","ringworm","skin candidiasis"]',
 '["azole allergy"]',
 'Apply thin layer twice daily for 2-4 weeks.',
 'Same as adult (age 3+).',
 '["Clean and dry area before applying","Continue 1 week after clearing","Do not cover with tight bandages"]',
 '["local burning","stinging (usually mild)"]',
 TRUE, 2),
('med_007','Saline Nasal Spray',
 '["Sterimar","Nasex","Physiomer"]','respiratory','spray','0.9% NaCl',
 '["nasal congestion","allergic rhinitis","common cold"]',
 '[]',
 '1-2 sprays per nostril 2-3x daily.',
 '1 spray per nostril 2-3x daily. Safe from birth.',
 '["Tilt head slightly forward","Breathe in gently","Safe to use as often as needed"]',
 '["mild stinging initially"]',
 TRUE, 1),
('med_008','Hydrocortisone Cream',
 '["HC45","Cortaid"]','topical','cream','1%',
 '["mild eczema","insect bite reactions","contact dermatitis"]',
 '["infected skin","fungal skin infections","rosacea"]',
 'Apply thin layer twice daily. Max 7 days on face.',
 'Use with caution. Avoid face in young children.',
 '["Apply thinnest effective layer","Do not use on infected skin","Max 7 days on face","Return if no improvement in 7 days"]',
 '["skin thinning (prolonged use)","striae"]',
 TRUE, 2),
('med_009','Bisacodyl',
 '["Dulcolax"]','GI','tablet','5mg',
 '["short-term constipation"]',
 '["bowel obstruction","appendicitis","severe abdominal pain"]',
 '5-10mg at bedtime. Effect in 6-12h.',
 '5mg at bedtime (age 6-12y).',
 '["Take at bedtime","Swallow whole — do not crush","Do not take with antacids","Max 5 consecutive days"]',
 '["abdominal cramps","diarrhoea"]',
 TRUE, 1),
('med_010','Zinc Sulphate',
 '["Zincomed","Zinc-Sol"]','GI','syrup','20mg elemental zinc',
 '["diarrhoea adjunct (WHO protocol)","zinc deficiency"]',
 '[]',
 '20mg daily for 10-14 days.',
 'Under 6 months: 10mg/day. Over 6 months: 20mg/day for 10-14 days.',
 '["Always give alongside ORS for diarrhoea in children","Take with food to reduce nausea","Continue full 10-14 days"]',
 '["nausea","vomiting (take with food)"]',
 TRUE, 2)
ON CONFLICT (id) DO NOTHING;

-- ── Seed: referral rules ──────────────────────────────────────────────────
INSERT INTO referral_rules (id, rule_name, trigger_type, trigger_value, action, message, priority) VALUES
('rule_001','Emergency — chest pain','symptom','{"symptom":"chest pain"}','emergencyReferral','Chest pain requires immediate emergency assessment.',10),
('rule_002','Emergency — difficulty breathing','symptom','{"symptom":"difficulty breathing"}','emergencyReferral','Severe breathing difficulty requires immediate emergency care.',10),
('rule_003','Emergency — confusion','symptom','{"symptom":"confusion"}','emergencyReferral','Confusion is a danger sign. Seek emergency care immediately.',10),
('rule_004','Infant with fever','age','{"age_group":"infant","symptom":"fever"}','urgentReferral','Infants with fever must be assessed clinically.',9),
('rule_005','Infant with diarrhoea','age','{"age_group":"infant","symptom":"diarrhoea"}','urgentReferral','Infants with diarrhoea require urgent clinical assessment.',9),
('rule_006','Bloody diarrhoea','symptom','{"symptom":"bloody stool"}','urgentReferral','Bloody diarrhoea requires urgent clinical assessment.',9),
('rule_007','Cough > 21 days','duration','{"symptom":"cough","max_days":21}','urgentReferral','Cough lasting more than 3 weeks. Possible TB, pneumonia, or pertussis.',8),
('rule_008','Fever > 3 days','duration','{"symptom":"fever","max_days":3}','urgentReferral','Fever lasting more than 3 days. Possible malaria or typhoid.',8),
('rule_009','Diarrhoea > 5 days','duration','{"symptom":"diarrhoea","max_days":5}','urgentReferral','Diarrhoea lasting more than 5 days requires clinical review.',8),
('rule_010','Ibuprofen in pregnancy','pregnancy','{"pregnant":true}','blockOtc','Ibuprofen is contraindicated in pregnancy. Use paracetamol instead.',8),
('rule_011','Suspected malaria','symptom','{"symptom":"malaria"}','urgentReferral','Suspected malaria must be tested or referred.',9),
('rule_012','Heartburn > 14 days','duration','{"symptom":"heartburn","max_days":14}','warn','Heartburn symptoms > 2 weeks may indicate peptic ulcer. Pharmacist review.',5)
ON CONFLICT (id) DO NOTHING;

-- ── Seed: sample interaction ──────────────────────────────────────────────
INSERT INTO interactions (id, medicine_a_id, medicine_b_id, severity, description, management) VALUES
('int_001','med_002','med_001',
 'minor',
 'Both are analgesics. Combining at OTC doses is generally safe but monitor for additive effects.',
 'Can be used together at standard doses if one alone is insufficient. Do not exceed max dose of either.')
ON CONFLICT (id) DO NOTHING;

-- ── Seed: active alert ────────────────────────────────────────────────────
INSERT INTO alerts (title, message, severity, is_active) VALUES
('Cholera season alert',
 'Recommend ORS for all diarrhoea presentations. Refer suspected cases immediately. Do not dispense antibiotics OTC.',
 'danger', TRUE)
ON CONFLICT DO NOTHING;

-- ── Seed: conditions ─────────────────────────────────────────────────────
INSERT INTO conditions (id, name, body_system, definition, symptoms, red_flags,
    otc_manageable, recommended_meds, counselling_points, referral_criteria, severity_level, content_version) VALUES
('cond_001','Tension headache','pain_fever',
 'Mild-to-moderate diffuse head pain, often described as pressure or tightness.',
 '["headache","pressure sensation","neck stiffness (mild)"]',
 '["Thunderclap headache — EMERGENCY","Fever + stiff neck — REFER","Neurological symptoms","Post-trauma headache"]',
 TRUE,'["med_001","med_002"]',
 '["Rest in quiet dark room","Stay hydrated","Cool compress to neck/forehead"]',
 '["Thunderclap onset","Fever with stiff neck","No relief after 2 doses"]','mild',1),
('cond_002','Fever (non-malarial, mild)','pain_fever',
 'Core temperature above 37.5°C. Common with viral infections.',
 '["fever","sweating","chills","body aches","fatigue"]',
 '["Temp > 39°C with confusion — EMERGENCY","Fever in child under 3 months — URGENT","Fever > 3 days — REFER","Suspected malaria — test or refer"]',
 TRUE,'["med_001","med_002"]',
 '["Paracetamol or ibuprofen reduce fever","Encourage fluids","Dress lightly","Return if confusion or worsening"]',
 '["Fever > 39°C","Infant under 3 months","Fever > 3 days","Confusion or rash"]','mild',3),
('cond_003','Acute watery diarrhoea','gastrointestinal',
 'Three or more loose or watery stools in 24 hours.',
 '["watery stool","frequent bowel movements","abdominal cramps","nausea","thirst"]',
 '["Bloody diarrhoea — REFER IMMEDIATELY","More than 6 stools/day","Cannot keep fluids down","Severe dehydration signs","Child under 2 with fever"]',
 TRUE,'["med_004","med_010"]',
 '["ORS is the priority","Mix 1 sachet in exactly 1 litre of clean boiled cooled water","Small frequent sips","Continue feeding"]',
 '["Bloody stool","Cannot keep fluids down","Severe dehydration","Child under 2 with fever"]','moderate',4),
('cond_004','Allergic rhinitis','respiratory',
 'Nasal inflammation triggered by allergens.',
 '["sneezing","runny nose","nasal congestion","itchy eyes","watery eyes"]',
 '["Severe facial pain — possible sinusitis","Unilateral symptoms or blood in discharge","No response after 2 weeks"]',
 TRUE,'["med_003","med_007"]',
 '["Antihistamine once daily","Saline spray flushes allergens","Identify and reduce exposure to triggers"]',
 '["Nasal polyps","Sinusitis suspected","Persistent after 2 weeks treatment"]','mild',1),
('cond_005','Athlete''s foot','skin',
 'Fungal infection of the feet, typically between the toes.',
 '["itching between toes","scaling skin feet","redness","cracking","burning feet"]',
 '["Spreading cellulitis — REFER","Nail involvement — REFER for systemic antifungal","Immunocompromised patient"]',
 TRUE,'["med_006"]',
 '["Dry feet thoroughly after washing","Wear cotton socks","Apply cream twice daily for 2-4 weeks","Continue 1 week after clearing"]',
 '["Nail involvement","No improvement after 4 weeks","Immunocompromised"]','mild',1)
ON CONFLICT (id) DO NOTHING;

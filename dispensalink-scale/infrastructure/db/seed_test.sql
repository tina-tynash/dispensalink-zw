-- DispensaLink ZW — CI test seed data
-- Inserts minimal data so integration + smoke tests pass.

-- Test user (password: test_password_123 — bcrypt hash)
INSERT INTO users (id, email, password_hash, salt, role, full_name, is_active)
VALUES (
  'usr_test_001',
  'test@dispensary.co.zw',
  '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBpj2QWXb8SsEO',
  'test_salt',
  'dispensary_assistant',
  'Test Dispensary Assistant',
  true
) ON CONFLICT (email) DO NOTHING;

-- Facilities
INSERT INTO facilities (id, name, location, type)
VALUES ('fac_001', 'Test Pharmacy Harare', 'Harare', 'pharmacy')
ON CONFLICT (id) DO NOTHING;

-- Sample medicine
INSERT INTO medicines (
  id, generic_name, brand_names, category, dosage_form,
  strength, indications, contraindications, side_effects,
  adult_dose, child_dose, counselling_notes, otc_legal_zw, is_active, content_version
) VALUES (
  'med_001', 'Paracetamol',
  '["Panado","Calpol","Panadol"]',
  'analgesic_antipyretic', 'tablet', '500mg',
  '["pain","fever","headache"]',
  '["liver disease","alcohol dependence"]',
  '["rare at standard doses"]',
  '500mg-1g every 4-6h. Max 4g/day.',
  '10-15mg/kg every 4-6h.',
  '["Take with water.","Do not exceed 8 tablets per day."]',
  true, true, 1
) ON CONFLICT (id) DO NOTHING;

-- Sample condition
INSERT INTO conditions (
  id, name, body_system, definition, symptoms, red_flags,
  otc_manageable, recommended_meds, counselling_points, referral_criteria,
  severity_level, content_version
) VALUES (
  'cond_001', 'Tension headache', 'pain_fever',
  'Mild-to-moderate diffuse headache.',
  '["headache","pressure sensation"]',
  '["Thunderclap onset","Fever with stiff neck"]',
  true,
  '["med_001"]',
  '["Rest in quiet room.","Stay hydrated."]',
  '["No relief after 2 doses","Fever with stiff neck"]',
  'mild', 1
) ON CONFLICT (id) DO NOTHING;

-- Sample referral rule
INSERT INTO referral_rules (
  id, rule_name, trigger_type, trigger_value, action, message, priority, is_active
) VALUES (
  'rule_001', 'Emergency — chest pain',
  'symptom',
  '{"symptom":"chest pain"}',
  'emergencyReferral',
  'Chest pain requires immediate emergency assessment.',
  10, true
) ON CONFLICT (id) DO NOTHING;

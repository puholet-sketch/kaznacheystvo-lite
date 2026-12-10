-- Казначейство Лайт — схема v1 (ядро)

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS organizations (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  color TEXT DEFAULT '#666666',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS org_bank_accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  label TEXT NOT NULL,
  account_number TEXT NOT NULL,
  bic TEXT,
  balance NUMERIC(18, 2) DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS counterparties (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  inn TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cost_articles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  code TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  number SERIAL,
  organization_id UUID REFERENCES organizations(id),
  applicant TEXT,
  subject TEXT,
  cost_article_id UUID REFERENCES cost_articles(id),
  counterparty_id UUID REFERENCES counterparties(id),
  counterparty_name TEXT,
  invoice_number TEXT,
  invoice_date DATE,
  pay_by DATE,
  amount NUMERIC(18, 2),
  pay_from_account_id UUID REFERENCES org_bank_accounts(id),
  paid BOOLEAN NOT NULL DEFAULT false,
  paid_at DATE,
  approved BOOLEAN NOT NULL DEFAULT false,
  is_template BOOLEAN NOT NULL DEFAULT false,
  send_to_payment BOOLEAN NOT NULL DEFAULT false,
  source_file TEXT,
  ocr_json JSONB,
  status TEXT NOT NULL DEFAULT 'draft',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS recognition_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  filename TEXT NOT NULL,
  stored_path TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  result_json JSONB,
  error TEXT,
  payment_request_id UUID REFERENCES payment_requests(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

INSERT INTO cost_articles (code, title) VALUES
  ('Salaries and Taxes', 'Salaries and Taxes'),
  ('Rent', 'Rent'),
  ('Professional Services', 'Professional Services'),
  ('Office', 'Office'),
  ('Marketing & Advertising', 'Marketing & Advertising'),
  ('IT Supplies', 'IT Supplies'),
  ('Staff exp''s', 'Staff exp''s'),
  ('Other', 'Other'),
  ('VAT', 'VAT'),
  ('Transfer', 'Transfer'),
  ('Capex', 'Capex'),
  ('EUR conversion', 'EUR conversion'),
  ('USD conversion', 'USD conversion'),
  ('Loan', 'Loan'),
  ('Deposit', 'Deposit'),
  ('Income tax', 'Income tax'),
  ('Cash Receipts', 'Cash Receipts'),
  ('Business development', 'Business development'),
  ('Tranche', 'Tranche')
ON CONFLICT (code) DO NOTHING;

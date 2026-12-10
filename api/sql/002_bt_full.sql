-- БТ: расширения схемы (идемпотентно)

ALTER TABLE organizations
  ADD COLUMN IF NOT EXISTS inn TEXT,
  ADD COLUMN IF NOT EXISTS kpp TEXT,
  ADD COLUMN IF NOT EXISTS director_name TEXT,
  ADD COLUMN IF NOT EXISTS finance_director_name TEXT,
  ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;

ALTER TABLE org_bank_accounts
  ADD COLUMN IF NOT EXISTS bank_name TEXT,
  ADD COLUMN IF NOT EXISTS currency TEXT NOT NULL DEFAULT 'RUB',
  ADD COLUMN IF NOT EXISTS corr_account TEXT,
  ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;

ALTER TABLE counterparties
  ADD COLUMN IF NOT EXISTS kpp TEXT,
  ADD COLUMN IF NOT EXISTS bic TEXT,
  ADD COLUMN IF NOT EXISTS account TEXT,
  ADD COLUMN IF NOT EXISTS bank_name TEXT,
  ADD COLUMN IF NOT EXISTS notes TEXT,
  ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;

ALTER TABLE cost_articles
  ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;

ALTER TABLE payment_requests
  ADD COLUMN IF NOT EXISTS organization_name TEXT,
  ADD COLUMN IF NOT EXISTS cost_article_code TEXT,
  ADD COLUMN IF NOT EXISTS cost_article_title TEXT,
  ADD COLUMN IF NOT EXISTS pay_from_label TEXT,
  ADD COLUMN IF NOT EXISTS is_template BOOLEAN NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS attachment_path TEXT;

CREATE TABLE IF NOT EXISTS payment_sheets (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  number SERIAL,
  title TEXT NOT NULL,
  organization_id UUID REFERENCES organizations(id),
  organization_name TEXT,
  sheet_date DATE NOT NULL DEFAULT CURRENT_DATE,
  status TEXT NOT NULL DEFAULT 'draft',
  pdf_path TEXT,
  total_amount NUMERIC(18, 2) DEFAULT 0,
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payment_sheet_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  sheet_id UUID NOT NULL REFERENCES payment_sheets(id) ON DELETE CASCADE,
  payment_request_id UUID REFERENCES payment_requests(id) ON DELETE SET NULL,
  seq INT NOT NULL DEFAULT 1,
  request_number INT,
  invoice_number TEXT,
  invoice_date DATE,
  counterparty_name TEXT,
  amount NUMERIC(18, 2),
  subject TEXT,
  pay_by DATE,
  pay_from_account_id UUID,
  pay_from_label TEXT,
  source_file TEXT,
  attachment_path TEXT
);

CREATE TABLE IF NOT EXISTS app_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  login TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'operator',
  pin_hash TEXT,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_requests_org ON payment_requests(organization_id);
CREATE INDEX IF NOT EXISTS idx_requests_status ON payment_requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_pay_by ON payment_requests(pay_by);
CREATE INDEX IF NOT EXISTS idx_requests_send ON payment_requests(send_to_payment);
CREATE INDEX IF NOT EXISTS idx_sheet_items_sheet ON payment_sheet_items(sheet_id);

INSERT INTO organizations (name, color, director_name, finance_director_name)
SELECT 'ООО «Основная организация»', '#0D7377', 'Генеральный директор', 'Финансовый директор'
WHERE NOT EXISTS (SELECT 1 FROM organizations LIMIT 1);

INSERT INTO org_bank_accounts (organization_id, label, account_number, bic, bank_name, balance)
SELECT o.id, 'Основной р/с', '40702810100000000001', '044525225', 'Банк', 0
FROM organizations o
WHERE NOT EXISTS (SELECT 1 FROM org_bank_accounts LIMIT 1)
LIMIT 1;

INSERT INTO app_users (login, display_name, role)
VALUES
  ('admin', 'Администратор', 'admin'),
  ('operator', 'Оператор', 'operator')
ON CONFLICT (login) DO NOTHING;

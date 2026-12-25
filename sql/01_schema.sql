-- 僅供指定資料庫首次建表。已建表的環境請勿重跑，驗收紀錄見 docs/database_runbook.md。
-- 由 psql -v ON_ERROR_STOP=1 執行。遇到同名表即停止，保留原表。
BEGIN;
DO $guard$
BEGIN
    IF current_database() <> 'semiconductor_intelligence' THEN
        RAISE EXCEPTION '請先確認專案資料庫';
    END IF;
END;
$guard$;

-- 複合唯一限制提供營收、公告的配對外鍵引用。
CREATE TABLE public.company_master (
    company_tax_id text NOT NULL CHECK (company_tax_id ~ '^[0-9]{8}$'),
    stock_code text NOT NULL CHECK (stock_code ~ '^[0-9]{4}$'),
    company_name text NOT NULL CHECK (btrim(company_name) <> ''),
    company_short_name text NOT NULL CHECK (btrim(company_short_name) <> ''),
    market text NOT NULL CHECK (market IN ('TWSE', 'TPEX')),
    research_category text CHECK (research_category IN ('equipment', 'component', 'service')),
    selection_reason text CHECK (btrim(selection_reason) <> ''),
    selection_source_url text CHECK (btrim(selection_source_url) <> ''),
    PRIMARY KEY (company_tax_id),
    UNIQUE (stock_code),
    UNIQUE (company_tax_id, stock_code)
);

CREATE TABLE public.companies (
    company_tax_id text NOT NULL CHECK (company_tax_id ~ '^[0-9]{8}$'),
    company_name text NOT NULL CHECK (btrim(company_name) <> ''),
    company_status text NOT NULL CHECK (btrim(company_status) <> ''),
    capital_stock_twd bigint NOT NULL CHECK (capital_stock_twd >= 0),
    paid_in_capital_twd bigint NOT NULL CHECK (paid_in_capital_twd >= 0),
    responsible_name text NOT NULL CHECK (btrim(responsible_name) <> ''),
    company_address_raw text NOT NULL CHECK (btrim(company_address_raw) <> ''),
    company_address_clean text NOT NULL CHECK (btrim(company_address_clean) <> ''),
    company_setup_date_raw text NOT NULL CHECK (btrim(company_setup_date_raw) <> ''),
    company_setup_date date NOT NULL,
    company_change_date_raw text CHECK (btrim(company_change_date_raw) <> ''),
    company_change_date date,
    register_authority text CHECK (btrim(register_authority) <> ''),
    source_name text NOT NULL CHECK (btrim(source_name) <> ''),
    source_url text NOT NULL CHECK (btrim(source_url) <> ''),
    source_file text CHECK (btrim(source_file) <> ''),
    source_record_id text CHECK (btrim(source_record_id) <> ''),
    source_as_of date,
    source_period text CHECK (source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' AND source_period NOT LIKE '0000-%'),
    retrieved_at timestamptz NOT NULL,
    quality_flags text CHECK (btrim(quality_flags) <> ''),
    PRIMARY KEY (company_tax_id),
    FOREIGN KEY (company_tax_id) REFERENCES public.company_master (company_tax_id)
);

CREATE TABLE public.factories (
    company_tax_id text NOT NULL CHECK (company_tax_id ~ '^[0-9]{8}$'),
    factory_operator_tax_id text NOT NULL CHECK (factory_operator_tax_id ~ '^[0-9]{8}$'),
    factory_registration_id text NOT NULL CHECK (factory_registration_id ~ '^[A-Za-z0-9]+$'),
    factory_name text NOT NULL CHECK (btrim(factory_name) <> ''),
    address_raw text NOT NULL CHECK (btrim(address_raw) <> ''),
    address_clean text NOT NULL CHECK (btrim(address_clean) <> ''),
    county_city text CHECK (btrim(county_city) <> ''),
    district text CHECK (btrim(district) <> ''),
    industry_raw text CHECK (btrim(industry_raw) <> ''),
    products_raw text CHECK (btrim(products_raw) <> ''),
    registration_status text NOT NULL CHECK (btrim(registration_status) <> ''),
    registration_date_raw text CHECK (btrim(registration_date_raw) <> ''),
    registration_date date,
    establishment_approval_date_raw text CHECK (btrim(establishment_approval_date_raw) <> ''),
    establishment_approval_date date,
    source_name text NOT NULL CHECK (btrim(source_name) <> ''),
    source_url text NOT NULL CHECK (btrim(source_url) <> ''),
    source_file text NOT NULL CHECK (btrim(source_file) <> ''),
    source_record_id text NOT NULL CHECK (btrim(source_record_id) <> ''),
    source_as_of date,
    source_period text CHECK (source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' AND source_period NOT LIKE '0000-%'),
    retrieved_at timestamptz NOT NULL,
    quality_flags text CHECK (btrim(quality_flags) <> ''),
    PRIMARY KEY (factory_registration_id),
    FOREIGN KEY (company_tax_id) REFERENCES public.company_master (company_tax_id),
    CHECK (factory_operator_tax_id = company_tax_id)
);

CREATE TABLE public.monthly_revenue (
    company_tax_id text NOT NULL CHECK (company_tax_id ~ '^[0-9]{8}$'),
    stock_code text NOT NULL CHECK (stock_code ~ '^[0-9]{4}$'),
    revenue_month text NOT NULL CHECK (revenue_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' AND revenue_month NOT LIKE '0000-%'),
    reporting_scope text NOT NULL CHECK (reporting_scope IN ('consolidated', 'individual', 'unknown')),
    monthly_revenue_raw text NOT NULL CHECK (btrim(monthly_revenue_raw) <> ''),
    source_revenue_unit text NOT NULL CHECK (source_revenue_unit IN ('TWD', 'TWD_THOUSAND')),
    monthly_revenue_twd bigint NOT NULL,
    previous_month_revenue_twd bigint,
    previous_year_same_month_revenue_twd bigint,
    ytd_revenue_twd bigint,
    previous_year_ytd_revenue_twd bigint,
    mom_growth_pct numeric CHECK (mom_growth_pct NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
    yoy_growth_pct numeric CHECK (yoy_growth_pct NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
    revenue_note text CHECK (btrim(revenue_note) <> ''),
    source_name text NOT NULL CHECK (btrim(source_name) <> ''),
    source_url text NOT NULL CHECK (btrim(source_url) <> ''),
    source_file text CHECK (btrim(source_file) <> ''),
    source_record_id text CHECK (btrim(source_record_id) <> ''),
    source_as_of date,
    source_period text CHECK (source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' AND source_period NOT LIKE '0000-%'),
    retrieved_at timestamptz NOT NULL,
    quality_flags text CHECK (btrim(quality_flags) <> ''),
    PRIMARY KEY (company_tax_id, revenue_month, reporting_scope),
    FOREIGN KEY (company_tax_id, stock_code)
        REFERENCES public.company_master (company_tax_id, stock_code),
    CHECK (mom_growth_pct IS NULL OR COALESCE(previous_month_revenue_twd, 0) <> 0),
    CHECK (yoy_growth_pct IS NULL OR COALESCE(previous_year_same_month_revenue_twd, 0) <> 0)
);

CREATE TABLE public.announcements (
    company_tax_id text NOT NULL CHECK (company_tax_id ~ '^[0-9]{8}$'),
    stock_code text NOT NULL CHECK (stock_code ~ '^[0-9]{4}$'),
    announcement_id text CHECK (btrim(announcement_id) <> ''),
    announcement_date date NOT NULL,
    announcement_time time,
    announcement_title text NOT NULL CHECK (btrim(announcement_title) <> ''),
    announcement_url text NOT NULL CHECK (btrim(announcement_url) <> ''),
    announcement_content text CHECK (btrim(announcement_content) <> ''),
    event_date date,
    announcement_category text CHECK (btrim(announcement_category) <> ''),
    source_name text NOT NULL CHECK (btrim(source_name) <> ''),
    source_url text NOT NULL CHECK (btrim(source_url) <> ''),
    source_file text CHECK (btrim(source_file) <> ''),
    source_record_id text NOT NULL CHECK (source_record_id ~ '^(sii|otc|rotc):[0-9]{4}:[0-9]{8}:[0-9]{1,6}:[0-9]+$'),
    source_as_of date,
    source_period text CHECK (source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' AND source_period NOT LIKE '0000-%'),
    retrieved_at timestamptz NOT NULL,
    quality_flags text CHECK (btrim(quality_flags) <> ''),
    PRIMARY KEY (source_record_id),
    FOREIGN KEY (company_tax_id, stock_code)
        REFERENCES public.company_master (company_tax_id, stock_code)
);

-- 公司和營收主鍵已以統編開頭。另兩表補上依統編查詢所需索引。
CREATE INDEX factories_company_idx ON public.factories (company_tax_id);
CREATE INDEX announcements_company_date_idx
    ON public.announcements (company_tax_id, announcement_date DESC);

COMMIT;

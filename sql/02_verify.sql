-- 唯讀驗收。使用同一份輸入的 --check 輸出對帳，驗收紀錄見 docs/database_runbook.md。
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- 1. 核對目標、筆數與唯一性。每列 total 應等於同名 CSV 的筆數與 unique_keys。
SELECT current_database() AS database_name, current_setting('server_version') AS server_version;
SELECT 'company_master' AS dataset, count(*) AS total, count(DISTINCT company_tax_id) AS unique_keys
FROM public.company_master
UNION ALL SELECT 'companies', count(*), count(DISTINCT company_tax_id) FROM public.companies
UNION ALL SELECT 'factories', count(*), count(DISTINCT factory_registration_id) FROM public.factories
UNION ALL SELECT 'monthly_revenue', count(*),
    count(DISTINCT (company_tax_id, revenue_month, reporting_scope)) FROM public.monthly_revenue
UNION ALL SELECT 'announcements', count(*), count(DISTINCT source_record_id) FROM public.announcements;

-- 2. 每一項異常都應為零。公司登記與主檔需雙向核對。
SELECT 'duplicate_stock' AS issue, count(*) - count(DISTINCT stock_code) AS problems
FROM public.company_master
UNION ALL SELECT 'company_missing_or_name', count(*)
FROM public.company_master m FULL JOIN public.companies c USING (company_tax_id)
WHERE m.company_tax_id IS NULL OR c.company_tax_id IS NULL OR m.company_name IS DISTINCT FROM c.company_name
UNION ALL SELECT 'factory_owner', count(*)
FROM public.factories f LEFT JOIN public.company_master m USING (company_tax_id)
WHERE m.company_tax_id IS NULL OR f.factory_operator_tax_id IS DISTINCT FROM f.company_tax_id
UNION ALL SELECT 'revenue_pair', count(*)
FROM public.monthly_revenue r LEFT JOIN public.company_master m USING (company_tax_id, stock_code)
WHERE m.company_tax_id IS NULL
UNION ALL SELECT 'announcement_pair', count(*)
FROM public.announcements a LEFT JOIN public.company_master m USING (company_tax_id, stock_code)
WHERE m.company_tax_id IS NULL
UNION ALL SELECT 'announcement_source', count(*)
FROM public.announcements
WHERE split_part(source_record_id, ':', 2) <> stock_code
   OR split_part(source_record_id, ':', 3) <> to_char(announcement_date, 'YYYYMMDD')
   OR (announcement_time IS NOT NULL AND
       lpad(split_part(source_record_id, ':', 4), 6, '0') <> to_char(announcement_date + announcement_time, 'HH24MISS'))
   OR (announcement_id IS NOT NULL AND split_part(source_record_id, ':', 5) <> announcement_id)
UNION ALL SELECT 'revenue_base', count(*)
FROM public.monthly_revenue
WHERE (mom_growth_pct IS NOT NULL AND coalesce(previous_month_revenue_twd, 0) = 0)
   OR (yoy_growth_pct IS NOT NULL AND coalesce(previous_year_same_month_revenue_twd, 0) = 0);

-- 3. 各可空欄的缺值數，逐項與 --check 對照。零值不算缺值。
SELECT 'company_master' AS dataset,
    count(*) FILTER (WHERE research_category IS NULL) AS research_category,
    count(*) FILTER (WHERE selection_reason IS NULL) AS selection_reason,
    count(*) FILTER (WHERE selection_source_url IS NULL) AS selection_source_url
FROM public.company_master;
SELECT 'companies' AS dataset,
    count(*) FILTER (WHERE company_change_date_raw IS NULL) AS company_change_date_raw,
    count(*) FILTER (WHERE company_change_date IS NULL) AS company_change_date,
    count(*) FILTER (WHERE register_authority IS NULL) AS register_authority,
    count(*) FILTER (WHERE source_file IS NULL) AS source_file,
    count(*) FILTER (WHERE source_record_id IS NULL) AS source_record_id,
    count(*) FILTER (WHERE source_as_of IS NULL) AS source_as_of,
    count(*) FILTER (WHERE source_period IS NULL) AS source_period,
    count(*) FILTER (WHERE quality_flags IS NULL) AS quality_flags
FROM public.companies;
SELECT 'factories' AS dataset,
    count(*) FILTER (WHERE county_city IS NULL) AS county_city,
    count(*) FILTER (WHERE district IS NULL) AS district,
    count(*) FILTER (WHERE industry_raw IS NULL) AS industry_raw,
    count(*) FILTER (WHERE products_raw IS NULL) AS products_raw,
    count(*) FILTER (WHERE registration_date_raw IS NULL) AS registration_date_raw,
    count(*) FILTER (WHERE registration_date IS NULL) AS registration_date,
    count(*) FILTER (WHERE establishment_approval_date_raw IS NULL) AS establishment_approval_date_raw,
    count(*) FILTER (WHERE establishment_approval_date IS NULL) AS establishment_approval_date,
    count(*) FILTER (WHERE source_as_of IS NULL) AS source_as_of,
    count(*) FILTER (WHERE source_period IS NULL) AS source_period,
    count(*) FILTER (WHERE quality_flags IS NULL) AS quality_flags
FROM public.factories;
SELECT 'monthly_revenue' AS dataset,
    count(*) FILTER (WHERE previous_month_revenue_twd IS NULL) AS previous_month_revenue_twd,
    count(*) FILTER (WHERE previous_year_same_month_revenue_twd IS NULL) AS previous_year_same_month_revenue_twd,
    count(*) FILTER (WHERE ytd_revenue_twd IS NULL) AS ytd_revenue_twd,
    count(*) FILTER (WHERE previous_year_ytd_revenue_twd IS NULL) AS previous_year_ytd_revenue_twd,
    count(*) FILTER (WHERE mom_growth_pct IS NULL) AS mom_growth_pct,
    count(*) FILTER (WHERE yoy_growth_pct IS NULL) AS yoy_growth_pct,
    count(*) FILTER (WHERE revenue_note IS NULL) AS revenue_note,
    count(*) FILTER (WHERE source_file IS NULL) AS source_file,
    count(*) FILTER (WHERE source_record_id IS NULL) AS source_record_id,
    count(*) FILTER (WHERE source_as_of IS NULL) AS source_as_of,
    count(*) FILTER (WHERE source_period IS NULL) AS source_period,
    count(*) FILTER (WHERE quality_flags IS NULL) AS quality_flags
FROM public.monthly_revenue;
SELECT 'announcements' AS dataset,
    count(*) FILTER (WHERE announcement_id IS NULL) AS announcement_id,
    count(*) FILTER (WHERE announcement_time IS NULL) AS announcement_time,
    count(*) FILTER (WHERE announcement_content IS NULL) AS announcement_content,
    count(*) FILTER (WHERE event_date IS NULL) AS event_date,
    count(*) FILTER (WHERE announcement_category IS NULL) AS announcement_category,
    count(*) FILTER (WHERE source_file IS NULL) AS source_file,
    count(*) FILTER (WHERE source_as_of IS NULL) AS source_as_of,
    count(*) FILTER (WHERE source_period IS NULL) AS source_period,
    count(*) FILTER (WHERE quality_flags IS NULL) AS quality_flags
FROM public.announcements;
SELECT reporting_scope, count(*) AS records
FROM public.monthly_revenue GROUP BY reporting_scope ORDER BY reporting_scope;
SELECT min(revenue_month) AS first_month, max(revenue_month) AS last_month FROM public.monthly_revenue;
SELECT count(DISTINCT announcement_id) AS distinct_sequences FROM public.announcements;

-- 4. 各表先個別彙總，避免一家多廠讓營收或公告重複計數。
WITH f AS (
    SELECT company_tax_id, count(*) AS factories FROM public.factories GROUP BY company_tax_id
), r AS (
    SELECT company_tax_id, count(*) AS revenue_rows FROM public.monthly_revenue GROUP BY company_tax_id
), a AS (
    SELECT company_tax_id, count(*) AS announcements FROM public.announcements GROUP BY company_tax_id
)
SELECT m.company_tax_id, m.stock_code, c.company_name,
       coalesce(f.factories, 0) AS factories, coalesce(r.revenue_rows, 0) AS revenue_rows,
       coalesce(a.announcements, 0) AS announcements
FROM public.company_master m
LEFT JOIN public.companies c USING (company_tax_id)
LEFT JOIN f USING (company_tax_id)
LEFT JOIN r USING (company_tax_id)
LEFT JOIN a USING (company_tax_id)
ORDER BY m.stock_code;

-- 5. 三個獨立的明細範例。各取前十列，按來源鍵回查 CSV。
SELECT c.company_name, f.factory_registration_id, f.county_city, f.district
FROM public.companies c JOIN public.factories f USING (company_tax_id)
ORDER BY c.company_tax_id, f.factory_registration_id LIMIT 10;

-- 僅展示確認為合併的公司月營收，未確認口徑仍保留於資料表。
SELECT c.company_name, r.revenue_month, r.reporting_scope, r.monthly_revenue_twd
FROM public.companies c JOIN public.monthly_revenue r USING (company_tax_id)
WHERE r.reporting_scope = 'consolidated'
ORDER BY r.revenue_month DESC, c.company_tax_id LIMIT 10;

SELECT c.company_name, a.announcement_date, a.event_date, a.source_record_id
FROM public.companies c JOIN public.announcements a USING (company_tax_id)
ORDER BY a.announcement_date DESC, a.source_record_id LIMIT 10;

COMMIT;

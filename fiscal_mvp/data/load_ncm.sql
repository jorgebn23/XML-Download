BEGIN;

CREATE TEMP TABLE tmp_fiscal_ncm (
    code VARCHAR(10),
    description TEXT,
    valid_from DATE,
    valid_to DATE,
    source_act_type TEXT,
    source_act_number TEXT,
    source_act_year TEXT
);

\copy tmp_fiscal_ncm (code, description, valid_from, valid_to, source_act_type, source_act_number, source_act_year) FROM 'fiscal_mvp/data/ncm_normalized.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

INSERT INTO fiscal_mvp.fiscal_ncm (
    code,
    description,
    valid_from,
    valid_to,
    source_act_type,
    source_act_number,
    source_act_year
)
SELECT
    code,
    description,
    valid_from,
    valid_to,
    source_act_type,
    source_act_number,
    source_act_year
FROM tmp_fiscal_ncm
ON CONFLICT (code) DO UPDATE
SET
    description = EXCLUDED.description,
    valid_from = EXCLUDED.valid_from,
    valid_to = EXCLUDED.valid_to,
    source_act_type = EXCLUDED.source_act_type,
    source_act_number = EXCLUDED.source_act_number,
    source_act_year = EXCLUDED.source_act_year,
    updated_at = NOW();

COMMIT;

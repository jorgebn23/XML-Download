BEGIN;

CREATE SCHEMA IF NOT EXISTS fiscal_mvp;

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_ncm (
    code VARCHAR(10) PRIMARY KEY,
    description TEXT NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL DEFAULT DATE '9999-12-31',
    source_act_type TEXT,
    source_act_number TEXT,
    source_act_year TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_tax_regime (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_output_type (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_legal_basis (
    id BIGSERIAL PRIMARY KEY,
    tax_type TEXT NOT NULL CHECK (tax_type IN ('icms', 'pis', 'cofins', 'pis_cofins', 'geral')),
    title TEXT NOT NULL UNIQUE,
    act_type TEXT,
    act_number TEXT,
    act_date DATE,
    article TEXT,
    description TEXT,
    source_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_cst_icms (
    code VARCHAR(3) PRIMARY KEY,
    description TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_cst_pis (
    code VARCHAR(2) PRIMARY KEY,
    description TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_cst_cofins (
    code VARCHAR(2) PRIMARY KEY,
    description TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_icms_rule_ac (
    id BIGSERIAL PRIMARY KEY,
    output_type TEXT NOT NULL REFERENCES fiscal_mvp.fiscal_output_type(code),
    regime_code TEXT REFERENCES fiscal_mvp.fiscal_tax_regime(code),
    ncm_code VARCHAR(10) REFERENCES fiscal_mvp.fiscal_ncm(code),
    ncm_prefix VARCHAR(8),
    applies_to_all_ncm BOOLEAN NOT NULL DEFAULT FALSE,
    product_label TEXT,
    cst_icms VARCHAR(3) NOT NULL REFERENCES fiscal_mvp.fiscal_cst_icms(code),
    icms_rate NUMERIC(5,2) NOT NULL CHECK (icms_rate >= 0 AND icms_rate <= 100),
    priority INTEGER NOT NULL DEFAULT 100,
    confidence_level TEXT NOT NULL DEFAULT 'media'
        CHECK (confidence_level IN ('baixa', 'media', 'alta')),
    review_required BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    legal_basis_id BIGINT REFERENCES fiscal_mvp.fiscal_legal_basis(id),
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL DEFAULT DATE '9999-12-31',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (applies_to_all_ncm OR ncm_code IS NOT NULL OR ncm_prefix IS NOT NULL),
    CHECK (ncm_prefix IS NULL OR LENGTH(ncm_prefix) BETWEEN 2 AND 8)
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_pis_cofins_general_rule (
    id BIGSERIAL PRIMARY KEY,
    regime_code TEXT NOT NULL REFERENCES fiscal_mvp.fiscal_tax_regime(code),
    output_type TEXT NOT NULL REFERENCES fiscal_mvp.fiscal_output_type(code),
    cst_pis VARCHAR(2) NOT NULL REFERENCES fiscal_mvp.fiscal_cst_pis(code),
    pis_rate NUMERIC(5,2) NOT NULL CHECK (pis_rate >= 0 AND pis_rate <= 100),
    cst_cofins VARCHAR(2) NOT NULL REFERENCES fiscal_mvp.fiscal_cst_cofins(code),
    cofins_rate NUMERIC(5,2) NOT NULL CHECK (cofins_rate >= 0 AND cofins_rate <= 100),
    confidence_level TEXT NOT NULL DEFAULT 'media'
        CHECK (confidence_level IN ('baixa', 'media', 'alta')),
    review_required BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    legal_basis_id BIGINT REFERENCES fiscal_mvp.fiscal_legal_basis(id),
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL DEFAULT DATE '9999-12-31',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (regime_code, output_type, valid_from)
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_pis_cofins_exception_rule (
    id BIGSERIAL PRIMARY KEY,
    regime_code TEXT REFERENCES fiscal_mvp.fiscal_tax_regime(code),
    output_type TEXT NOT NULL REFERENCES fiscal_mvp.fiscal_output_type(code),
    incidence_type TEXT NOT NULL
        CHECK (incidence_type IN (
            'tributada',
            'monofasica',
            'aliquota_zero',
            'isenta',
            'suspensa',
            'nao_incidencia',
            'substituicao_tributaria',
            'outras'
        )),
    ncm_code VARCHAR(10) REFERENCES fiscal_mvp.fiscal_ncm(code),
    ncm_prefix VARCHAR(8),
    product_label TEXT,
    cst_pis VARCHAR(2) NOT NULL REFERENCES fiscal_mvp.fiscal_cst_pis(code),
    pis_rate NUMERIC(5,2) NOT NULL CHECK (pis_rate >= 0 AND pis_rate <= 100),
    cst_cofins VARCHAR(2) NOT NULL REFERENCES fiscal_mvp.fiscal_cst_cofins(code),
    cofins_rate NUMERIC(5,2) NOT NULL CHECK (cofins_rate >= 0 AND cofins_rate <= 100),
    priority INTEGER NOT NULL DEFAULT 100,
    confidence_level TEXT NOT NULL DEFAULT 'media'
        CHECK (confidence_level IN ('baixa', 'media', 'alta')),
    review_required BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT,
    legal_basis_id BIGINT REFERENCES fiscal_mvp.fiscal_legal_basis(id),
    valid_from DATE NOT NULL,
    valid_to DATE NOT NULL DEFAULT DATE '9999-12-31',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (ncm_code IS NOT NULL OR ncm_prefix IS NOT NULL),
    CHECK (ncm_prefix IS NULL OR LENGTH(ncm_prefix) BETWEEN 2 AND 8)
);

CREATE TABLE IF NOT EXISTS fiscal_mvp.fiscal_consultation_log (
    id BIGSERIAL PRIMARY KEY,
    ncm_code VARCHAR(10) NOT NULL,
    regime_code TEXT NOT NULL,
    output_type TEXT NOT NULL,
    consulted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    result_payload JSONB NOT NULL,
    source_rule_ids JSONB,
    user_label TEXT
);

CREATE INDEX IF NOT EXISTS idx_fiscal_ncm_description
    ON fiscal_mvp.fiscal_ncm USING gin (to_tsvector('simple', description));

CREATE INDEX IF NOT EXISTS idx_fiscal_icms_rule_lookup
    ON fiscal_mvp.fiscal_icms_rule_ac (output_type, regime_code, ncm_code, ncm_prefix, valid_from, valid_to, priority);

CREATE UNIQUE INDEX IF NOT EXISTS uq_fiscal_icms_rule_identity
    ON fiscal_mvp.fiscal_icms_rule_ac (
        output_type,
        COALESCE(regime_code, ''),
        COALESCE(ncm_code, ''),
        COALESCE(ncm_prefix, ''),
        applies_to_all_ncm,
        valid_from
    );

CREATE INDEX IF NOT EXISTS idx_fiscal_pis_cofins_general_lookup
    ON fiscal_mvp.fiscal_pis_cofins_general_rule (regime_code, output_type, valid_from, valid_to);

CREATE INDEX IF NOT EXISTS idx_fiscal_pis_cofins_exception_lookup
    ON fiscal_mvp.fiscal_pis_cofins_exception_rule (output_type, regime_code, ncm_code, ncm_prefix, incidence_type, valid_from, valid_to, priority);

INSERT INTO fiscal_mvp.fiscal_tax_regime (code, name)
VALUES
    ('simples_nacional', 'Simples Nacional'),
    ('lucro_presumido', 'Lucro Presumido'),
    ('lucro_real', 'Lucro Real')
ON CONFLICT (code) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_output_type (code, name)
VALUES
    ('interna', 'Saida interna'),
    ('interestadual', 'Saida interestadual')
ON CONFLICT (code) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_cst_icms (code, description)
VALUES
    ('00', 'Tributada integralmente'),
    ('10', 'Tributada e com cobranca do ICMS por substituicao tributaria'),
    ('20', 'Com reducao de base de calculo'),
    ('30', 'Isenta ou nao tributada e com cobranca do ICMS por substituicao tributaria'),
    ('40', 'Isenta'),
    ('41', 'Nao tributada'),
    ('50', 'Suspensao'),
    ('51', 'Diferimento'),
    ('60', 'ICMS cobrado anteriormente por substituicao tributaria'),
    ('70', 'Com reducao de base de calculo e cobranca do ICMS por substituicao tributaria'),
    ('90', 'Outras')
ON CONFLICT (code) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_cst_pis (code, description)
VALUES
    ('01', 'Operacao tributavel com aliquota basica'),
    ('02', 'Operacao tributavel com aliquota diferenciada'),
    ('03', 'Operacao tributavel com aliquota por unidade de medida de produto'),
    ('04', 'Operacao tributavel monofasica - revenda a aliquota zero'),
    ('05', 'Operacao tributavel por substituicao tributaria'),
    ('06', 'Operacao tributavel a aliquota zero'),
    ('07', 'Operacao isenta da contribuicao'),
    ('08', 'Operacao sem incidencia da contribuicao'),
    ('09', 'Operacao com suspensao da contribuicao'),
    ('49', 'Outras operacoes de saida'),
    ('99', 'Outras operacoes')
ON CONFLICT (code) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_cst_cofins (code, description)
VALUES
    ('01', 'Operacao tributavel com aliquota basica'),
    ('02', 'Operacao tributavel com aliquota diferenciada'),
    ('03', 'Operacao tributavel com aliquota por unidade de medida de produto'),
    ('04', 'Operacao tributavel monofasica - revenda a aliquota zero'),
    ('05', 'Operacao tributavel por substituicao tributaria'),
    ('06', 'Operacao tributavel a aliquota zero'),
    ('07', 'Operacao isenta da contribuicao'),
    ('08', 'Operacao sem incidencia da contribuicao'),
    ('09', 'Operacao com suspensao da contribuicao'),
    ('49', 'Outras operacoes de saida'),
    ('99', 'Outras operacoes')
ON CONFLICT (code) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_legal_basis (
    tax_type,
    title,
    act_type,
    act_number,
    article,
    description,
    source_url
)
VALUES
    (
        'pis_cofins',
        'Regra geral PIS/COFINS - regime cumulativo',
        'Lei',
        '9.718/1998',
        NULL,
        'Base legal inicial para a regra geral de PIS e COFINS no lucro presumido.',
        'https://www.planalto.gov.br/ccivil_03/leis/l9718.htm'
    ),
    (
        'pis',
        'Regra geral PIS - regime nao cumulativo',
        'Lei',
        '10.637/2002',
        NULL,
        'Base legal inicial para a regra geral do PIS no lucro real.',
        'https://www.planalto.gov.br/ccivil_03/leis/2002/l10637.htm'
    ),
    (
        'cofins',
        'Regra geral COFINS - regime nao cumulativo',
        'Lei',
        '10.833/2003',
        NULL,
        'Base legal inicial para a regra geral da COFINS no lucro real.',
        'https://www.planalto.gov.br/ccivil_03/leis/2003/l10.833.htm'
    ),
    (
        'pis_cofins',
        'Regra geral PIS/COFINS - regime nao cumulativo',
        'Leis',
        '10.637/2002 e 10.833/2003',
        NULL,
        'Base legal inicial para a regra geral de PIS e COFINS no lucro real.',
        'https://www.planalto.gov.br/ccivil_03/leis/2002/l10637.htm'
    ),
    (
        'geral',
        'Regras do Simples Nacional',
        'Lei Complementar',
        '123/2006',
        NULL,
        'Base legal inicial para observacoes e tratamento simplificado do Simples Nacional.',
        'https://www.planalto.gov.br/ccivil_03/leis/lcp/Lcp123.htm'
    ),
    (
        'icms',
        'Aliquotas gerais do ICMS no Acre',
        'Lei Complementar Estadual',
        '55/1997',
        'Art. 18',
        'Base legal inicial das aliquotas do ICMS do Acre.',
        'https://www.legis.ac.gov.br/detalhar/5461'
    )
ON CONFLICT DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_pis_cofins_general_rule (
    regime_code,
    output_type,
    cst_pis,
    pis_rate,
    cst_cofins,
    cofins_rate,
    confidence_level,
    review_required,
    notes,
    legal_basis_id,
    valid_from
)
SELECT
    data.regime_code,
    data.output_type,
    data.cst_pis,
    data.pis_rate,
    data.cst_cofins,
    data.cofins_rate,
    data.confidence_level,
    data.review_required,
    data.notes,
    lb.id,
    DATE '2026-04-01'
FROM (
    VALUES
        ('lucro_presumido', 'interna', '01', 0.65, '01', 3.00, 'alta', FALSE, 'Regra geral inicial para saida interna.'),
        ('lucro_presumido', 'interestadual', '01', 0.65, '01', 3.00, 'alta', FALSE, 'Regra geral inicial para saida interestadual.'),
        ('lucro_real', 'interna', '01', 1.65, '01', 7.60, 'alta', FALSE, 'Regra geral inicial para saida interna.'),
        ('lucro_real', 'interestadual', '01', 1.65, '01', 7.60, 'alta', FALSE, 'Regra geral inicial para saida interestadual.'),
        ('simples_nacional', 'interna', '49', 0.00, '49', 0.00, 'media', TRUE, 'Tratamento inicial simplificado. A apuracao efetiva ocorre no DAS e pode exigir analise humana.'),
        ('simples_nacional', 'interestadual', '49', 0.00, '49', 0.00, 'media', TRUE, 'Tratamento inicial simplificado. A apuracao efetiva ocorre no DAS e pode exigir analise humana.')
) AS data(regime_code, output_type, cst_pis, pis_rate, cst_cofins, cofins_rate, confidence_level, review_required, notes)
JOIN fiscal_mvp.fiscal_legal_basis lb
  ON lb.title = CASE
    WHEN data.regime_code = 'lucro_presumido' THEN 'Regra geral PIS/COFINS - regime cumulativo'
    WHEN data.regime_code = 'lucro_real' THEN 'Regra geral PIS/COFINS - regime nao cumulativo'
    ELSE 'Regras do Simples Nacional'
  END
ON CONFLICT (regime_code, output_type, valid_from) DO NOTHING;

INSERT INTO fiscal_mvp.fiscal_icms_rule_ac (
    output_type,
    regime_code,
    ncm_prefix,
    applies_to_all_ncm,
    product_label,
    cst_icms,
    icms_rate,
    priority,
    confidence_level,
    review_required,
    notes,
    legal_basis_id,
    valid_from
)
SELECT
    data.output_type,
    NULL,
    data.ncm_prefix,
    data.applies_to_all_ncm,
    data.product_label,
    data.cst_icms,
    data.icms_rate,
    data.priority,
    data.confidence_level,
    data.review_required,
    data.notes,
    lb.id,
    DATE '2026-04-01'
FROM (
    VALUES
        ('interna', NULL, TRUE, 'Regra geral saida interna AC', '00', 19.00, 100, 'alta', FALSE, 'Regra geral inicial do AC para operacoes internas.'),
        ('interestadual', NULL, TRUE, 'Regra geral saida interestadual AC', '00', 12.00, 100, 'alta', FALSE, 'Regra geral inicial do AC para operacoes interestaduais.')
) AS data(output_type, ncm_prefix, applies_to_all_ncm, product_label, cst_icms, icms_rate, priority, confidence_level, review_required, notes)
JOIN fiscal_mvp.fiscal_legal_basis lb
  ON lb.title = 'Aliquotas gerais do ICMS no Acre'
ON CONFLICT DO NOTHING;

COMMIT;

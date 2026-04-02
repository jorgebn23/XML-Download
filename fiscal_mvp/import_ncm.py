from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = (
    Path.home()
    / "Documents"
    / "Dados-Fiscais-Oficiais"
    / "NCM"
    / "NCM-Produtos-8-Digitos.csv"
)
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "data"


@dataclass(frozen=True)
class NCMRecord:
    code: str
    description: str
    valid_from: str
    valid_to: str
    source_act_type: str
    source_act_number: str
    source_act_year: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Normaliza a tabela oficial de NCM e gera carga para fiscal_mvp.fiscal_ncm.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="Caminho do CSV oficial NCM-Produtos-8-Digitos.csv",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Pasta onde serao gerados o CSV normalizado e o SQL de carga.",
    )
    return parser.parse_args()


def normalize_date(value: str) -> str:
    return datetime.strptime(value.strip(), "%d/%m/%Y").strftime("%Y-%m-%d")


def normalize_text(value: str) -> str:
    return " ".join(value.strip().split())


def read_ncm_rows(input_path: Path) -> list[NCMRecord]:
    if not input_path.exists():
        raise FileNotFoundError(f"Arquivo nao encontrado: {input_path}")

    records: list[NCMRecord] = []
    seen_codes: set[str] = set()

    with input_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required_columns = {
            "Codigo",
            "Descricao",
            "Data_Inicio",
            "Data_Fim",
            "Tipo_Ato_Ini",
            "Numero_Ato_Ini",
            "Ano_Ato_Ini",
        }
        missing = required_columns.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(
                "CSV de entrada sem as colunas esperadas: "
                + ", ".join(sorted(missing)),
            )

        for row in reader:
            code = normalize_text(row["Codigo"])
            if code in seen_codes:
                continue

            seen_codes.add(code)
            records.append(
                NCMRecord(
                    code=code,
                    description=normalize_text(row["Descricao"]),
                    valid_from=normalize_date(row["Data_Inicio"]),
                    valid_to=normalize_date(row["Data_Fim"]),
                    source_act_type=normalize_text(row["Tipo_Ato_Ini"]),
                    source_act_number=normalize_text(row["Numero_Ato_Ini"]),
                    source_act_year=normalize_text(row["Ano_Ato_Ini"]),
                )
            )

    return records


def write_normalized_csv(output_path: Path, records: list[NCMRecord]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig evita mojibake ao abrir no Windows PowerShell/Excel.
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "code",
                "description",
                "valid_from",
                "valid_to",
                "source_act_type",
                "source_act_number",
                "source_act_year",
            ]
        )
        for record in records:
            writer.writerow(
                [
                    record.code,
                    record.description,
                    record.valid_from,
                    record.valid_to,
                    record.source_act_type,
                    record.source_act_number,
                    record.source_act_year,
                ]
            )


def write_load_sql(output_path: Path, normalized_csv_path: Path) -> None:
    relative_csv_path = "fiscal_mvp/data/ncm_normalized.csv"
    sql = f"""BEGIN;

CREATE TEMP TABLE tmp_fiscal_ncm (
    code VARCHAR(10),
    description TEXT,
    valid_from DATE,
    valid_to DATE,
    source_act_type TEXT,
    source_act_number TEXT,
    source_act_year TEXT
);

\\copy tmp_fiscal_ncm (code, description, valid_from, valid_to, source_act_type, source_act_number, source_act_year) FROM '{relative_csv_path}' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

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
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(sql, encoding="utf-8-sig")


def main() -> None:
    args = parse_args()
    records = read_ncm_rows(args.input)

    output_dir = args.output_dir.resolve()
    normalized_csv_path = output_dir / "ncm_normalized.csv"
    load_sql_path = output_dir / "load_ncm.sql"

    write_normalized_csv(normalized_csv_path, records)
    write_load_sql(load_sql_path, normalized_csv_path)

    print(f"Entrada oficial: {args.input.resolve()}")
    print(f"Registros NCM processados: {len(records)}")
    print(f"CSV normalizado: {normalized_csv_path}")
    print(f"SQL de carga: {load_sql_path}")


if __name__ == "__main__":
    main()

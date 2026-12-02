#!/usr/bin/env python3

import sys
import pandas as pd

def convert_xls_to_csv(xls_path, csv_path):
    try:
        # Read the first sheet of the XLS file
        df = pd.read_excel(xls_path, sheet_name=0, dtype=str, keep_default_na=False)
        for column in df.columns:
            if str(column).strip().upper() in {"DELIVERY ZIPCODE", "PHYSICAL ZIP"}:
                df[column] = df[column].map(lambda value: value.zfill(5) if value.isdigit() else value)
        df.to_csv(csv_path, index=False, encoding='utf-8')
        print(f"Successfully converted {xls_path} to {csv_path}")
    except Exception as e:
        print(f"Error converting XLS to CSV: {e}")
        sys.exit(1)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: convert_xls_to_csv.py <input_xls> <output_csv>")
        sys.exit(1)
    xls_file = sys.argv[1]
    csv_file = sys.argv[2]
    convert_xls_to_csv(xls_file, csv_file)

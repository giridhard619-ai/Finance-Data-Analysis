
import pandas as pd
import os
import glob
from datetime import datetime

# UPDATE this path to the folder where all the input files are located:
PROJECT_DIRECTORY = r"C:\Users"

# Output settings
OUTPUT_SUMMARY_FOLDER = 'monthly_summaries'
PIVOT_OUTPUT_FILE = 'automated_expected_profit_pivot.csv'

# names of input Data files
FUUSE_CSV = 'Charge My Street Full Session 2024-06-19 - 2025-06-19.csv'
MAPPING_CSV = 'total cost of energy per month_june.xlsx - What is the total cost of energ.csv'
OCTOPUS_FILE_PATTERN = 'KCB-A-63A6AD34-*_data*.csv'

# Charging rate (per kWh)
UNIT_RATE = 0.59

# -DATE BOUNDARIES -
# The script will only process data that falls between these two dates
# YYYY-MM-DD
MIN_DATE = '2024-06-01'
MAX_DATE = '2025-05-31'


def setup_environment():
    try:
        os.chdir(PROJECT_DIRECTORY)
        if not os.path.exists(OUTPUT_SUMMARY_FOLDER):
            os.makedirs(OUTPUT_SUMMARY_FOLDER)
            print(f"Created directory: {OUTPUT_SUMMARY_FOLDER}")
        return True
    except FileNotFoundError:
        print(f"\n--- DIRECTORY NOT FOUND ---")
        print(f"Error: The directory '{PROJECT_DIRECTORY}' was not found.")
        print("Please update the 'PROJECT_DIRECTORY' variable with your correct folder path.")
        return False


def load_and_process_data():
    print(f"Loading data (Strictly keeping records from {MIN_DATE} to {MAX_DATE})...")

    # 1. Load and Group Fuuse Data

    df_fuuse = pd.read_csv(FUUSE_CSV, encoding='utf-8-sig', engine='python')

    # Convert UK dates safely
    df_fuuse['Session started'] = pd.to_datetime(df_fuuse['Session started'], dayfirst=True, format='mixed',
                                                 errors='coerce')
    df_fuuse = df_fuuse.dropna(subset=['Session started'])

    # date boundaries
    mask_fuuse = (df_fuuse['Session started'] >= MIN_DATE) & (df_fuuse['Session started'] <= MAX_DATE)
    df_fuuse = df_fuuse[mask_fuuse]

    df_fuuse['Month'] = df_fuuse['Session started'].dt.strftime('%b-%y')

    fuuse_summary = df_fuuse.groupby(['Site name', 'Month']).agg({
        'kWh Delivered': 'sum',
        'Revenue': 'sum'
    }).reset_index()
    fuuse_summary.rename(
        columns={'kWh Delivered': 'kWh from Fuuse', 'Revenue': 'Revenue from Fuuse', 'Site name': 'Fuuse site name'},
        inplace=True)
    fuuse_summary['Fuuse site name'] = fuuse_summary['Fuuse site name'].astype(str).str.strip()

    # 2. Load and Clean Mapping Data

    df_map = pd.read_csv(MAPPING_CSV, encoding='utf-8-sig', engine='python')
    site_map = df_map[['Site Location (octopus_summary_name)', 'Fuuse site name']].dropna().drop_duplicates()
    site_map.columns = ['Site Location', 'Fuuse site name']

    site_map['Site Location'] = site_map['Site Location'].astype(str).str.replace(r'[,\s]+$', '',
                                                                                  regex=True).str.strip()
    site_map['Fuuse site name'] = site_map['Fuuse site name'].astype(str).str.strip()

    # 3. Load and Group Octopus Data
    octopus_files = glob.glob(OCTOPUS_FILE_PATTERN)
    if not octopus_files:
        print(f"\n--- WARNING: No Octopus files found matching pattern: '{OCTOPUS_FILE_PATTERN}' ---")
        return None

    all_octo = []

    for file in octopus_files:
        df_o = pd.read_csv(file, encoding='utf-8-sig', engine='python')

        # total cost
        if 'elec_gross_pounds' in df_o.columns:
            df_o['Total Cost (£)'] = df_o['elec_gross_pounds']
        elif 'elec_gross' in df_o.columns:
            df_o['Total Cost (£)'] = df_o['elec_gross']
        else:
            df_o['Total Cost (£)'] = 0

        # changes for kWh
        if 'kwh_elec' in df_o.columns:
            df_o['Octopus kWh'] = df_o['kwh_elec']
        else:
            kwh_cols = [c for c in df_o.columns if c in ['kwh_elec_standard', 'kwh_elec_day', 'kwh_elec_night']]
            df_o['Octopus kWh'] = df_o[kwh_cols].sum(axis=1) if kwh_cols else 0

        # Extract dates
        df_o['min_start_at'] = pd.to_datetime(df_o['min_start_at'], dayfirst=True, format='mixed', errors='coerce')

        # application of data boundaries
        mask_octo = (df_o['min_start_at'] >= MIN_DATE) & (df_o['min_start_at'] <= MAX_DATE)
        df_o = df_o[mask_octo]

        df_o['Month'] = df_o['min_start_at'].dt.strftime('%b-%y')
        all_octo.append(df_o)

    df_octopus = pd.concat(all_octo, ignore_index=True)
    octopus_summary = df_octopus.groupby(['address', 'Month']).agg(
        {'Total Cost (£)': 'sum', 'Octopus kWh': 'sum'}).reset_index()
    octopus_summary.rename(columns={'address': 'Site Location'}, inplace=True)

    octopus_summary['Site Location'] = octopus_summary['Site Location'].astype(str).str.replace(r'[,\s]+$', '',
                                                                                                regex=True).str.strip()

    # 4. merging of fuuse and octopus data
    print("Merging datasets safely...")
    octo_mapped = pd.merge(octopus_summary, site_map, on='Site Location', how='left')
    octo_mapped['kWh from Fuuse'] = 0
    octo_mapped['Revenue from Fuuse'] = 0

    reverse_map = site_map.drop_duplicates(subset=['Fuuse site name'])
    fuuse_mapped = pd.merge(fuuse_summary, reverse_map, on='Fuuse site name', how='left')
    fuuse_mapped['Total Cost (£)'] = 0
    fuuse_mapped['Octopus kWh'] = 0

    df_combined = pd.concat([octo_mapped, fuuse_mapped], ignore_index=True)

    df_combined['Site Location'] = df_combined['Site Location'].fillna('Unmapped Site Location')
    df_combined['Fuuse site name'] = df_combined['Fuuse site name'].fillna('Unmapped Fuuse Name')

    df_final = df_combined.groupby(['Site Location', 'Fuuse site name', 'Month']).agg({
        'Total Cost (£)': 'sum',
        'Octopus kWh': 'sum',
        'kWh from Fuuse': 'sum',
        'Revenue from Fuuse': 'sum'
    }).reset_index()

    # 5. Financial calculation
    df_final['Expected Revenue'] = df_final['kWh from Fuuse'] * UNIT_RATE
    df_final['Kwh discrepancy (octopus-Fuuse)'] = df_final['Octopus kWh'] - df_final['kWh from Fuuse']
    df_final['Profit according to fuuse'] = df_final['Revenue from Fuuse'] - df_final['Total Cost (£)']
    df_final['Expected profit'] = df_final['Expected Revenue'] - df_final['Total Cost (£)']

    return df_final


def generate_outputs(df_final):
    print("\nGenerating monthly summary CSVs...") #to save monthly summaries

    summary_columns = [
        'Site Location', 'Fuuse site name', 'Month', 'Total Cost (£)', 'Octopus kWh',
        'kWh from Fuuse', 'Revenue from Fuuse', 'Expected Revenue',
        'Kwh discrepancy (octopus-Fuuse)', 'Profit according to fuuse', 'Expected profit'
    ]

    months = df_final['Month'].dropna().unique()
    for month in months:
        month_df = df_final[df_final['Month'] == month]
        month_summary_df = month_df[summary_columns]

        try:
            month_dt = datetime.strptime(month, '%b-%y')
            month_filename = month_dt.strftime('%B_%Y').lower()
        except:
            month_filename = month.replace('-', '_').lower()

        output_filename = os.path.join(OUTPUT_SUMMARY_FOLDER, f"summary_{month_filename}.csv")
        month_summary_df.to_csv(output_filename, index=False)

    print("Generating Pivot Table...")
    #pivot table
    profit_pivot = df_final.pivot_table(
        index=['Site Location', 'Fuuse site name'],
        columns='Month',
        values='Expected profit',
        aggfunc='sum',
        fill_value=0
    )

    sorted_months = sorted(profit_pivot.columns, key=lambda x: datetime.strptime(x, '%b-%y'))
    profit_pivot = profit_pivot[sorted_months]

    profit_pivot['Total profit'] = profit_pivot.sum(axis=1)

    try:
        profit_pivot.to_csv(PIVOT_OUTPUT_FILE)
        print(f"✓ Master pivot table successfully saved to {PIVOT_OUTPUT_FILE}")
    except PermissionError:
        print("\n" + "!" * 60)
        print(f"PERMISSION ERROR: Could not save '{PIVOT_OUTPUT_FILE}'!")
        print("Please CLOSE the file in Microsoft Excel and run the script again.")
        print("!" * 60)


def main():
    print("=" * 60)
    print("CHARGE MY STREET - FINANCIAL ANALYSIS SCRIPT")
    print("=" * 60)

    if setup_environment():
        df_final = load_and_process_data()
        if df_final is not None:
            generate_outputs(df_final)
            print("\nAnalysis Complete! All files are ready.")


if __name__ == "__main__":
    main()
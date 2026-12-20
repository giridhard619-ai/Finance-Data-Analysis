
import pandas as pd
import re

# Provide the path to the Fuuse file here
input_file_path = r"c:/Charge My Street Full Session 2024-06-19 - 2025-06-19.csv"

# Give the name for the output file.
# It will be saved in the exact same folder where you are running this Python script
output_filename = "Inefficient_Sessions_Output.csv"

try:
    df = pd.read_csv(input_file_path)
    df.columns = df.columns.str.strip()

# Function to convert the string duration into total numeric hours
    def duration_to_hours(duration_str):
        if pd.isna(duration_str):
            return 0.0
        match = re.match(r'(\d+)d\s+(\d+)h\s+(\d+)m', str(duration_str))
        if match:
            days = int(match.group(1))
            hours = int(match.group(2))
            minutes = int(match.group(3))
            return (days * 24) + hours + (minutes / 60.0)
        return 0.0


    df['Duration Hours'] = df['Session duration'].apply(duration_to_hours)

    df['kWh Delivered'] = pd.to_numeric(df['kWh Delivered'], errors='coerce').fillna(0)

    inefficient_sessions = df[(df['Duration Hours'] > 4) & (df['kWh Delivered'] < 5)]

    output_cols = ['Site name', 'Session started', 'Session ended', 'Session duration', 'kWh Delivered']
    missing_cols = [col for col in output_cols if col not in df.columns]
    if missing_cols:
        raise KeyError(f"The following required columns are missing from your file: {missing_cols}")

    result_df = inefficient_sessions[output_cols].copy()
    result_df['Session started parsed'] = pd.to_datetime(result_df['Session started'], format='%d-%m-%Y %H:%M',
                                                         errors='coerce')
    result_df =result_df.sort_values('Session started parsed').drop(columns=['Session started parsed'])

    result_df.to_csv(output_filename, index=False)

    print("-" * 50)
    print(f"SUCCESS! Processed data from:\n{input_file_path}")
    print(f"Total inefficient sessions found: {len(result_df)}")
    print(f"File saved as: {output_filename} (in your current working directory)")
    print("-" * 50)

except FileNotFoundError:
    print(f"\nERROR: Could not find the file at:\n{input_file_path}")
    print("Please double-check that the file path is correct and includes the '.csv' extension at the end.")
except KeyError as e:
    print(f"\nERROR: {e}")
    print("Available columns in the file you just loaded are:")
    try:
        print(df.columns.tolist())
    except:
        pass

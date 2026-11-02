from pathlib import Path
import re

import pandas as pd


BASE_PATH = Path(__file__).resolve().parent
DATA_PATH = BASE_PATH / 'data' #Input path
OUTPUT_PATH = BASE_PATH / 'output' #Output path

FIXES = {'BASE_UO_M': 'BASE_UOM'} #Write here any exceptions from the standard normalization rule

#Status values
REJECTED_STATUS = 'Finally Rejected'
CLOSED_STATUSES = ['Completed', REJECTED_STATUS] #Statuses that need a completion date
VALID_STATUSES = CLOSED_STATUSES + ['Open']

#Input requirements for the validation to work
REQUIRED_COLUMNS = {
    'tickets.csv': ['TicketID', 'CreatedDate', 'CompletionDate', 'Country', 'System', 'Status', 'CreatedBy', 'CustomerID', 'MaterialID'],
    'customers.csv': ['CustomerID', 'CustomerName', 'Country', 'TaxID', 'PayerTo'],
    'materials.csv': ['MaterialID', 'MaterialType', 'BaseUoM', 'NetWeightKg'],
    'country_map.csv': ['CountryCode4', 'CountryName', 'Region'],
}
UNIQUE_KEYS = {
    'customers.csv': 'CustomerID',
    'materials.csv': 'MaterialID',
    'country_map.csv': 'CountryCode4',
}


##Part A — Data prep

class DataValidationError(Exception):
    def __init__(self, messages):
        self.messages = messages
        super().__init__(f'{len(messages)} problem(s) found in the input files')

#Normalize a column name to UPPER_SNAKE_CASE
def normalize(name):
    name = name.strip()
    name = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name) 
    name = re.sub(r'[\s_-]+', '_', name).upper() 
    return FIXES.get(name, name)

#Load the csv and normalize the column names
def load(data_file):
    df = pd.read_csv(DATA_PATH / data_file, dtype=str, keep_default_na=False)
    df.columns = df.columns.map(normalize)
    df = df.apply(lambda col: col.str.strip())
    return df.mask(df == '').dropna(how='all') #rows with no values at all are Excel leftovers

#Validate if the csv files match the requirements
def load_and_validate():
    frames = {}
    messages = []

    for file_name, required in REQUIRED_COLUMNS.items():
        if not (DATA_PATH / file_name).exists():
            messages.append(f'{file_name} not found in data/')
            continue

        try:
            df = load(file_name)
        except pd.errors.EmptyDataError:
            messages.append(f'{file_name} is empty')
            continue
        except UnicodeDecodeError:
            messages.append(f'{file_name} is not saved as UTF-8: in Excel use Save As -> CSV UTF-8 (Comma delimited)')
            continue
        except pd.errors.ParserError as e:
            messages.append(f'{file_name} could not be read as CSV: {str(e).strip()}')
            continue
        frames[file_name] = df

        missing = [col for col in required if normalize(col) not in df.columns]
        for col in missing:
            messages.append(f'{file_name} is missing column {col}')

        if len(df.columns) == 1:
            messages.append(f'{file_name}: check that the file uses commas as separators')

        key = UNIQUE_KEYS.get(file_name)
        key_col = normalize(key) if key else None
        if key_col in df.columns:
            #Empty keys would be joined to the tickets with a missing ID
            blanks = df[key_col].isnull().sum()
            if blanks:
                messages.append(f'{file_name} has {blanks} row(s) with an empty {key}')

            values = df[key_col].dropna()
            dupes = values[values.duplicated()].unique()
            if len(dupes) > 0:
                messages.append(f'{file_name} has duplicate {key} values: {", ".join(dupes[:5])}')

        #Excel removes leading zeros when it saves a CSV again (0530 -> 530)
        if file_name == 'country_map.csv' and 'COUNTRY_CODE4' in df.columns:
            codes = df['COUNTRY_CODE4'].dropna()
            not_4_digits = codes[codes.str.isdigit() & (codes.str.len() != 4)].unique()
            if len(not_4_digits) > 0:
                messages.append(f'country_map.csv has CountryCode4 values that are not 4 digits: {", ".join(not_4_digits[:5])} '
                                '(Excel may have removed the leading zeros: format the column as Text)')

    if messages:
        raise DataValidationError(messages)
    return frames

#Clean the loaded files so they can be joined and checked
def prepare(frames):
    tickets = frames['tickets.csv'].rename(columns={'TICKET_ID': 'TICKETID'})
    customers = frames['customers.csv']
    materials = frames['materials.csv']
    country_map = frames['country_map.csv']

    tickets['CREATED_DATE'] = pd.to_datetime(tickets['CREATED_DATE'], errors='coerce', format='ISO8601')
    tickets['COMPLETION_DATE'] = pd.to_datetime(tickets['COMPLETION_DATE'], errors='coerce', format='ISO8601')

    tickets['COUNTRY_RAW'] = tickets['COUNTRY']
    tickets['COUNTRY_4'] = tickets['COUNTRY'].str.zfill(4).where(tickets['COUNTRY'].str.isdigit(), tickets['COUNTRY'])

    #Avoid a clash with the tickets COUNTRY column in the merge
    customers = customers.rename(columns={'COUNTRY': 'CUSTOMER_COUNTRY'})

    return tickets, customers, materials, country_map


##Part B — Master join

#Build MASTER_DF; left joins keep every ticket, even when the lookup has no match
def build_master(tickets, customers, materials, country_map):
    master_df = pd.merge(tickets, customers, how="left", on='CUSTOMER_ID', validate='m:1')
    master_df = pd.merge(master_df, materials, how="left", on='MATERIAL_ID', validate='m:1')
    master_df = pd.merge(master_df, country_map, how="left", left_on='COUNTRY_4', right_on='COUNTRY_CODE4', validate='m:1')
    return master_df


##Part C — Checks (output only NOT_OK rows)

#Get the task specific issues
def get_issues(df, mask, check_name, severity, message, value_col=None):
    issues = df[mask].copy()
    issues['CHECK_NAME'] = check_name
    issues['SEVERITY'] = severity
    if value_col:
        issues['MESSAGE'] = [message.format(value=value) for value in issues[value_col].fillna('(blank)')]
    else:
        issues['MESSAGE'] = message
    issues['RESULT'] = 'NOT_OK'
    return issues[['TICKETID', 'CHECK_NAME', 'RESULT', 'SEVERITY', 'MESSAGE', 'SYSTEM']]

#Run every check and collect the flagged rows
def find_issues(master_df, customers, materials, country_map):
    customer_id = master_df['CUSTOMER_ID']
    material_id = master_df['MATERIAL_ID']
    country = master_df['COUNTRY_4']
    status = master_df['STATUS']
    net_weight = master_df['NET_WEIGHT_KG']

    #Missing keys
    missing_customer_id = customer_id.isnull()
    missing_material_id = material_id.isnull()

    #Keys not found in the lookup files
    customer_not_found = customer_id.notnull() & ~customer_id.isin(customers['CUSTOMER_ID'])
    material_not_found = material_id.notnull() & ~material_id.isin(materials['MATERIAL_ID'])

    #Country mapping
    country_not_mapped = country.notnull() & country.str.isdigit() & ~country.isin(country_map['COUNTRY_CODE4'])

    #Status
    status_clean = status.mask(status.str.contains('(R)', regex=False), REJECTED_STATUS)
    master_df['STATUS_CLEAN'] = status_clean 
    unknown_status = ~status_clean.isin(VALID_STATUSES)

    #Dates
    missing_completion_date = master_df['COMPLETION_DATE'].isnull() & status_clean.isin(CLOSED_STATUSES)
    completion_before_created = master_df['COMPLETION_DATE'] < master_df['CREATED_DATE']

    #Customer payer rule
    payer_to_self = master_df['PAYER_TO'] == customer_id

    #Material net weight
    net_weight_not_numeric = net_weight.notnull() & pd.to_numeric(net_weight, errors='coerce').isnull()
    net_weight_missing = (master_df['MATERIAL_TYPE'] == 'FG') & net_weight.isnull()

    checks = [
        (missing_customer_id, 'MISSING_CUSTOMER_ID', 'HIGH', 'Customer ID is missing', None),
        (missing_material_id, 'MISSING_MATERIAL_ID', 'HIGH', 'Material ID is missing', None),
        (customer_not_found, 'CUSTOMER_NOT_FOUND', 'HIGH', 'Customer {value} not found in customers table', 'CUSTOMER_ID'),
        (material_not_found, 'MATERIAL_NOT_FOUND', 'HIGH', 'Material {value} not found in materials table', 'MATERIAL_ID'),
        (country_not_mapped, 'COUNTRY_NOT_MAPPED', 'MEDIUM', 'Country code {value} not mapped in country_map table', 'COUNTRY_4'),
        (missing_completion_date, 'MISSING_COMPLETION_DATE', 'HIGH', 'Completion date is missing for status {value}', 'STATUS_CLEAN'),
        (completion_before_created, 'COMPLETION_BEFORE_CREATED', 'HIGH', 'Completion date is before created date', None),
        (unknown_status, 'UNKNOWN_STATUS', 'MEDIUM', 'Unknown status {value}', 'STATUS_CLEAN'),
        (payer_to_self, 'PAYER_TO_SELF', 'MEDIUM', 'Customer {value} is set as its own payer', 'CUSTOMER_ID'),
        (net_weight_not_numeric, 'NET_WEIGHT_NOT_NUMERIC', 'MEDIUM', 'Net weight {value} is not numeric', 'NET_WEIGHT_KG'),
        (net_weight_missing, 'NET_WEIGHT_MISSING', 'MEDIUM', 'Net weight is missing for FG material {value}', 'MATERIAL_ID'),
    ]

    issues_list = []
    for mask, check_name, severity, message, value_col in checks:
        issues_list.append(get_issues(master_df, mask, check_name, severity, message, value_col))

    dq_issues = pd.concat(issues_list, ignore_index=True)
    return dq_issues, checks


##Part D — Reporting

#Count the issues per check
def build_summary(dq_issues, checks, systems):
    dq_summary = pd.DataFrame([(check_name, severity) for _, check_name, severity, _, _ in checks], columns=['CHECK_NAME', 'SEVERITY'])
    dq_summary['COUNT'] = dq_summary['CHECK_NAME'].map(dq_issues['CHECK_NAME'].value_counts()).fillna(0).astype(int)
    for system in systems:
        system_counts = dq_issues.loc[dq_issues['SYSTEM'] == system, 'CHECK_NAME'].value_counts()
        dq_summary[f'COUNT_{system}'] = dq_summary['CHECK_NAME'].map(system_counts).fillna(0).astype(int)
    return dq_summary

#Write the output files
def write_outputs(dq_issues, dq_summary, totals):
    total_rows = pd.DataFrame([(name.upper(), '', count) for name, count in totals.items()], columns=['CHECK_NAME', 'SEVERITY', 'COUNT'])
    total_rows = total_rows.reindex(columns=dq_summary.columns, fill_value='') #the system columns stay empty
    OUTPUT_PATH.mkdir(exist_ok=True)
    dq_issues.to_csv(OUTPUT_PATH / 'dq_issues.csv', index=False)
    pd.concat([dq_summary, total_rows], ignore_index=True).to_csv(OUTPUT_PATH / 'dq_summary.csv', index=False)


##Pipeline

#Run Parts A–D and return the results
def run_checks(frames=None):
    if frames is None:
        frames = load_and_validate()
    tickets, customers, materials, country_map = prepare(frames)
    master_df = build_master(tickets, customers, materials, country_map)
    dq_issues, checks = find_issues(master_df, customers, materials, country_map)
    systems = sorted(tickets['SYSTEM'].dropna().unique())
    dq_summary = build_summary(dq_issues, checks, systems)
    totals = {
        'total_tickets': len(tickets),
        'total_issues': len(dq_issues),
        'tickets_with_issues': dq_issues['TICKETID'].nunique(),
    }
    write_outputs(dq_issues, dq_summary, totals)

    return {'dq_issues': dq_issues, 'dq_summary': dq_summary, **totals}


if __name__ == '__main__':
    try:
        results = run_checks()
    except DataValidationError as e:
        print('Data validation failed:')
        for msg in e.messages:
            print(' -', msg)
    else:
        print(results['dq_summary'])
        print('Total tickets:', results['total_tickets'])
        print('Total issues:', results['total_issues'])
        print('Tickets with >= 1 issue:', results['tickets_with_issues'])

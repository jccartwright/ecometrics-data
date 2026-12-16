from asyncio import constants

import pandas as pd
import numpy as np
from collections import defaultdict
import h3
import warnings
from datetime import datetime
import logging
import os
import argparse
import json

'''
accommodate native date format from Excel. Ignores seconds and milliseconds 
'''
def convert_date(date_string):
    date_str,time_str = date_string.split(' ')
    hours = time_str.split(':')[0]
    datetime_str = f'{date_str}T{hours}:00:00'
    try:
        return datetime.strptime(datetime_str, '%Y-%m-%dT%H:%M:%S').isoformat(timespec='minutes')
    except:
        logging.error(f'Could not parse date {datetime_str}')
        return None

'''
Process surveyed elevation points along profile

reads CSV file exported from Excel and reformats and exports as JSON file more 
suitable for use with D3 charts.

WARNING: code is tightly coupled to Excel spreadsheet format

output attribute names shortened to minimize file size:
    x: distance along profile in feet
    z: water level in feet

 e.g.
    [
        {
            "x": 15.7,
            "z": 10266.88
        },
        ...
    ]
'''
def write_elevations(data):
    results = []
    for col in data.items():
        # col[0] is column name
        results.append({
            'x': col[0],
            'z': col[1]
        })
    return results


'''
given a series of the interpolated waterlevel measurements for a given profile and timestamp, calculate the 
area of surface water and unsaturated ground
'''
def calculate_areas(waterlevels, headers, constants):
    min_values = pd.concat([waterlevels,headers.loc['ground elevation']], axis=1).min(axis=1)
    min_values.name = 'min'

    max_values = pd.concat([waterlevels,headers.loc['ground elevation']], axis=1).max(axis=1)
    max_values.name = 'max'

    min_aoi_wl_values = pd.concat([waterlevels,headers.loc['AOI bottom'],headers.loc['ground elevation']], axis=1).min(axis=1)
    # min_aoi_wl_values = pd.concat([waterlevels,headers.loc['AOI bottom']], axis=1).min(axis=1)
    min_aoi_wl_values.name = 'min'

    area_below_highest_line = np.trapezoid(max_values, waterlevels.index)
    area_below_lowest_line = np.trapezoid(min_values, waterlevels.index)
    area_below_aoi_and_water_line = np.trapezoid(min_aoi_wl_values, waterlevels.index)
    area_below_ground_line = np.trapezoid(headers.loc['ground elevation'], waterlevels.index)
    area_below_water_line = np.trapezoid(waterlevels, waterlevels.index)
    surface_water_area = area_below_highest_line - area_below_ground_line
    # saturated_area = area_below_lowest_line - constants['area_below_aoi']
    saturated_area = area_below_lowest_line - area_below_aoi_and_water_line
    logging.info(f'area_below_highest_line {area_below_highest_line}')
    logging.info(f'area_below_lowest_line {area_below_lowest_line}')
    logging.info(f'area_below_ground_line {area_below_ground_line}')
    logging.info(f'area_below_water_line {area_below_water_line}')
    logging.info(f'surface_water_area {surface_water_area}')
    logging.info(f'saturated_area {saturated_area}')
    return {
        'surface_water_area': int(surface_water_area),
        'saturated_area': int(saturated_area),
        'unsaturated_area': int(area_below_highest_line - area_below_water_line),
        'surface_water_percentage': round((surface_water_area / constants['aoi_area'])*100, 2),
        'saturated_area_percentage' : round((saturated_area / constants['aoi_area'])*100, 2)
    }


'''
Process water level data

reads CSV file exported from Excel and reformats and exports as JSON file more 
suitable for use with D3 charts.

WARNING: code is tightly coupled to Excel spreadsheet format

output attribute names shortened to minimize file size:
    id: well id
    x: distance along profile in feet
    z: water level in feet

e.g.
    [
        {
            "label": "2023-09-24T14:00",
            "values": [
                {
                    "id": "1.1",
                    "x": 15.7,
                    "z": 10266.88
                },
                ...
            ]
        }
    ]
'''
def write_waterlevels(measured_waterlevels, interpolated_waterlevels,  beaverdams, constants, headers):
    # calculated areas
    calculated_values = []
    # list of dicts, ready for json output
    results = []
    for row in measured_waterlevels.iterrows():
        # row is a tuple. element 0 is datetime as string. element 1 is a series with station as index and waterlevel as value
        dt = row[0]
        record = {
            "label": dt,
            "measured": [],
            "interpolated": []
        }
        # add beaverdams attributes if necessary
        if pd.notna(beaverdams.at[dt,'mimicry']):
            record['mimicry'] = beaverdams.at[dt,'mimicry']
        if pd.notna(beaverdams.at[dt,'beavers']):
            record['beavers'] = beaverdams.at[dt,'beavers']

        measurements = row[1]
        # only write out non-null waterlevels
        for col in measurements[measurements.notna()].items():
            station = col[0]
            waterlevel = col[1]
            # flag "below sensor" readings
            if waterlevel == 'BS':
                sensor = headers.loc['sensor elev'][station]
                record['measured'].append({ "x": station, "z": sensor,"bs": True})
            else:
                record['measured'].append({ "x": station, "z": waterlevel})

        # calculate areas and add to record. interpolated values have waterlevel value at all stations and limited to AOI
        areas = calculate_areas(interpolated_waterlevels.loc[dt], headers, constants)
        # print(areas)
        calculated_values.append(areas)
        # append dict to record
        record.update(areas)

        # add record for this timestamp
        results.append(record)

    # with open(output_filename, "w") as file:
    #     json.dump(results, file, indent=2)

    return results, calculated_values

'''
    Create a wells data file using both the elevations and waterlevels CSV input data
     WARNING: code is tightly coupled to Excel spreadsheet format

    output attribute names shortened to minimize file size:
        id: well id
        x: distance along profile
        min_z: minimum water level (in meters) over all datetimes
        max_z: maximum water level (in meters) over all datetimes
        surface: elevation (in meters) of surface where well is located

    e.g.
    [
        {
            "id": "1.1",
            "x": 15.7,
            "min_z": 10270.88,
            "max_z": 10266.77,
            "surface": 10269.57,
            "sensor": 8404.24
        }
        ...
    ]
'''
def write_wells(df):
    results = []
    for col in df.items():
        # col[0] is column name
        results.append({
            'x': col[0],
            'surface': col[1]['ground elevation'],
            'sensor': col[1]['sensor elev'],
            'id': col[1]['well id'],
            'min_z': col[1]['min'],
            'max_z': col[1]['max']
        })
    return results


# expects incoming dataframe to have 7 "header" rows: station, ground elevation, GGL, AOI bottom, AOI sides, sensor elev, well id
def calculate_wells(df):
    wells = df.iloc[0:7].copy(deep=True)
    # drop all columns except for those with wells
    wells = wells.dropna(axis=1, subset=['well id'])
    well_ids = wells.loc['well id']
    # label columns by station rather than well id to match elevations, waterlevels
    wells.index.name = 'station'
    wells.columns = wells.iloc[0].tolist()
    wells = wells[1:]

    # temporary dataframe with just the waterlevel values
    tmp_df = df[7:].copy(deep=True)
    # tmp_df.index.name = 'station'
    tmp_df.columns = df.loc['station'].tolist()

    # just the waterlevel columns with wells
    well_values = tmp_df[wells.columns]

    # TODO since 'BS' values are replaced with sensor elevation, should that be included in min calculation?
    min_values = well_values[tmp_df != 'BS'].min(skipna=True)
    min_values.name = 'min'
    max_values = well_values[tmp_df != 'BS'].max(skipna=True)
    max_values.name = 'max'

    # append to wells dataframe
    wells.loc['min'] = min_values
    wells.loc['max'] = max_values

    # remove unnecessary rows
    wells = wells.drop(['GGL','AOI bottom','AOI sides'], axis=0)
    return wells


def calculate_interpolated_waterlevels(waterlevels, wells):
    df = waterlevels.copy(deep=True)
    # replace BS flags with corresponding sensor elevation
    for row in df.iterrows():
        dt = row[0]
        for col in row[1].items():
            station = col[0]
            if col[1] == 'BS':
                try:
                    df.at[dt,station] = wells.at['sensor elev',station]
                except:
                    logging.warning(f'BS value detected at station {station} and date {dt} where there is no well')
                    df.at[dt,station] = np.nan
    df = df.astype(float)
    # drop columns from measured values dataframe which contain no waterlevel measurements.
    # Note that some columns w/o wells may contain values
    df.interpolate(axis=1,limit_direction='both',method='index', inplace=True)
    return df.dropna(axis=1, how='all')


def load_excel_file(filename, worksheet_name):
    # Excel file expected to contain a single worksheet named to match file basename. Sheet is organized with one
    # column for each surveyed location (i.e. Station).
    # First eight rows are metadata:
    #   beaver dams (activity and mimicry)
    #   station (distance along profile)
    #   ground elevation
    #   GGL (geomorphic grade line)
    #   AOI bottom (line 3.3 ft below GGL)
    #   AOI sides (markers for left/right boundaries of Area of Interest
    #   sensor elev (height of sensor w/in well)
    #   well id (string uniquely identifying well along profile)
    # read worksheet and drop any rows where all fields are null
    df = pd.read_excel(filename, sheet_name=worksheet_name, header=None, index_col=0).dropna(how='all')
    # remove rows with no timestamp value. Not caught on import due to spurious values in beaverdams columns
    return df[df.index.notna()]


def create_beavers_dataframe(df):
    # create new "beaverdams" dataframe with two columns, "mimicry" and "beavers", indexed by timestamp
    beaverdams = df.iloc[8:, -2:].copy()
    beaverdams.name = 'beaver dams'
    beaverdams.index.name = 'datetime'
    beaverdams.columns = ['mimicry', 'beavers']
    try:
        beaverdams.index = beaverdams.index.map(lambda x: x.strftime('%Y-%m-%d %H:%M'))
    except:
        logging.error(f'failed to convert index to datetime: {beaverdams.index}')

    return beaverdams


'''
given a DataFrame, extracts out the portion marked by the AOI left/right markers and returns as a new DataFrame
'''
def extract_aoi(df):
    left_idx = 0
    right_idx = 99
    for index, value in df.loc['AOI sides'].items():
        if value == 'left':
            left_idx = index - 1
        if value == 'right':
            right_idx = index

    aoi = df.iloc[:,list(range(left_idx,right_idx))]
    # set column labels to station values
    aoi.columns = aoi.loc['station'].to_list()
    aoi.index.name = 'station'
    return aoi


def main(args):
    if not os.path.exists(args.manifest):
        logging.error(f'file {args.manifest} does not exist')
        return

    output_dir = args.output_dir
    os.makedirs(output_dir, exist_ok=True)

    # default to directory containing the manifest file
    if not args.input_dir:
        input_dir = os.path.dirname(args.manifest)
    else:
        input_dir = args.input_dir

    with open(args.manifest, 'r') as file:
        profile_names = [i.strip() for i in  file.readlines()]

    # profile name is the basename for the incoming Excel file as well as the worksheet name

    # Webapp needs a JSON file listing file basenames
    with open(os.path.join(output_dir, 'input_files.json'), 'w') as file:
        json.dump(profile_names, file)

    # for file in input_files[0:1]:
    for profile_name in profile_names:
        logging.info(f'processing {profile_name}...')
        try:
            # read worksheet and drop any rows where all fields are null
            excel_filename = os.path.join(input_dir, f"{profile_name}.xlsx")
            df = load_excel_file(excel_filename, profile_name)
            rows, cols = np.where(df == ' ')
            if len(rows):
                logging.warning('Dataframe contains whitespace-only cells')
                print(rows,cols)
                #df = df.replace(r'^\s*$', np.nan, regex=True)
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} is not formatted correctly. skipping...')
            continue

        try:
            # create new "beaverdams" dataframe with two columns, "mimicry", "beavers", indexed by timestamp
            beaverdams = create_beavers_dataframe(df)
            # having made a copy, remove the two beaverdams columns from original dataframe
            df = df.drop(columns=df.columns[[-2,-1]])
            df = df.drop(['beaver dams'], axis=0)
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed creating beaver dams dataframe. skipping...')
            continue

        try:
            # create a dataframe with just the wells
            wells = calculate_wells(df)
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed creating wells dataframe. skipping...')
            continue

        try:
            # limit to area of interest. returned DataFrame includes all headers.
            aoi = extract_aoi(df)
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed creating AOI dataframe. skipping...')
            continue

        try:
            # calculate areas which are constant for given profile. limited to area of interest
            profile_constants = {
                'area_below_ground_line': np.trapezoid(aoi.loc['ground elevation'], x=aoi.loc['station']),
                'area_below_ggl': np.trapezoid(aoi.loc['GGL'], x=aoi.loc['station']),
                'area_below_aoi': np.trapezoid(aoi.loc['AOI bottom'], x=aoi.loc['station']),
                'aoi_left': aoi.loc['AOI sides'].index[0],
                'aoi_right': aoi.loc['AOI sides'].index[-1]
            }
            profile_constants['aoi_area'] = profile_constants['area_below_ggl'] - profile_constants['area_below_aoi']
            # print(profile_constants)
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed creating profile constants. skipping...')
            continue

        try:
            # create water level dataframe limited to AOI. includes 'BS' values. convert index (datetime) to string
            # standardizing on minute precision. Avoids issues with variable precision across data
            measured_waterlevels = aoi.iloc[7:].copy(deep=True)
            measured_waterlevels.index = measured_waterlevels.index.map(lambda x: x.strftime('%Y-%m-%d %H:%M'))
            # drop empty rows
            measured_waterlevels = measured_waterlevels.dropna(how='all')

            # create water level dataframe with interpolated/extrapolated values. limited to AOI
            interpolated_waterlevels = calculate_interpolated_waterlevels(measured_waterlevels, wells)
            # create a dataframe with just per-station metadata to simplify parameter passing
            profile_headers = aoi.iloc[0:7].copy(deep=True)
            profile_headers = profile_headers.drop(['AOI sides'])
            # measured_waterlevels used in graph; interpolated_waterlevels used in area calculations
            results, areas = write_waterlevels(
                measured_waterlevels,
                interpolated_waterlevels,
                beaverdams=beaverdams,
                constants=profile_constants,
                headers=profile_headers
            )
        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed creating waterlevels dataframe. skipping...')
            continue

        try:
            profile_output = {
                'aoi_left': aoi.loc['AOI sides'].index[0],
                'aoi_right': aoi.loc['AOI sides'].index[-1],
                'ggl': aoi.loc['GGL'].iat[0],
                'aoi_bottom': aoi.loc['AOI bottom'].iat[0],
                'waterlevels': results
            }

            #
            # write out waterlevels
            #
            # write out Excel file with the calculated areas
            tmp_df = pd.DataFrame(areas,index=interpolated_waterlevels.index)
            tmp_df['AOI'] = profile_constants['aoi_area']
            # make the column names more readable
            tmp_df.columns = [i.replace('_',' ') for i in tmp_df.columns]
            tmp_df.to_excel(os.path.join(output_dir, f'{profile_name}_output.xlsx'), index=True)

            # write waterlevels to JSON file used by the webapp
            # with open(os.path.join(output_dir, f'{profile_name}_waterlevels.json'), "w") as file:
            #     json.dump(results, file, indent=2)


            # write wells to JSON file used by wells
            # with open(os.path.join(output_dir, f'{profile_name}_wells.json'), "w") as f:
            #     json.dump(write_wells(df=wells), f, indent=2)
            profile_output['wells'] = write_wells(df=wells)

            # ground surface is not clipped to AOI
            elevations = df.loc['ground elevation'].copy()
            elevations.index = df.loc['station'].to_list()
            # with open( os.path.join(output_dir, f'{profile_name}_elevations.json'), "w") as file:
            #     json.dump(write_elevations(data=elevations), file, indent=2)
            profile_output['elevations'] = write_elevations(data=elevations)

            with open( os.path.join(output_dir, f'{profile_name}.json'), "w") as file:
                json.dump(profile_output, file, indent=2)

            logging.info(f'\t...{len(measured_waterlevels)} waterlevel records')
            logging.info(f'\t...{len(elevations)} survey stations along profile')
            logging.info(f'\t...{len(interpolated_waterlevels.columns)} survey stations within AOI')
            logging.info(f'\t...{len(wells.loc['well id'])} well records')

        except Exception as e:
            logging.exception(e)
            logging.error(f'profile {profile_name} failed writing results. skipping...')
            continue


if __name__ == "__main__":
    levels = {
        'error': logging.ERROR,
        'warning': logging.WARNING,
        'info': logging.INFO,
        'debug': logging.DEBUG
    }

    # setup command line arguments
    arg_parser = argparse.ArgumentParser(
        description="""create files to support Ecometrics Demo"""
    )
    arg_parser.add_argument("--manifest", required=True, help="path to manifest of profile names")
    arg_parser.add_argument("--output_dir", default=".", help="directory to hold output files, default is current directory")
    arg_parser.add_argument("--input_dir", help="directory containing the Excel files. Default is the directory containing the manifest")
    arg_parser.add_argument("--loglevel", default="warning", required=False,
                            choices=['debug', 'info', 'warning', 'error'],
                            help="set verbosity of logging, default is 'warning'")
    args = arg_parser.parse_args()
    logging.basicConfig(level=levels.get(args.loglevel))
    logging.getLogger('chardet').level = logging.ERROR

    main(args)
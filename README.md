# ecometrics-data

process with script

```
usage: ecometrics-excel-to-json.py [-h] --manifest MANIFEST [--output_dir OUTPUT_DIR] [--input_dir INPUT_DIR] [--loglevel {debug,info,warning,error}]

create files to support Ecometrics Demo

options:
  -h, --help            show this help message and exit
  --manifest MANIFEST   path to manifest of profile names
  --output_dir OUTPUT_DIR
                        directory to hold output files, default is current directory
  --input_dir INPUT_DIR
                        directory containing the Excel files. Default is the directory containing the manifest
  --loglevel {debug,info,warning,error}
                        set verbosity of logging, default is 'warning'
```
e.g.

```
python ecometrics-excel-to-json.py --manifest profiles.txt --input_dir raw_data --loglevel info --output_dir processed_data
```
produces two output files for each profile.
* <profile name>.json used by webapp
* <profile name>.xlsx Excel sheet used for further analysis
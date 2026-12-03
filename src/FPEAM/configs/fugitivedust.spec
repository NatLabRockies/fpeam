# shared run metadata supplied by the FPEAM orchestrator
scenario_name = string
project_path = filepath

## production table identifier (feedstock_measure in production data)
onfarm_feedstock_measure_type = string(default='harvested')
onroad_feedstock_measure_type = string(default='production')

## particulate matter emission factors by acreage
fugitive_dust_factors = filepath(default='data/inputs/fugitive_dust_emission_factors.csv')

## road silt content by state
silt_content = filepath(default='data/inputs/fugitive_dust_silt_content.csv')

## constants for calculating onroad fugitive dust
fugitive_dust_onroad_constants = filepath(default='data/inputs/fugitive_dust_onroad_constants.csv')

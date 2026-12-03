# SPDX-License-Identifier: LicenseRef-FPEAM
import io
import re
from glob import glob
from os.path import basename
from os.path import dirname
from os.path import join
from os.path import splitext

from setuptools import find_packages
from setuptools import setup


DATA_PACKAGES = [
    "FPEAM.configs",
    "FPEAM.data",
    "FPEAM.data.equipment",
    "FPEAM.data.inputs",
    "FPEAM.data.inputs.tl_2019_us_county",
    "FPEAM.data.outputs",
    "FPEAM.data.production",
    "FPEAM.schemas",
]

CONFIG_FILES = [
    "configs/bc1060.ini",
    "configs/btsnext_test.ini",
    "configs/emissionfactors.ini",
    "configs/emissionfactors.spec",
    "configs/example.ini",
    "configs/fpeam.ini",
    "configs/fpeam.spec",
    "configs/fugitivedust.ini",
    "configs/fugitivedust.spec",
    "configs/moves.ini",
    "configs/moves.spec",
    "configs/nonroad.ini",
    "configs/nonroad.spec",
    "configs/run_config.ini",
    "configs/run_config.spec",
]

DATA_FILES = [
    "data/equipment/bts16_equipment.csv",
    "data/equipment/equipment_sample_bc1060_mhle_2017.csv",
    "data/equipment/equipment_sample_hh3060_hhle_2040.csv",
    "data/inputs/ammonia_provider_params.csv",
    "data/inputs/avft.csv",
    "data/inputs/bushel_conversion.csv",
    "data/inputs/county_locations.csv",
    "data/inputs/county_nodes.csv",
    "data/inputs/emission_factors.csv",
    "data/inputs/feedstock_loss_factors.csv",
    "data/inputs/fips_to_fips.csv",
    "data/inputs/fugitive_dust_emission_factors.csv",
    "data/inputs/fugitive_dust_onroad_constants.csv",
    "data/inputs/fugitive_dust_silt_content.csv",
    "data/inputs/geophysical_context_example.csv",
    "data/inputs/irrigation.csv",
    "data/inputs/moisture_content.csv",
    "data/inputs/node_locations.csv",
    "data/inputs/nonroad_equipment.csv",
    "data/inputs/region_fips_map.csv",
    "data/inputs/resource_distribution.csv",
    "data/inputs/scc_codes.csv",
    "data/inputs/state_fips_map.csv",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.cpg",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.dbf",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.prj",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.shp",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.shp.ea.iso.xml",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.shp.iso.xml",
    "data/inputs/tl_2019_us_county/tl_2019_us_county.shx",
    "data/inputs/transportation_graph.csv",
    "data/inputs/truck_capacity.csv",
    "data/outputs/default_emission_factors_results.csv",
    "data/production/production_2015_bc1060.csv",
    "data/production/production_2015_hh3060.csv",
    "data/production/production_2017_bc1060.csv",
    "data/production/production_2017_hh3060.csv",
    "data/production/production_2017_hhhe.csv",
    "data/production/production_2017_mhle.csv",
    "data/production/production_2040_bc1060.csv",
    "data/production/production_2040_hh3060.csv",
    "data/production/production_2040_hhhe.csv",
    "data/production/production_2040_mhle.csv",
    "data/production/production_sample_bc1060_mhle_2017.csv",
    "data/production/production_sample_hh3060_hhhe_2040.csv",
    "data/production/production_sample_hh3060_hhle_2040.csv",
]

SCHEMA_FILES = [
    "schemas/work-plan-v1.schema.json",
    "schemas/work-result-v1.schema.json",
]


def read(*names, **kwargs):
    return io.open(join(dirname(__file__), *names), encoding=kwargs.get("encoding", "utf8")).read()


setup(
    name="FPEAM",
    version="2.6.0",
    license="FPEAM License",
    license_files=["LICENSE.md"],
    description="Feedstock Production Emissions to Air Model",
    long_description="%s\n%s"
    % (
        re.compile("^.. start-badges.*^.. end-badges", re.M | re.S).sub("", read("README.md")),
        re.sub(":[a-z]+:`~?(.*?)`", r"``\1``", read("CHANGELOG.md")),
    ),
    long_description_content_type="text/markdown",
    author="FPEAM contributors",
    maintainer="Dylan Hettinger",
    maintainer_email="dylan.hettinger@nlr.gov",
    url="https://github.com/NatLabRockies/fpeam",
    project_urls={
        "Documentation": "https://github.com/NatLabRockies/fpeam#readme",
        "Issues": "https://github.com/NatLabRockies/fpeam/issues",
        "Source": "https://github.com/NatLabRockies/fpeam",
    },
    packages=find_packages("src") + DATA_PACKAGES,
    package_dir={"": "src"},
    py_modules=[splitext(basename(path))[0] for path in glob("src/*.py")],
    package_data={
        "FPEAM": [*CONFIG_FILES, *DATA_FILES, *SCHEMA_FILES]
    },
    include_package_data=True,
    python_requires=">=3.11",
    zip_safe=False,
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Science/Research",
        "Natural Language :: English",
        "Operating System :: OS Independent",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3 :: Only",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "Topic :: Scientific/Engineering :: Atmospheric Science",
    ],
    keywords=[
        "biomass",
        "bioenergy",
        "air quality",
        "pollutants",
        "supply chain",
    ],
    install_requires=[
        "configobj>=5.0",
        "geopandas>=0.14",
        "joblib>=1.3",
        "lxml>=5.0",
        "networkx>=3.0",
        "pandas>=2.0",
        "pymysql>=1.1",
        "scipy>=1.10",
        "shapely>=2.0",
    ],
    extras_require={"gui": ["PyQt5>=5.15"]},
    entry_points={
        "console_scripts": [
            "fpeam = FPEAM.scripts.fpeam:main",
            "fpeam-work = FPEAM.work_units:main",
        ]
    },
)

# SPDX-License-Identifier: LicenseRef-FPEAM
"""Executes FPEAM against given datasets and configuration files."""

import argparse
import logging
import os
from datetime import datetime
from importlib.resources import files as _pkg_files

from FPEAM import IO, FPEAM


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Execute FPEAM model against a given equipment"
        " group set, production"
        " dataset, and configuration files"
    )

    parser.add_argument("run_config", nargs="?", type=str, help="execution configuration")
    parser.add_argument(
        "--example",
        metavar="OUTPUT_DIR",
        help="run the bundled reviewer example and write outputs to OUTPUT_DIR",
    )
    parser.add_argument(
        "--output-dir",
        metavar="OUTPUT_DIR",
        help="override project_path and create the output directory if needed",
    )
    parser.add_argument("--version", action="store_true", help="print the FPEAM version and exit")

    config_group = parser.add_argument_group("configuration files")
    config_group.add_argument(
        "--fpeam_config", type=str, default=None, help="FPEAM model configuration options"
    )
    config_group.add_argument(
        "--moves_config", type=str, default=None, help="MOVES model configuration options"
    )
    config_group.add_argument(
        "--nonroad_config", type=str, default=None, help="NONROAD configuration options"
    )
    config_group.add_argument(
        "--emissionfactors_config",
        type=str,
        default=None,
        help="emission factors module configuration options",
    )
    config_group.add_argument(
        "--fugitivedust_config",
        type=str,
        default=None,
        help="fugitive dust module configuration options",
    )

    run_group = parser.add_argument_group("run options")
    run_group.add_argument("-v", dest="verbose", action="store_true", help="print more messages")
    run_group.add_argument(
        "--l",
        "--log",
        dest="log",
        type=str,
        default=None,
        help="log file path (default: <output-dir>/fpeam_<timestamp>.log)",
    )

    args = parser.parse_args(argv)

    if args.version:
        print("FPEAM {}".format(FPEAM.__version__))
        return 0

    if args.example and args.run_config:
        parser.error("run_config cannot be combined with --example")
    if not args.example and not args.run_config:
        parser.error("run_config is required unless --example or --version is used")

    if args.example:
        args.run_config = str(_pkg_files("FPEAM").joinpath("configs/example.ini"))
        args.output_dir = args.example

    if args.output_dir:
        args.output_dir = os.path.abspath(os.path.expanduser(args.output_dir))
        os.makedirs(args.output_dir, exist_ok=True)

    if args.log is None:
        log_dir = args.output_dir or os.path.abspath(os.path.curdir)
        args.log = os.path.join(
            log_dir, "fpeam_%s.log" % (datetime.now().strftime("%Y%m%d_%H%M%S"))
        )

    # create shared logger
    logging.basicConfig(
        level="DEBUG",
        format="%(asctime)s, %(levelname)-8s"
        " [%(filename)s:%(module)s."
        "%(funcName)s.%(lineno)d] %(message)s",
        filename=args.log,
        filemode="w",
    )

    _console = logging.StreamHandler()

    if args.verbose:
        _console.setLevel(logging.DEBUG)
    else:
        _console.setLevel(logging.INFO)
    _console.setFormatter(logging.Formatter("%(name)-12s %(lineno)s: %(levelname)-8s: %(message)s"))
    logging.getLogger("").addHandler(_console)

    # load config options
    _config = IO.load_configs(
        args.fpeam_config,
        args.moves_config,
        args.nonroad_config,
        args.emissionfactors_config,
        args.fugitivedust_config,
        args.run_config,
    )
    if args.output_dir:
        _config["run_config"]["project_path"] = args.output_dir

    with FPEAM(run_config=_config) as _fpeam:
        _fpeam.run()

        # save the raw results to the project path folder specified in run_config
        _fpath = os.path.join(
            _fpeam.config["project_path"], "%s_raw.csv" % _fpeam.config["scenario_name"]
        )
        _fpeam.results.to_csv(_fpath, index=False)

        # save several summarized results files to the project folder
        _fpeam.summarize()

    return 0


if __name__ == "__main__":
    main()

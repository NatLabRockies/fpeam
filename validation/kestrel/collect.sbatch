#!/bin/bash
#SBATCH --partition=debug
#SBATCH --time=00:10:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=1G
#SBATCH --job-name=fpeam-collect
#SBATCH --output=logs/collect-%j.out
#SBATCH --error=logs/collect-%j.err

set -euo pipefail

qualification_root=${FPEAM_QUALIFICATION_ROOT:?set FPEAM_QUALIFICATION_ROOT to the shared qualification directory}
fpeam_revision=${FPEAM_REVISION:?set FPEAM_REVISION to the qualified commit SHA}
expected=${FPEAM_EXPECT_COLLECTION:-complete}
source_root=${qualification_root}/software/fpeam-${fpeam_revision}
run_root=${qualification_root}/runs/${fpeam_revision}
plan=${run_root}/work-plan.json
result_root=${run_root}/work-results
summary=${run_root}/collection.json
python_executable=${source_root}/.pixi/envs/default/bin/python

case "${expected}" in
    complete|incomplete) ;;
    *)
        echo "FPEAM_EXPECT_COLLECTION must be complete or incomplete" >&2
        exit 2
        ;;
esac

test -x "${python_executable}"
test -f "${plan}"

set +e
env PYTHONPATH="${source_root}/src" \
    "${python_executable}" -m FPEAM.work_units collect \
    "${plan}" --results "${result_root}" --summary "${summary}"
status=$?
set -e

if [[ "${expected}" == "incomplete" ]]; then
    if [[ "${status}" == "0" ]]; then
        echo "incomplete collection unexpectedly succeeded" >&2
        exit 3
    fi
    echo "collection_rejected_as_expected status=${status}"
    exit 0
fi

exit "${status}"

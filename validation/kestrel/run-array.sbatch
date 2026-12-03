#!/bin/bash
#SBATCH --partition=short
#SBATCH --time=03:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --exclusive
#SBATCH --job-name=fpeam-qualification
#SBATCH --output=logs/science-%A_%a.out
#SBATCH --error=logs/science-%A_%a.err

set -euo pipefail

qualification_root=${FPEAM_QUALIFICATION_ROOT:?set FPEAM_QUALIFICATION_ROOT to the shared qualification directory}
fpeam_revision=${FPEAM_REVISION:?set FPEAM_REVISION to the qualified commit SHA}
source_root=${qualification_root}/software/fpeam-${fpeam_revision}
moves_source=${qualification_root}/software/moves-6305ff0
run_root=${qualification_root}/runs/${fpeam_revision}
plan=${run_root}/work-plan.json
result_root=${run_root}/work-results
database_base=${qualification_root}/database/mariadb-10.11.13-movesdb20241112-lctn1
mariadb_image=${qualification_root}/images/mariadb-10.11.13.sif
java_image=${qualification_root}/images/java17.sif
secret_file=${qualification_root}/secrets/database.env
python_executable=${source_root}/.pixi/envs/default/bin/python
database_root=/tmp/fpeam-db-${SLURM_JOB_ID}-${SLURM_ARRAY_TASK_ID}
moves_runtime=/tmp/fpeam-kestrel-moves
moves_data=/tmp/fpeam-moves-data
nonroad_runtime=/tmp/fpeam-nonroad
nonroad_data=/tmp/nr
database_launcher_pid=

cleanup() {
    if [[ -f "${database_root}/run/mariadb.pid" ]]; then
        kill "$(<"${database_root}/run/mariadb.pid")" 2>/dev/null || true
    elif [[ -n "${database_launcher_pid}" ]]; then
        kill "${database_launcher_pid}" 2>/dev/null || true
    fi
    for path in \
        "${database_root}" \
        "${moves_runtime}" \
        "${moves_data}" \
        "${nonroad_runtime}" \
        "${nonroad_data}"; do
        [[ ! -d "${path}" ]] || rm -r -- "${path}"
    done
}
trap cleanup EXIT

module load apptainer/1.3.3
module load gcc-stdalone/12.3.0
unset LD_PRELOAD
test -r "${secret_file}"
# shellcheck disable=SC1090
source "${secret_file}"
: "${FPEAM_MOVES_DB_PASS:?database credential is missing}"
: "${FPEAM_NONROAD_DB_PASS:?database credential is missing}"
: "${MOVES_ENCODED_DB_PASS:?encoded MOVES credential is missing}"
test -x "${python_executable}"
test -f "${plan}"
test -f "${database_base}/READY"

fpeam_work() {
    env PYTHONPATH="${source_root}/src" \
        "${python_executable}" -m FPEAM.work_units "$@"
}

force_args=()
if [[ "${FPEAM_QUALIFICATION_FORCE:-0}" == "1" ]]; then
    force_args+=("--force")
fi

mkdir -p \
    "${database_root}/data" \
    "${database_root}/run" \
    "${database_root}/tmp" \
    "${moves_runtime}" \
    "${moves_data}" \
    "${nonroad_runtime}" \
    "${nonroad_data}" \
    "${run_root}/runtime-metadata"

metadata=${run_root}/runtime-metadata/${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}.txt
{
    echo "host=$(hostname)"
    echo "started_at=$(date --iso-8601=seconds)"
    echo "job_id=${SLURM_JOB_ID}"
    echo "array_job_id=${SLURM_ARRAY_JOB_ID}"
    echo "array_task_id=${SLURM_ARRAY_TASK_ID}"
    echo "account=${SLURM_JOB_ACCOUNT}"
    echo "partition=${SLURM_JOB_PARTITION}"
    echo "cpus=${SLURM_CPUS_PER_TASK}"
    echo "fpeam_revision=${fpeam_revision}"
    uname -a
    sha256sum \
        "${moves_source}/gov/epa/otaq/moves/master/commandline/MOVESCommandLine.class" \
        "${moves_source}/generators/externalgeneratorlinux64" \
        "${moves_source}/calc/externalcalculatorlinux64" \
        "${moves_source}/NONROAD/NR08a/NONROAD.linux" \
        "${java_image}" \
        "${mariadb_image}"
} > "${metadata}"

if [[ "${SLURM_ARRAY_TASK_ID}" == "0" && "${FPEAM_QUALIFICATION_FAIL_MOVES:-0}" == "1" ]]; then
    echo "controlled_failure=database-intentionally-unavailable" >> "${metadata}"
    set +e
    fpeam_work execute-index \
        "${plan}" "${SLURM_ARRAY_TASK_ID}" --results "${result_root}" "${force_args[@]}"
    status=$?
    set -e
    if [[ "${status}" == "0" ]]; then
        echo "controlled failure unexpectedly succeeded" >&2
        exit 3
    fi
    exit "${status}"
fi

cp -a "${database_base}/data/." "${database_root}/data/"
apptainer exec \
    --bind "${database_root}:/qualification-db" \
    "${mariadb_image}" \
    mariadbd \
    --no-defaults \
    --lower-case-table-names=1 \
    --datadir=/qualification-db/data \
    --socket=/qualification-db/run/mariadb.sock \
    --pid-file=/qualification-db/run/mariadb.pid \
    --tmpdir=/qualification-db/tmp \
    --log-error=/qualification-db/run/mariadb.log \
    --port=43306 \
    --bind-address=127.0.0.1 \
    --skip-networking=0 \
    --local-infile=1 \
    --innodb-use-native-aio=0 &
database_launcher_pid=$!

for _ in $(seq 1 120); do
    if apptainer exec "${mariadb_image}" mariadb-admin \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=moves \
        --password="${FPEAM_MOVES_DB_PASS}" ping >/dev/null 2>&1; then
        break
    fi
    sleep 1
done
apptainer exec "${mariadb_image}" mariadb-admin \
    --protocol=TCP --host=127.0.0.1 --port=43306 --user=moves \
    --password="${FPEAM_MOVES_DB_PASS}" ping

if [[ "${SLURM_ARRAY_TASK_ID}" == "0" ]]; then
    cp -a "${moves_source}/." "${moves_runtime}/"
    mkdir -p \
        "${moves_runtime}/java-home/bin" \
        "${moves_runtime}/sharedwork" \
        "${moves_runtime}/worker" \
        "${moves_runtime}/master"
    export FPEAM_JAVA_IMAGE="${java_image}"
    export FPEAM_MOVES_RUNTIME="${moves_runtime}"
    cat > "${moves_runtime}/java-home/bin/java" <<'JAVA_WRAPPER'
#!/bin/bash
exec apptainer exec \
    --bind "${FPEAM_MOVES_RUNTIME}:${FPEAM_MOVES_RUNTIME}" \
    --pwd "${FPEAM_MOVES_RUNTIME}" \
    "${FPEAM_JAVA_IMAGE}" java "$@"
JAVA_WRAPPER
    chmod 755 "${moves_runtime}/java-home/bin/java"
    export JAVA_HOME="${moves_runtime}/java-home"

    cat > "${moves_runtime}/MOVESConfiguration.txt" <<MOVES_CONFIGURATION
defaultServerName = 127.0.0.1
defaultDatabaseName = movesdb20241112
executionServerName = 127.0.0.1
executionDatabaseName = *
outputServerName = 127.0.0.1
outputDatabaseName = fpeam_kestrel_moves_output
nonroadExePath = NONROAD/NR08a/NONROAD.linux
sharedDistributedFolderPath = ${moves_runtime}/sharedwork
computerIDPath =
masterFolderPath = ${moves_runtime}
saveTODOPath =
mysqlUserName = moves
mysqlPassword = ${MOVES_ENCODED_DB_PASS}
generatorExePath = generators/externalgeneratorlinux64
MOVES_CONFIGURATION
    cat > "${moves_runtime}/WorkerConfiguration.txt" <<WORKER_CONFIGURATION
workFolderPath = ${moves_runtime}/worker
workerDatabaseName = *
computerIDPath =
workerServerName = 127.0.0.1
sharedDistributedFolderPath = ${moves_runtime}/sharedwork
concurrentStatements = 1
nonroadApplicationPath = NONROAD/NR08a/NONROAD.linux
nonroadWorkingFolderPath = NONROAD/NR08a
calculatorApplicationPath = calc/externalcalculatorlinux64
workerDebug = False
mysqlUserName = moves
mysqlPassword = ${MOVES_ENCODED_DB_PASS}
WORKER_CONFIGURATION
else
    cp -a "${moves_source}/NONROAD/NR08a/." "${nonroad_runtime}/"
    chmod 755 "${nonroad_runtime}/NONROAD.linux"
fi

fpeam_work execute-index \
    "${plan}" "${SLURM_ARRAY_TASK_ID}" --results "${result_root}" "${force_args[@]}"
if [[ "${SLURM_ARRAY_TASK_ID}" == "0" ]]; then
    input_evidence=${run_root}/input-evidence/${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}
    mkdir -p "${input_evidence}"
    for path in \
        "${moves_data}/county_inputs" \
        "${moves_data}/national_inputs" \
        "${moves_data}/import_files" \
        "${moves_data}/run_specs"; do
        test -d "${path}"
        cp -a "${path}" "${input_evidence}/"
    done
    find "${input_evidence}" -type f -print0 \
        | sort -z \
        | xargs -0 sha256sum > "${input_evidence}/MANIFEST.sha256"
    rateperdistance_rows=$(apptainer exec "${mariadb_image}" mariadb \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=moves \
        --password="${FPEAM_MOVES_DB_PASS}" --batch --skip-column-names \
        --execute="SELECT COUNT(*) FROM fpeam_kestrel_moves_output.rateperdistance;")
    ratepervehicle_rows=$(apptainer exec "${mariadb_image}" mariadb \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=moves \
        --password="${FPEAM_MOVES_DB_PASS}" --batch --skip-column-names \
        --execute="SELECT COUNT(*) FROM fpeam_kestrel_moves_output.ratepervehicle;")
    {
        echo "rateperdistance_rows=${rateperdistance_rows}"
        echo "ratepervehicle_rows=${ratepervehicle_rows}"
    } >> "${metadata}"
    [[ "${rateperdistance_rows}" == "2543" ]]
    [[ "${ratepervehicle_rows}" == "43" ]]
else
    echo "nonroad_option_files=$(find "${nonroad_data}" -type f -name '*.opt' | wc -l)" \
        >> "${metadata}"
    echo "nonroad_output_files=$(find "${nonroad_data}" -type f -name '*.out' | wc -l)" \
        >> "${metadata}"
fi
echo "finished_at=$(date --iso-8601=seconds)" >> "${metadata}"

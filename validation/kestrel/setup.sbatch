#!/bin/bash
#SBATCH --partition=short
#SBATCH --time=01:30:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --job-name=fpeam-qualification-setup
#SBATCH --output=logs/setup-%j.out
#SBATCH --error=logs/setup-%j.err

set -euo pipefail

qualification_root=${FPEAM_QUALIFICATION_ROOT:?set FPEAM_QUALIFICATION_ROOT to the shared qualification directory}
fpeam_revision=${FPEAM_REVISION:?set FPEAM_REVISION to the archived commit SHA}
moves_revision=${MOVES_REVISION:?set MOVES_REVISION to the tested MOVES commit SHA}
archive=${qualification_root}/archives/fpeam-${fpeam_revision}.tar
source_root=${qualification_root}/software/fpeam-${fpeam_revision}
moves_root=${qualification_root}/software/moves-6305ff0
database_base=${qualification_root}/database/mariadb-10.11.13-movesdb20241112-lctn1
database_stage=${qualification_root}/database/.mariadb-10.11.13-movesdb20241112-lctn1-${SLURM_JOB_ID}
database_root=/tmp/fpeam-db-setup-${SLURM_JOB_ID}
mariadb_image=${qualification_root}/images/mariadb-10.11.13.sif
java_image=${qualification_root}/images/java17.sif
pixi=${FPEAM_PIXI:-pixi}
secret_file=${qualification_root}/secrets/database.env
database_launcher_pid=

cleanup() {
    if [[ -f "${database_root}/run/mariadb.pid" ]]; then
        kill "$(<"${database_root}/run/mariadb.pid")" 2>/dev/null || true
    elif [[ -n "${database_launcher_pid}" ]]; then
        kill "${database_launcher_pid}" 2>/dev/null || true
    fi
    [[ ! -d "${database_root}" ]] || rm -r -- "${database_root}"
    [[ ! -d "${database_stage}" ]] || rm -r -- "${database_stage}"
}
trap cleanup EXIT

module load apptainer/1.3.3
unset LD_PRELOAD
module load wrf/4.5.1-intel
module load go/1.22.0
test -r "${secret_file}"
# shellcheck disable=SC1090
source "${secret_file}"
: "${FPEAM_MOVES_DB_PASS:?database credential is missing}"
: "${FPEAM_NONROAD_DB_PASS:?database credential is missing}"
[[ "${FPEAM_MOVES_DB_PASS}" == "${FPEAM_NONROAD_DB_PASS}" ]]
[[ "${FPEAM_MOVES_DB_PASS}" =~ ^[A-Za-z0-9_.-]+$ ]]

echo "host=$(hostname)"
echo "started_at=$(date --iso-8601=seconds)"

test -f "${archive}"
test -f "${moves_root}/build.xml"

echo "Building MOVES native executables"
go version
(
    cd "${moves_root}/calc"
    go build -trimpath -o externalcalculatorlinux64 externalcalculatorgo.go
)
(
    cd "${moves_root}/generators"
    go build -trimpath -mod=vendor -o externalgeneratorlinux64 externalgenerator.go
)

apptainer exec \
    --bind "${moves_root}:${moves_root}" \
    --pwd "${moves_root}" \
    "${java_image}" \
    bash -lc 'chmod +x ant/bin/ant && ant/bin/ant -f build.xml compileall'
moves_command_class=${moves_root}/gov/epa/otaq/moves/master/commandline/MOVESCommandLine.class
test -f "${moves_command_class}"

if [[ ! -d "${source_root}" ]]; then
    mkdir -p "${source_root}"
    tar -xf "${archive}" -C "${source_root}"
fi
cd "${source_root}"
"${pixi}" install --locked
python_executable=${source_root}/.pixi/envs/default/bin/python
env PYTHONPATH="${source_root}/src" "${python_executable}" \
    validation/kestrel/prepare.py \
    --root "${qualification_root}" \
    --account "${FPEAM_SLURM_ACCOUNT:?set FPEAM_SLURM_ACCOUNT to the allocation used for submission}" \
    --fpeam-revision "${fpeam_revision}" \
    --moves-revision "${moves_revision}"
env PYTHONPATH="${source_root}/src" "${python_executable}" \
    -m FPEAM.work_units validate \
    "${qualification_root}/runs/${fpeam_revision}/work-plan.json"

if [[ -f "${database_base}/READY" ]]; then
    echo "database_base=reused"
else
    test ! -e "${database_base}"
    mkdir -p "${database_root}/data" "${database_root}/run" "${database_root}/tmp"
    apptainer exec \
        --bind "${database_root}:/qualification-db" \
        "${mariadb_image}" \
        mariadb-install-db \
        --no-defaults \
        --lower-case-table-names=1 \
        --datadir=/qualification-db/data \
        --auth-root-authentication-method=normal \
        --skip-test-db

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
            --protocol=TCP --host=127.0.0.1 --port=43306 --user=root ping \
            >/dev/null 2>&1; then
            break
        fi
        sleep 1
    done
    apptainer exec "${mariadb_image}" mariadb-admin \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=root ping

    command -v unzip >/dev/null
    unzip -p \
        "${moves_root}/database/Setup/movesdb20241112.zip" \
        movesdb20241112.sql | \
        apptainer exec "${mariadb_image}" mariadb \
            --protocol=TCP --host=127.0.0.1 --port=43306 --user=root

    apptainer exec "${mariadb_image}" mariadb \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=root \
        --execute="CREATE OR REPLACE USER 'moves'@'localhost' IDENTIFIED BY '${FPEAM_MOVES_DB_PASS}'; CREATE OR REPLACE USER 'moves'@'127.0.0.1' IDENTIFIED BY '${FPEAM_MOVES_DB_PASS}'; CREATE OR REPLACE USER 'moves'@'%' IDENTIFIED BY '${FPEAM_MOVES_DB_PASS}'; GRANT ALL PRIVILEGES ON *.* TO 'moves'@'localhost' WITH GRANT OPTION; GRANT ALL PRIVILEGES ON *.* TO 'moves'@'127.0.0.1' WITH GRANT OPTION; GRANT ALL PRIVILEGES ON *.* TO 'moves'@'%' WITH GRANT OPTION; FLUSH PRIVILEGES;"
    apptainer exec "${mariadb_image}" mariadb \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=moves \
        --password="${FPEAM_MOVES_DB_PASS}" --batch --skip-column-names \
        --execute="SELECT COUNT(*) FROM movesdb20241112.county;"
    apptainer exec "${mariadb_image}" mariadb-admin \
        --protocol=TCP --host=127.0.0.1 --port=43306 --user=root shutdown
    wait "${database_launcher_pid}" || true
    database_launcher_pid=

    mkdir -p "${database_stage}"
    cp -a "${database_root}/data" "${database_stage}/data"
    sha256sum \
        "${moves_root}/database/Setup/movesdb20241112.zip" \
        "${mariadb_image}" > "${database_stage}/source-sha256.txt"
    date --iso-8601=seconds > "${database_stage}/READY"
    mv "${database_stage}" "${database_base}"
fi

sha256sum \
    "${archive}" \
    "${source_root}/pixi.lock" \
    "${moves_command_class}" \
    "${java_image}"
echo "finished_at=$(date --iso-8601=seconds)"

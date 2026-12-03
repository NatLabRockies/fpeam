# SPDX-License-Identifier: LicenseRef-FPEAM
"""Property-based tests for the scheduler-neutral work-unit contract."""

from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from FPEAM.work_units import OutputSpec, WorkPlan, WorkUnit, WorkUnitContractError


_IDENTIFIER_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
_IDENTIFIER_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_identifier = st.builds(
    lambda first, rest: first + rest,
    st.sampled_from(tuple(_IDENTIFIER_START)),
    st.text(alphabet=_IDENTIFIER_ALPHABET, max_size=31),
)
_json_scalar = (
    st.none()
    | st.booleans()
    | st.integers(min_value=-(2**31), max_value=2**31 - 1)
    | st.text(max_size=24)
)
_json_value = st.recursive(
    _json_scalar,
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(st.text(min_size=1, max_size=12), children, max_size=4)
    ),
    max_leaves=12,
)
_metadata = st.dictionaries(st.text(min_size=1, max_size=12), _json_value, max_size=5)


def _unit(unit_id, metadata=None):
    return WorkUnit(
        unit_id=unit_id,
        module="generated",
        command=("python", "-c", "pass"),
        working_directory="staged-run",
        expected_outputs=(OutputSpec(f"results/{unit_id}.csv"),),
        resources=("database:shared", "database:shared"),
        metadata=metadata or {},
    )


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    unit_ids=st.lists(_identifier, min_size=1, max_size=8, unique=True),
    metadata=_metadata,
)
def test_plan_identity_is_order_independent_and_round_trips(tmp_path, unit_ids, metadata):
    units = tuple(_unit(unit_id) for unit_id in unit_ids)
    forward = WorkPlan.create("generated", units, metadata=metadata)
    reverse = WorkPlan.create(
        "generated", reversed(units), metadata=dict(reversed(metadata.items()))
    )
    manifest = tmp_path / "generated-plan.json"

    forward.write(manifest)

    assert forward.plan_id == reverse.plan_id
    assert forward.units == tuple(sorted(units, key=lambda unit: unit.unit_id))
    assert WorkPlan.read(manifest) == forward


@given(unit_id=_identifier, revision=st.text(max_size=24))
def test_unit_digest_changes_when_meaningful_content_changes(unit_id, revision):
    before = _unit(unit_id, metadata={"revision": revision})
    after = _unit(unit_id, metadata={"revision": revision + "x"})

    assert before.digest != after.digest


@given(component=_identifier)
def test_output_contract_rejects_parent_directory_traversal(component):
    try:
        OutputSpec(str(Path("..") / component))
    except WorkUnitContractError:
        pass
    else:
        raise AssertionError("parent-directory output path was accepted")

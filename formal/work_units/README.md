# Work-unit protocol model

This directory contains a bounded TLA+ design model for a future distributed
claim, lease-expiry, retry, fencing, and collection protocol. It is
intentionally not a claim that `src/FPEAM/work_units.py` or a Slurm adapter has
been formally verified.

The checked instance contains three units, two workers, two exclusive resources,
and at most two attempts per unit. Two units share one resource so the model
exercises the exclusion invariant; the third can run concurrently.

Run TLC with an official `tla2tools.jar` release:

```bash
cd formal/work_units
java -cp /path/to/tla2tools.jar tlc2.TLC \
  -config WorkUnitProtocol.cfg WorkUnitProtocol.tla
```

TLC checks type correctness, logical ownership, exclusive-resource scheduling,
current-epoch completion, attempt/epoch consistency, and the collection gate.
The model checks safety only. It does not assert liveness because worker and
scheduler fairness have not yet been selected for the production adapter.

The configuration disables TLC's deadlock warning because collection is an
intentional terminal state. All safety invariants remain enabled.

The model abstracts a failed worker as no longer using its resource. A real
adapter must justify that abstraction by isolating writable resources or
confirming termination before reassignment. Fencing prevents a stale worker
from committing a result, but fencing alone does not prevent it from modifying
an unisolated external database.

The checked configuration was validated with TLC 2.19 on 2026-10-02. TLC
generated 5,365 states, found 1,163 distinct reachable states, exhausted the
state queue, and reported no invariant violation.

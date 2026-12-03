-------------------------- MODULE WorkUnitProtocol --------------------------
EXTENDS Integers, FiniteSets

(***************************************************************************
Design model for a future distributed FPEAM work-unit claim protocol.

This specification is not an implementation model of work_units.py. In
particular, the current Python executor has process-local resource locks but no
distributed claim or lease service. Epoch is a fencing token: a worker may
commit only while it owns the unit at the current epoch.
***************************************************************************)

CONSTANTS UnitA, UnitB, UnitC,
          Worker1, Worker2,
          SharedResource, IsolatedResource,
          NoWorker, MaxAttempts

Units == {UnitA, UnitB, UnitC}
Workers == {Worker1, Worker2}
Resources == {SharedResource, IsolatedResource}
UnitResources ==
    [u \in Units |->
        IF u \in {UnitA, UnitB} THEN {SharedResource} ELSE {IsolatedResource}]

ASSUME /\ Units # {}
       /\ Workers # {}
       /\ NoWorker \notin Workers
       /\ MaxAttempts \in Nat
       /\ MaxAttempts > 0

Statuses == {"planned", "running", "failed", "complete"}

VARIABLES status,
          owner,
          epoch,
          attempt,
          resultEpoch,
          collected

vars == <<status, owner, epoch, attempt, resultEpoch, collected>>

TypeOK ==
    /\ status \in [Units -> Statuses]
    /\ owner \in [Units -> Workers \cup {NoWorker}]
    /\ epoch \in [Units -> 0..MaxAttempts]
    /\ attempt \in [Units -> 0..MaxAttempts]
    /\ resultEpoch \in [Units -> -1..MaxAttempts]
    /\ collected \in BOOLEAN

Init ==
    /\ status = [u \in Units |-> "planned"]
    /\ owner = [u \in Units |-> NoWorker]
    /\ epoch = [u \in Units |-> 0]
    /\ attempt = [u \in Units |-> 0]
    /\ resultEpoch = [u \in Units |-> -1]
    /\ collected = FALSE

Conflicts(u, v) == UnitResources[u] \intersect UnitResources[v] # {}

CanClaim(u) ==
    /\ status[u] \in {"planned", "failed"}
    /\ attempt[u] < MaxAttempts
    /\ \A v \in Units :
          status[v] = "running" => (u = v \/ ~Conflicts(u, v))

Claim(u, w) ==
    /\ ~collected
    /\ CanClaim(u)
    /\ status' = [status EXCEPT ![u] = "running"]
    /\ owner' = [owner EXCEPT ![u] = w]
    /\ epoch' = [epoch EXCEPT ![u] = @ + 1]
    /\ attempt' = [attempt EXCEPT ![u] = @ + 1]
    /\ resultEpoch' = [resultEpoch EXCEPT ![u] = -1]
    /\ UNCHANGED collected

Commit(u, w, token) ==
    /\ ~collected
    /\ status[u] = "running"
    /\ owner[u] = w
    /\ epoch[u] = token
    /\ status' = [status EXCEPT ![u] = "complete"]
    /\ owner' = [owner EXCEPT ![u] = NoWorker]
    /\ resultEpoch' = [resultEpoch EXCEPT ![u] = token]
    /\ UNCHANGED <<epoch, attempt, collected>>

Fail(u, w, token) ==
    /\ ~collected
    /\ status[u] = "running"
    /\ owner[u] = w
    /\ epoch[u] = token
    /\ status' = [status EXCEPT ![u] = "failed"]
    /\ owner' = [owner EXCEPT ![u] = NoWorker]
    /\ resultEpoch' = [resultEpoch EXCEPT ![u] = -1]
    /\ UNCHANGED <<epoch, attempt, collected>>

LeaseExpires(u, token) ==
    /\ ~collected
    /\ status[u] = "running"
    /\ epoch[u] = token
    /\ status' = [status EXCEPT ![u] = "failed"]
    /\ owner' = [owner EXCEPT ![u] = NoWorker]
    /\ resultEpoch' = [resultEpoch EXCEPT ![u] = -1]
    /\ UNCHANGED <<epoch, attempt, collected>>

Force(u) ==
    /\ ~collected
    /\ status[u] = "complete"
    /\ status' = [status EXCEPT ![u] = "planned"]
    /\ resultEpoch' = [resultEpoch EXCEPT ![u] = -1]
    /\ UNCHANGED <<owner, epoch, attempt, collected>>

Collect ==
    /\ ~collected
    /\ \A u \in Units :
          /\ status[u] = "complete"
          /\ resultEpoch[u] = epoch[u]
    /\ collected' = TRUE
    /\ UNCHANGED <<status, owner, epoch, attempt, resultEpoch>>

Next ==
    \/ \E u \in Units, w \in Workers : Claim(u, w)
    \/ \E u \in Units, w \in Workers, token \in 1..MaxAttempts :
          Commit(u, w, token)
    \/ \E u \in Units, w \in Workers, token \in 1..MaxAttempts :
          Fail(u, w, token)
    \/ \E u \in Units, token \in 1..MaxAttempts : LeaseExpires(u, token)
    \/ \E u \in Units : Force(u)
    \/ Collect

Spec == Init /\ [][Next]_vars

OwnersMatchRunning ==
    \A u \in Units : (status[u] = "running") <=> (owner[u] # NoWorker)

ExclusiveResources ==
    \A u, v \in Units :
        (u # v /\ status[u] = "running" /\ status[v] = "running")
            => ~Conflicts(u, v)

CurrentCompletedResult ==
    \A u \in Units :
        status[u] = "complete" => resultEpoch[u] = epoch[u]

AttemptsMatchEpochs ==
    \A u \in Units : attempt[u] = epoch[u]

CollectedOnlyWhenComplete ==
    collected => \A u \in Units :
        /\ status[u] = "complete"
        /\ resultEpoch[u] = epoch[u]

=============================================================================

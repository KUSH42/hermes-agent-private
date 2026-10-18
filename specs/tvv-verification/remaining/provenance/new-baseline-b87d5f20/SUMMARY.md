# TVP-T3 new baseline at b87d5f20

The authorized new experiment reports 16 passed, zero failed, zero errors,
and zero skipped. Attribution is verified for this new experiment only.
Historical baseline provenance remains unverified. Parent TVV-T1 remains
in-progress because this post-repair baseline cannot prove before-fix behavior.

## Identity and procedure

The user selects commit `b87d5f20f8faef813f1ac797de659929bc005fce` for both
runtime and frame harness. The runtime and harness patches are empty.
The [manifest](manifest.json) precedes execution and owns the exact command,
working-directory alias, fixture, matrix, timeout, and source identities.
The [environment manifest](environment.json) records Python, Textual, platform,
198 resolved distributions, module/executable paths, environment settings,
and local editable-source handling. The test process uses the exported
snapshot through its working directory and explicit `PYTHONPATH`. Module
origin checks confirm snapshot imports before execution. No dependency changes.

The [retained frame harness](frame_harness.py) is an unchanged source copy.
The pinned Git commit owns all runtime sources. No branch switch occurs.
A separate exported snapshot keeps existing working-tree changes outside the
experiment. Synthetic HOME and HERMES_HOME directories isolate application data.

## Outcomes and integrity

The [result record](result.json) owns case outcomes, per-case elapsed times,
trace/source paths and hashes, observed paint intervals, and process boundaries.
The [pytest log](pytest.log.gz) reports 16 passed in 14.66 seconds. The full
process takes 14.93 seconds and exits with status 0. The
[JUnit report](junit.xml.gz) records all 16 parameterized cases without skips.
The matrix covers turns, overflow, paging, and delays at 80×24 and 160×48,
with effects disabled and enabled. All 16 traces and 16 source snapshots are
retained as byte-preserving gzip files. The traces contain 1,190 frame records.

The [before hashes](source-hashes-before.json) and
[after hashes](source-hashes-after.json) match for all 3,387 exported source
and configuration files. The environment manifest hash is unchanged.
Each case has a contiguous frame sequence. Pytest records successful completion
separately; the trace format has no explicit completion sentinel. A passing
matrix does not certify every parent painted-frame acceptance criterion.

[Final validation](validation.json) records artifact, document, publication,
and task-state checks. All checks pass after the XML publication correction.

## Publication and limits

Traces and source snapshots contain synthetic content and retain their bytes.
Published log and JUnit paths use manifest aliases. JUnit also replaces the
host name. Original uncompressed traces and XML remain in the temporary
experiment workspace; published gzip copies preserve trace bytes. Initial XML
string redaction failed parsing because aliases contain angle brackets.
Redacting XML values and serializing the tree resolves publication validation.
No runtime test rerun occurs.

Historical artifacts, dispositions, and the two original timeouts remain
unchanged. This new experiment closes the TVP-AC3 evidence procedure; it does
not waive the parent before-fix criterion. The full default suite is skipped
because no runtime or test source changes. This run uses the bounded headless
matrix; terminal checks and other child diagnoses remain unverified.

No deployment or durable application-data change occurs. Recovery removes only
this experiment's evidence and tracking changes; original evidence stays intact.
Skill and memory updates are skipped because the spec already owns the manifest
and isolation rules, and no new runtime API or reusable project rule changes.

# Shared task register (opt-in)

Use this when multiple agents work concurrently on one project. The authoritative register lives on the adopting project's dedicated `project-keeper-state` Git branch, not in this public policy repository. Existing plans and logs remain authoritative for scope and acceptance. Reconcile existing ownership and blocked jobs before enabling this register; never create a second independent dispatcher.

Python 3.9+ and Git are required. No service, package installation or extra credentials are needed. Use the same explicit remote URL (or equivalent SSH aliases) on each node. Only trusted writers may access the state branch; this is cooperative coordination, not an authorization or sandbox boundary. Never force-push, delete or manually rewrite the state branch. Configure branch protection against force pushes/deletion where possible.

From the Project Keeper checkout, use:

```sh
python3 scripts/task_register.py --remote git@example.org:team/project.git init
python3 scripts/task_register.py --remote git@example.org:team/project.git add P1 --title "Simulator" --scope simulator
python3 scripts/task_register.py --remote git@example.org:team/project.git claim P1 --owner worker-a --branch work/simulator
```

Only the operator initializes and seeds tasks. Assign the same conflict scope to tasks that may touch overlapping files or resources; do not assume different scopes are automatically safe. Check dependencies and permission in the project plan before claiming. Each process must use a distinct owner identifier. Store the returned reservation token and use it with --owner and --token for start, heartbeat, submit, block, finish and release. A claim is permission to begin only after a confirmed push/readback AND existing project policy allows work.

Use start before implementation; heartbeat periodically; submit with --evidence identifying PR, exact revision and tests. Block with --evidence identifying the blocker. Review retains the reservation. An independent authorized reviewer may finish with --confirm and --evidence after verification, using the reservation identity. Release requires --confirm and evidence of stopped work, preserved changes and reconciled ownership. No automatic expiry or retry. A failed or ambiguous operation requires list/readback and reconciliation before further work. Never treat a missing heartbeat as proof of termination.

The CLI uses temporary Git repositories and ordinary fast-forward pushes; concurrent updates from the same parent cannot both succeed. It does not modify the caller's checkout. Status and history are readable with list. Tokens are coordination identifiers visible to trusted repository readers, not credentials. The tool does not enforce human approval, independently verify test evidence or prevent agents from bypassing the protocol; project instructions and access controls must do that.

Pilot status: local Git regression tests passed; live adoption is not yet verified. Register contents and history inherit the visibility of the adopting repository. Never place secrets or private operational data in a public repository, including its state branch. Do not migrate active projects until existing claims have been reconciled, tests pass, and all participating agents agree on one authoritative register.

## Upgrade an existing register

Pause register writes and compare `list` with active workers. Update every writer and dispatcher together before using the new commands. Older clients can mistakenly claim a scope held by `changes_requested`. Keep the same remote, branch, schema 1 file, owner IDs and tokens. Do not initialize again, release active tasks or rewrite history. Compare `list` again before resuming. Keep the updated clients while new states are in use.

Add the following guidance to local agent instructions when adopting this workflow.

- Keep the reservation through review and corrections. Only the assigned worker implements changes. Only an authorized independent reviewer records a decision using the current reservation and their own reviewer ID.
- Use a unique immutable revision ID for each submission. Check the revision against the actual work before deciding. Record actionable feedback and test evidence. On any failure, stop and reconcile with `list`.
- Before transfer, stop the outgoing worker, preserve its work, agree on the receiving worker and branch, and record the recovery point. The recipient checks the confirmed owner, branch, status and fresh token before continuing.

## Review and correct

Example in a POSIX shell with REMOTE and TOKEN set to the project URL and confirmed reservation token. Replace r1 and r2 with actual commit IDs. Start from in_progress.

```sh
register() { python3 scripts/task_register.py --remote "$REMOTE" "$@"; }
register submit P1 --owner worker-a --token "$TOKEN" --revision r1 --evidence "PR 12, unit tests passed"
register request-changes P1 --owner worker-a --token "$TOKEN" --revision r1 --reviewer peer --feedback "Cover the empty input case"
register start P1 --owner worker-a --token "$TOKEN"
register submit P1 --owner worker-a --token "$TOKEN" --revision r2 --evidence "PR 12, empty input test passed"
register finish P1 --owner worker-a --token "$TOKEN" --revision r2 --reviewer peer --confirm --evidence "Verified fix and suite"
```

Only review accepts request-changes. The resulting changes_requested state holds the scope and accepts heartbeat, start, block, handoff or confirmed release. Repeat start and submit as needed. History links submissions and decisions by revision, with UTC time, owner and branch. Decisions include reviewer and feedback (approval defaults to evidence).

Legacy submit without --revision generates a register ID visible in list. Use that ID for review and check the source revision in evidence. For an older open review with no ID, supply the verified source revision at decision time. Legacy finish without a structured submission or subsequent transfer still accepts confirmation and evidence alone, leaving reviewer unknown and generating an ID if needed. Historical entries remain unchanged.

After any handoff during review, --reviewer is mandatory even for legacy submissions. The reviewer must differ from both the owner recorded at submission and the current reservation owner. Further transfers do not reset this check.

## Transfer an active reservation

```sh
register handoff P1 --owner worker-a --token "$TOKEN" --new-owner worker-b --branch work/simulator --confirm --evidence "Worker stopped, r2 pushed, review pending"
```

Handoff preserves status (including blocked), scope, open revision and history. It records both owners and branches and replaces the token in one update. Use the returned task.token for the new owner. The old token immediately stops working. Handoff does not push code, restart blocked work or grant review approval.

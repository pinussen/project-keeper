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

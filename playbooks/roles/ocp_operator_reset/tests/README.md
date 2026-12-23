# ocp_operator_reset unit tests

- `candidates/` - task-level: runs the pure resolution task files directly
  with the flattened `k8s_info` results pre-set by each fixture, then
  asserts the candidate/skip collections. No cluster access. Covers the
  happy path, failed upgrades (distinct installedCSV/currentCSV),
  independent copied/reference protection, catalog-ownership fallback,
  orphaned partial state, duplicate ambiguity, plan ownerReferences
  (internal Subscription-owned vs external), legacy `status.installplan`
  plan references and the default namespace.
  Run: `./candidates/run_tests.py`
- `validation/` - full-role via `include_role`, only for fixtures that
  abort in `tasks/main.yml`'s upfront validation before any live call
  (invalid mode, empty operator list). No happy path fixture exists: a
  valid input reaches the live Subscription query. Run:
  `./validation/run_tests.py`

The playbook-level gating and the role's deletion tasks are pinned down
statically by `tests/test_ocp_operator_reset_contract.py` at the repo root;
everything else that needs a cluster is not covered here.

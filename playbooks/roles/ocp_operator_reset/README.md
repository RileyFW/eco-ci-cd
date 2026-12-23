# ocp_operator_reset

OLM-only reset for **explicitly selected** operators, included by
`playbooks/deploy-ocp-operators.yml` reset modes. It deletes the operator's
OLM bookkeeping so a subsequent install starts clean, while preserving all
user data and shared cluster plumbing.

| Variable | Meaning |
|----------|---------|
| `ocp_operator_reset_mode` | `preview` (read-only: resolve and print candidates, delete nothing) or `reinstall` (resolve, then delete). The playbook owns mode validation and the `off` default. |
| `ocp_operator_reset_operators` | The Jenkins-filtered operator list: `name` (OLM package), optional `nsname` and `subscription_name`, same shape as the `operators` list passed to `ocp_operator_deployment`. |
| `ocp_operator_reset_default_namespace` | Namespace used when an entry has no `nsname` (default `openshift-operators`). |
| `ocp_operator_reset_wait_timeout` | Seconds to wait per object deletion (default 600). |

Cluster access goes through `kubernetes.core.k8s_info`/`k8s` on the same
kubeconfig as the rest of the play (`K8S_AUTH_KUBECONFIG`).

## What gets deleted (reinstall mode)

Per selected operator, in this order:

1. **Subscription** matched by `spec.name` (the package) **and** namespace.
2. **InstallPlans** in that namespace unambiguously owned by the reset
   (see below).
3. **ClusterServiceVersions** resolved from the subscription's
   `status.installedCSV` **and** `status.currentCSV` when distinct (so a
   failed upgrade resets both the running and the broken CSV), or, when
   the subscription reports neither (or no subscription exists - orphaned
   partial state), from the package's PackageManifest channel `currentCSV`
   names matched against CSVs present in the namespace (unique match only).
   Each CSV name is vetted independently.

Deletions carry a `delete_options.preconditions.uid` precondition captured
during resolution (a replaced object aborts the play) and `wait` for
completion. After the Subscription deletions, CSV references are re-checked
so a Subscription created mid-run cannot lose its CSV.

## Fail-closed safety rules

- **Subscription matching is package-scoped**: `spec.name` is authoritative,
  so a same-named subscription for a different package is never touched.
  A unique package+namespace match is used even when its `metadata.name`
  differs from the entry's `subscription_name`/`name` (logged as a note);
  several matching subscriptions skip the whole operator.
- **Copied CSVs are never deleted**: `status.phase: Copied` or an
  `olm.copiedFrom` marker (label or annotation). Deleting the source CSV
  lets OLM garbage-collect the copies.
- **A CSV referenced (via `installedCSV` or `currentCSV`) by any other
  subscription in the same namespace is never deleted.** References from
  other namespaces point at different, namespaced CSV objects.
- **InstallPlan ownerReferences are internal only when every entry is
  Subscription-typed (`operators.coreos.com/v1alpha1`) and its name and uid
  exactly match one of the selected Subscription deletion candidates in the
  namespace**; plans with a non-candidate Subscription owner, a mismatched
  name/uid pair, a foreign kind, or missing identifiers are preserved. CSVs
  with any ownerReferences are preserved (OLM sets none on CSVs).
- **An InstallPlan is deleted only when every CSV in its
  `spec.clusterServiceVersionNames` is a CSV deletion candidate for that
  namespace** (multi-operator dependency plans are deleted when fully
  owned) **and no subscription outside the reset references it** (via
  `status.installPlanRef` or the legacy `status.installplan` reference).
  Plans without `clusterServiceVersionNames` are skipped.
- **Subscription deletion uses `propagationPolicy: Orphan`** so cluster GC
  cannot cascade-delete plans this reset deliberately preserved; plans in
  the reset scope are deleted explicitly with UID preconditions instead.
- **Nothing else is ever deleted**: no CRs, no CRDs, no Namespaces, no
  OperatorGroups, no CatalogSources, no registry/mirror configuration,
  regardless of input.
- Every skipped/ambiguous match is logged in the `skipped` section of the
  candidates report; `preview` prints exactly what `reinstall` would act on.

## Limitations

- Reset is scoped to the namespaces declared by the selection; a
  subscription or CSV in a different namespace is not found and not touched.
- Orphan/catalog-fallback CSV discovery needs a working catalog
  (PackageManifest); otherwise nothing is deleted for that operator and
  the state is logged.
- Superseded CSVs the subscription no longer references are not deleted.
- A CSV referenced by another *selected* operator's subscription is skipped
  (two packages resolving to one CSV) to stay fail-closed.

## Tests

`tests/candidates/` runs the pure resolution logic
(`tasks/resolve_reset_candidates.yml`, `tasks/resolve_reset_csv.yml`,
`tasks/resolve_reset_plans.yml`) against fixtures shaped like `k8s_info`
results - no cluster access. `tests/validation/` runs the whole role for
inputs that abort in upfront validation. See `tests/README.md`.

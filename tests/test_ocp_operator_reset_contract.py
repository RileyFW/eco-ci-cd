#!/usr/bin/env python3
"""Static guardrail tests for the operator reset modes of
playbooks/deploy-ocp-operators.yml and the scoping of the
ocp_operator_reset role. Playbook-level gating and the role's deletion
tasks cannot be exercised without a live cluster, so their safety
properties are pinned down statically here; everything else is covered by
the role's fixture suites."""

from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYBOOK = ROOT / "playbooks" / "deploy-ocp-operators.yml"
ROLE_TASKS = ROOT / "playbooks" / "roles" / "ocp_operator_reset" / "tasks"

ALLOWED_KINDS = {"Subscription", "InstallPlan", "ClusterServiceVersion", "PackageManifest"}


def load_play_tasks():
    play = yaml.safe_load(PLAYBOOK.read_text(encoding="utf-8"))[0]
    return [(task.get("name"), task) for task in play["tasks"]]


class PlaybookResetContract(unittest.TestCase):
    def test_invalid_reset_modes_fail_before_any_writes(self):
        """Mode validation must be the first task, so an invalid mode or a
        reset mode combined with mirror_only aborts before pip, version
        resolution or mirroring write anything."""
        first_name, first = load_play_tasks()[0]
        self.assertEqual(first_name, "Validate operator reset mode")
        that = " ".join(first["ansible.builtin.assert"]["that"])
        self.assertIn("ocp_operator_reset_mode in ['off', 'preview', 'reinstall']", that)
        self.assertIn("mirror_only", that)


class RoleScopeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.task_files = {
            path.name: yaml.safe_load(path.read_text(encoding="utf-8"))
            for path in sorted(ROLE_TASKS.glob("*.yml"))
        }

    def test_role_only_touches_olm_objects(self):
        """The role may only query/delete Subscriptions, InstallPlans,
        CSVs (and read PackageManifests) - never CRs, CRDs, namespaces,
        OperatorGroups or CatalogSources."""
        for filename, tasks in self.task_files.items():
            for task in tasks:
                for module in ("kubernetes.core.k8s", "kubernetes.core.k8s_info"):
                    if module in task:
                        kind = task[module].get("kind")
                        self.assertIn(kind, ALLOWED_KINDS,
                                      f"{filename}: unexpected kind {kind!r}")

    def test_deletions_are_uid_preconditioned_and_reinstall_gated(self):
        """Every state-changing k8s call must be gated to reinstall mode,
        carry a UID precondition (a replaced object aborts the play instead
        of deleting the wrong thing) and wait for deletion. The Subscription
        delete must orphan dependents so cluster GC cannot cascade-delete
        plans the reset deliberately preserved."""
        main = self.task_files["main.yml"]
        delete_tasks = [
            task for task in main
            if "kubernetes.core.k8s" in task
            and task["kubernetes.core.k8s"].get("state") == "absent"
        ]
        self.assertEqual(len(delete_tasks), 3, "expected exactly three deletion tasks")
        for task in main:
            if "kubernetes.core.k8s" in task:
                self.assertIn("'reinstall'", " ".join(task.get("when", []) if isinstance(task.get("when"), list) else [task.get("when", "")]),
                              f"{task['name']}: not gated to reinstall")
        for task in delete_tasks:
            params = task["kubernetes.core.k8s"]
            self.assertEqual(params["delete_options"]["preconditions"]["uid"], "{{ item.uid }}",
                             f"{task['name']}: missing UID precondition")
            self.assertIs(params["wait"], True, f"{task['name']}: missing wait")
        sub_delete = [t for t in delete_tasks
                      if t["kubernetes.core.k8s"]["kind"] == "Subscription"]
        self.assertEqual(len(sub_delete), 1, "expected exactly one Subscription delete task")
        self.assertEqual(sub_delete[0]["kubernetes.core.k8s"]["delete_options"]["propagationPolicy"],
                         "Orphan", "Subscription delete must orphan dependents")


if __name__ == "__main__":
    unittest.main()

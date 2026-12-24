"""Offline tests for the Pages repository transfer."""
import unittest
from unittest.mock import Mock

from reconnect_pages import reconnect


class TransferTests(unittest.TestCase):
    """Only the original Pancake Git connection may be disconnected."""

    def setUp(self):
        self.source = {"type": "github", "config": {
            "owner": "bureauofmissingtools", "repo_name": "pancake",
            "production_branch": "pancake-web-release",
            "production_deployments_enabled": True, "preview_deployment_setting": "none",
        }}
        self.old = {"type": "github", "config": dict(self.source["config"], owner="tasercake")}

    def test_transfer_and_recovery(self):
        for current in (self.old, None):
            api = Mock(side_effect=[{"source": current}, *([None] if current else []), {"source": self.source}])
            reconnect(api, self.source)
            self.assertEqual([call.args[0] for call in api.call_args_list],
                             ["GET", "DELETE", "POST"] if current else ["GET", "POST"])
            self.assertEqual(api.call_args.args[2]["config"]["owner_id"], "371013224")
            self.assertEqual(api.call_args.args[2]["config"]["repo_id"], "1469989706")

    def test_already_connected(self):
        api = Mock(return_value={"source": self.source})
        reconnect(api, self.source)
        api.assert_called_once_with("GET", "")

    def test_unexpected_repository_and_failed_connection(self):
        for key, value in (("repo_name", "other"), ("owner", "someone"), ("production_branch", "main")):
            changed = dict(self.old, config=dict(self.old["config"], **{key: value}))
            api = Mock(return_value={"source": changed})
            with self.assertRaises(ValueError):
                reconnect(api, self.source)
            api.assert_called_once_with("GET", "")
        with self.assertRaises(ValueError):
            reconnect(Mock(side_effect=[{"source": None}, {"source": self.old}]), self.source)

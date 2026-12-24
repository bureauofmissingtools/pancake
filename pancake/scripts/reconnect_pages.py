"""Reconnect the transferred Pancake repository using the reviewed Pages plan."""
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(method, path, body=None):
    """Return only the API result. Never log project settings or credentials."""
    account = os.environ["TF_VAR_account_id"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/pages/projects/pancake{path}"
    headers = {"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"],
               "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body else None
    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=60) as response:
            payload = json.load(response)
    except HTTPError as error:
        payload = json.load(error)
    if not payload.get("success"):
        codes = [item["code"] for item in payload.get("errors", [])]
        raise RuntimeError(f"Pages {method} {path} failed with codes {codes}")
    return payload.get("result")


def reconnect(api, planned):
    """Disconnect only the old Git source and allow resuming after an interrupted transfer."""
    config = planned["config"]
    if planned["type"] != "github" or config["owner"] != "bureauofmissingtools" or (
        config["repo_name"] != "pancake" or config["production_branch"] != "pancake-web-release"
        or not config["production_deployments_enabled"] or config["preview_deployment_setting"] != "none"
    ):
        raise ValueError("Unexpected planned Pages source")
    current = api("GET", "").get("source")
    if current:
        old = current["config"]
        if (current["type"] != "github" or old["repo_name"] != "pancake"
                or old["production_branch"] != config["production_branch"]
                or old["owner"] not in ("tasercake", config["owner"])):
            raise ValueError("Unexpected live Pages source")
        if old["owner"] == config["owner"]:
            return
        api("DELETE", "/source")
    source = {"type": "github", "config": {
        "owner": config["owner"], "owner_id": "371013224",
        "repo_name": config["repo_name"], "repo_id": "1469989706",
        "production_branch": config["production_branch"], "deployments_enabled": True,
        "production_deployments_enabled": True, "preview_deployment_setting": "none",
        "preview_branch_includes": [], "preview_branch_excludes": [],
        "path_includes": ["*"], "path_excludes": [], "pr_comments_enabled": False,
    }}
    connected = api("POST", "/source", source)["source"]
    if connected["type"] != "github" or any(
        connected["config"].get(key) != config[key]
        for key in ("repo_name", "owner", "production_branch", "production_deployments_enabled",
                    "preview_deployment_setting")
    ):
        raise ValueError("Pages did not confirm the expected Git source")


if __name__ == "__main__":
    reconnect(request, json.load(sys.stdin))

mock_provider "cloudflare" {}

variables {
  account_id = "fedcba9876543210fedcba9876543210"
  zone_id    = "0123456789abcdef0123456789abcdef"
}

run "deploy_stable_browser_branch" {
  command = plan
  plan_options {
    # Mock providers cannot import the Pages project. Plan the browser cache
    # and assert the source object passed to Pages without invoking its import.
    target = [cloudflare_ruleset.cache]
  }

  assert {
    condition = (
      local.browser_source.type == "github" &&
      local.browser_source.config.owner == "bureauofmissingtools" &&
      local.browser_source.config.repo_name == "pancake" &&
      local.browser_source.config.production_branch == "pancake-web-release" &&
      local.browser_source.config.production_deployments_enabled &&
      local.browser_source.config.preview_deployment_setting == "none"
    )
    error_message = "Deploy the stable browser branch from bureauofmissingtools/pancake and keep previews disabled."
  }
}

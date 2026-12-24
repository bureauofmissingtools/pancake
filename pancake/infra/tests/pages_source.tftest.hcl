mock_provider "cloudflare" {}

variables {
  account_id = "fedcba9876543210fedcba9876543210"
  zone_id    = "0123456789abcdef0123456789abcdef"
}

run "deploy_stable_browser_branch" {
  command = plan
  plan_options {
    target = [cloudflare_pages_project.browser]
  }

  assert {
    condition = (
      cloudflare_pages_project.browser.source.type == "github" &&
      cloudflare_pages_project.browser.source.config.owner == "bureauofmissingtools" &&
      cloudflare_pages_project.browser.source.config.repo_name == "pancake" &&
      cloudflare_pages_project.browser.source.config.production_branch == "pancake-web-release" &&
      cloudflare_pages_project.browser.source.config.production_deployments_enabled &&
      cloudflare_pages_project.browser.source.config.preview_deployment_setting == "none"
    )
    error_message = "Deploy the stable browser branch from bureauofmissingtools/pancake and keep previews disabled."
  }
}

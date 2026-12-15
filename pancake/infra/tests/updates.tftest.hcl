mock_provider "cloudflare" {}

variables {
  account_id = "fedcba9876543210fedcba9876543210"
  zone_id    = "0123456789abcdef0123456789abcdef"
}

run "serve_signed_packages" {
  command = plan
  plan_options {
    target = [cloudflare_r2_custom_domain.updates]
  }

  assert {
    condition = (
      cloudflare_r2_custom_domain.updates.domain == "apt.pancake.penukonda.me" &&
      cloudflare_r2_custom_domain.updates.enabled &&
      cloudflare_r2_custom_domain.updates.min_tls == "1.2" &&
      cloudflare_r2_custom_domain.updates.bucket_name == "pancake-native-updates"
    )
    error_message = "Serve authenticated release metadata and APT packages over HTTPS."
  }
}

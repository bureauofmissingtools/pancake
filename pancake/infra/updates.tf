resource "cloudflare_r2_bucket" "updates" {
  account_id    = var.account_id
  name          = "pancake-native-updates"
  storage_class = "Standard"
}

resource "cloudflare_r2_custom_domain" "updates" {
  account_id  = var.account_id
  bucket_name = cloudflare_r2_bucket.updates.name
  zone_id     = var.zone_id
  domain      = "apt.pancake.penukonda.me"
  enabled     = true
  min_tls     = "1.2"
}

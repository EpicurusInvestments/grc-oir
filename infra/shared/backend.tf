terraform {
  backend "s3" {
    bucket       = "grc-oir-terraform-state"
    key          = "shared/terraform.tfstate"
    region       = "us-west-2"
    encrypt      = true
    use_lockfile = true
  }
}

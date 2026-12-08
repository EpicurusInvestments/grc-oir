terraform {
  backend "s3" {
    bucket       = "grc-oir-terraform-state" # ajusta si usaste sufijo -272379234020
    key          = "test/terraform.tfstate"
    region       = "us-west-2"
    encrypt      = true
    use_lockfile = true # bloqueo nativo de S3 (Terraform >= 1.10), sin DynamoDB
  }
}

provider "aws" {
  region = "us-west-2"

  default_tags {
    tags = {
      Project     = "grc-oir"
      Environment = "shared"
      ManagedBy   = "terraform"
    }
  }
}

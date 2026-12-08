# Provider principal de la región de trabajo.
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "grc-oir"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# Provider aliased SOLO para el certificado de CloudFront (debe vivir en us-east-1).
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project     = "grc-oir"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

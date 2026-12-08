variable "github_role_name" {
  description = "Nombre del rol OIDC de GitHub Actions a ampliar."
  type        = string
  default     = "grc-oir-github-actions-role"
}

variable "environments" {
  description = "Entornos a habilitar en el pipeline (PassRole, S3 frontend). PROD se agrega cuando toque."
  type        = list(string)
  default     = ["test"]
}

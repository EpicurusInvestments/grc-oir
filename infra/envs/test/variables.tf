variable "aws_region" { type = string }
variable "environment" { type = string }
variable "vpc_cidr" { type = string }
variable "azs" { type = list(string) }
variable "domain_app" { type = string }
variable "domain_api" { type = string }
variable "rds_instance_class" { type = string }
variable "rds_allocated_storage" { type = number }
variable "rds_engine_version" { type = string }

variable "rds_master_username" { type = string }
variable "rds_master_password" {
  type      = string
  sensitive = true
  default   = "" # pasar vía TF_VAR_rds_master_password en el primer apply
}

variable "backend_desired_count" { type = number }
variable "backend_cpu" { type = number }
variable "backend_memory" { type = number }
variable "backend_image_tag" {
  type    = string
  default = "latest"
}
variable "force_https_redirect" { type = bool }
variable "admin_ssh_cidrs" { type = list(string) }
variable "bastion_public_key" { type = string }

# Recursos compartidos (se referencian, no se crean aquí)
variable "ecr_repository_url" { type = string }
variable "option_group_name" { type = string }
variable "backup_restore_role_name" { type = string }

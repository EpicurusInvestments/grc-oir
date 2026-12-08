# Raíz del entorno TEST: instancia el módulo reutilizable.
module "environment" {
  source = "../../modules/environment"

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  environment           = var.environment
  aws_region            = var.aws_region
  vpc_cidr              = var.vpc_cidr
  azs                   = var.azs
  domain_app            = var.domain_app
  domain_api            = var.domain_api
  rds_instance_class    = var.rds_instance_class
  rds_allocated_storage = var.rds_allocated_storage
  rds_engine_version    = var.rds_engine_version
  rds_master_username   = var.rds_master_username
  rds_master_password   = var.rds_master_password
  backend_desired_count = var.backend_desired_count
  backend_cpu           = var.backend_cpu
  backend_memory        = var.backend_memory
  backend_image_tag     = var.backend_image_tag
  force_https_redirect  = var.force_https_redirect
  admin_ssh_cidrs       = var.admin_ssh_cidrs
  bastion_public_key    = var.bastion_public_key

  ecr_repository_url       = var.ecr_repository_url
  option_group_name        = var.option_group_name
  backup_restore_role_name = var.backup_restore_role_name
}

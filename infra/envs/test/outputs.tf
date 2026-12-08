output "vpc_id" { value = module.environment.vpc_id }
output "public_subnet_ids" { value = module.environment.public_subnet_ids }
output "private_subnet_ids" { value = module.environment.private_subnet_ids }
output "alb_sg_id" { value = module.environment.alb_sg_id }
output "backend_sg_id" { value = module.environment.backend_sg_id }
output "rds_sg_id" { value = module.environment.rds_sg_id }
output "bastion_sg_id" { value = module.environment.bastion_sg_id }

output "rds_endpoint" { value = module.environment.rds_endpoint }
output "rds_port" { value = module.environment.rds_port }
output "rds_identifier" { value = module.environment.rds_identifier }
output "db_subnet_group_name" { value = module.environment.db_subnet_group_name }

output "db_secret_arn" { value = module.environment.db_secret_arn }
output "jwt_secret_arn" { value = module.environment.jwt_secret_arn }
output "backend_log_group" { value = module.environment.backend_log_group }

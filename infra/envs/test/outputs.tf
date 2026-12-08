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

output "alb_dns_name" { value = module.environment.alb_dns_name }
output "target_group_arn" { value = module.environment.target_group_arn }
output "acm_api_cert_arn" { value = module.environment.acm_api_cert_arn }
output "acm_api_validation_records" { value = module.environment.acm_api_validation_records }

output "ecs_cluster_name" { value = module.environment.ecs_cluster_name }
output "ecs_service_name" { value = module.environment.ecs_service_name }
output "backend_task_family" { value = module.environment.backend_task_family }
output "ecs_execution_role_arn" { value = module.environment.ecs_execution_role_arn }
output "ecs_task_role_arn" { value = module.environment.ecs_task_role_arn }

output "frontend_bucket" { value = module.environment.frontend_bucket }
output "adjuntos_bucket" { value = module.environment.adjuntos_bucket }
output "cloudfront_domain_name" { value = module.environment.cloudfront_domain_name }
output "cloudfront_distribution_id" { value = module.environment.cloudfront_distribution_id }
output "acm_frontend_cert_arn" { value = module.environment.acm_frontend_cert_arn }
output "acm_frontend_validation_records" { value = module.environment.acm_frontend_validation_records }

output "bastion_public_ip" { value = module.environment.bastion_public_ip }
output "bastion_instance_id" { value = module.environment.bastion_instance_id }
output "bastion_key_name" { value = module.environment.bastion_key_name }

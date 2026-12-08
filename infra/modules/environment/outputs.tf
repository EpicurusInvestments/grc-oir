# ---- Red ----
output "vpc_id" { value = aws_vpc.this.id }
output "public_subnet_ids" { value = aws_subnet.public[*].id }
output "private_subnet_ids" { value = aws_subnet.private[*].id }
output "nat_gateway_id" { value = aws_nat_gateway.this.id }

# ---- Security Groups ----
output "alb_sg_id" { value = aws_security_group.alb.id }
output "backend_sg_id" { value = aws_security_group.backend.id }
output "rds_sg_id" { value = aws_security_group.rds.id }
output "bastion_sg_id" { value = aws_security_group.bastion.id }

# ---- Datos (RDS) ----
output "rds_endpoint" {
  description = "Host/endpoint de la RDS (para DB_HOST del secreto)."
  value       = aws_db_instance.this.address
}
output "rds_port" { value = aws_db_instance.this.port }
output "rds_identifier" { value = aws_db_instance.this.identifier }
output "db_subnet_group_name" { value = aws_db_subnet_group.this.name }

# ---- Secretos y logs ----
output "db_secret_arn" { value = aws_secretsmanager_secret.db.arn }
output "jwt_secret_arn" { value = aws_secretsmanager_secret.jwt.arn }
output "backend_log_group" { value = aws_cloudwatch_log_group.backend.name }

# ---- ALB ----
output "alb_dns_name" {
  description = "DNS del ALB. Crea en GoDaddy un CNAME api-<env>-grcoir -> este valor."
  value       = aws_lb.this.dns_name
}
output "alb_arn" { value = aws_lb.this.arn }
output "target_group_arn" { value = aws_lb_target_group.backend.arn }
output "acm_api_cert_arn" { value = aws_acm_certificate.api.arn }
output "acm_api_validation_records" {
  description = "CNAME de validación del certificado de la API — agrégalos en GoDaddy."
  value = [
    for o in aws_acm_certificate.api.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}

# ---- Cómputo (ECS) ----
output "ecs_cluster_name" { value = aws_ecs_cluster.this.name }
output "ecs_service_name" { value = aws_ecs_service.backend.name }
output "backend_task_family" { value = aws_ecs_task_definition.backend.family }
output "ecs_execution_role_arn" { value = aws_iam_role.ecs_execution.arn }
output "ecs_task_role_arn" { value = aws_iam_role.ecs_task.arn }

# ---- Frontend (S3 + CloudFront) ----
output "frontend_bucket" { value = aws_s3_bucket.frontend.bucket }
output "adjuntos_bucket" { value = aws_s3_bucket.adjuntos.bucket }
output "cloudfront_domain_name" {
  description = "Dominio de CloudFront. Crea en GoDaddy un CNAME <env>-grcoir -> este valor."
  value       = aws_cloudfront_distribution.frontend.domain_name
}
output "cloudfront_distribution_id" {
  description = "ID de la distribución (para invalidaciones del pipeline)."
  value       = aws_cloudfront_distribution.frontend.id
}
output "acm_frontend_cert_arn" { value = aws_acm_certificate.frontend.arn }
output "acm_frontend_validation_records" {
  description = "CNAME de validación del certificado de CloudFront (us-east-1) — agrégalos en GoDaddy."
  value = [
    for o in aws_acm_certificate.frontend.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}

# ---- Bastión ----
output "bastion_public_ip" {
  description = "IP pública del bastión (cambia al detener/encender si no se usa EIP)."
  value       = aws_instance.bastion.public_ip
}
output "bastion_instance_id" { value = aws_instance.bastion.id }
output "bastion_key_name" { value = aws_key_pair.bastion.key_name }

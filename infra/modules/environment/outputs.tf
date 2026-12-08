# ---- Red ----
output "vpc_id" {
  description = "ID de la VPC del entorno."
  value       = aws_vpc.this.id
}

output "public_subnet_ids" {
  description = "IDs de las 2 subredes públicas."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "IDs de las 2 subredes privadas."
  value       = aws_subnet.private[*].id
}

output "nat_gateway_id" {
  description = "ID del NAT Gateway."
  value       = aws_nat_gateway.this.id
}

# ---- Security Groups ----
output "alb_sg_id" {
  value = aws_security_group.alb.id
}

output "backend_sg_id" {
  value = aws_security_group.backend.id
}

output "rds_sg_id" {
  value = aws_security_group.rds.id
}

output "bastion_sg_id" {
  value = aws_security_group.bastion.id
}

# ---- Datos (RDS) ----
output "rds_endpoint" {
  description = "Host/endpoint de la RDS (para DB_HOST del secreto)."
  value       = aws_db_instance.this.address
}

output "rds_port" {
  value = aws_db_instance.this.port
}

output "rds_identifier" {
  value = aws_db_instance.this.identifier
}

output "db_subnet_group_name" {
  value = aws_db_subnet_group.this.name
}

# ---- Secretos y logs ----
output "db_secret_arn" {
  value = aws_secretsmanager_secret.db.arn
}

output "jwt_secret_arn" {
  value = aws_secretsmanager_secret.jwt.arn
}

output "backend_log_group" {
  value = aws_cloudwatch_log_group.backend.name
}

# ---- ALB ----
output "alb_dns_name" {
  description = "DNS del ALB. Crea en GoDaddy un CNAME api-<env>-grcoir -> este valor."
  value       = aws_lb.this.dns_name
}

output "alb_arn" {
  value = aws_lb.this.arn
}

output "target_group_arn" {
  description = "ARN del target group del backend (lo usa el service de ECS)."
  value       = aws_lb_target_group.backend.arn
}

output "acm_api_cert_arn" {
  value = aws_acm_certificate.api.arn
}

output "acm_api_validation_records" {
  description = "CNAME de validación del certificado de la API — agrégalos en GoDaddy para que el cert pase a ISSUED."
  value = [
    for o in aws_acm_certificate.api.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}

# ---- Próximas tandas (placeholder) ----
# output "cloudfront_domain_name" { ... }
# output "acm_frontend_validation_records" { ... }  # CNAME a pegar en GoDaddy (us-east-1)

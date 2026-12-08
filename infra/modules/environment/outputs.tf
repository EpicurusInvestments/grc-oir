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
  description = "SG del ALB."
  value       = aws_security_group.alb.id
}

output "backend_sg_id" {
  description = "SG del backend (ECS)."
  value       = aws_security_group.backend.id
}

output "rds_sg_id" {
  description = "SG de la RDS."
  value       = aws_security_group.rds.id
}

output "bastion_sg_id" {
  description = "SG del bastion."
  value       = aws_security_group.bastion.id
}

# ---- Datos (RDS) ----
output "rds_endpoint" {
  description = "Host/endpoint de la RDS (para DB_HOST del secreto)."
  value       = aws_db_instance.this.address
}

output "rds_port" {
  description = "Puerto de la RDS (1433)."
  value       = aws_db_instance.this.port
}

output "rds_identifier" {
  description = "Identificador de la instancia RDS."
  value       = aws_db_instance.this.identifier
}

output "db_subnet_group_name" {
  description = "Nombre del DB subnet group (subredes privadas)."
  value       = aws_db_subnet_group.this.name
}

# ---- Secretos y logs ----
output "db_secret_arn" {
  description = "ARN del secreto de BD (grc-oir/<env>/db)."
  value       = aws_secretsmanager_secret.db.arn
}

output "jwt_secret_arn" {
  description = "ARN del secreto JWT (grc-oir/<env>/jwt)."
  value       = aws_secretsmanager_secret.jwt.arn
}

output "backend_log_group" {
  description = "Log group del backend en CloudWatch."
  value       = aws_cloudwatch_log_group.backend.name
}

# ---- Próximas tandas (placeholder) ----
# output "alb_dns_name" { ... }
# output "cloudfront_domain_name" { ... }
# output "acm_validation_records" { ... }  # CNAME a pegar en GoDaddy

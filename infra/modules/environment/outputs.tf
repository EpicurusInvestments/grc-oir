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

# ---- Próximas tandas (placeholder) ----
# output "rds_endpoint" { ... }
# output "alb_dns_name" { ... }
# output "cloudfront_domain_name" { ... }
# output "acm_validation_records" { ... }  # CNAME a pegar en GoDaddy

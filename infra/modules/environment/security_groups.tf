# Cadena de seguridad encadenada: cada capa solo acepta tráfico de la anterior.
# Internet -> ALB(443/80) -> Backend(8000) -> RDS(1433)
# y en paralelo: Admin -> Bastion(22) -> RDS(1433)

# ---------------- ALB ----------------
resource "aws_security_group" "alb" {
  name        = "${local.name_prefix}-alb-sg"
  description = "SG del ALB GRC-OIR ${upper(var.environment)}"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name_prefix}-alb-sg" }
}

resource "aws_vpc_security_group_ingress_rule" "alb_http" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTP desde Internet"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 80
  to_port           = 80
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "alb_https" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTPS desde Internet"
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "alb_all" {
  security_group_id = aws_security_group.alb.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------------- Backend (ECS) ----------------
resource "aws_security_group" "backend" {
  name        = "${local.name_prefix}-backend-sg"
  description = "SG de las tareas ECS del backend GRC-OIR ${upper(var.environment)}"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name_prefix}-backend-sg" }
}

resource "aws_vpc_security_group_ingress_rule" "backend_from_alb" {
  security_group_id            = aws_security_group.backend.id
  description                  = "8000 solo desde el ALB"
  referenced_security_group_id = aws_security_group.alb.id
  from_port                    = 8000
  to_port                      = 8000
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "backend_all" {
  security_group_id = aws_security_group.backend.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------------- Bastion ----------------
resource "aws_security_group" "bastion" {
  name        = "${local.name_prefix}-bastion-sg"
  description = "SSH al bastion GRC-OIR ${upper(var.environment)} solo desde IPs admin"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name_prefix}-bastion-sg" }
}

# Una regla por cada IP /32 de administrador (var.admin_ssh_cidrs)
resource "aws_vpc_security_group_ingress_rule" "bastion_ssh" {
  for_each          = toset(var.admin_ssh_cidrs)
  security_group_id = aws_security_group.bastion.id
  description       = "SSH admin"
  cidr_ipv4         = each.value
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "bastion_all" {
  security_group_id = aws_security_group.bastion.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------------- RDS ----------------
resource "aws_security_group" "rds" {
  name        = "${local.name_prefix}-rds-sg"
  description = "SG de la RDS GRC-OIR ${upper(var.environment)}"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${local.name_prefix}-rds-sg" }
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_backend" {
  security_group_id            = aws_security_group.rds.id
  description                  = "1433 desde el backend"
  referenced_security_group_id = aws_security_group.backend.id
  from_port                    = 1433
  to_port                      = 1433
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_bastion" {
  security_group_id            = aws_security_group.rds.id
  description                  = "1433 desde el bastion"
  referenced_security_group_id = aws_security_group.bastion.id
  from_port                    = 1433
  to_port                      = 1433
  ip_protocol                  = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "rds_all" {
  security_group_id = aws_security_group.rds.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

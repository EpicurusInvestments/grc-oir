# DB subnet group DEDICADO con las 2 subredes PRIVADAS.
# (Mejora respecto a DEV, que usaba el grupo "default" abarcando también las públicas.)
resource "aws_db_subnet_group" "this" {
  name       = "${local.name_prefix}-db-subnet-group"
  subnet_ids = aws_subnet.private[*].id

  tags = { Name = "${local.name_prefix}-db-subnet-group" }
}

# RDS SQL Server Express 2022 — privada, idéntica a DEV en motor/clase/almacenamiento.
resource "aws_db_instance" "this" {
  identifier     = "${local.name_prefix}-db"
  engine         = "sqlserver-ex"
  engine_version = var.rds_engine_version
  instance_class = var.rds_instance_class
  license_model  = "license-included"

  allocated_storage = var.rds_allocated_storage
  storage_type      = "gp3"
  storage_encrypted = true

  # Contraseña por variable sensible al apply (TF_VAR_rds_master_password), no en el repo.
  username = var.rds_master_username
  password = var.rds_master_password

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  option_group_name      = var.option_group_name # Option Group compartido (reuso)
  port                   = 1433

  multi_az                = false
  publicly_accessible     = false # privada: solo backend y bastión la alcanzan
  backup_retention_period = 7
  deletion_protection     = false
  skip_final_snapshot     = true # TEST es desechable; sin snapshot final al destruir
  apply_immediately       = true # TEST: aplica cambios de inmediato

  lifecycle {
    # La contraseña se administra por canal seguro, no por Terraform.
    ignore_changes = [password]
  }

  tags = { Name = "${local.name_prefix}-db" }
}

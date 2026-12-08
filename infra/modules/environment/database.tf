# DB subnet group DEDICADO con las 2 subredes PRIVADAS.
# (Mejora respecto a DEV, que usaba el grupo "default" abarcando también las públicas.)
resource "aws_db_subnet_group" "this" {
  name       = "${local.name_prefix}-db-subnet-group"
  subnet_ids = aws_subnet.private[*].id

  tags = { Name = "${local.name_prefix}-db-subnet-group" }
}

# Rol de servicio (compartido a nivel cuenta) que RDS usa para el backup/restore
# nativo de SQL Server desde/hacia S3. Se resuelve por nombre; el ARN real incluye
# el path /service-role/.
data "aws_iam_role" "backup_restore" {
  name = var.backup_restore_role_name
}

# Option Group DEDICADO de TEST para el restore nativo de SQL Server.
# IMPORTANTE: un Option Group de SQL Server con la opción SQLSERVER_BACKUP_RESTORE
# queda ligado a la VPC de la instancia que lo usa; por eso NO se puede reutilizar
# el de DEV (ya amarrado a la VPC de DEV). Cada VPC necesita el suyo. Contiene la
# misma opción apuntando al mismo rol de servicio compartido.
resource "aws_db_option_group" "this" {
  name                     = "${local.name_prefix}-sqlserver-ex-2022"
  engine_name              = "sqlserver-ex"
  major_engine_version     = "16.00"
  option_group_description = "Option group para restore nativo GRC-OIR (${var.environment})"

  option {
    option_name = "SQLSERVER_BACKUP_RESTORE"
    option_settings {
      name  = "IAM_ROLE_ARN"
      value = data.aws_iam_role.backup_restore.arn
    }
  }

  tags = { Name = "${local.name_prefix}-sqlserver-ex-2022" }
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
  option_group_name      = aws_db_option_group.this.name # Option Group DEDICADO de TEST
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

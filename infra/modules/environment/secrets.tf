locals {
  # El backend usa su propia convención de nombre, igual que en DEV (grc-oir-backend-dev).
  backend_name = "grc-oir-backend-${var.environment}"
}

# Log group del backend (retención 7 días, como DEV).
resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${local.backend_name}"
  retention_in_days = 7

  tags = { Name = "/ecs/${local.backend_name}" }
}

# Secretos VACÍOS: Terraform crea solo los contenedores; los valores los pones tú
# por la consola de Secrets Manager (canal seguro). Sin secret_version para no
# escribir ningún valor desde Terraform.
resource "aws_secretsmanager_secret" "db" {
  name                    = "grc-oir/${var.environment}/db"
  description             = "Credenciales de BD del backend GRC-OIR ${upper(var.environment)}"
  recovery_window_in_days = 0 # TEST: permite recrear el nombre sin espera de 30 días

  tags = { Name = "grc-oir/${var.environment}/db" }
}

resource "aws_secretsmanager_secret" "jwt" {
  name                    = "grc-oir/${var.environment}/jwt"
  description             = "Clave de firma JWT del backend GRC-OIR ${upper(var.environment)}"
  recovery_window_in_days = 0

  tags = { Name = "grc-oir/${var.environment}/jwt" }
}

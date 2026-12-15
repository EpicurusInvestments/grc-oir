environment           = "test"
aws_region            = "us-west-2"
vpc_cidr              = "10.1.0.0/16"
azs                   = ["us-west-2a", "us-west-2b"]

domain_app            = "test-grcoir.pointwise.com.mx"
domain_api            = "api-test-grcoir.pointwise.com.mx"

# RDS idéntica a DEV: SQL Server 2022 Express, db.t3.small, 200 GB
rds_instance_class    = "db.t3.small"
rds_allocated_storage = 200
rds_engine_version    = "16.00.4295.3.v1" # puedes relajar a "16.00" para tomar el último parche de 2022
rds_master_username = "saBDGRCOIRtest"

# Backend igual a DEV (1 tarea)
backend_desired_count = 1
backend_cpu           = 512
backend_memory        = 1024
backend_image_tag = "a1d2ce5d411041181ba4abd368d7410238b0d892"

# Listener :80 -> redirect 443 (hacerlo bien desde el inicio)
force_https_redirect  = true

# Completar con las IPs /32 de administradores (las mismas que ya autorizaste en DEV)
admin_ssh_cidrs       = [
  "189.151.218.212/32", # Casa Yaz
  "187.190.206.124/32", # Casa Carlos Rocha
  "189.203.102.58/32",  # Casa Ulises
  "13.65.173.64/32",    # Maquina Virtual TI de Azure
  "70.37.68.59/32",     # Maquina Virtual TI de Azure
  "189.131.139.146/32", # Temporal
]

# Compartidos (de cuenta) — se referencian con data sources en el módulo
ecr_repository_url       = "272379234020.dkr.ecr.us-west-2.amazonaws.com/grc-oir/backend"
option_group_name        = "grc-oir-sqlserver-ex-2022"
backup_restore_role_name  = "grc-oir-rds-backup-restore-role"

# Clave publica SSH para el Bastion
bastion_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOLV4+QiQMi9xkSHw8nvJmf2Y1UedK8AUrss+csGg4lT grc-oir-dev-yreyes"

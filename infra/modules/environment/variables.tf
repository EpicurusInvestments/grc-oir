# ---- Contrato del módulo: lo que cambia por entorno ----

variable "environment" {
  description = "Nombre del entorno (test | prod). Prefijo de todos los recursos."
  type        = string
}

variable "aws_region" {
  description = "Región principal (us-west-2)."
  type        = string
}

variable "vpc_cidr" {
  description = "CIDR de la VPC del entorno (TEST 10.1.0.0/16, PROD 10.2.0.0/16)."
  type        = string
}

variable "azs" {
  description = "Zonas de disponibilidad (2)."
  type        = list(string)
}

variable "domain_app" {
  description = "Dominio del frontend (p. ej. test-grcoir.pointwise.com.mx)."
  type        = string
}

variable "domain_api" {
  description = "Dominio de la API/ALB (p. ej. api-test-grcoir.pointwise.com.mx)."
  type        = string
}

variable "rds_instance_class" {
  description = "Clase de la instancia RDS (db.t3.small)."
  type        = string
}

variable "rds_allocated_storage" {
  description = "Almacenamiento gp3 en GB (200)."
  type        = number
}

variable "rds_engine_version" {
  description = "Versión del motor SQL Server Express 2022."
  type        = string
}

variable "rds_master_username" {
  description = "Usuario maestro de la RDS. Debe coincidir con DB_USER del secreto del entorno."
  type        = string
  default     = "grcoiradmin"
}

variable "rds_master_password" {
  description = "Contraseña maestra de la RDS. Pasar al apply vía TF_VAR_rds_master_password (no en el repo)."
  type        = string
  sensitive   = true
  default     = "" # se exige SOLO en el primer apply; luego se ignora
}

variable "backend_desired_count" {
  description = "Número de tareas Fargate del backend."
  type        = number
}

variable "backend_cpu" {
  description = "CPU de la task (512 = 0.5 vCPU)."
  type        = number
}

variable "backend_memory" {
  description = "Memoria de la task en MB (1024)."
  type        = number
}

variable "backend_image_tag" {
  description = "Tag de la imagen del backend en ECR para la task definition inicial. El pipeline luego despliega por :sha."
  type        = string
  default     = "latest"
}

variable "force_https_redirect" {
  description = "Si true, el listener :80 del ALB redirige a 443 en vez de forward."
  type        = bool
  default     = true
}

variable "admin_ssh_cidrs" {
  description = "IPs /32 de administradores autorizadas a SSH al bastión."
  type        = list(string)
}

variable "bastion_public_key" {
  description = "Llave SSH PÚBLICA del administrador para el key pair del bastión (no es sensible)."
  type        = string
}

# ---- Recursos compartidos de cuenta (se referencian con data sources) ----

variable "ecr_repository_url" {
  description = "URL del repositorio ECR compartido grc-oir/backend."
  type        = string
}

variable "option_group_name" {
  description = "Option Group de RDS reutilizable (grc-oir-sqlserver-ex-2022)."
  type        = string
}

variable "backup_restore_role_name" {
  description = "Rol de servicio RDS para backup/restore (grc-oir-rds-backup-restore-role)."
  type        = string
}

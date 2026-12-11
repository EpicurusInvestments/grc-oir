data "aws_caller_identity" "current" {}

# El rol ya existe (creado para DEV). Lo referenciamos; NO lo recreamos ni tocamos
# su política actual (grc-oir-cicd-permissions). Solo le AGREGAMOS una política inline.
data "aws_iam_role" "github_actions" {
  name = var.github_role_name
}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = "us-west-2"

  passrole_arns = flatten([
    for e in var.environments : [
      "arn:aws:iam::${local.account_id}:role/grc-oir-${e}-ecs-execution-role",
      "arn:aws:iam::${local.account_id}:role/grc-oir-${e}-ecs-task-role",
    ]
  ])

  frontend_bucket_arns = flatten([
    for e in var.environments : [
      "arn:aws:s3:::grc-oir-${e}-frontend",
      "arn:aws:s3:::grc-oir-${e}-frontend/*",
    ]
  ])

  # Log groups del backend de cada entorno (para que el pipeline lea el SQL del
  # preview y el log de la tarea de migraciones desde CloudWatch).
  backend_log_group_arns = [
    for e in var.environments :
    "arn:aws:logs:${local.region}:${local.account_id}:log-group:/ecs/grc-oir-backend-${e}:*"
  ]

  # Repositorio ECR compartido del backend (para verificar que la imagen a promover existe).
  ecr_backend_repo_arn = "arn:aws:ecr:${local.region}:${local.account_id}:repository/grc-oir/backend"
}

data "aws_iam_policy_document" "cicd_envs" {
  # PassRole a los roles ECS de cada entorno (necesario para register-task-definition
  # y para la tarea de migración).
  statement {
    sid       = "PassRolesToEcsEnvs"
    actions   = ["iam:PassRole"]
    resources = local.passrole_arns
  }

  # Deploy del frontend de cada entorno a su bucket.
  statement {
    sid       = "DeployFrontendEnvs"
    actions   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = local.frontend_bucket_arns
  }

  # Ejecutar la tarea puntual de migraciones Alembic (run-task) y esperar su resultado.
  # Resource "*" por simplicidad; puede acotarse al cluster/task def del entorno más adelante.
  statement {
    sid       = "RunMigrationTask"
    actions   = ["ecs:RunTask", "ecs:DescribeTasks"]
    resources = ["*"]
  }

  # Leer los logs del backend de cada entorno (SQL del preview y log de migraciones).
  statement {
    sid       = "ReadMigrationLogs"
    actions   = ["logs:GetLogEvents", "logs:DescribeLogStreams"]
    resources = local.backend_log_group_arns
  }

  # Verificar que la imagen :sha a promover existe en el repo ECR.
  statement {
    sid       = "DescribeBackendImages"
    actions   = ["ecr:DescribeImages"]
    resources = [local.ecr_backend_repo_arn]
  }
}

resource "aws_iam_role_policy" "cicd_envs" {
  name   = "grc-oir-cicd-permissions-envs"
  role   = data.aws_iam_role.github_actions.name
  policy = data.aws_iam_policy_document.cicd_envs.json
}

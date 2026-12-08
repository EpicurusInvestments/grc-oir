# ---------------- ECS Cluster ----------------
resource "aws_ecs_cluster" "this" {
  name = local.name_prefix # grc-oir-test (igual patrón que DEV: grc-oir-dev)

  tags = { Name = local.name_prefix }
}

# ---------------- Roles IAM (propios del entorno) ----------------
data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Execution role: ECS arranca la tarea (baja la imagen de ECR, lee los secretos).
resource "aws_iam_role" "ecs_execution" {
  name               = "${local.name_prefix}-ecs-execution-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json

  tags = { Name = "${local.name_prefix}-ecs-execution-role" }
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "read_secrets" {
  statement {
    sid       = "ReadSecrets"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.db.arn, aws_secretsmanager_secret.jwt.arn]
  }
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  name   = "${local.name_prefix}-read-secrets"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.read_secrets.json
}

# Task role: permisos que la app usa en ejecución (S3 de adjuntos de contrato).
resource "aws_iam_role" "ecs_task" {
  name               = "${local.name_prefix}-ecs-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json

  tags = { Name = "${local.name_prefix}-ecs-task-role" }
}

data "aws_iam_policy_document" "task_s3" {
  statement {
    sid     = "S3Contratos"
    actions = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = [
      "arn:aws:s3:::s3-grc-oir-${var.environment}",
      "arn:aws:s3:::s3-grc-oir-${var.environment}/*",
    ]
  }
}

resource "aws_iam_role_policy" "ecs_task_s3" {
  name   = "${local.name_prefix}-s3-contratos"
  role   = aws_iam_role.ecs_task.id
  policy = data.aws_iam_policy_document.task_s3.json
}

# ---------------- Task Definition ----------------
resource "aws_ecs_task_definition" "backend" {
  family                   = local.backend_name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(var.backend_cpu)
  memory                   = tostring(var.backend_memory)
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  runtime_platform {
    cpu_architecture        = "X86_64"
    operating_system_family = "LINUX"
  }

  container_definitions = jsonencode([
    {
      name         = "backend"
      image        = "${var.ecr_repository_url}:${var.backend_image_tag}"
      essential    = true
      portMappings = [{ containerPort = 8000, protocol = "tcp" }]
      environment = [
        { name = "APP_ENV", value = "production" },
        { name = "AUTH_PROVIDER", value = "local" },
        { name = "STORAGE_BACKEND", value = "s3" },
        { name = "AWS_REGION", value = var.aws_region },
        { name = "DB_NAME", value = "GRC-OIR-${upper(var.environment)}-DB" },
        { name = "DB_HOST", value = aws_db_instance.this.address },
        { name = "DB_PORT", value = "1433" },
        { name = "S3_BUCKET_CONTRATOS", value = "s3-grc-oir-${var.environment}" },
        { name = "CORS_ORIGINS", value = "https://${var.domain_app}" },
      ]
      secrets = [
        { name = "DB_USER", valueFrom = "${aws_secretsmanager_secret.db.arn}:DB_USER::" },
        { name = "DB_PASSWORD", valueFrom = "${aws_secretsmanager_secret.db.arn}:DB_PASSWORD::" },
        { name = "SECRET_KEY", valueFrom = "${aws_secretsmanager_secret.jwt.arn}:SECRET_KEY::" },
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.backend.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "backend"
        }
      }
    }
  ])

  tags = { Name = local.backend_name }
}

# ---------------- Service ----------------
resource "aws_ecs_service" "backend" {
  name            = local.backend_name
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = var.backend_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.backend.id]
    assign_public_ip = false # las tareas no se exponen; salen por el NAT
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.backend.arn
    container_name   = "backend"
    container_port   = 8000
  }

  health_check_grace_period_seconds = 120

  depends_on = [aws_lb_listener.https]

  lifecycle {
    # El pipeline de CI/CD registra nuevas task definitions (imagen :sha) y actualiza
    # el service; Terraform NO debe revertir esa imagen.
    ignore_changes = [task_definition]
  }

  tags = { Name = local.backend_name }
}

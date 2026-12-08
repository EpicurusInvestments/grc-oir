# shared/ — recursos de cuenta compartidos

Root de Terraform (estado propio: shared/terraform.tfstate) para recursos que NO son
por entorno. Hoy: ampliación del rol grc-oir-github-actions-role para que el pipeline
pueda operar TEST (y, a futuro, PROD) sin tocar la política existente de DEV.

Qué agrega (política inline adicional grc-oir-cicd-permissions-envs):
- iam:PassRole a los roles ECS de cada entorno (grc-oir-<env>-ecs-execution/task-role).
- s3 deploy al bucket de frontend de cada entorno (grc-oir-<env>-frontend).
- ecs:RunTask / ecs:DescribeTasks para la tarea puntual de migraciones Alembic.

Lo que ya cubría la política de DEV (Resource *) y NO se repite: login/push a ECR,
update-service / register-task-definition de ECS, e invalidación de CloudFront.

Uso:
  cd infra/shared
  terraform init
  terraform plan
  terraform apply

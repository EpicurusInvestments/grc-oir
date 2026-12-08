# Infraestructura GRC-OIR (Terraform)

IaC para los entornos aislados del Sistema GRC-OIR en AWS (us-west-2).
Cada entorno (TEST 10.1.0.0/16, PROD 10.2.0.0/16) es un clon del diseño de DEV,
instanciado desde un único módulo reutilizable.

## Estructura
- `envs/test`, `envs/prod` — raíz por entorno (llama al módulo con su .tfvars y su backend).
- `modules/environment` — el módulo reutilizable (un entorno completo).
- `shared/` — recursos de cuenta compartidos (p. ej. ampliar el rol OIDC de GitHub para TEST/PROD).
- `bootstrap/` — (no usado: el bucket de estado se creó por consola).

## Estado remoto
- Bucket S3: `grc-oir-terraform-state` (versioning + cifrado + block public access).
- Bloqueo: nativo de S3 (`use_lockfile = true`, requiere Terraform >= 1.10). Sin DynamoDB.
- Clave por entorno: `test/terraform.tfstate`, `prod/terraform.tfstate`.

## Flujo de trabajo
1. Rama + PR por módulo/tanda (TI revisa y aprueba el merge).
2. `cd infra/envs/test && terraform init`
3. `terraform plan -var-file=test.tfvars`  <-- revisar SIEMPRE antes de aplicar
4. `terraform apply -var-file=test.tfvars`  <-- tras revisar el plan

## Pasos que quedan MANUALES (no los hace Terraform)
- Restore del .bak a GRC-OIR-TEST-DB (bastión/SSMS).
- Validación ACM + registros DNS en GoDaddy (Terraform entrega los CNAME en outputs).
- Alta de la llave SSH del dev en el bastión.
- Valores de los secretos (grc-oir/test/db, grc-oir/test/jwt) por la consola de Secrets Manager.
- Migraciones Alembic (hasta montar el pipeline del Track B).

# PROD (a futuro)

Se construye más adelante replicando envs/test con prod.tfvars:
- vpc_cidr = "10.2.0.0/16"
- dominios: grcoir / api-grcoir
- RDS dimensionada + Multi-AZ
- backend con autoescalado (2 -> 10)
- key de estado: prod/terraform.tfstate

NO aplicar todavía. Se completa cuando TEST esté validado.

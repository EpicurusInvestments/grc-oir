# shared/ — recursos de cuenta compartidos

Aquí vivirá la AMPLIACIÓN del rol grc-oir-github-actions-role para TEST/PROD
(una política inline adicional: PassRole a los roles ECS de cada entorno,
S3 deploy a los buckets de frontend, y ecs:RunTask para las migraciones Alembic),
sin tocar la política actual de DEV. Se añade en una tanda posterior (Track B).

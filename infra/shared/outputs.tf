output "github_role_name" {
  value = data.aws_iam_role.github_actions.name
}

output "cicd_policy_name" {
  value = aws_iam_role_policy.cicd_envs.name
}

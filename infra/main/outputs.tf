output "raw_bucket" {
  value = aws_s3_bucket.raw.bucket
}

output "public_bucket" {
  value = aws_s3_bucket.public.bucket
}

output "function_name" {
  value = aws_lambda_function.ingest.function_name
}

output "public_snapshot_url" {
  value = "https://${aws_s3_bucket.public.bucket_regional_domain_name}/${local.live_prefix}/vehicles_latest.json"
}

output "curate_repository_url" {
  value = aws_ecr_repository.pipeline["curate"].repository_url
}

output "transform_repository_url" {
  value = aws_ecr_repository.pipeline["transform"].repository_url
}

output "gold_url" {
  value = "https://${aws_s3_bucket.public.bucket_regional_domain_name}/${local.gold_prefix}"
}

output "train_function_name" {
  description = "The weekly forecast training Lambda (empty unless enable_r3)."
  value       = one(aws_lambda_function.train[*].function_name)
}

output "api_url" {
  description = "Base URL of the public metric API (empty unless enable_r4)."
  value       = one(aws_apigatewayv2_api.api[*].api_endpoint)
}

output "api_function_name" {
  description = "The API Lambda (empty unless enable_r4)."
  value       = one(aws_lambda_function.api[*].function_name)
}

output "train_actions_role_arn" {
  description = "Set this as the repository variable AWS_TRAIN_ROLE_ARN (and RAW_BUCKET as the bucket name) to start the weekly training workflow. Empty unless enable_r3 and training_host = github_actions."
  value       = local.train_on_actions ? aws_iam_role.train_actions[0].arn : ""
}

output "training_host" {
  value = var.training_host
}

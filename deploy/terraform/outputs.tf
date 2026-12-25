output "repository_url" {
  value = aws_ecr_repository.vision.repository_url
}

output "artifacts_bucket" {
  value = aws_s3_bucket.artifacts.bucket
}

output "security_group_id" {
  description = "Allow this group in the Postgres security group."
  value       = aws_security_group.vision.id
}

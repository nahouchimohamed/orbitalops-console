variable "region" {
  description = "Same region as the public Sentinel-2 bucket, so scene reads stay fast and free."
  type        = string
  default     = "us-west-2"
}

variable "name" {
  description = "Prefix for every resource."
  type        = string
  default     = "orbitalops-vision"
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  description = "Private subnets with outbound internet access."
  type        = list(string)
}

variable "gateway_security_group_id" {
  description = "Security group of the API gateway, the only allowed caller."
  type        = string
}

variable "database_url_secret_arn" {
  description = "Secrets Manager secret holding the Postgres connection URL."
  type        = string
}

variable "image_tag" {
  type = string
}

variable "model_prefix" {
  description = "Folder in the artifacts bucket holding water_optical.onnx and its .json file."
  type        = string
}

variable "cpu" {
  type    = number
  default = 2048
}

variable "memory" {
  type    = number
  default = 8192
}

variable "workers" {
  description = "Number of tasks. The Postgres queue hands each analysis to exactly one."
  type        = number
  default     = 1
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${var.name}-execution"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "read_secret" {
  statement {
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.database_url_secret_arn]
  }
}

resource "aws_iam_role_policy" "read_secret" {
  name   = "read-database-url"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.read_secret.json
}

resource "aws_cloudwatch_log_group" "vision" {
  name              = "/ecs/${var.name}"
  retention_in_days = 30
}

resource "aws_security_group" "vision" {
  name   = var.name
  vpc_id = var.vpc_id

  ingress {
    description     = "API gateway"
    from_port       = 8083
    to_port         = 8083
    protocol        = "tcp"
    security_groups = [var.gateway_security_group_id]
  }

  egress {
    description = "Imagery catalogue, scene files and Postgres"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_ecs_cluster" "vision" {
  name = var.name
}

resource "aws_ecs_task_definition" "vision" {
  family                   = var.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn

  container_definitions = jsonencode([{
    name         = "vision"
    image        = "${aws_ecr_repository.vision.repository_url}:${var.image_tag}"
    essential    = true
    portMappings = [{ containerPort = 8083 }]
    secrets      = [{ name = "DATABASE_URL", valueFrom = var.database_url_secret_arn }]
    healthCheck = {
      command = [
        "CMD", "python", "-c",
        "import urllib.request as u; u.urlopen('http://localhost:8083/healthz', timeout=3)"
      ]
      startPeriod = 30
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.vision.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "vision"
      }
    }
  }])
}

resource "aws_ecs_service" "vision" {
  name            = var.name
  cluster         = aws_ecs_cluster.vision.id
  task_definition = aws_ecs_task_definition.vision.arn
  desired_count   = var.workers
  launch_type     = "FARGATE"

  network_configuration {
    subnets         = var.subnet_ids
    security_groups = [aws_security_group.vision.id]
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
}

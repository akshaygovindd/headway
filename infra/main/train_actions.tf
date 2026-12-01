# Weekly training on GitHub Actions (docs/TRAINING_GITHUB_ACTIONS.md, RUNBOOK "Training job").
# Exists only with enable_r3 and training_host = "github_actions". The workflow
# (.github/workflows/train.yml) assumes this role through GitHub's OIDC provider: no AWS key is
# stored anywhere. The role can do what the training Lambda's role can do, minus logging, and
# nothing else: it reads the closed-day examples and gate days, and reads and writes the MLflow
# database (and its artifacts and lock) and the model registry. Gold is public, so reading it needs
# no permission, and the job reads none.

locals {
  # The two spellings of this repository's main branch in the token's subject: the classic one, and
  # the immutable one (owner and repository ids) that a repository with use_immutable_subject, as
  # this one, receives (`gh api repos/<owner>/<repo>/actions/oidc/customization/sub`). Exact
  # strings: no wildcard, no other branch, no other repository.
  github_owner     = split("/", var.github_repository)[0]
  github_repo_name = split("/", var.github_repository)[1]
  github_main_subjects = [
    "repo:${var.github_repository}:ref:refs/heads/main",
    "repo:${local.github_owner}@${var.github_owner_id}/${local.github_repo_name}@${var.github_repository_id}:ref:refs/heads/main",
  ]
  train_on_actions = var.enable_r3 && var.training_host == "github_actions"
  github_oidc_arn = local.train_on_actions ? (
    var.github_oidc_provider_arn != "" ? var.github_oidc_provider_arn : aws_iam_openid_connect_provider.github[0].arn
  ) : ""
}

# One provider per URL per account: pass an existing one with github_oidc_provider_arn. AWS no
# longer checks the thumbprint for this provider; the value is the one GitHub documents.
resource "aws_iam_openid_connect_provider" "github" {
  count = local.train_on_actions && var.github_oidc_provider_arn == "" ? 1 : 0

  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

data "aws_iam_policy_document" "train_actions_trust" {
  count = local.train_on_actions ? 1 : 0

  statement {
    sid     = "GitHubActionsOnMain"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # This repository, its main branch, in either subject format: a fork, a pull request or another
    # branch cannot assume it.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = local.github_main_subjects
    }
  }
}

resource "aws_iam_role" "train_actions" {
  count = local.train_on_actions ? 1 : 0

  name                 = "${local.train_name}-actions-role"
  assume_role_policy   = data.aws_iam_policy_document.train_actions_trust[0].json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "train_actions" {
  count = local.train_on_actions ? 1 : 0

  # Listing is scoped to the three prefixes the job touches.
  statement {
    sid       = "ListTrainingPrefixes"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.raw.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["state/forecast_*", "mlflow/*", "models/forecast/*"]
    }
  }

  # The closed-day examples and gate days: read only.
  statement {
    sid       = "ReadForecastState"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.raw.arn}/state/forecast_*/*"]
  }

  # MLflow database, its artifacts and the single-writer lock; the model registry and the run
  # record (models/forecast/last_run.json). Delete is for releasing the lock.
  statement {
    sid     = "ReadWriteMlflowAndModels"
    actions = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [
      "${aws_s3_bucket.raw.arn}/mlflow/*",
      "${aws_s3_bucket.raw.arn}/models/forecast/*",
    ]
  }
}

resource "aws_iam_role_policy" "train_actions" {
  count = local.train_on_actions ? 1 : 0

  name   = "train-actions"
  role   = aws_iam_role.train_actions[0].id
  policy = data.aws_iam_policy_document.train_actions[0].json
}

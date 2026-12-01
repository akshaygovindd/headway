variable "alert_email" {
  description = "Email address subscribed to the headway-alerts SNS topic."
  type        = string
}

variable "budget_email" {
  description = "Email address that receives AWS Budgets cost alerts."
  type        = string
}

variable "city_id" {
  description = "City whose realtime feeds are captured."
  type        = string
  default     = "boston"
}

variable "budget_limit_usd" {
  description = "Monthly cost budget in USD for resources tagged project=headway."
  type        = string
  default     = "15"
}

variable "curate_image_uri" {
  description = "ECR image URI for the curate and static Lambdas (printed by `make images-push`)."
  type        = string
}

variable "transform_image_uri" {
  description = "ECR image URI for the transform Lambda (printed by `make images-push`)."
  type        = string
}

variable "lookback_days" {
  description = "Days of realtime history the transform Lambda reads."
  type        = number
  default     = 7
}

variable "transform_duckdb_memory_limit" {
  description = "DuckDB memory_limit inside the transform Lambda (account cap is 3008 MB, ADR-024)."
  type        = string
  default     = "1500MB"
}

variable "transform_duckdb_threads" {
  description = "DuckDB and dbt threads inside the transform Lambda."
  type        = number
  default     = 1
}

variable "transform_duckdb_max_temp" {
  description = "Spill budget under /tmp for the transform Lambda; must fit its ephemeral storage."
  type        = string
  default     = "8GB"
}

variable "lambda_memory_cap_mb" {
  description = "The account's Lambda memory limit in MB (AWS rejects more with: must have value less than or equal to 3008, ADR-024). No function may be configured above it; tests/unit/test_lambda_memory_cap.py checks."
  type        = number
  default     = 3008
}

variable "vehicle_polls" {
  description = "Vehicle position polls per minute: 1 is one poll per minute, 4 is 15 s sampling (ADR-014)."
  type        = number
  default     = 1

  validation {
    condition     = contains([1, 4], var.vehicle_polls)
    error_message = "vehicle_polls must be 1 or 4."
  }
}

variable "enable_r2" {
  description = "Build the Release 2 dbt models (tag r2) in the transform Lambda."
  type        = bool
  default     = false
}

variable "enable_r3" {
  description = "Build the Release 3 dbt models (tag r3: forecast examples, training gate) in the transform Lambda. Needs enable_r2."
  type        = bool
  default     = false

  validation {
    condition     = !var.enable_r3 || var.enable_r2
    error_message = "enable_r3 reads Release 2 models: set enable_r2 = true as well."
  }
}

variable "train_image_uri" {
  description = "ECR image URI for the weekly forecast training Lambda (printed by `make images-push`). Needed when enable_r3 = true."
  type        = string
  default     = ""

  validation {
    condition     = !var.enable_r3 || var.train_image_uri != ""
    error_message = "enable_r3 deploys the training Lambda: set train_image_uri (make images-push prints it)."
  }
}

variable "enable_r4" {
  description = "Deploy the Release 4 public read-only metric API (Lambda behind an HTTP API). Needs a Lambda concurrency limit of at least 100: see api_confirmed_concurrency_limit."
  type        = bool
  default     = false

  validation {
    condition     = !var.enable_r4 || var.api_image_uri != ""
    error_message = "enable_r4 deploys the API Lambda: set api_image_uri (make images-push ENABLE_R4=true prints it)."
  }

  validation {
    condition     = !var.enable_r4 || var.api_confirmed_concurrency_limit >= 100 + var.api_reserved_concurrency
    error_message = "enable_r4 needs api_confirmed_concurrency_limit of at least 100 plus api_reserved_concurrency: Lambda keeps 100 unreserved, and the reservation comes out of the rest. Terraform cannot read the quota, so state it. Check: aws lambda get-account-settings --query AccountLimit.ConcurrentExecutions (1000 on this account), then set api_confirmed_concurrency_limit to the value it prints. If it prints less, request an increase under Service Quotas > Lambda > Concurrent executions first."
  }
}

variable "api_confirmed_concurrency_limit" {
  description = "The account's Lambda concurrent executions limit as printed by `aws lambda get-account-settings --query AccountLimit.ConcurrentExecutions`. enable_r4 requires at least 100 plus api_reserved_concurrency (the account has 1000). A statement you make, not a lookup: the plan cannot read the quota."
  type        = number
  default     = 0
}

variable "api_image_uri" {
  description = "ECR image URI for the public API Lambda (printed by `make images-push ENABLE_R4=true`). Needed when enable_r4 = true."
  type        = string
  default     = ""
}

variable "api_reserved_concurrency" {
  description = "Reserved concurrent executions of the API Lambda: its ceiling, and the capacity it takes away from the pipeline functions."
  type        = number
  default     = 50 # ADR-023: 3, then 20, were exhausted by the site's page regenerations (INCIDENTS, 1 Dec)

  validation {
    condition     = var.api_reserved_concurrency >= 1 && var.api_reserved_concurrency <= 50
    error_message = "api_reserved_concurrency must be between 1 and 50."
  }
}

variable "api_cors_origins" {
  description = "Browser origins the API allows (CORS), comma separated. Placeholder until the Vercel domain exists; never a wildcard."
  type        = string
  default     = "https://headway.example.vercel.app"

  validation {
    condition     = !strcontains(var.api_cors_origins, "*")
    error_message = "api_cors_origins must list explicit origins, not a wildcard."
  }
}

variable "api_throttle_rate" {
  description = "API Gateway steady-state requests per second for the whole API."
  type        = number
  default     = 50 # ADR-023
}

variable "api_throttle_burst" {
  description = "API Gateway burst limit (requests) for the whole API."
  type        = number
  default     = 100 # ADR-023
}

variable "release_gate_mode" {
  description = "Release gate mode for the transform: report (validate, record, still switch the pointer) or enforce (a failing release is not switched). Start with report; see docs/DEPLOY.md."
  type        = string
  default     = "report"

  validation {
    condition     = contains(["report", "enforce"], var.release_gate_mode)
    error_message = "release_gate_mode must be report or enforce."
  }
}

variable "training_host" {
  description = "Where the weekly forecast training runs: lambda (the training Lambda, on its schedule; fits about 1.8 million examples at the account's 3008 MB cap) or github_actions (the workflow in .github/workflows/train.yml; the Lambda stays for manual small runs with its schedule disabled, and the OIDC role is created). Only with enable_r3. This is the one flag: see docs/RUNBOOK.md, Training job."
  type        = string
  default     = "lambda"

  validation {
    condition     = contains(["lambda", "github_actions"], var.training_host)
    error_message = "training_host must be lambda or github_actions."
  }
}

variable "github_repository" {
  description = "owner/name of the repository whose main branch may assume the training role (training_host = github_actions)."
  type        = string
  default     = "akshaygovindd/headway"
}

variable "github_owner_id" {
  description = "Numeric id of the repository owner: the immutable form of the OIDC subject (`gh api repos/<owner>/<repo> -q .owner.id`)."
  type        = string
  default     = "97725846"
}

variable "github_repository_id" {
  description = "Numeric id of the repository: the immutable form of the OIDC subject (`gh api repos/<owner>/<repo> -q .id`)."
  type        = string
  default     = "1466700770"
}

variable "github_oidc_provider_arn" {
  description = "ARN of the account's existing GitHub OIDC provider (token.actions.githubusercontent.com), if there is one; empty creates it. An account can have one."
  type        = string
  default     = ""
}

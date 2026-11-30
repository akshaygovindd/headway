resource "aws_sns_topic" "alerts" {
  name = "headway-alerts"
}

resource "aws_sns_topic_subscription" "alert_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "ingest_errors" {
  alarm_name          = "${local.function_name}-errors"
  alarm_description   = "Ingest Lambda failed 3 or more times in 15 minutes. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-ingest-rt-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.ingest.function_name }
  statistic           = "Sum"
  period              = 900
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 3
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "ingest_invocations_low" {
  alarm_name          = "${local.function_name}-invocations-low"
  alarm_description   = "Ingest Lambda ran fewer than 10 times in 15 minutes (expected ~15). Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-ingest-rt-invocations-low"
  namespace           = "AWS/Lambda"
  metric_name         = "Invocations"
  dimensions          = { FunctionName = aws_lambda_function.ingest.function_name }
  statistic           = "Sum"
  period              = 900
  evaluation_periods  = 1
  comparison_operator = "LessThanThreshold"
  threshold           = 10
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "curate_errors" {
  alarm_name          = "${local.curate_name}-errors"
  alarm_description   = "Curate Lambda failed at least once in 15 minutes. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-curate-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.curate.function_name }
  statistic           = "Sum"
  period              = 900
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "static_errors" {
  alarm_name          = "${local.static_name}-errors"
  alarm_description   = "Static GTFS Lambda failed in the last day. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-static-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.static.function_name }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "transform_errors" {
  alarm_name          = "${local.transform_name}-errors"
  alarm_description   = "Transform Lambda failed at least once in the hourly run window. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-transform-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.transform.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# Fires before the hard OutOfMemory (the account caps Lambda memory at 3008 MB, ADR-024). The
# metric is the run's own peak memory as a percentage of the configured limit (EMF, emitted by
# the transform); an out-of-memory run emits nothing, and transform_errors catches that.
resource "aws_cloudwatch_metric_alarm" "transform_memory_high" {
  alarm_name          = "${local.transform_name}-memory-high"
  alarm_description   = "Transform Lambda peak memory exceeded 85% of its limit. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-transform-memory-high"
  namespace           = "Headway"
  metric_name         = "TransformMemoryUsedPct"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 85
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# An error-severity dbt data test failed in the hourly run (docs/DATA_QUALITY.md): a value that
# cannot be true. Gold is still exported, so this is the only signal; the metric is emitted by the
# transform for every scheduled run (0 when clean, so the alarm clears). Warn-severity tests stay
# in the run summary (DataTestsWarned) and have no alarm.
resource "aws_cloudwatch_metric_alarm" "data_tests_failed" {
  alarm_name          = "headway-data-tests-failed"
  alarm_description   = "An error-severity dbt data test failed in the hourly transform run. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-data-tests-failed"
  namespace           = "Headway"
  metric_name         = "DataTestsFailed"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# The release gate (ADR-027) rejected a staged gold release in enforce mode: the previous release
# stays live and MotherDuck keeps serving it. Emitted by the transform for every scheduled run
# (0 when clean, so the alarm clears). In report mode the gate only emits ReleaseWouldBlock, which
# has no alarm: read it in the run summary while the bounds are tuned.
resource "aws_cloudwatch_metric_alarm" "release_blocked" {
  alarm_name          = "headway-release-blocked"
  alarm_description   = "The release gate rejected a gold release; the previous release is still live. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-release-blocked"
  namespace           = "Headway"
  metric_name         = "ReleaseBlocked"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# Fires well before the 900 s Lambda timeout (a timed-out run emits nothing, and transform_errors
# catches that). The metric is the run's own wall time (EMF, emitted by the transform for every
# scheduled run, failed ones included); two runs in a row above 600 s means the window is outgrowing
# the function (ADR-024), not a single slow run.
resource "aws_cloudwatch_metric_alarm" "transform_duration_high" {
  alarm_name          = "${local.transform_name}-duration-high"
  alarm_description   = "Transform Lambda took more than 600 s in 2 consecutive runs (limit 900 s). Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-transform-duration-high"
  namespace           = "Headway"
  metric_name         = "TransformDurationSeconds"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  comparison_operator = "GreaterThanThreshold"
  threshold           = 600
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "transform_stale" {
  alarm_name          = "${local.transform_name}-not-succeeded"
  alarm_description   = "Transform Lambda has not completed successfully in 2 hours. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-transform-not-succeeded"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  evaluation_periods  = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "successes"
    expression  = "invocations - errors"
    label       = "Successful runs"
    return_data = true
  }

  metric_query {
    id = "invocations"

    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Invocations"
      dimensions  = { FunctionName = aws_lambda_function.transform.function_name }
      period      = 7200
      stat        = "Sum"
    }
  }

  metric_query {
    id = "errors"

    metric {
      namespace   = "AWS/Lambda"
      metric_name = "Errors"
      dimensions  = { FunctionName = aws_lambda_function.transform.function_name }
      period      = 7200
      stat        = "Sum"
    }
  }
}

# Ingest writes FeedErrorCount as an embedded-metric-format log line (namespace Headway, dimension
# Feed): a failed fetch is not a Lambda error, so the Errors alarm never sees a feed outage.
resource "aws_cloudwatch_metric_alarm" "feed_errors" {
  alarm_name          = "headway-feed-errors"
  alarm_description   = "A realtime feed failed in at least 5 of the last 10 minutes. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-feed-errors"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  evaluation_periods  = 10
  datapoints_to_alarm = 5
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "worst"
    expression  = "MAX([FILL(trip_updates, 0), FILL(vehicle_positions, 0), FILL(alerts, 0)])"
    label       = "Worst feed errors per minute"
    return_data = true
  }

  dynamic "metric_query" {
    for_each = ["trip_updates", "vehicle_positions", "alerts"]

    content {
      id = metric_query.value

      metric {
        namespace   = "Headway"
        metric_name = "FeedErrorCount"
        dimensions  = { Feed = metric_query.value }
        period      = 60
        stat        = "Sum"
      }
    }
  }
}

# The transform writes these as embedded-metric-format log lines at the end of each hourly run
# (namespace Headway, no dimensions), so they need no PutMetricData permission.
resource "aws_cloudwatch_metric_alarm" "gold_stale" {
  alarm_name          = "headway-gold-stale"
  alarm_description   = "Gold was replaced more than 90 minutes after the previous export, two hours running. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-gold-stale"
  namespace           = "Headway"
  metric_name         = "GoldAgeMinutes"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 2
  comparison_operator = "GreaterThanThreshold"
  threshold           = 90
  # Missing data keeps the alarm's state. The first transform run after a deploy has no previous
  # export to measure and emits nothing, so "breaching" would alarm a new alarm at creation; a
  # transform that stops running is the job of headway-transform-not-succeeded.
  treat_missing_data = "missing"
  alarm_actions      = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "missed_minutes" {
  alarm_name          = "headway-missed-minutes"
  alarm_description   = "Ingest missed 5 or more of the last 60 minutes. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-missed-minutes"
  namespace           = "Headway"
  metric_name         = "MissedRunsLastHour"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 5
  # A transform that stops reporting is the job of headway-transform-not-succeeded and
  # headway-gold-stale; this alarm only judges hours the transform did measure.
  treat_missing_data = "notBreaching"
  alarm_actions      = [aws_sns_topic.alerts.arn]
}

# Release 2 only: the metric exists only with enable_r2, and only in service hours (05:00 to 01:00
# local), so the quiet night hours keep the alarm in its current state instead of breaching.
resource "aws_cloudwatch_metric_alarm" "arrival_coverage_low" {
  count = var.enable_r2 ? 1 : 0

  alarm_name          = "headway-arrival-coverage-low"
  alarm_description   = "Fewer than 70% of scheduled stops had a usable reconstructed arrival for 3 hours in a row. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-arrival-coverage-low"
  namespace           = "Headway"
  metric_name         = "ArrivalCoveragePct"
  statistic           = "Minimum"
  period              = 3600
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 70
  treat_missing_data  = var.enable_r2 ? "missing" : "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# The weekly training job (R3 only) failed: an unhandled error, a timeout or an out-of-memory kill all
# count as Lambda Errors. A run that returns baselines_only or no_data is not an error. The job runs
# once a week with no retry, so one error in the hour of the run is the signal.
resource "aws_cloudwatch_metric_alarm" "train_errors" {
  count = var.enable_r3 ? 1 : 0

  alarm_name          = "${local.train_name}-errors"
  alarm_description   = "The weekly training Lambda failed (error, timeout or out of memory). Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-train-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.train[0].function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# The signal that replaces the Lambda's Errors alarm for the job: the transform reads the run record
# (models/forecast/last_run.json) every hour and emits TrainJobFailed, 1 when the last run failed or
# no run has finished for 9 days (the schedule stopped). It also covers the Lambda host. (train_actions.tf holds the role.)
resource "aws_cloudwatch_metric_alarm" "train_job_failed" {
  count = var.enable_r3 ? 1 : 0

  alarm_name          = "headway-train-job-failed"
  alarm_description   = "The last weekly training run failed, or no run finished in 9 days. Runbook: https://github.com/akshaygovindd/headway/blob/main/docs/RUNBOOK.md#alarm-headway-train-job-failed"
  namespace           = "Headway"
  metric_name         = "TrainJobFailed"
  statistic           = "Maximum"
  period              = 3600
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

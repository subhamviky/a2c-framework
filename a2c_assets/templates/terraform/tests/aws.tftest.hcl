# Plans the configuration against a mocked AWS provider: no account and no
# credentials. Data sources return random strings unless given defaults.
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
}

variables {
  jwt_issuer   = "https://login.example.com/pool"
  jwt_audience = ["test-client"]
{{settings_test_variables}}}

run "plan_with_mocks" {
  command = plan

  assert {
    condition     = contains(aws_lambda_event_source_mapping.queue.function_response_types, "ReportBatchItemFailures")
    error_message = "The queue consumer must report partial batch failures."
  }

  assert {
    condition     = aws_sqs_queue.dlq.message_retention_seconds == 1209600
    error_message = "The dead-letter queue must keep messages for 14 days."
  }

  assert {
    condition     = aws_sqs_queue.main.visibility_timeout_seconds == 6 * aws_lambda_function.app.timeout
    error_message = "A message must stay invisible for six times the function's timeout."
  }
{{settings_test_asserts}}}

run "every_route_needs_a_login" {
  command = plan

  assert {
    condition     = aws_apigatewayv2_route.proxy.authorization_type == "JWT"
    error_message = "The route ANY /{proxy+} must ask for a token."
  }

  assert {
    condition     = aws_apigatewayv2_authorizer.jwt.authorizer_type == "JWT" && aws_apigatewayv2_authorizer.jwt.jwt_configuration[0].issuer == "https://login.example.com/pool" && contains(aws_apigatewayv2_authorizer.jwt.jwt_configuration[0].audience, "test-client")
    error_message = "The authorizer must check the issuer and the audience of the deployment."
  }
}

run "no_deployment_without_an_issuer" {
  command = plan

  variables {
    jwt_issuer = ""
  }

  expect_failures = [var.jwt_issuer]
}

run "no_deployment_without_an_audience" {
  command = plan

  variables {
    jwt_audience = []
  }

  expect_failures = [var.jwt_audience]
}

run "the_exception_for_local_tests_is_refused_elsewhere" {
  command = plan

  variables {
    local_tests_without_login = true
  }

  expect_failures = [aws_apigatewayv2_route.proxy]
}

run "the_exception_for_local_tests" {
  command = plan

  variables {
    environment               = "local"
    local_tests_without_login = true
  }

  assert {
    condition     = aws_apigatewayv2_route.proxy.authorization_type == "NONE"
    error_message = "A local test may call the API without a token."
  }
}

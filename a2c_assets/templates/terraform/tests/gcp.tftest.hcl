# Plans the configuration against a mocked google provider: no project and
# no credentials.
mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
}

variables {
  project_id = "demo-project"
{{settings_test_variables}}}

run "plan_with_mocks" {
  command = plan

  assert {
    condition     = google_pubsub_subscription.events.dead_letter_policy[0].max_delivery_attempts == 5
    error_message = "The subscription must dead-letter after 5 delivery attempts."
  }

  assert {
    condition     = google_pubsub_subscription.dlq.message_retention_duration == "604800s" && google_pubsub_subscription.dlq.expiration_policy[0].ttl == ""
    error_message = "A subscription must keep dead letters for 7 days, and must not expire."
  }

  assert {
    condition     = google_pubsub_topic_iam_member.agent_dead_letters.role == "roles/pubsub.publisher" && google_pubsub_topic_iam_member.agent_dead_letters.member == "serviceAccount:service-123456789012@gcp-sa-pubsub.iam.gserviceaccount.com"
    error_message = "Pub/Sub's service account must be able to publish to the dead-letter topic."
  }

  assert {
    condition     = google_pubsub_subscription_iam_member.agent_acks_source.role == "roles/pubsub.subscriber" && google_pubsub_subscription_iam_member.agent_acks_source.member == "serviceAccount:service-123456789012@gcp-sa-pubsub.iam.gserviceaccount.com"
    error_message = "Pub/Sub's service account must be able to acknowledge a message that it moved."
  }

  assert {
    condition     = strcontains(google_monitoring_alert_policy.dead_letters.conditions[0].condition_threshold[0].filter, "\"${google_pubsub_subscription.dlq.name}\"") && google_monitoring_alert_policy.dead_letters.conditions[0].condition_threshold[0].threshold_value == 0
    error_message = "One waiting dead letter must raise the alert."
  }
{{settings_test_asserts}}}

# Plans the configuration against a mocked azurerm provider: no subscription
# and no credentials. Data sources return random strings unless given defaults.
mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      tenant_id = "00000000-0000-0000-0000-000000000000"
    }
  }
}

variables {
  subscription_id = "00000000-0000-0000-0000-000000000000"
{{settings_test_variables}}}

run "plan_with_mocks" {
  command = plan

  assert {
    condition     = azurerm_servicebus_queue.events.dead_lettering_on_message_expiration
    error_message = "Expired messages must go to the dead-letter sub-queue."
  }
{{settings_test_asserts}}}

run "closed_to_the_internet_unless_opened" {
  command = plan

  variables {
    public_without_login = false # also when your terraform.tfvars opens it
  }

  assert {
    condition     = !azurerm_container_app.app.ingress[0].external_enabled
    error_message = "The service must not be reachable from the internet unless public_without_login is set."
  }
}

run "public_only_when_somebody_says_so" {
  command = plan

  variables {
    public_without_login = true
  }

  assert {
    condition     = azurerm_container_app.app.ingress[0].external_enabled
    error_message = "public_without_login must open the service."
  }
}

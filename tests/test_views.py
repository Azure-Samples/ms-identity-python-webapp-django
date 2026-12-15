import json
import time
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse


class IdentityViewsTests(TestCase):
    sign_in_url = "https://issuer.invalid/authorize"
    endpoint = "https://api.invalid/me"

    def setUp(self):
        # Leave the helper's decorators, callback, cache and Django session
        # untouched. Replace only the MSAL clients that talk to the issuer.
        for kind in ("Public", "Confidential"):
            constructor = patch("identity.web.msal." + kind + "ClientApplication")
            setattr(self, kind.lower(), constructor.start().return_value)
            self.addCleanup(constructor.stop)
        self.public.initiate_auth_code_flow.side_effect = lambda *a, **kw: {
            "auth_uri": self.sign_in_url, "state": "offline-state",
        }
        no_http = patch("requests.sessions.Session.request",
                        side_effect=AssertionError("Unexpected network request"))
        no_http.start()
        self.addCleanup(no_http.stop)

    def complete_login(self, path="/"):
        self.client.get(path)
        now = int(time.time())
        self.confidential.acquire_token_by_auth_code_flow.return_value = {
            "id_token_claims": {"name": "Offline User", "iat": now, "exp": now + 3600},
        }
        return self.client.get("/redirect", {"state": "offline-state", "code": "offline-code"})

    def test_anonymous_protected_views_offer_login(self):
        for path, scopes in [("/", []), ("/call_api", ["User.Read"])]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertTemplateUsed(response, "identity/login.html")
                self.assertContains(response, self.sign_in_url)
                self.public.initiate_auth_code_flow.assert_called_with(
                    scopes, redirect_uri="http://testserver/redirect",
                    state=None, prompt="select_account",
                )

    def test_callback_resumes_requested_page_in_same_session_only(self):
        resume = "/?tab=profile"
        self.assertRedirects(self.complete_login(resume), resume, fetch_redirect_response=False)
        flow, query = self.confidential.acquire_token_by_auth_code_flow.call_args.args
        self.assertEqual(flow["state"], query["state"])
        self.assertEqual(query["code"], "offline-code")
        page = self.client.get(resume)
        self.assertTemplateUsed(page, "index.html")
        self.assertContains(page, "Welcome Offline User!")
        self.assertContains(page, "/call_api")
        self.assertContains(page, reverse("identity.logout"))
        self.assertTemplateUsed(Client().get("/"), "identity/login.html")

    def test_callback_without_session_does_not_exchange_code(self):
        self.assertRedirects(self.client.get("/redirect", {"code": "unused"}), "/",
                             fetch_redirect_response=False)
        self.confidential.acquire_token_by_auth_code_flow.assert_not_called()
        self.assertTemplateUsed(self.client.get("/"), "identity/login.html")

    def test_rejected_callback_does_not_sign_in(self):
        self.client.get("/")
        self.confidential.acquire_token_by_auth_code_flow.return_value = {
            "error": "access_denied", "error_description": "Consent declined",
        }
        response = self.client.get("/redirect", {"error": "access_denied", "state": "offline-state"})
        self.assertTemplateUsed(response, "identity/auth_error.html")
        self.assertContains(response, "Consent declined")
        self.assertTemplateUsed(self.client.get("/"), "identity/login.html")

    def test_call_api_forwards_token_and_displays_json_including_api_errors(self):
        self.complete_login()
        self.confidential.get_accounts.return_value = [{"username": "offline-user"}]
        self.confidential.acquire_token_silent_with_error.return_value = {
            "access_token": "offline-token",
        }
        for status, body in [(200, {"displayName": "Offline User"}),
                             (403, {"error": {"code": "Authorization_RequestDenied"}})]:
            with self.subTest(status=status), patch("mysite.views.requests.get") as get:
                get.return_value.status_code = status
                get.return_value.json.return_value = body
                response = self.client.get("/call_api")
                self.assertTemplateUsed(response, "display.html")
                self.assertEqual(json.loads(response.context["content"]), body)
                self.assertNotContains(response, "offline-token")
                get.assert_called_once_with(self.endpoint,
                    headers={"Authorization": "Bearer offline-token"}, timeout=30)
                self.confidential.acquire_token_silent_with_error.assert_called_with(
                    ["User.Read"], account={"username": "offline-user"}, force_refresh=None)

    def test_missing_token_returns_to_login_without_calling_api(self):
        self.complete_login()
        self.confidential.get_accounts.return_value = []
        with patch("mysite.views.requests.get") as get:
            response = self.client.get("/call_api")
            self.assertTemplateUsed(response, "identity/login.html")
            get.assert_not_called()

    def test_logout_ends_local_session_and_redirects_to_provider(self):
        self.complete_login()
        with patch("identity.web.requests.get") as metadata:
            metadata.return_value.json.return_value = {
                "end_session_endpoint": "https://issuer.invalid/logout",
            }
            response = self.client.get(reverse("identity.logout"))
        self.assertRedirects(response, "https://issuer.invalid/logout?post_logout_redirect_uri=http://testserver/",
                             fetch_redirect_response=False)
        self.assertTemplateUsed(self.client.get("/"), "identity/login.html")

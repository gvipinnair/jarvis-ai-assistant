"""Tests for the read-only Gmail adapter."""
import base64
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from integrations.gmail_reader import GmailReader, GMAIL_READONLY_SCOPE


class GmailReaderTests(unittest.TestCase):
    def test_extracts_plain_text_from_mime_payload(self):
        encoded = base64.urlsafe_b64encode(b"Hello Boss, your report is ready.").decode().rstrip("=")
        payload = {
            "mimeType": "multipart/alternative",
            "parts": [{"mimeType": "text/plain", "body": {"data": encoded}}],
        }
        self.assertEqual(
            GmailReader._extract_body(payload),
            "Hello Boss, your report is ready.",
        )

    def test_read_only_scope_is_used(self):
        self.assertEqual(
            GMAIL_READONLY_SCOPE,
            "https://www.googleapis.com/auth/gmail.readonly",
        )

    def test_rejects_invalid_message_identifier_before_network_access(self):
        reader = GmailReader(credentials_file="missing.json")
        with self.assertRaises(ValueError):
            reader.read_message("../not-a-message")


class GmailSignInRecoveryTests(unittest.TestCase):
    def _fake_google(self, stale, fresh):
        """Stand-ins for the Google libraries so the sign-in logic runs without them."""
        def module(name, **attrs):
            mod = ModuleType(name)
            mod.__dict__.update(attrs)
            return mod
        flow = SimpleNamespace(run_local_server=mock.Mock(return_value=fresh))
        modules = {
            "google": module("google"),
            "google.auth": module("google.auth"),
            "google.auth.transport": module("google.auth.transport"),
            "google.auth.transport.requests": module("google.auth.transport.requests", Request=mock.Mock()),
            "google.oauth2": module("google.oauth2"),
            "google.oauth2.credentials": module(
                "google.oauth2.credentials",
                Credentials=SimpleNamespace(from_authorized_user_file=mock.Mock(return_value=stale)),
            ),
            "google_auth_oauthlib": module("google_auth_oauthlib"),
            "google_auth_oauthlib.flow": module(
                "google_auth_oauthlib.flow",
                InstalledAppFlow=SimpleNamespace(from_client_secrets_file=mock.Mock(return_value=flow)),
            ),
            "googleapiclient": module("googleapiclient"),
            "googleapiclient.discovery": module("googleapiclient.discovery", build=mock.Mock(return_value="service")),
        }
        return modules, flow

    def test_revoked_refresh_token_falls_back_to_new_sign_in(self):
        stale = SimpleNamespace(
            expired=True, refresh_token="revoked", valid=False,
            refresh=mock.Mock(side_effect=RuntimeError("invalid_grant")),
        )
        fresh = SimpleNamespace(valid=True, to_json=lambda: "{}")
        modules, flow = self._fake_google(stale, fresh)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(sys.modules, modules):
            creds = Path(folder, "credentials.json")
            creds.write_text("{}")
            token = Path(folder, "gmail_token.json")
            token.write_text("{}")
            reader = GmailReader(credentials_file=creds, token_file=token)
            self.assertEqual(reader._get_service(), "service")
            flow.run_local_server.assert_called_once()
            self.assertEqual(token.read_text(), "{}")

    def test_working_refresh_does_not_ask_for_new_sign_in(self):
        def refresh(_request):
            stale.valid = True
        stale = SimpleNamespace(
            expired=True, refresh_token="ok", valid=False,
            refresh=mock.Mock(side_effect=refresh), to_json=lambda: "{}",
        )
        modules, flow = self._fake_google(stale, None)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(sys.modules, modules):
            creds = Path(folder, "credentials.json")
            creds.write_text("{}")
            token = Path(folder, "gmail_token.json")
            token.write_text("{}")
            reader = GmailReader(credentials_file=creds, token_file=token)
            self.assertEqual(reader._get_service(), "service")
            flow.run_local_server.assert_not_called()


if __name__ == "__main__":
    unittest.main()

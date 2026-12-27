"""Tests for the read-only Gmail adapter."""
import base64
import unittest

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


if __name__ == "__main__":
    unittest.main()

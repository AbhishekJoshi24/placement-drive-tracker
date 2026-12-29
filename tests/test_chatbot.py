import json
import unittest
from io import BytesIO
from unittest.mock import patch

from app.chatbot import (
    build_gemini_request,
    explicit_delete_action,
    generate_gemini_reply,
)
from app.config import settings
from app.schemas import AddApplicationAction, ChatMessage, DeleteApplicationAction


class ChatbotTests(unittest.TestCase):
    def test_explicit_delete_command_matches_unique_tracker_entry(self) -> None:
        tracker = [{"application_id": 17, "company": "saas"}]

        action = explicit_delete_action(
            "Delete the saas application from my tracker.", tracker
        )

        self.assertEqual(
            action,
            DeleteApplicationAction(
                type="delete_application", application_id=17
            ),
        )
        self.assertEqual(
            explicit_delete_action("saas wali file dlete kr placement ki", tracker),
            DeleteApplicationAction(type="delete_application", application_id=17),
        )

    def test_explicit_delete_command_ignores_negation_and_ambiguous_company(self) -> None:
        tracker = [{"application_id": 17, "company": "saas"}]
        self.assertIsNone(
            explicit_delete_action("Don't delete saas from my tracker.", tracker)
        )
        self.assertIsNone(
            explicit_delete_action("How do I delete saas from my tracker?", tracker)
        )
        self.assertIsNone(
            explicit_delete_action(
                "Delete saas from my tracker.",
                tracker + [{"application_id": 18, "company": "saas"}],
            )
        )

    def test_gemini_request_omits_sampling_parameters_for_flash_lite(self) -> None:
        with (
            patch.object(settings, "gemini_api_key", "server-only-key"),
            patch.object(settings, "gemini_model", "gemini-3.5-flash-lite"),
        ):
            request = build_gemini_request(
                [ChatMessage(role="user", content="List active drives")], {}
            )

        payload = json.loads(request.data)
        self.assertTrue(
            request.full_url.endswith(
                "/models/gemini-3.5-flash-lite:generateContent"
            )
        )
        self.assertEqual(payload["generationConfig"], {"maxOutputTokens": 700})

    def test_gemini_request_redacts_credentials_and_account_identifiers(self) -> None:
        with patch.object(settings, "gemini_api_key", "server-only-key"):
            request = build_gemini_request(
                [
                    ChatMessage(
                        role="user",
                        content=(
                            "Email me at student@example.com; password: secret-value "
                            "```python\nprint('private source')\n```\n"
                            "const privateSource = 'unfenced source';"
                        ),
                    )
                ],
                {
                    "tracker": [
                        {
                            "application_id": 9234567890,
                            "note": "Call +919876543210; `print('tracker source')`",
                        }
                    ]
                },
            )

        request_body = request.data.decode("utf-8")
        self.assertEqual(request.get_header("X-goog-api-key"), "server-only-key")
        self.assertNotIn("server-only-key", request_body)
        self.assertNotIn("student@example.com", request_body)
        self.assertNotIn("secret-value", request_body)
        self.assertNotIn("+919876543210", request_body)
        self.assertNotIn("private source", request_body)
        self.assertNotIn("unfenced source", request_body)
        self.assertNotIn("tracker source", request_body)
        self.assertIn("9234567890", request_body)

    def test_gemini_function_call_is_parsed_as_a_confirmation_proposal(self) -> None:
        response = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "add_application",
                                    "args": {
                                        "company": "Acme Robotics",
                                        "role": "Engineer",
                                    },
                                }
                            }
                        ]
                    }
                }
            ]
        }
        with (
            patch.object(settings, "gemini_api_key", "server-only-key"),
            patch(
                "app.chatbot.urlopen",
                return_value=BytesIO(json.dumps(response).encode("utf-8")),
            ),
        ):
            result = generate_gemini_reply(
                [ChatMessage(role="user", content="Add Acme Robotics")], {}
            )

        self.assertEqual(
            result.action,
            AddApplicationAction(
                type="add_application",
                company="Acme Robotics",
                role="Engineer",
            ),
        )

    def test_gemini_delete_function_call_is_parsed_as_a_confirmation_proposal(self) -> None:
        response = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "delete_application",
                                    "args": {"application_id": 17},
                                }
                            }
                        ]
                    }
                }
            ]
        }
        with (
            patch.object(settings, "gemini_api_key", "server-only-key"),
            patch(
                "app.chatbot.urlopen",
                return_value=BytesIO(json.dumps(response).encode("utf-8")),
            ),
        ):
            result = generate_gemini_reply(
                [ChatMessage(role="user", content="Delete Acme")], {}
            )

        self.assertEqual(
            result.action,
            DeleteApplicationAction(type="delete_application", application_id=17),
        )

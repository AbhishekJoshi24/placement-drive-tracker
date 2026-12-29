import json
import unittest
from io import BytesIO
from unittest.mock import patch

from app.chatbot import build_gemini_request, generate_gemini_reply
from app.config import settings
from app.schemas import AddApplicationAction, ChatMessage


class ChatbotTests(unittest.TestCase):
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

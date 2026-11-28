import unittest
from unittest.mock import MagicMock, patch
from pydantic import BaseModel, Field

from app.services.gemini_service import (
    GeminiConfigError,
    GeminiNetworkError,
    GeminiRateLimitError,
    GeminiResponseError,
    GeminiService,
    GeminiServiceError,
)


class MockEngineeringOutput(BaseModel):
    """Sample Pydantic schema for test structured responses."""
    subsystem_name: str
    verified_spec: str
    preliminary_estimate: float = Field(..., description="Estimated cost or metric")
    is_estimate: bool = True
    confidence: str = "medium"


class TestGeminiService(unittest.TestCase):
    def setUp(self):
        # Create an unconfigured service
        self.unconfigured_service = GeminiService(api_key="", mock_mode=False)
        # Create a mock service
        self.mock_service = GeminiService(mock_mode=True)

    def test_missing_api_key(self):
        """Verify GeminiConfigError is raised when API key is missing and mock_mode is False."""
        self.assertFalse(self.unconfigured_service.is_configured())
        with self.assertRaises(GeminiConfigError) as cm:
            self.unconfigured_service.generate_text("Test prompt")
        self.assertIn("not configured", str(cm.exception))

    def test_mock_mode_text(self):
        """Verify mock mode returns deterministic synthetic response without API calls."""
        self.assertTrue(self.mock_service.is_configured())
        res = self.mock_service.generate_text("Analyze pneumatic pressure limits.")
        self.assertTrue(res.startswith("[MOCK_RESPONSE]"))

    def test_mock_mode_structured(self):
        """Verify structured response in mock mode validates against Pydantic schema."""
        mock_payload = {
            "subsystem_name": "Hydraulic Power Pack",
            "verified_spec": "300 bar rated working pressure",
            "preliminary_estimate": 4500.0,
            "is_estimate": True,
            "confidence": "high",
        }
        output = self.mock_service.generate_structured(
            prompt="Generate subsystem analysis",
            response_model=MockEngineeringOutput,
            mock_data=mock_payload,
        )
        self.assertIsInstance(output, MockEngineeringOutput)
        self.assertEqual(output.subsystem_name, "Hydraulic Power Pack")
        self.assertEqual(output.preliminary_estimate, 4500.0)
        self.assertTrue(output.is_estimate)

    @patch("app.services.gemini_service.settings")
    def test_valid_structured_response_with_mocked_client(self, mock_settings):
        """Verify successful structured generation and Pydantic validation when API returns JSON."""
        mock_settings.GEMINI_API_KEY = "test-key"
        mock_settings.GEMINI_MODEL = "gemini-2.5-flash"

        service = GeminiService(api_key="test-key", mock_mode=False)

        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = '{"subsystem_name": "Cooling Loop", "verified_spec": "Water-glycol 50/50", "preliminary_estimate": 1200.0, "is_estimate": true, "confidence": "high"}'
        mock_client.models.generate_content.return_value = mock_response

        service._client = mock_client

        result = service.generate_structured(
            prompt="Design cooling loop",
            response_model=MockEngineeringOutput,
        )

        self.assertIsInstance(result, MockEngineeringOutput)
        self.assertEqual(result.subsystem_name, "Cooling Loop")
        self.assertEqual(result.preliminary_estimate, 1200.0)

    @patch("app.services.gemini_service.settings")
    def test_invalid_json_response(self, mock_settings):
        """Verify GeminiResponseError is raised when the API returns unparseable text."""
        service = GeminiService(api_key="test-key", mock_mode=False)
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.text = "This is not valid JSON string."
        mock_client.models.generate_content.return_value = mock_response
        service._client = mock_client

        with self.assertRaises(GeminiResponseError) as cm:
            service.generate_structured(
                prompt="Test prompt",
                response_model=MockEngineeringOutput,
            )
        self.assertIn("not valid JSON", str(cm.exception))

    @patch("app.services.gemini_service.settings")
    def test_schema_mismatch_response(self, mock_settings):
        """Verify GeminiResponseError is raised when JSON structure does not match Pydantic schema."""
        service = GeminiService(api_key="test-key", mock_mode=False)
        mock_client = MagicMock()
        mock_response = MagicMock()
        # Missing required field 'preliminary_estimate'
        mock_response.text = '{"subsystem_name": "Incomplete Module", "verified_spec": "None"}'
        mock_client.models.generate_content.return_value = mock_response
        service._client = mock_client

        with self.assertRaises(GeminiResponseError) as cm:
            service.generate_structured(
                prompt="Test prompt",
                response_model=MockEngineeringOutput,
            )
        self.assertIn("failed schema validation", str(cm.exception))

    @patch("app.services.gemini_service.settings")
    def test_rate_limit_error_handling(self, mock_settings):
        """Verify GeminiRateLimitError is raised on 429 / resource exhausted errors."""
        service = GeminiService(api_key="test-key", mock_mode=False)
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception("429 ResourceExhausted: Quota exceeded")
        service._client = mock_client

        with self.assertRaises(GeminiRateLimitError):
            service.generate_text("Test rate limit")

    @patch("app.services.gemini_service.settings")
    def test_network_error_handling(self, mock_settings):
        """Verify GeminiNetworkError is raised on network connection failures."""
        service = GeminiService(api_key="test-key", mock_mode=False)
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception("Failed to connect to host: connection refused")
        service._client = mock_client

        with self.assertRaises(GeminiNetworkError):
            service.generate_text("Test network failure")

    @patch("app.services.gemini_service.settings")
    def test_auth_error_handling(self, mock_settings):
        """Verify GeminiConfigError is raised when API returns 401 unauthenticated."""
        service = GeminiService(api_key="test-key", mock_mode=False)
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception("401 Invalid API key provided")
        service._client = mock_client

        with self.assertRaises(GeminiConfigError):
            service.generate_text("Test invalid key")


if __name__ == "__main__":
    unittest.main()

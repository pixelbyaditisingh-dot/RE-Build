import json
import logging
from typing import Any, Dict, Optional, Type, TypeVar
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class GeminiServiceError(Exception):
    """Base exception for Gemini AI service errors."""
    def __init__(self, message: str, error_code: str = "GEMINI_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class GeminiConfigError(GeminiServiceError):
    """Raised when the Gemini API key is missing or invalid."""
    def __init__(self, message: str = "Gemini API key is not configured."):
        super().__init__(message, error_code="MISSING_API_KEY")


class GeminiRateLimitError(GeminiServiceError):
    """Raised when API quota or rate limit is exceeded."""
    def __init__(self, message: str = "Gemini API rate limit or quota exceeded."):
        super().__init__(message, error_code="RATE_LIMIT_EXCEEDED")


class GeminiNetworkError(GeminiServiceError):
    """Raised when connection or network error occurs."""
    def __init__(self, message: str = "Network error connecting to Gemini API."):
        super().__init__(message, error_code="NETWORK_ERROR")


class GeminiResponseError(GeminiServiceError):
    """Raised when model returns an empty, invalid, or unparseable response."""
    def __init__(self, message: str = "Failed to parse valid structured response from Gemini."):
        super().__init__(message, error_code="INVALID_RESPONSE")


class GeminiService:
    """Service to interact with Google Gemini AI using the official google-genai SDK.
    
    Provides:
    - Safe client initialization without leaking keys.
    - Support for mock mode during testing or dry runs.
    - Structured JSON output generation with Pydantic validation.
    - Strict engineering disclaimers to prevent hallucination.
    """

    # System instruction ensuring facts and estimates remain separated
    SYSTEM_INSTRUCTION = (
        "You are an expert Principal Industrial R&D Engineer assisting on the RE:BUILD platform.\n"
        "STRICT GROUNDING RULES:\n"
        "1. Never invent or hallucinate engineering facts, component specifications, standards, or citations.\n"
        "2. Clearly distinguish between verified technical evidence (found directly in provided source documents) "
        "and AI-generated preliminary estimates, assumptions, or recommendations.\n"
        "3. When prices, materials, or tolerances are estimated, explicitly flag them as preliminary estimates with high uncertainty.\n"
        "4. Respond with valid JSON matching the requested structure."
    )

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        mock_mode: bool = False,
    ):
        self._api_key = api_key
        self._model_name = model_name
        self.mock_mode = mock_mode
        self._client = None

    @property
    def api_key(self) -> Optional[str]:
        # If api_key was explicitly passed to constructor (even empty string or None), respect it;
        # otherwise fall back to settings.GEMINI_API_KEY
        if self._api_key is not None:
            return self._api_key or None
        return settings.GEMINI_API_KEY

    @property
    def model_name(self) -> str:
        return self._model_name or settings.GEMINI_MODEL

    def is_configured(self) -> bool:
        """Returns True if mock_mode is on or an API key is present."""
        if self.mock_mode:
            return True
        key = self.api_key
        return bool(key and key.strip())

    def _get_client(self):
        """Initializes and returns the official google-genai Client."""
        if self.mock_mode:
            return None

        if not self.is_configured():
            raise GeminiConfigError(
                "Gemini API key is not configured. Please set GEMINI_API_KEY in your environment or .env file."
            )

        if self._client is None:
            try:
                from google import genai
                # Pass api_key explicitly; do not log or print it
                self._client = genai.Client(api_key=self.api_key)
            except Exception as e:
                logger.error(f"Failed to initialize google-genai Client: {e}")
                raise GeminiConfigError(f"Failed to initialize Gemini client: {str(e)}")

        return self._client

    def generate_text(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
    ) -> str:
        """Generates raw text response with error handling."""
        if self.mock_mode:
            return f"[MOCK_RESPONSE] Response for prompt: {prompt[:40]}..."

        client = self._get_client()
        sys_inst = system_instruction or self.SYSTEM_INSTRUCTION

        try:
            from google.genai import types
            config = types.GenerateContentConfig(
                temperature=temperature,
                system_instruction=sys_inst,
            )
            response = client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )

            if not response or not response.text:
                raise GeminiResponseError("Gemini returned an empty response.")

            return response.text

        except GeminiServiceError:
            raise
        except Exception as e:
            self._handle_api_exception(e)

    def generate_structured(
        self,
        prompt: str,
        response_model: Type[T],
        system_instruction: Optional[str] = None,
        temperature: float = 0.1,
        mock_data: Optional[Dict[str, Any]] = None,
    ) -> T:
        """Generates structured output validated against a Pydantic model."""
        if self.mock_mode:
            if mock_data is not None:
                return response_model.model_validate(mock_data)
            # Default empty mock instantiation if model permits
            try:
                return response_model.model_validate({})
            except ValidationError:
                raise GeminiResponseError(
                    "Mock mode requires valid mock_data matching the Pydantic schema."
                )

        client = self._get_client()
        sys_inst = system_instruction or self.SYSTEM_INSTRUCTION

        try:
            from google.genai import types
            # Request JSON response format using the SDK
            config = types.GenerateContentConfig(
                temperature=temperature,
                system_instruction=sys_inst,
                response_mime_type="application/json",
                response_schema=response_model,
            )

            response = client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )

            if not response or not response.text:
                raise GeminiResponseError("Gemini returned an empty response.")

            raw_text = response.text.strip()
            # Clean possible markdown fence blocks if present
            if raw_text.startswith("```json"):
                raw_text = raw_text[7:]
            if raw_text.startswith("```"):
                raw_text = raw_text[3:]
            if raw_text.endswith("```"):
                raw_text = raw_text[:-3]
            raw_text = raw_text.strip()

            try:
                parsed_json = json.loads(raw_text)
            except json.JSONDecodeError as json_err:
                logger.error(f"Malformed JSON returned by Gemini: {json_err}")
                raise GeminiResponseError(f"Model response was not valid JSON: {str(json_err)}")

            # Validate against Pydantic model
            try:
                validated_model = response_model.model_validate(parsed_json)
                return validated_model
            except ValidationError as val_err:
                logger.error(f"Pydantic validation failed for model {response_model.__name__}: {val_err}")
                raise GeminiResponseError(
                    f"Generated output failed schema validation for {response_model.__name__}: {str(val_err)}"
                )

        except GeminiServiceError:
            raise
        except Exception as e:
            self._handle_api_exception(e)

    def _handle_api_exception(self, e: Exception) -> None:
        """Translates upstream SDK exceptions into domain-specific GeminiServiceErrors."""
        err_msg = str(e).lower()

        # Quota and rate limits (HTTP 429)
        if "429" in err_msg or "resource_exhausted" in err_msg or "quota" in err_msg:
            raise GeminiRateLimitError(
                "Gemini API rate limit or quota exceeded. Please retry after brief backoff."
            )

        # Invalid API key or permission denied (HTTP 401 / 403)
        if "401" in err_msg or "403" in err_msg or "api_key" in err_msg or "unauthenticated" in err_msg or "permission" in err_msg:
            raise GeminiConfigError(
                "Gemini API authentication failed. Please verify your GEMINI_API_KEY."
            )

        # Network / Connection / Timeout errors
        if "connection" in err_msg or "timeout" in err_msg or "failed to connect" in err_msg or "dns" in err_msg:
            raise GeminiNetworkError(
                f"Network error while connecting to Google Gemini API: {str(e)}"
            )

        # Fallback generic error
        raise GeminiServiceError(f"Gemini API error: {str(e)}")


# App-wide singleton instance
gemini_service = GeminiService()

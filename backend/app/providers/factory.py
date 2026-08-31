from decimal import Decimal

from app.core.config import Settings
from app.providers.interfaces import LLMProvider
from app.providers.openai_responses import OpenAIResponsesProvider


class ProviderConfigurationError(ValueError):
    pass


def create_llm_provider(settings: Settings, *, task: str) -> LLMProvider:
    if task == "screening":
        provider_name = settings.llm_cheap_provider
        model = settings.llm_cheap_model
    elif task == "research":
        provider_name = settings.llm_reasoning_provider
        model = settings.llm_reasoning_model
    elif task == "writing":
        provider_name = settings.llm_writing_provider
        model = settings.llm_writing_model
    else:
        raise ProviderConfigurationError(f"Unknown LLM task: {task}")

    if not provider_name or not model:
        raise ProviderConfigurationError(f"LLM provider/model is not configured for {task}")
    if provider_name.lower() != "openai":
        raise ProviderConfigurationError(
            f"Provider '{provider_name}' is not implemented; supported now: openai"
        )
    if not settings.openai_api_key:
        raise ProviderConfigurationError("OPENAI_API_KEY is not configured")

    return OpenAIResponsesProvider(
        api_key=settings.openai_api_key,
        model=model,
        api_base_url=settings.openai_api_base_url,
        input_cost_cny_per_million=Decimal(str(settings.openai_input_cost_cny_per_million)),
        output_cost_cny_per_million=Decimal(str(settings.openai_output_cost_cny_per_million)),
    )

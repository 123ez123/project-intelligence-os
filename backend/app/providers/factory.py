from decimal import Decimal

from app.core.config import Settings
from app.providers.interfaces import ImageProvider, LLMProvider
from app.providers.openai_responses import OpenAIResponsesProvider
from app.providers.runninghub import RunningHubProvider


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


def create_image_provider(settings: Settings) -> ImageProvider:
    """构建当前图片适配器；配置不完整时绝不降级成假成功。"""

    if settings.image_provider.lower() != "runninghub":
        raise ProviderConfigurationError(
            f"Provider '{settings.image_provider}' is not implemented; supported now: runninghub"
        )
    missing = [
        name
        for name, value in (
            ("RUNNINGHUB_API_KEY", settings.runninghub_api_key),
            ("RUNNINGHUB_WORKFLOW_ID", settings.runninghub_workflow_id),
            ("RUNNINGHUB_PROMPT_NODE_ID", settings.runninghub_prompt_node_id),
        )
        if not value
    ]
    if missing:
        raise ProviderConfigurationError(
            f"RunningHub is not configured: {', '.join(missing)}"
        )
    return RunningHubProvider(
        api_key=settings.runninghub_api_key,
        base_url=settings.runninghub_base_url,
        workflow_id=settings.runninghub_workflow_id,
        prompt_node_id=settings.runninghub_prompt_node_id,
        prompt_field_name=settings.runninghub_prompt_field_name,
        estimated_cost_cny=Decimal(str(settings.runninghub_estimated_cost_cny)),
        timeout_seconds=settings.runninghub_request_timeout_seconds,
        poll_max_retries=settings.runninghub_poll_max_retries,
    )

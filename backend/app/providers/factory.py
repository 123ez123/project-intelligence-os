from decimal import Decimal
from urllib.parse import urlsplit

from app.core.config import Settings
from app.providers.deepseek_responses import DeepSeekResponsesProvider
from app.providers.interfaces import ImageProvider, LLMProvider, ObjectStorageProvider
from app.providers.openai_responses import OpenAIResponsesProvider
from app.providers.runninghub import RunningHubProvider
from app.storage.local import LocalObjectStorageProvider
from app.storage.s3 import S3ObjectStorageProvider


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
    normalized_provider = provider_name.lower()
    if normalized_provider not in {"openai", "deepseek"}:
        raise ProviderConfigurationError(
            f"Provider '{provider_name}' is not implemented; supported now: openai, deepseek"
        )
    api_key = settings.llm_api_key(normalized_provider)
    if not api_key:
        raise ProviderConfigurationError(
            f"{normalized_provider.upper()}_API_KEY is not configured"
        )

    if normalized_provider == "deepseek":
        if (
            settings.deepseek_input_cost_cny_per_million <= 0
            or settings.deepseek_output_cost_cny_per_million <= 0
        ):
            raise ProviderConfigurationError(
                "DeepSeek input/output cost must be configured; unknown price is not free"
            )
        return DeepSeekResponsesProvider(
            api_key=api_key,
            model=model,
            api_base_url=settings.deepseek_api_base_url,
            input_cost_cny_per_million=Decimal(
                str(settings.deepseek_input_cost_cny_per_million)
            ),
            output_cost_cny_per_million=Decimal(
                str(settings.deepseek_output_cost_cny_per_million)
            ),
        )
    if (
        settings.openai_input_cost_cny_per_million <= 0
        or settings.openai_output_cost_cny_per_million <= 0
    ):
        raise ProviderConfigurationError(
            "OpenAI input/output cost must be configured; unknown price is not free"
        )
    return OpenAIResponsesProvider(
        api_key=api_key,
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
    mode = settings.runninghub_submit_mode.strip().lower()
    if mode not in {"model_api", "workflow"}:
        raise ProviderConfigurationError(
            "RUNNINGHUB_SUBMIT_MODE must be model_api or workflow"
        )
    required = [("RUNNINGHUB_API_KEY", settings.runninghub_api_key)]
    if mode == "workflow":
        required.extend(
            [
                ("RUNNINGHUB_WORKFLOW_ID", settings.runninghub_workflow_id),
                ("RUNNINGHUB_PROMPT_NODE_ID", settings.runninghub_prompt_node_id),
            ]
        )
    missing = [name for name, value in required if not value]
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
        submit_mode=mode,
        image_model=settings.runninghub_image_model,
        aspect_ratio=settings.runninghub_aspect_ratio,
        resolution=settings.runninghub_resolution,
    )


def create_object_storage_provider(settings: Settings) -> ObjectStorageProvider:
    """创建本地或 S3/R2 永久存储 Provider；配置不完整时直接失败。

    这里不能用临时 URL 冒充永久副本。图片归档是证据链的一部分，因此本地目录、
    来源白名单或远端凭据缺失时，都必须在真正下载/写入前暴露为配置错误。
    """

    provider_name = (settings.object_storage_provider or "").strip().lower()
    if not provider_name:
        raise ProviderConfigurationError("OBJECT_STORAGE_PROVIDER is not configured")
    if provider_name not in {"local", "s3", "r2"}:
        raise ProviderConfigurationError(
            f"Provider '{settings.object_storage_provider}' is not implemented; supported now: local, s3, r2"
        )

    try:
        allowed_hosts = settings.object_storage_allowed_host_list
    except ValueError as exc:
        raise ProviderConfigurationError(str(exc)) from exc
    if not allowed_hosts:
        raise ProviderConfigurationError(
            "Object storage is not configured: OBJECT_STORAGE_ALLOWED_HOSTS"
        )
    if provider_name == "local":
        try:
            return LocalObjectStorageProvider(root_path=settings.object_storage_local_path)
        except ValueError as exc:
            raise ProviderConfigurationError(str(exc)) from exc

    missing = [
        name
        for name, value in (
            ("OBJECT_STORAGE_BUCKET", settings.object_storage_bucket),
            ("OBJECT_STORAGE_REGION", settings.object_storage_region),
            ("OBJECT_STORAGE_ACCESS_KEY_ID", settings.object_storage_access_key_id),
            ("OBJECT_STORAGE_SECRET_ACCESS_KEY", settings.object_storage_secret_access_key),
        )
        if not str(value or "").strip()
    ]
    # R2 没有 AWS 默认端点，必须显式指定账户的 S3 兼容 URL。
    if provider_name == "r2" and not str(settings.object_storage_endpoint_url or "").strip():
        missing.append("OBJECT_STORAGE_ENDPOINT_URL")
    endpoint = str(settings.object_storage_endpoint_url or "").strip()
    if endpoint:
        parsed_endpoint = urlsplit(endpoint)
        if parsed_endpoint.scheme != "https" or not parsed_endpoint.hostname:
            raise ProviderConfigurationError(
                "OBJECT_STORAGE_ENDPOINT_URL must be an HTTPS URL"
            )
    if missing:
        raise ProviderConfigurationError(
            f"Object storage is not configured: {', '.join(missing)}"
        )

    return S3ObjectStorageProvider(
        bucket=settings.object_storage_bucket.strip(),
        region=settings.object_storage_region.strip(),
        endpoint_url=(settings.object_storage_endpoint_url or "").strip() or None,
        access_key_id=settings.object_storage_access_key_id.strip(),
        secret_access_key=settings.object_storage_secret_access_key.strip(),
        expected_bucket_owner=(settings.object_storage_expected_bucket_owner or "").strip() or None,
    )

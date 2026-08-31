from pydantic import BaseModel, ConfigDict, Field


class TelegramUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int


class TelegramChat(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int


class TelegramMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message_id: int
    chat: TelegramChat
    from_user: TelegramUser | None = Field(default=None, validation_alias="from")
    text: str | None = None


class TelegramUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    update_id: int
    message: TelegramMessage | None = None

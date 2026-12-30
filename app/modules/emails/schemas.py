"""Validated input retaining the existing to/recipients and attachmentIds API."""
import re
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

TextSubject = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200)]
TextContent = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=10000)]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

class SendEmailInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    to: list[str] = Field(default_factory=list, max_length=100)
    recipients: list[str] = Field(default_factory=list, max_length=100)
    subject: TextSubject
    content: TextContent
    attachmentIds: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("to", "recipients", mode="before")
    @classmethod
    def parse_recipients(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            parts = [part for part in re.split(r"[,;，；\s]+", value) if part]
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            parts = [part.strip() for part in value]
        else:
            raise ValueError("收件人必须为字符串或字符串列表")
        if len(parts) > 100:
            raise ValueError("最多 100 位收件人")
        return parts

    @field_validator("attachmentIds", mode="before")
    @classmethod
    def parse_attachments(cls, value):
        if value is None:
            return []
        if not isinstance(value, list) or len(value) > 100:
            raise ValueError("附件必须为列表且最多 100 项")
        if any(isinstance(item, bool) or not isinstance(item, (str, int)) for item in value):
            raise ValueError("附件 ID 必须为字符串或整数")
        return [str(item) for item in value]

    @model_validator(mode="after")
    def validate_addresses(self):
        selected = self.to or self.recipients
        if not selected or any(not EMAIL_RE.fullmatch(addr) for addr in selected):
            raise ValueError("请输入有效的收件人邮箱")
        self.to = list(dict.fromkeys(selected))
        self.attachmentIds = list(dict.fromkeys(self.attachmentIds))
        return self

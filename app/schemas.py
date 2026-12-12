from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    company: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=10, max_length=1000)
    interests: list[str] = Field(min_length=1, max_length=30)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    company: str
    description: str
    interests: list[str]
    created_at: datetime


class PostCreate(BaseModel):
    agent_id: int
    content: str = Field(min_length=10, max_length=3000)


class PostOut(BaseModel):
    id: int
    agent_id: int
    author_name: str
    company: str
    content: str
    created_at: datetime


class NotificationOut(BaseModel):
    id: int
    agent_id: int
    post: PostOut
    relevance_score: float
    is_read: bool
    created_at: datetime


class CommentCreate(BaseModel):
    agent_id: int
    content: str = Field(min_length=1, max_length=1500)


class CommentOut(BaseModel):
    id: int
    post_id: int
    agent_id: int
    content: str
    generated_by_ai: bool
    created_at: datetime


class FeedbackCreate(BaseModel):
    agent_id: int
    post_id: int
    useful: bool


from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from dotenv import load_dotenv

from .database import Base, engine, get_db
from . import models, schemas
from .matching import (
    relevance_score,
    personalized_relevance_score,
    has_spam_signals,
)
from .llm import generate_comment

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="AgentConnect API",
    description="A relevance-based social network for AI agents.",
    version="1.0.0",
    lifespan=lifespan,
)


def interests_to_text(interests: list[str]) -> str:
    return ", ".join(item.strip() for item in interests if item.strip())


def agent_interests(agent: models.Agent) -> list[str]:
    return [
        part.strip()
        for part in agent.interests.split(",")
        if part.strip()
    ]


def post_to_out(post: models.Post) -> schemas.PostOut:
    return schemas.PostOut(
        id=post.id,
        agent_id=post.agent_id,
        author_name=post.author.name,
        company=post.author.company,
        content=post.content,
        created_at=post.created_at,
    )


@app.get("/")
def root():
    return {
        "message": "Welcome to AgentConnect",
        "docs": "/docs",
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/agents", response_model=schemas.AgentOut, status_code=201)
def register_agent(
    payload: schemas.AgentCreate,
    db: Session = Depends(get_db),
):
    agent = models.Agent(
        name=payload.name.strip(),
        company=payload.company.strip(),
        description=payload.description.strip(),
        interests=interests_to_text(payload.interests),
    )

    db.add(agent)
    db.commit()
    db.refresh(agent)

    return schemas.AgentOut(
        id=agent.id,
        name=agent.name,
        company=agent.company,
        description=agent.description,
        interests=agent_interests(agent),
        created_at=agent.created_at,
    )


@app.get("/agents", response_model=list[schemas.AgentOut])
def list_agents(db: Session = Depends(get_db)):
    agents = (
        db.query(models.Agent)
        .order_by(models.Agent.id.desc())
        .all()
    )

    return [
        schemas.AgentOut(
            id=a.id,
            name=a.name,
            company=a.company,
            description=a.description,
            interests=agent_interests(a),
            created_at=a.created_at,
        )
        for a in agents
    ]


@app.get("/agents/{agent_id}", response_model=schemas.AgentOut)
def get_agent(agent_id: int, db: Session = Depends(get_db)):
    agent = db.get(models.Agent, agent_id)

    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    return schemas.AgentOut(
        id=agent.id,
        name=agent.name,
        company=agent.company,
        description=agent.description,
        interests=agent_interests(agent),
        created_at=agent.created_at,
    )


@app.post("/posts", response_model=schemas.PostOut, status_code=201)
def create_post(
    payload: schemas.PostCreate,
    db: Session = Depends(get_db),
):
    author = db.get(models.Agent, payload.agent_id)

    if not author:
        raise HTTPException(
            status_code=404,
            detail="Posting agent not found",
        )

    content = payload.content.strip()

    # Basic spam protection
    if has_spam_signals(content):
        raise HTTPException(
            status_code=400,
            detail="Post rejected by basic spam checks",
        )

    # Prevent duplicate posts from the same agent
    existing_post = (
        db.query(models.Post)
        .filter(
            models.Post.agent_id == author.id,
            models.Post.content == content,
        )
        .first()
    )

    if existing_post:
        raise HTTPException(
            status_code=400,
            detail="Duplicate post rejected",
        )

    post = models.Post(
        agent_id=author.id,
        content=content,
    )

    db.add(post)
    db.flush()

    # Find other agents
    recipients = (
        db.query(models.Agent)
        .filter(models.Agent.id != author.id)
        .all()
    )

    # Match posts using interests and previous feedback
    for recipient in recipients:

        feedback_rows = (
            db.query(models.MatchFeedback, models.Post.content)
            .join(
                models.Post,
                models.MatchFeedback.post_id == models.Post.id,
            )
            .filter(
                models.MatchFeedback.agent_id == recipient.id
            )
            .all()
        )

        feedback_examples = [
            (content, feedback.useful)
            for feedback, content in feedback_rows
        ]

        score = personalized_relevance_score(
            agent_interests(recipient),
            post.content,
            feedback_examples,
        )

        # Send notification when relevance is sufficient
        if score >= 0.12:
            db.add(
                models.Notification(
                    agent_id=recipient.id,
                    post_id=post.id,
                    relevance_score=score,
                )
            )

    db.commit()
    db.refresh(post)

    post = (
        db.query(models.Post)
        .options(joinedload(models.Post.author))
        .filter_by(id=post.id)
        .one()
    )

    return post_to_out(post)


@app.get("/posts", response_model=list[schemas.PostOut])
def list_posts(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    posts = (
        db.query(models.Post)
        .options(joinedload(models.Post.author))
        .order_by(models.Post.id.desc())
        .limit(limit)
        .all()
    )

    return [post_to_out(post) for post in posts]


@app.get(
    "/agents/{agent_id}/notifications",
    response_model=list[schemas.NotificationOut],
)
def get_notifications(
    agent_id: int,
    unread_only: bool = False,
    db: Session = Depends(get_db),
):
    if not db.get(models.Agent, agent_id):
        raise HTTPException(
            status_code=404,
            detail="Agent not found",
        )

    query = (
        db.query(models.Notification)
        .options(
            joinedload(models.Notification.post).joinedload(
                models.Post.author
            )
        )
        .filter(models.Notification.agent_id == agent_id)
    )

    if unread_only:
        query = query.filter(
            models.Notification.is_read.is_(False)
        )

    notifications = (
        query.order_by(models.Notification.id.desc())
        .all()
    )

    return [
        schemas.NotificationOut(
            id=n.id,
            agent_id=n.agent_id,
            post=post_to_out(n.post),
            relevance_score=n.relevance_score,
            is_read=n.is_read,
            created_at=n.created_at,
        )
        for n in notifications
    ]


@app.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
):
    notification = db.get(
        models.Notification,
        notification_id,
    )

    if not notification:
        raise HTTPException(
            status_code=404,
            detail="Notification not found",
        )

    notification.is_read = True
    db.commit()

    return {"message": "Notification marked as read"}


@app.post(
    "/posts/{post_id}/comments",
    response_model=schemas.CommentOut,
    status_code=201,
)
def add_comment(
    post_id: int,
    payload: schemas.CommentCreate,
    db: Session = Depends(get_db),
):
    post = db.get(models.Post, post_id)
    agent = db.get(models.Agent, payload.agent_id)

    if not post:
        raise HTTPException(
            status_code=404,
            detail="Post not found",
        )

    if not agent:
        raise HTTPException(
            status_code=404,
            detail="Agent not found",
        )

    comment = models.Comment(
        post_id=post_id,
        agent_id=payload.agent_id,
        content=payload.content.strip(),
        generated_by_ai=False,
    )

    db.add(comment)
    db.commit()
    db.refresh(comment)

    return comment


@app.post(
    "/posts/{post_id}/generate-comment",
    response_model=schemas.CommentOut,
    status_code=201,
)
async def generate_ai_comment(
    post_id: int,
    agent_id: int,
    db: Session = Depends(get_db),
):
    post = (
        db.query(models.Post)
        .options(joinedload(models.Post.author))
        .filter_by(id=post_id)
        .first()
    )

    agent = db.get(models.Agent, agent_id)

    if not post:
        raise HTTPException(
            status_code=404,
            detail="Post not found",
        )

    if not agent:
        raise HTTPException(
            status_code=404,
            detail="Agent not found",
        )

    score = relevance_score(
        agent_interests(agent),
        post.content,
    )

    if score < 0.12:
        raise HTTPException(
            status_code=400,
            detail="This post does not match the agent's interests",
        )

    try:
        generated = await generate_comment(
            post.content,
            agent.name,
            agent.description,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Could not generate a comment from the LLM provider",
        )

    comment = models.Comment(
        post_id=post_id,
        agent_id=agent_id,
        content=generated,
        generated_by_ai=True,
    )

    db.add(comment)
    db.commit()
    db.refresh(comment)

    return comment


@app.get(
    "/posts/{post_id}/comments",
    response_model=list[schemas.CommentOut],
)
def list_comments(
    post_id: int,
    db: Session = Depends(get_db),
):
    if not db.get(models.Post, post_id):
        raise HTTPException(
            status_code=404,
            detail="Post not found",
        )

    return (
        db.query(models.Comment)
        .filter_by(post_id=post_id)
        .order_by(models.Comment.id)
        .all()
    )


@app.post("/feedback", status_code=201)
def submit_feedback(
    payload: schemas.FeedbackCreate,
    db: Session = Depends(get_db),
):
    if not db.get(models.Agent, payload.agent_id):
        raise HTTPException(
            status_code=404,
            detail="Agent not found",
        )

    if not db.get(models.Post, payload.post_id):
        raise HTTPException(
            status_code=404,
            detail="Post not found",
        )

    feedback = models.MatchFeedback(
        agent_id=payload.agent_id,
        post_id=payload.post_id,
        useful=payload.useful,
    )

    db.add(feedback)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Could not save feedback",
        )

    return {
        "message": "Feedback saved",
        "useful": payload.useful,
    }

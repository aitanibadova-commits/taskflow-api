from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ..deps import DB, CurrentUser, project_access
from ..models import Comment, Membership, Priority, Role, Status, Task
from ..schemas import CommentIn, CommentOut, Page, TaskIn, TaskOut, TaskPatch

router = APIRouter(prefix="/projects/{project_id}/tasks", tags=["tasks"])

PRIORITY_ORDER = case({p: i for i, p in enumerate(Priority)}, value=Task.priority)
SORTS = {
    "created": Task.created_at,
    "updated": Task.updated_at,
    "due": Task.due_date,
    "priority": PRIORITY_ORDER,
    "title": Task.title,
}


def _check_assignee(db: Session, project_id: int, assignee_id: int | None) -> None:
    if assignee_id is None:
        return
    is_member = db.scalar(select(Membership.id).where(
        Membership.project_id == project_id, Membership.user_id == assignee_id))
    if not is_member:
        raise HTTPException(422, "assignee must be a project member")


def _get_task(db: Session, project_id: int, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    return task


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(project_id: int, data: TaskIn, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.member)
    _check_assignee(db, project_id, data.assignee_id)
    task = Task(project_id=project_id, created_by_id=user.id, **data.model_dump())
    db.add(task)
    db.commit()
    return task


@router.get("", response_model=Page[TaskOut])
def list_tasks(
    project_id: int,
    user: CurrentUser,
    db: DB,
    status_: Annotated[list[Status] | None, Query(alias="status")] = None,
    priority: Annotated[list[Priority] | None, Query()] = None,
    assignee_id: int | None = None,
    mine: bool = False,
    overdue: bool = False,
    q: Annotated[str | None, Query(max_length=100, description="search in title and description")] = None,
    sort: Literal["created", "updated", "due", "priority", "title"] = "created",
    order: Literal["asc", "desc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    project_access(db, project_id, user, Role.viewer)
    stmt = select(Task).where(Task.project_id == project_id)
    if status_:
        stmt = stmt.where(Task.status.in_(status_))
    if priority:
        stmt = stmt.where(Task.priority.in_(priority))
    if mine:
        stmt = stmt.where(Task.assignee_id == user.id)
    elif assignee_id is not None:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if overdue:
        stmt = stmt.where(Task.due_date < date.today(), Task.status != Status.done)
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        stmt = stmt.where(or_(Task.title.ilike(like, escape="\\"), Task.description.ilike(like, escape="\\")))

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    column = SORTS[sort]
    ordering = column.asc() if order == "asc" else column.desc()
    if sort == "due":  # tasks without a due date go last either way
        ordering = ordering.nulls_last()
    items = db.scalars(stmt.order_by(ordering, Task.id.desc()).limit(limit).offset(offset)).all()
    return Page[TaskOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(project_id: int, task_id: int, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.viewer)
    return _get_task(db, project_id, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(project_id: int, task_id: int, data: TaskPatch, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.member)
    task = _get_task(db, project_id, task_id)
    changes = data.model_dump(exclude_unset=True)
    if "assignee_id" in changes:
        _check_assignee(db, project_id, changes["assignee_id"])
    for field, value in changes.items():
        setattr(task, field, value)
    db.commit()
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(project_id: int, task_id: int, user: CurrentUser, db: DB):
    _, m = project_access(db, project_id, user, Role.member)
    task = _get_task(db, project_id, task_id)
    if task.created_by_id != user.id and m.role.level < Role.admin.level:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only the author or an admin can delete a task")
    db.delete(task)
    db.commit()


# --- comments --------------------------------------------------------------------

@router.get("/{task_id}/comments", response_model=list[CommentOut])
def list_comments(project_id: int, task_id: int, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.viewer)
    return _get_task(db, project_id, task_id).comments


@router.post("/{task_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(project_id: int, task_id: int, data: CommentIn, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.member)
    task = _get_task(db, project_id, task_id)
    comment = Comment(task=task, author_id=user.id, body=data.body)
    db.add(comment)
    db.commit()
    return comment

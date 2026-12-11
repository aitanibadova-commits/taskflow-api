from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from ..deps import DB, CurrentUser, project_access
from ..models import Membership, Priority, Project, Role, Status, Task, User
from ..schemas import MemberIn, MemberOut, ProjectIn, ProjectOut, ProjectPatch, ProjectStats

router = APIRouter(prefix="/projects", tags=["projects"])


def _out(project: Project, role: Role) -> ProjectOut:
    return ProjectOut.model_validate(project).model_copy(update={"role": role})


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectIn, user: CurrentUser, db: DB):
    project = Project(name=data.name, description=data.description)
    project.members.append(Membership(user=user, role=Role.owner))
    db.add(project)
    db.commit()
    return _out(project, Role.owner)


@router.get("", response_model=list[ProjectOut])
def list_projects(user: CurrentUser, db: DB):
    rows = db.execute(
        select(Project, Membership.role)
        .join(Membership, Membership.project_id == Project.id)
        .where(Membership.user_id == user.id)
        .order_by(Project.created_at.desc(), Project.id.desc())
    ).all()
    return [_out(p, role) for p, role in rows]


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, user: CurrentUser, db: DB):
    project, m = project_access(db, project_id, user, Role.viewer)
    return _out(project, m.role)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, data: ProjectPatch, user: CurrentUser, db: DB):
    project, m = project_access(db, project_id, user, Role.admin)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.commit()
    return _out(project, m.role)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, user: CurrentUser, db: DB):
    project, _ = project_access(db, project_id, user, Role.owner)
    db.delete(project)
    db.commit()


# --- members ---------------------------------------------------------------------

@router.get("/{project_id}/members", response_model=list[MemberOut])
def list_members(project_id: int, user: CurrentUser, db: DB):
    project, _ = project_access(db, project_id, user, Role.viewer)
    return [MemberOut(user_id=m.user.id, email=m.user.email, name=m.user.name, role=m.role)
            for m in sorted(project.members, key=lambda m: (-m.role.level, m.user.name))]


@router.post("/{project_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(project_id: int, data: MemberIn, user: CurrentUser, db: DB):
    project, me = project_access(db, project_id, user, Role.admin)
    if data.role.level >= me.role.level:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cannot grant a role equal to or above your own")
    invitee = db.scalar(select(User).where(User.email == data.email.lower()))
    if invitee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no user with this email")
    if any(m.user_id == invitee.id for m in project.members):
        raise HTTPException(status.HTTP_409_CONFLICT, "already a member")
    m = Membership(user=invitee, project=project, role=data.role)
    db.add(m)
    db.commit()
    return MemberOut(user_id=invitee.id, email=invitee.email, name=invitee.name, role=m.role)


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(project_id: int, user_id: int, user: CurrentUser, db: DB):
    project, me = project_access(db, project_id, user, Role.viewer)
    target = next((m for m in project.members if m.user_id == user_id), None)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not a member")
    leaving_self = target.user_id == user.id
    if target.role == Role.owner:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "the owner cannot be removed; delete the project instead")
    if not leaving_self and (me.role.level < Role.admin.level or target.role.level >= me.role.level):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "not allowed to remove this member")
    db.delete(target)
    db.commit()


# --- stats -----------------------------------------------------------------------

@router.get("/{project_id}/stats", response_model=ProjectStats)
def project_stats(project_id: int, user: CurrentUser, db: DB):
    project_access(db, project_id, user, Role.viewer)
    by_status = dict(db.execute(
        select(Task.status, func.count()).where(Task.project_id == project_id).group_by(Task.status)).all())
    by_priority = dict(db.execute(
        select(Task.priority, func.count()).where(Task.project_id == project_id).group_by(Task.priority)).all())
    overdue = db.scalar(select(func.count()).where(
        Task.project_id == project_id, Task.status != Status.done, Task.due_date < date.today())) or 0
    total = sum(by_status.values())
    return ProjectStats(
        total=total,
        by_status={s: by_status.get(s, 0) for s in Status},
        by_priority={p: by_priority.get(p, 0) for p in Priority},
        overdue=overdue,
        completion_rate=round(by_status.get(Status.done, 0) / total, 3) if total else 0.0,
    )

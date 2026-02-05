from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from uuid import UUID

from app.db.session import get_db
from app.schemas.tasks import TaskCreate, TaskResponse, TaskUpdate
from app.services.task_service import TaskService
from app.db.models import TaskStatus

router = APIRouter()

@router.post("/", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
async def create_task(task: TaskCreate, db: AsyncSession = Depends(get_db)):
    return await TaskService.create_task(db, task)

@router.get("/", response_model=List[TaskResponse])
async def read_tasks(
    skip: int = 0, 
    limit: int = 10, 
    status: Optional[TaskStatus] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    return await TaskService.get_all_tasks(db, skip, limit, status)

@router.get("/{task_id}", response_model=TaskResponse)
async def read_task(task_id: UUID, db: AsyncSession = Depends(get_db)):
    task = await TaskService.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

@router.post("/{task_id}", response_model=TaskResponse)
async def update_task(task_id: UUID, task_update: TaskUpdate, db: AsyncSession = Depends(get_db)):
    task = await TaskService.update_task(db, task_id, task_update)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: UUID, db: AsyncSession = Depends(get_db)):
    success = await TaskService.delete_task(db, task_id)
    if not success:
        raise HTTPException(status_code=404, detail="Task not found")
    return None
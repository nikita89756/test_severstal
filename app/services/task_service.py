import json
from uuid import UUID
from typing import List, Optional
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update, delete
from redis import asyncio as aioredis
from redis.exceptions import RedisError
import logging

from app.db.models import Task, TaskStatus
from app.schemas.tasks import TaskCreate, TaskUpdate, TaskResponse
from app.core.config import settings

logger = logging.getLogger(__name__)

class CustomJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


def json_dumps(obj) -> str:
    return json.dumps(obj, cls=CustomJSONEncoder)

class RedisCache:
    def __init__(self, redis_url: str):
        self._redis: Optional[aioredis.Redis] = None
        self.redis_url = redis_url
        self.enabled = True
    
    async def get_client(self) -> aioredis.Redis:
        if self._redis is None:
            self._redis = await aioredis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2
            )
        return self._redis
    
    async def get(self, key: str) -> Optional[str]:
        if not self.enabled:
            return None
        
        try:
            redis = await self.get_client()
            return await redis.get(key)
        except RedisError as e:
            logger.warning(f"Redis GET failed for {key}: {e}")
            return None
    
    async def set(self, key: str, value: str, ttl: int) -> bool:
        if not self.enabled:
            return False
        
        try:
            redis = await self.get_client()
            await redis.setex(key, ttl, value)
            return True
        except RedisError as e:
            logger.warning(f"Redis SET failed for {key}: {e}")
            return False
    
    async def delete(self, *keys: str) -> bool:
        if not self.enabled or not keys:
            return False
        
        try:
            redis = await self.get_client()
            await redis.delete(*keys)
            return True
        except RedisError as e:
            logger.warning(f"Redis DELETE failed: {e}")
            return False
    
    async def delete_pattern(self, pattern: str) -> int:
        if not self.enabled:
            return 0
        
        try:
            redis = await self.get_client()
            keys = []
            async for key in redis.scan_iter(match=pattern):
                keys.append(key)
            
            if keys:
                return await redis.delete(*keys)
            return 0
        except RedisError as e:
            logger.warning(f"Redis DELETE_PATTERN failed for {pattern}: {e}")
            return 0
    
    async def close(self):
        if self._redis:
            await self._redis.close()

cache = RedisCache(settings.get_redis_url())

class TaskService:
    
    CACHE_TTL = settings.CACHE_TTL
    
    @staticmethod
    def _task_key(task_id: UUID) -> str:
        return f"task:{task_id}"
    
    @staticmethod
    def _list_key(skip: int, limit: int, status: Optional[TaskStatus]) -> str:
        status_str = status.value if status else "all"
        return f"tasks:{skip}:{limit}:{status_str}"
    
    @staticmethod
    async def get_task(db: AsyncSession, task_id: UUID) -> Optional[TaskResponse]:

        cache_key = TaskService._task_key(task_id)

        cached = await cache.get(cache_key)
        if cached:
            logger.debug(f"Cache HIT: {cache_key}")
            data = json.loads(cached)
            return TaskResponse(**data)
        
        logger.debug(f"Cache MISS: {cache_key}")

        result = await db.execute(select(Task).where(Task.id == task_id))
        task = result.scalars().first()
        
        if not task:
            return None
        task_response = TaskResponse.model_validate(task)
        await cache.set(
            cache_key,
            task_response.model_dump_json(), 
            ttl=TaskService.CACHE_TTL
        )
        
        return task_response
    
    @staticmethod
    async def get_all_tasks(
        db: AsyncSession,
        skip: int = 0,
        limit: int = 10,
        status: Optional[TaskStatus] = None
    ) -> List[TaskResponse]:
        cache_key = TaskService._list_key(skip, limit, status)

        cached = await cache.get(cache_key)
        if cached:
            logger.debug(f"Cache HIT: {cache_key}")
            data = json.loads(cached)
            return [TaskResponse(**item) for item in data]
        
        logger.debug(f"Cache MISS: {cache_key}")

        query = select(Task).offset(skip).limit(limit)
        if status:
            query = query.where(Task.status == status)
        
        result = await db.execute(query)
        tasks = result.scalars().all()

        task_responses = [TaskResponse.model_validate(t) for t in tasks]

        tasks_data = [t.model_dump(mode='json') for t in task_responses]
        
        await cache.set(
            cache_key,
            json_dumps(tasks_data),
            ttl=TaskService.CACHE_TTL // 2
        )
        
        return task_responses
    
    @staticmethod
    async def create_task(db: AsyncSession, task_in: TaskCreate) -> TaskResponse:
        new_task = Task(**task_in.model_dump())
        db.add(new_task)
        await db.commit()
        await db.refresh(new_task)

        await cache.delete_pattern("tasks:*")
        
        return TaskResponse.model_validate(new_task)
    
    @staticmethod
    async def update_task(
        db: AsyncSession,
        task_id: UUID,
        task_in: TaskUpdate
    ) -> Optional[TaskResponse]:
        query = (update(Task).where(Task.id == task_id).values(**task_in.model_dump(exclude_unset=True)).returning(Task))
        result = await db.execute(query)
        updated_task = result.scalars().first()
        
        if not updated_task:
            return None
        
        await db.commit()
        
        await cache.delete(TaskService._task_key(task_id))
        await cache.delete_pattern("tasks:*")
        
        return TaskResponse.model_validate(updated_task)
    
    @staticmethod
    async def delete_task(db: AsyncSession, task_id: UUID) -> bool:
        result = await db.execute(delete(Task).where(Task.id == task_id))
        await db.commit()
        
        if result.rowcount > 0:
            await cache.delete(TaskService._task_key(task_id))
            await cache.delete_pattern("tasks:*")
            return True
        
        return False


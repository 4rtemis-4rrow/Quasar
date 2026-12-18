"""DataLoader for batching and caching"""

from typing import List, Callable, Any, Dict, Optional, TypeVar, Generic
import asyncio
from collections import defaultdict

T = TypeVar('T')
K = TypeVar('K')


class DataLoader(Generic[K, T]):
    """
    DataLoader for batching and caching requests.
    
    Solves N+1 query problem by batching multiple loads into single request.
    
    Example:
        async def batch_load_users(ids: List[int]) -> List[User]:
            users = await db.query("SELECT * FROM users WHERE id IN (?)", ids)
            return [users_by_id[id] for id in ids]
        
        user_loader = DataLoader(batch_load_users)
        
        # These will be batched into single database query
        user1 = await user_loader.load(1)
        user2 = await user_loader.load(2)
        user3 = await user_loader.load(3)
    """
    
    def __init__(
        self,
        batch_load_fn: Callable[[List[K]], Any],
        cache: bool = True,
        max_batch_size: int = 100,
    ):
        self.batch_load_fn = batch_load_fn
        self.cache_enabled = cache
        self.max_batch_size = max_batch_size
        
        self._cache: Dict[K, T] = {}
        self._queue: List[tuple[K, asyncio.Future]] = []
        self._batch_scheduled = False
    
    async def load(self, key: K) -> T:
        """Load single item by key"""
        # Check cache
        if self.cache_enabled and key in self._cache:
            return self._cache[key]
        
        # Create future for this load
        future: asyncio.Future = asyncio.Future()
        
        # Add to queue
        self._queue.append((key, future))
        
        # Schedule batch if not already scheduled
        if not self._batch_scheduled:
            self._batch_scheduled = True
            asyncio.create_task(self._dispatch_batch())
        
        # Wait for result
        return await future
    
    async def load_many(self, keys: List[K]) -> List[T]:
        """Load multiple items"""
        tasks = [self.load(key) for key in keys]
        return await asyncio.gather(*tasks)
    
    def prime(self, key: K, value: T) -> None:
        """Prime cache with value"""
        if self.cache_enabled:
            self._cache[key] = value
    
    def clear(self, key: Optional[K] = None) -> None:
        """Clear cache for key or all keys"""
        if key is None:
            self._cache.clear()
        elif key in self._cache:
            del self._cache[key]
    
    async def _dispatch_batch(self):
        """Dispatch queued loads as batch"""
        # Wait for event loop tick to collect all loads
        await asyncio.sleep(0)
        
        self._batch_scheduled = False
        
        if not self._queue:
            return
        
        # Take queued loads
        queue = self._queue
        self._queue = []
        
        # Split into batches if needed
        while queue:
            batch = queue[:self.max_batch_size]
            queue = queue[self.max_batch_size:]
            
            await self._dispatch_single_batch(batch)
    
    async def _dispatch_single_batch(self, batch: List[tuple[K, asyncio.Future]]):
        """Dispatch single batch"""
        keys = [key for key, _ in batch]
        futures = [future for _, future in batch]
        
        try:
            # Call batch load function
            if asyncio.iscoroutinefunction(self.batch_load_fn):
                values = await self.batch_load_fn(keys)
            else:
                values = self.batch_load_fn(keys)
            
            # Ensure we got right number of values
            if len(values) != len(keys):
                raise ValueError(
                    f"Batch function returned {len(values)} values for {len(keys)} keys"
                )
            
            # Resolve futures and update cache
            for key, value, future in zip(keys, values, futures):
                if self.cache_enabled:
                    self._cache[key] = value
                
                if not future.done():
                    future.set_result(value)
        
        except Exception as e:
            # Reject all futures
            for future in futures:
                if not future.done():
                    future.set_exception(e)


class DataLoaderRegistry:
    """
    Registry for managing multiple DataLoaders.
    
    Useful in GraphQL context to have per-request DataLoaders.
    """
    
    def __init__(self):
        self._loaders: Dict[str, DataLoader] = {}
    
    def register(self, name: str, loader: DataLoader) -> None:
        """Register DataLoader"""
        self._loaders[name] = loader
    
    def get(self, name: str) -> Optional[DataLoader]:
        """Get DataLoader by name"""
        return self._loaders.get(name)
    
    def clear_all(self) -> None:
        """Clear all caches"""
        for loader in self._loaders.values():
            loader.clear()


# Decorator for creating DataLoaders
def dataloader(
    cache: bool = True,
    max_batch_size: int = 100,
):
    """
    Decorator to create DataLoader from batch function.
    
    Example:
        @dataloader()
        async def load_users(ids: List[int]) -> List[User]:
            return await db.query_users(ids)
    """
    def decorator(batch_fn: Callable):
        return DataLoader(batch_fn, cache=cache, max_batch_size=max_batch_size)
    
    return decorator

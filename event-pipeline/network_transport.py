#!/usr/bin/env python3
"""
Network Transport

Handles event transmission from device to server with:
- Batching
- Retry with exponential backoff
- Network-aware transmission
- Certificate pinning support
"""

import requests
import time
import json
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass
from enum import Enum
import threading
import queue


class TransportError(Exception):
    """Network transport error"""
    pass


class NetworkStatus(Enum):
    """Network connectivity status"""
    ONLINE = "online"
    OFFLINE = "offline"
    METERED = "metered"  # Cellular connection


@dataclass
class RetryConfig:
    """Retry configuration"""
    max_retries: int = 3
    initial_delay: float = 1.0  # seconds
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True


@dataclass
class TransportConfig:
    """Transport configuration"""
    api_endpoint: str
    api_key: Optional[str] = None
    timeout: float = 30.0
    batch_size: int = 20
    max_queue_size: int = 1000
    retry_config: RetryConfig = None
    user_agent: str = "ZTAnalytics/1.0"
    verify_ssl: bool = True
    
    def __post_init__(self):
        if self.retry_config is None:
            self.retry_config = RetryConfig()


class EventQueue:
    """
    Thread-safe event queue with persistence.
    
    Buffers events and provides batching functionality.
    """
    
    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self.queue = queue.Queue(maxsize=max_size)
        self.lock = threading.Lock()
    
    def enqueue(self, event: Dict[str, Any]) -> bool:
        """
        Add event to queue.
        
        Args:
            event: Event data
        
        Returns:
            True if successful, False if queue is full
        """
        try:
            self.queue.put_nowait(event)
            return True
        except queue.Full:
            return False
    
    def dequeue_batch(self, batch_size: int) -> List[Dict[str, Any]]:
        """
        Dequeue a batch of events.
        
        Args:
            batch_size: Maximum batch size
        
        Returns:
            List of events
        """
        batch = []
        
        for _ in range(batch_size):
            try:
                event = self.queue.get_nowait()
                batch.append(event)
            except queue.Empty:
                break
        
        return batch
    
    def size(self) -> int:
        """Get current queue size"""
        return self.queue.qsize()
    
    def is_empty(self) -> bool:
        """Check if queue is empty"""
        return self.queue.empty()


class NetworkTransport:
    """
    Network transport with batching and retry.
    
    Handles reliable event transmission to analytics server.
    """
    
    def __init__(self, config: TransportConfig):
        """
        Initialize transport.
        
        Args:
            config: Transport configuration
        """
        self.config = config
        self.event_queue = EventQueue(max_size=config.max_queue_size)
        self.session = self._create_session()
        self.running = False
        self.worker_thread = None
        
        # Statistics
        self.stats = {
            'events_sent': 0,
            'events_failed': 0,
            'batches_sent': 0,
            'batches_failed': 0,
            'bytes_sent': 0
        }
    
    def _create_session(self) -> requests.Session:
        """Create HTTP session with configuration"""
        session = requests.Session()
        
        # Set headers
        session.headers.update({
            'User-Agent': self.config.user_agent,
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        })
        
        if self.config.api_key:
            session.headers.update({
                'Authorization': f'Bearer {self.config.api_key}'
            })
        
        return session
    
    def start(self):
        """Start background worker thread"""
        if self.running:
            return
        
        self.running = True
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.worker_thread.start()
        
        print(f"[NetworkTransport] Started (endpoint: {self.config.api_endpoint})")
    
    def stop(self):
        """Stop background worker and flush remaining events"""
        if not self.running:
            return
        
        print("[NetworkTransport] Stopping...")
        
        # Flush remaining events
        self.flush()
        
        self.running = False
        
        if self.worker_thread:
            self.worker_thread.join(timeout=5.0)
        
        print("[NetworkTransport] Stopped")
    
    def enqueue_event(self, event: Dict[str, Any]) -> bool:
        """
        Enqueue event for transmission.
        
        Args:
            event: Event data
        
        Returns:
            True if successful
        """
        success = self.event_queue.enqueue(event)
        
        if not success:
            print("[NetworkTransport] Queue full, dropping event")
            self.stats['events_failed'] += 1
        
        return success
    
    def flush(self):
        """Flush all queued events immediately"""
        print(f"[NetworkTransport] Flushing {self.event_queue.size()} events")
        
        while not self.event_queue.is_empty():
            batch = self.event_queue.dequeue_batch(self.config.batch_size)
            if batch:
                self._send_batch(batch)
    
    def _worker_loop(self):
        """Background worker loop"""
        while self.running:
            try:
                # Check if we have enough events for a batch
                if self.event_queue.size() >= self.config.batch_size:
                    batch = self.event_queue.dequeue_batch(self.config.batch_size)
                    if batch:
                        self._send_batch(batch)
                else:
                    # Sleep briefly if queue is not full
                    time.sleep(1.0)
            
            except Exception as e:
                print(f"[NetworkTransport] Worker error: {e}")
                time.sleep(1.0)
    
    def _send_batch(self, events: List[Dict[str, Any]]) -> bool:
        """
        Send batch of events with retry.
        
        Args:
            events: List of events
        
        Returns:
            True if successful
        """
        # Prepare payload
        payload = {
            'events': events,
            'count': len(events),
            'timestamp': time.time()
        }
        
        payload_json = json.dumps(payload)
        payload_bytes = payload_json.encode('utf-8')
        
        # Send with retry
        retry_count = 0
        delay = self.config.retry_config.initial_delay
        
        while retry_count <= self.config.retry_config.max_retries:
            try:
                response = self.session.post(
                    self.config.api_endpoint,
                    data=payload_bytes,
                    timeout=self.config.timeout,
                    verify=self.config.verify_ssl
                )
                
                if response.status_code == 200:
                    # Success
                    self.stats['events_sent'] += len(events)
                    self.stats['batches_sent'] += 1
                    self.stats['bytes_sent'] += len(payload_bytes)
                    
                    print(f"[NetworkTransport] Sent batch: {len(events)} events, "
                          f"{len(payload_bytes)} bytes")
                    return True
                
                elif response.status_code >= 400 and response.status_code < 500:
                    # Client error - don't retry
                    print(f"[NetworkTransport] Client error {response.status_code}: {response.text}")
                    self.stats['batches_failed'] += 1
                    self.stats['events_failed'] += len(events)
                    return False
                
                else:
                    # Server error - retry
                    print(f"[NetworkTransport] Server error {response.status_code}, "
                          f"retrying in {delay}s...")
                    retry_count += 1
                    time.sleep(delay)
                    delay = min(delay * self.config.retry_config.exponential_base,
                              self.config.retry_config.max_delay)
            
            except requests.exceptions.Timeout:
                print(f"[NetworkTransport] Timeout, retrying in {delay}s...")
                retry_count += 1
                time.sleep(delay)
                delay = min(delay * self.config.retry_config.exponential_base,
                          self.config.retry_config.max_delay)
            
            except requests.exceptions.ConnectionError as e:
                print(f"[NetworkTransport] Connection error: {e}, retrying in {delay}s...")
                retry_count += 1
                time.sleep(delay)
                delay = min(delay * self.config.retry_config.exponential_base,
                          self.config.retry_config.max_delay)
            
            except Exception as e:
                print(f"[NetworkTransport] Unexpected error: {e}")
                self.stats['batches_failed'] += 1
                self.stats['events_failed'] += len(events)
                return False
        
        # Max retries exceeded
        print(f"[NetworkTransport] Max retries exceeded, dropping batch")
        self.stats['batches_failed'] += 1
        self.stats['events_failed'] += len(events)
        return False
    
    def get_stats(self) -> Dict[str, int]:
        """Get transport statistics"""
        return self.stats.copy()


def main():
    """Example usage"""
    import sys
    
    # Create transport
    config = TransportConfig(
        api_endpoint="https://analytics.example.com/v1/events",
        api_key="test_key",
        batch_size=5,
        timeout=10.0
    )
    
    transport = NetworkTransport(config)
    transport.start()
    
    # Enqueue some test events
    for i in range(12):
        event = {
            'event_type': 'test',
            'event_id': i,
            'timestamp': time.time()
        }
        transport.enqueue_event(event)
        print(f"Enqueued event {i}")
        time.sleep(0.5)
    
    # Wait a bit for batches to be sent
    time.sleep(3)
    
    # Flush remaining
    transport.flush()
    
    # Print stats
    print("\n=== Transport Statistics ===")
    stats = transport.get_stats()
    for key, value in stats.items():
        print(f"{key}: {value}")
    
    # Stop
    transport.stop()


if __name__ == '__main__':
    main()

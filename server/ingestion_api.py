#!/usr/bin/env python3
"""
Event Ingestion API

REST API for receiving analytics events from iOS devices.

Provides:
- Event validation
- Authentication/authorization
- Rate limiting
- Event forwarding to processing pipeline
"""

from flask import Flask, request, jsonify
from typing import Dict, Any, List, Optional
import json
import time
import hashlib
from datetime import datetime
from functools import wraps
import sqlite3
import threading


app = Flask(__name__)

# Configuration
API_KEYS = {
    'test_key': {'name': 'Test Client', 'rate_limit': 1000},
    'prod_key': {'name': 'Production', 'rate_limit': 10000}
}

RATE_LIMIT_WINDOW = 60  # seconds
MAX_BATCH_SIZE = 100
MAX_PAYLOAD_SIZE = 1024 * 1024  # 1 MB


class RateLimiter:
    """
    Simple in-memory rate limiter.
    
    Production deployment should use Redis or similar.
    """
    
    def __init__(self):
        self.requests = {}
        self.lock = threading.Lock()
    
    def is_allowed(self, api_key: str, limit: int, window: int = 60) -> bool:
        """
        Check if request is allowed under rate limit.
        
        Args:
            api_key: API key
            limit: Maximum requests per window
            window: Time window in seconds
        
        Returns:
            True if allowed
        """
        with self.lock:
            now = time.time()
            
            if api_key not in self.requests:
                self.requests[api_key] = []
            
            # Remove old requests outside window
            self.requests[api_key] = [
                ts for ts in self.requests[api_key]
                if now - ts < window
            ]
            
            # Check limit
            if len(self.requests[api_key]) >= limit:
                return False
            
            # Record this request
            self.requests[api_key].append(now)
            return True


class EventStore:
    """
    Simple SQLite event store.
    
    Production deployment should use PostgreSQL, ClickHouse, or similar.
    """
    
    def __init__(self, db_path: str = 'events.db'):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """Initialize database schema"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT UNIQUE,
                event_type TEXT NOT NULL,
                timestamp REAL NOT NULL,
                client_id TEXT,
                payload TEXT NOT NULL,
                received_at REAL NOT NULL,
                processed BOOLEAN DEFAULT 0
            )
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_event_type ON events(event_type)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_timestamp ON events(timestamp)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_processed ON events(processed)
        ''')
        
        conn.commit()
        conn.close()
    
    def store_events(self, events: List[Dict[str, Any]], client_id: str) -> int:
        """
        Store events in database.
        
        Args:
            events: List of events
            client_id: Client identifier
        
        Returns:
            Number of events stored
        """
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        stored = 0
        received_at = time.time()
        
        for event in events:
            # Generate event ID
            event_id = hashlib.sha256(
                f"{client_id}{event.get('timestamp', time.time())}{json.dumps(event)}".encode()
            ).hexdigest()
            
            try:
                cursor.execute('''
                    INSERT INTO events (event_id, event_type, timestamp, client_id, payload, received_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    event_id,
                    event.get('event_type', 'unknown'),
                    event.get('timestamp', time.time()),
                    client_id,
                    json.dumps(event),
                    received_at
                ))
                stored += 1
            except sqlite3.IntegrityError:
                # Duplicate event
                pass
        
        conn.commit()
        conn.close()
        
        return stored
    
    def get_unprocessed_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get unprocessed events"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, payload FROM events
            WHERE processed = 0
            ORDER BY timestamp ASC
            LIMIT ?
        ''', (limit,))
        
        events = []
        for row in cursor.fetchall():
            events.append({
                'id': row[0],
                'payload': json.loads(row[1])
            })
        
        conn.close()
        return events
    
    def mark_processed(self, event_ids: List[int]):
        """Mark events as processed"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.executemany('''
            UPDATE events SET processed = 1 WHERE id = ?
        ''', [(eid,) for eid in event_ids])
        
        conn.commit()
        conn.close()


# Global instances
rate_limiter = RateLimiter()
event_store = EventStore()


def require_api_key(f):
    """Decorator to require API key authentication"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('Authorization')
        
        if not api_key:
            return jsonify({'error': 'Missing API key'}), 401
        
        # Remove "Bearer " prefix if present
        if api_key.startswith('Bearer '):
            api_key = api_key[7:]
        
        if api_key not in API_KEYS:
            return jsonify({'error': 'Invalid API key'}), 401
        
        # Check rate limit
        client_config = API_KEYS[api_key]
        if not rate_limiter.is_allowed(api_key, client_config['rate_limit'], RATE_LIMIT_WINDOW):
            return jsonify({'error': 'Rate limit exceeded'}), 429
        
        # Add client info to request context
        request.client_id = api_key
        request.client_config = client_config
        
        return f(*args, **kwargs)
    
    return decorated_function


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': time.time()
    })


@app.route('/v1/events', methods=['POST'])
@require_api_key
def ingest_events():
    """
    Ingest analytics events.
    
    Request body:
    {
        "events": [...],
        "count": 10,
        "timestamp": 1234567890
    }
    """
    # Check payload size
    if request.content_length and request.content_length > MAX_PAYLOAD_SIZE:
        return jsonify({'error': 'Payload too large'}), 413
    
    # Parse JSON
    try:
        data = request.get_json()
    except Exception as e:
        return jsonify({'error': f'Invalid JSON: {e}'}), 400
    
    if not data or 'events' not in data:
        return jsonify({'error': 'Missing events field'}), 400
    
    events = data['events']
    
    if not isinstance(events, list):
        return jsonify({'error': 'Events must be an array'}), 400
    
    if len(events) == 0:
        return jsonify({'error': 'Empty events array'}), 400
    
    if len(events) > MAX_BATCH_SIZE:
        return jsonify({'error': f'Batch size exceeds maximum ({MAX_BATCH_SIZE})'}), 400
    
    # Validate events
    for i, event in enumerate(events):
        if not isinstance(event, dict):
            return jsonify({'error': f'Event {i} is not an object'}), 400
        
        if 'event_type' not in event:
            return jsonify({'error': f'Event {i} missing event_type'}), 400
    
    # Store events
    try:
        stored = event_store.store_events(events, request.client_id)
    except Exception as e:
        app.logger.error(f"Failed to store events: {e}")
        return jsonify({'error': 'Internal server error'}), 500
    
    # Success response
    return jsonify({
        'status': 'success',
        'received': len(events),
        'stored': stored,
        'timestamp': time.time()
    }), 200


@app.route('/v1/events/batch', methods=['POST'])
@require_api_key
def ingest_batch():
    """
    Ingest batch with metadata.
    
    Request body:
    {
        "batch_id": "abc123",
        "timestamp": 1234567890,
        "event_count": 10,
        "events": [...]
    }
    """
    try:
        data = request.get_json()
    except Exception as e:
        return jsonify({'error': f'Invalid JSON: {e}'}), 400
    
    if not data or 'events' not in data:
        return jsonify({'error': 'Missing events field'}), 400
    
    events = data['events']
    batch_id = data.get('batch_id', 'unknown')
    
    # Store events
    try:
        stored = event_store.store_events(events, request.client_id)
    except Exception as e:
        app.logger.error(f"Failed to store batch {batch_id}: {e}")
        return jsonify({'error': 'Internal server error'}), 500
    
    app.logger.info(f"Stored batch {batch_id}: {stored}/{len(events)} events")
    
    return jsonify({
        'status': 'success',
        'batch_id': batch_id,
        'received': len(events),
        'stored': stored,
        'timestamp': time.time()
    }), 200


@app.route('/v1/stats', methods=['GET'])
@require_api_key
def get_stats():
    """Get ingestion statistics"""
    conn = sqlite3.connect(event_store.db_path)
    cursor = conn.cursor()
    
    # Total events
    cursor.execute('SELECT COUNT(*) FROM events')
    total_events = cursor.fetchone()[0]
    
    # Unprocessed events
    cursor.execute('SELECT COUNT(*) FROM events WHERE processed = 0')
    unprocessed = cursor.fetchone()[0]
    
    # Events by type
    cursor.execute('''
        SELECT event_type, COUNT(*) as count
        FROM events
        GROUP BY event_type
        ORDER BY count DESC
    ''')
    by_type = {row[0]: row[1] for row in cursor.fetchall()}
    
    conn.close()
    
    return jsonify({
        'total_events': total_events,
        'unprocessed_events': unprocessed,
        'processed_events': total_events - unprocessed,
        'events_by_type': by_type,
        'timestamp': time.time()
    })


def main():
    """Run development server"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Analytics Event Ingestion API')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind to')
    parser.add_argument('--port', type=int, default=8080, help='Port to bind to')
    parser.add_argument('--debug', action='store_true', help='Enable debug mode')
    
    args = parser.parse_args()
    
    print("=" * 60)
    print("Zero-Tagging Analytics - Event Ingestion API")
    print("=" * 60)
    print(f"Listening on http://{args.host}:{args.port}")
    print(f"Health check: http://{args.host}:{args.port}/health")
    print(f"Events endpoint: http://{args.host}:{args.port}/v1/events")
    print("=" * 60)
    
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == '__main__':
    main()

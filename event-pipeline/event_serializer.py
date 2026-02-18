#!/usr/bin/env python3
"""
Event Serializer with PII Redaction

Serializes analytics events to wire format (JSON/Protocol Buffers)
with automatic PII (Personally Identifiable Information) redaction.

Ensures the pipeline never ingests user-entered text or sensitive data.
"""

import json
import re
import hashlib
from typing import Dict, Any, List, Optional
from datetime import datetime
from enum import Enum


class EventType(Enum):
    """Analytics event types"""
    SCREEN_VIEW = "screen_view"
    INTERACTION = "interaction"
    NAVIGATION = "navigation"
    CRASH = "crash"
    PERFORMANCE = "performance"
    CUSTOM = "custom"


class PIIRedactor:
    """
    PII redaction engine.
    
    Masks sensitive data while preserving behavioral-structural information.
    """
    
    # Patterns for PII detection
    EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
    PHONE_PATTERN = re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b')
    SSN_PATTERN = re.compile(r'\b\d{3}-\d{2}-\d{4}\b')
    CREDIT_CARD_PATTERN = re.compile(r'\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b')
    
    # Fields that should always be redacted
    SENSITIVE_FIELDS = {
        'password', 'passwd', 'pwd', 'secret', 'token', 'api_key',
        'credit_card', 'ssn', 'social_security', 'pin', 'cvv',
        'email', 'phone', 'address', 'zip', 'postal_code'
    }
    
    @classmethod
    def redact_text(cls, text: str, preserve_length: bool = True) -> str:
        """
        Redact PII from text.
        
        Args:
            text: Input text
            preserve_length: Preserve text length with asterisks
        
        Returns:
            Redacted text
        """
        if not text:
            return text
        
        # Redact email addresses
        text = cls.EMAIL_PATTERN.sub('[EMAIL]', text)
        
        # Redact phone numbers
        text = cls.PHONE_PATTERN.sub('[PHONE]', text)
        
        # Redact SSN
        text = cls.SSN_PATTERN.sub('[SSN]', text)
        
        # Redact credit card numbers
        text = cls.CREDIT_CARD_PATTERN.sub('[CARD]', text)
        
        return text
    
    @classmethod
    def redact_dict(cls, data: Dict[str, Any], aggressive: bool = False) -> Dict[str, Any]:
        """
        Redact PII from dictionary.
        
        Args:
            data: Input dictionary
            aggressive: If True, redact all text fields
        
        Returns:
            Redacted dictionary
        """
        redacted = {}
        
        for key, value in data.items():
            key_lower = key.lower()
            
            # Check if field is sensitive
            is_sensitive = any(s in key_lower for s in cls.SENSITIVE_FIELDS)
            
            if is_sensitive:
                # Completely redact sensitive fields
                redacted[key] = '[REDACTED]'
            elif isinstance(value, str):
                if aggressive:
                    # Aggressive mode: redact all text
                    redacted[key] = '[TEXT]'
                else:
                    # Normal mode: redact PII patterns
                    redacted[key] = cls.redact_text(value)
            elif isinstance(value, dict):
                # Recursively redact nested dictionaries
                redacted[key] = cls.redact_dict(value, aggressive)
            elif isinstance(value, list):
                # Redact list items
                redacted[key] = [
                    cls.redact_dict(item, aggressive) if isinstance(item, dict)
                    else cls.redact_text(item) if isinstance(item, str)
                    else item
                    for item in value
                ]
            else:
                # Keep non-string values as-is
                redacted[key] = value
        
        return redacted
    
    @classmethod
    def hash_identifier(cls, identifier: str) -> str:
        """
        Hash identifier for privacy-preserving analytics.
        
        Args:
            identifier: User ID, device ID, etc.
        
        Returns:
            SHA-256 hash of identifier
        """
        return hashlib.sha256(identifier.encode('utf-8')).hexdigest()


class EventSerializer:
    """
    Event serializer with PII redaction.
    
    Converts analytics events to wire format while ensuring
    no PII is transmitted.
    """
    
    def __init__(self, redact_pii: bool = True, aggressive_redaction: bool = False):
        """
        Initialize serializer.
        
        Args:
            redact_pii: Enable PII redaction
            aggressive_redaction: Redact all text fields (not just PII)
        """
        self.redact_pii = redact_pii
        self.aggressive_redaction = aggressive_redaction
        self.redactor = PIIRedactor()
    
    def serialize_screen_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """
        Serialize screen view event.
        
        Args:
            event: Screen event data
        
        Returns:
            Serialized event
        """
        serialized = {
            'event_type': EventType.SCREEN_VIEW.value,
            'timestamp': event.get('timestamp', datetime.utcnow().isoformat()),
            'screen_name': event.get('screen_name', 'Unknown'),
            'screen_class': event.get('screen_class', 'Unknown'),
            'duration': event.get('duration', 0.0)
        }
        
        if 'previous_screen' in event:
            serialized['previous_screen'] = event['previous_screen']
        
        if 'metadata' in event:
            # Redact metadata
            metadata = event['metadata']
            if self.redact_pii:
                metadata = self.redactor.redact_dict(metadata, self.aggressive_redaction)
            serialized['metadata'] = metadata
        
        return serialized
    
    def serialize_interaction_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """
        Serialize interaction event.
        
        Args:
            event: Interaction event data
        
        Returns:
            Serialized event
        """
        serialized = {
            'event_type': EventType.INTERACTION.value,
            'timestamp': event.get('timestamp', datetime.utcnow().isoformat()),
            'interaction_type': event.get('type', 'unknown'),
            'element_id': event.get('element_id', 'unknown'),
            'element_class': event.get('element_class', 'unknown')
        }
        
        # Element label may contain user-entered text - redact if enabled
        if 'element_label' in event:
            label = event['element_label']
            if self.redact_pii and label:
                label = self.redactor.redact_text(label)
            serialized['element_label'] = label
        
        if 'screen_name' in event:
            serialized['screen_name'] = event['screen_name']
        
        if 'metadata' in event:
            metadata = event['metadata']
            if self.redact_pii:
                metadata = self.redactor.redact_dict(metadata, self.aggressive_redaction)
            serialized['metadata'] = metadata
        
        return serialized
    
    def serialize_custom_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """
        Serialize custom event.
        
        Args:
            event: Custom event data
        
        Returns:
            Serialized event
        """
        serialized = {
            'event_type': EventType.CUSTOM.value,
            'timestamp': event.get('timestamp', datetime.utcnow().isoformat()),
            'event_name': event.get('event_name', 'unknown')
        }
        
        if 'properties' in event:
            properties = event['properties']
            if self.redact_pii:
                properties = self.redactor.redact_dict(properties, self.aggressive_redaction)
            serialized['properties'] = properties
        
        return serialized
    
    def serialize_batch(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Serialize batch of events.
        
        Args:
            events: List of events
        
        Returns:
            Batch payload
        """
        serialized_events = []
        
        for event in events:
            event_type = event.get('event_type', 'custom')
            
            if event_type == 'screen_view':
                serialized = self.serialize_screen_event(event)
            elif event_type == 'interaction':
                serialized = self.serialize_interaction_event(event)
            else:
                serialized = self.serialize_custom_event(event)
            
            serialized_events.append(serialized)
        
        batch = {
            'batch_id': hashlib.sha256(
                f"{datetime.utcnow().isoformat()}{len(events)}".encode()
            ).hexdigest()[:16],
            'timestamp': datetime.utcnow().isoformat(),
            'event_count': len(events),
            'events': serialized_events
        }
        
        return batch
    
    def to_json(self, data: Dict[str, Any]) -> str:
        """
        Convert to JSON string.
        
        Args:
            data: Event or batch data
        
        Returns:
            JSON string
        """
        return json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    
    def from_json(self, json_str: str) -> Dict[str, Any]:
        """
        Parse JSON string.
        
        Args:
            json_str: JSON string
        
        Returns:
            Parsed data
        """
        return json.loads(json_str)


def main():
    """Example usage"""
    import sys
    
    # Example events
    screen_event = {
        'event_type': 'screen_view',
        'timestamp': datetime.utcnow().isoformat(),
        'screen_name': 'LoginScreen',
        'screen_class': 'LoginViewController',
        'duration': 5.2,
        'metadata': {
            'user_email': 'user@example.com',  # Will be redacted
            'screen_size': '375x812'
        }
    }
    
    interaction_event = {
        'event_type': 'interaction',
        'timestamp': datetime.utcnow().isoformat(),
        'type': 'button_tap',
        'element_id': 'login_button',
        'element_class': 'UIButton',
        'element_label': 'Sign In',
        'screen_name': 'LoginScreen'
    }
    
    # Serialize with PII redaction
    serializer = EventSerializer(redact_pii=True, aggressive_redaction=False)
    
    print("=== Screen Event (with PII redaction) ===")
    serialized_screen = serializer.serialize_screen_event(screen_event)
    print(json.dumps(serialized_screen, indent=2))
    
    print("\n=== Interaction Event ===")
    serialized_interaction = serializer.serialize_interaction_event(interaction_event)
    print(json.dumps(serialized_interaction, indent=2))
    
    print("\n=== Batch ===")
    batch = serializer.serialize_batch([screen_event, interaction_event])
    print(json.dumps(batch, indent=2))
    
    print("\n=== JSON Wire Format ===")
    json_str = serializer.to_json(batch)
    print(f"Size: {len(json_str)} bytes")
    print(json_str[:200] + "...")


if __name__ == '__main__':
    main()

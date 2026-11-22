"""Install the ordinary-day overtime operation in the trusted native dispatcher."""

from datetime import datetime, timezone
import hashlib
import json


OPERATION = 'verify-live-overtime-grants'


def utc(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None or stamp.utcoffset() != timezone.utc.utcoffset(stamp):
        raise ValueError('原生事件须有明确UTC')
    return stamp


def digest(payload):
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def install(operations, lookup_user_event, lookup_recorded_grant):
    """Register a read-only operation using the host's own event lookup.

    lookup_user_event(side, ref) must read the protected native event source and
    return its messageId, role, original text, observed UTC, active class clock
    day/start, and host-adjudicated explicitContinue. lookup_recorded_grant must
    return the exact original grant and observation from the protected clock
    source, keyed by side, day, and grant ID. The listener owns socket security.
    """
    if OPERATION in operations:
        raise ValueError('普通日续时宿主入口已登记')

    def verify(side, payload):
        try:
            started = utc(payload['clockStartedAtUTC'])
            day = payload['day']
            entries = payload['entries']
            if side not in ('GPT', 'Claude') or type(day) is not int or day < 1 or not entries:
                raise ValueError('普通日续时缺授课端、日号或授时观察')
            messages, seen = [], set()
            for entry in entries:
                grant, observation = entry['grant'], entry['observation']
                ref = grant['liveMessageRef']
                recorded = lookup_recorded_grant(side, day, grant['grantId'])
                if not isinstance(recorded, dict) or digest(recorded) != digest(entry):
                    raise ValueError('可信原授时账缺此授权或观察原字节')
                message = lookup_user_event(side, ref)
                if not isinstance(message, dict):
                    raise ValueError('原生端找不到用户消息')
                identifier = message['messageId']
                when = utc(message['observedAtUTC'])
                if (not isinstance(identifier, str) or not identifier.strip() or identifier in seen
                        or message['role'] != 'user' or message['day'] != day or grant['day'] != day
                        or utc(message['clockStartedAtUTC']) != started or message['explicitContinue'] is not True
                        or message['text'] != grant['sourceUserMessage'] or observation['observationId'] != grant['observationId']
                        or not started <= utc(observation['fromUTC']) <= when <= utc(observation['toUTC'])
                        or utc(grant['grantedAtUTC']) != utc(observation['toUTC'])):
                    raise ValueError('用户消息与当日真实原话、开场或占用观察不符')
                seen.add(identifier)
                messages.append(dict(userMessageId=identifier, liveMessageRef=ref, original=message['text'],
                                     affirmative=True, userMessageAtUTC=when.isoformat()))
            return dict(verified=True, readOnly=True, boundPayloadSHA256=digest(payload), messages=messages)
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
            return dict(verified=False, reason=str(exc))

    operations[OPERATION] = verify

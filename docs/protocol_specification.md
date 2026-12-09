# --- FILE: networks-project-main/docs/protocol_specification.md ---
# Application-Layer Protocol Specification (Student 4)

The server supports two selectable application-layer protocols on `/ws/{user}?protocol=<name>`, both mapping to the shared internal `Message` representation (`server/models.py`) and supporting cross-protocol communication (`json` ↔ `binary`).

## 1. Protocol A: JSON (`?protocol=json`, default)
- **WebSocket frame type:** Text (`UTF-8` JSON object).
- **Wire fields:**
  - `type`: `"chat" | "ping" | "pong" | "ack" | "receipt" | "error"`
  - `from`: sender user ID (overwritten server-side from authenticated connection)
  - `to`: recipient user ID (direct `chat` only)
  - `group`: group ID (group `chat` only)
  - `message_id`: unique message identifier
  - `timestamp`: numeric epoch timestamp (or ISO-8601 in canonical offline dicts)
  - Type-specific payload keys: `text` (`chat`), `ts` (`ping`/`pong`), `message_id` (`ack`/`receipt`), `reason` (`error`).

## 2. Protocol B: Custom Binary (`?protocol=binary`)
- **WebSocket frame type:** Binary (`bytes` / `ArrayBuffer`).
- **Fixed 19-byte Header** (`struct.Struct("!BBBBdBBBI")`, big-endian / network byte order):

| Offset | Size | Type | Field | Description |
|---|---|---|---|---|
| 0 | 1 | `uint8` | `version` | Must be `1` |
| 1 | 1 | `uint8` | `msg_type` | `1=chat`, `2=ping`, `3=pong`, `4=ack`, `5=receipt`, `6=error`, `16=private_message`, `17=group_message` |
| 2 | 1 | `uint8` | `flags` | `0x01=is_group`, `0x02=text_payload`, `0x04=has_timestamp`, `0x08=ts_is_iso_str` |
| 3 | 1 | `uint8` | `reserved` | Must be `0` |
| 4 | 8 | `float64` | `timestamp` | Epoch seconds (`0.0` if `has_timestamp` unset) |
| 12 | 1 | `uint8` | `sender_len` | UTF-8 byte length of `sender_id` (`0..255`) |
| 13 | 1 | `uint8` | `target_len` | UTF-8 byte length of `recipient_id` or `group_id` (`0..255`) |
| 14 | 1 | `uint8` | `msg_id_len` | UTF-8 byte length of `message_id` (`0..255`) |
| 15 | 4 | `uint32` | `payload_len` | Payload byte length (`0..65536`) |

- **Body layout:** `sender_id` + `target_id` + `message_id` + (optional `1-byte ts_len + ts_str` if `0x08`) + `payload`.
- When `0x02` (`text_payload`) is set (all chat messages), `payload` is raw UTF-8 text with zero JSON key/punctuation overhead.

## 3. Validation Rules (`protocols/protocol_validation.py`)
- Rejects unsupported versions, non-zero reserved bytes, unknown flags, unknown message types, truncated/trailing frames, invalid UTF-8, empty chat text, missing/conflicting `to` and `group`, identifiers > 255 bytes, and payloads > 64 KiB by raising `ProtocolValidationError` (subclass of `BadMessage`).
- Browser compatibility is provided by `protocols/js/binary_protocol.js` (`encodeBinary` / `decodeBinary`).

## 4. Running Tests & Benchmarks
```bash
pytest
python benchmarks/protocol_benchmark.py --iterations 5000 --live
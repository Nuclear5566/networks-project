// --- FILE: networks-project-main/protocols/js/binary_protocol.js ---
/**
 * Browser & Node.js ES module matching protocols/binary_protocol.py (v1).
 *
 * Usage over WebSocket:
 *   const ws = new WebSocket(`ws://${location.host}/ws/${user}?protocol=binary`);
 *   ws.binaryType = "arraybuffer";
 *   ws.send(encodeBinary({ type: "chat", to: "bob", text: "hi", message_id: "m1" }));
 *   ws.onmessage = (e) => { const msg = decodeBinary(e.data); };
 */

export const PROTOCOL_VERSION = 1;
export const HEADER_SIZE = 19;
export const MAX_ID_BYTES = 255;
export const MAX_PAYLOAD_BYTES = 65536;

export const FLAG_GROUP = 0x01;
export const FLAG_TEXT_PAYLOAD = 0x02;
export const FLAG_HAS_TIMESTAMP = 0x04;
export const FLAG_TS_STR = 0x08;
const VALID_FLAGS_MASK = FLAG_GROUP | FLAG_TEXT_PAYLOAD | FLAG_HAS_TIMESTAMP | FLAG_TS_STR;

const TYPE_TO_CODE = {
  chat: 1,
  ping: 2,
  pong: 3,
  ack: 4,
  receipt: 5,
  error: 6,
  private_message: 16,
  group_message: 17,
};

const CODE_TO_TYPE = Object.fromEntries(
  Object.entries(TYPE_TO_CODE).map(([k, v]) => [v, k])
);

const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", { fatal: true });

export function encodeBinary(message) {
  if (!message || typeof message !== "object") {
    throw new Error("Message must be an object");
  }

  const isCanonical = "message_type" in message;
  const msgType = isCanonical ? message.message_type : message.type;
  const typeCode = TYPE_TO_CODE[msgType];
  if (!typeCode) {
    throw new Error(`Unsupported message type: ${msgType}`);
  }

  let flags = 0;
  const groupId = isCanonical ? message.group_id : (message.group ?? message.group_id);
  const recipientId = isCanonical ? message.recipient_id : (message.to ?? message.recipient_id);
  let target = "";
  if (groupId != null && groupId !== "") {
    flags |= FLAG_GROUP;
    target = String(groupId);
  } else if (recipientId != null) {
    target = String(recipientId);
  }

  let tsFloat = 0;
  let tsBytes = new Uint8Array(0);
  if (typeof message.timestamp === "string") {
    const parsed = Date.parse(message.timestamp);
    if (Number.isNaN(parsed)) {
      throw new Error("Invalid ISO-8601 timestamp");
    }
    flags |= FLAG_HAS_TIMESTAMP | FLAG_TS_STR;
    tsFloat = parsed / 1000;
    tsBytes = encoder.encode(message.timestamp);
    if (tsBytes.length > MAX_ID_BYTES) {
      throw new Error("Timestamp exceeds 255 bytes");
    }
  } else if (typeof message.timestamp === "number") {
    flags |= FLAG_HAS_TIMESTAMP;
    tsFloat = message.timestamp;
  }

  let payloadBytes;
  if (isCanonical) {
    if (typeof message.content !== "string" || !message.content) {
      throw new Error("Canonical message requires non-empty content");
    }
    flags |= FLAG_TEXT_PAYLOAD;
    payloadBytes = encoder.encode(message.content);
  } else if (msgType === "chat") {
    const text = message.text ?? message.payload?.text;
    if (typeof text !== "string" || !text) {
      throw new Error("chat requires non-empty text");
    }
    flags |= FLAG_TEXT_PAYLOAD;
    payloadBytes = encoder.encode(text);
  } else {
    const payloadObj = {};
    if (msgType === "ack" || msgType === "receipt") {
      if (!message.message_id) throw new Error(`${msgType} requires message_id`);
      payloadObj.message_id = message.message_id;
    } else if (msgType === "ping" || msgType === "pong") {
      payloadObj.ts = message.ts ?? null;
    } else if (msgType === "error") {
      payloadObj.reason = message.reason ?? "";
    }
    payloadBytes = encoder.encode(JSON.stringify(payloadObj));
  }

  const senderStr = isCanonical ? (message.sender_id ?? "") : (message.from ?? "");
  const senderBytes = encoder.encode(senderStr);
  const targetBytes = encoder.encode(target);
  const msgIdStr = (msgType === "ack" || msgType === "receipt") ? "" : (message.message_id ?? "");
  const msgIdBytes = encoder.encode(msgIdStr);

  if (senderBytes.length > MAX_ID_BYTES || targetBytes.length > MAX_ID_BYTES || msgIdBytes.length > MAX_ID_BYTES) {
    throw new Error("Identifier exceeds 255 bytes");
  }
  if (payloadBytes.length > MAX_PAYLOAD_BYTES) {
    throw new Error("Payload exceeds maximum binary length");
  }

  const extraTsLen = (flags & FLAG_TS_STR) ? (1 + tsBytes.length) : 0;
  const totalLen = HEADER_SIZE + senderBytes.length + targetBytes.length + msgIdBytes.length + extraTsLen + payloadBytes.length;
  const buffer = new ArrayBuffer(totalLen);
  const view = new DataView(buffer);
  const bytes = new Uint8Array(buffer);

  view.setUint8(0, PROTOCOL_VERSION);
  view.setUint8(1, typeCode);
  view.setUint8(2, flags);
  view.setUint8(3, 0);
  view.setFloat64(4, tsFloat, false);
  view.setUint8(12, senderBytes.length);
  view.setUint8(13, targetBytes.length);
  view.setUint8(14, msgIdBytes.length);
  view.setUint32(15, payloadBytes.length, false);

  let offset = HEADER_SIZE;
  bytes.set(senderBytes, offset); offset += senderBytes.length;
  bytes.set(targetBytes, offset); offset += targetBytes.length;
  bytes.set(msgIdBytes, offset); offset += msgIdBytes.length;
  if (flags & FLAG_TS_STR) {
    bytes[offset] = tsBytes.length;
    offset += 1;
    bytes.set(tsBytes, offset);
    offset += tsBytes.length;
  }
  bytes.set(payloadBytes, offset);

  return bytes;
}

export function decodeBinary(input) {
  let bytes;
  if (input instanceof ArrayBuffer) {
    bytes = new Uint8Array(input);
  } else if (ArrayBuffer.isView(input)) {
    bytes = new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  } else {
    throw new Error("Binary protocol expects ArrayBuffer or TypedArray");
  }

  if (bytes.length < HEADER_SIZE) {
    throw new Error("Truncated binary header");
  }

  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const version = view.getUint8(0);
  const typeCode = view.getUint8(1);
  const flags = view.getUint8(2);
  const reserved = view.getUint8(3);
  const tsFloat = view.getFloat64(4, false);
  const senderLen = view.getUint8(12);
  const targetLen = view.getUint8(13);
  const msgIdLen = view.getUint8(14);
  const payloadLen = view.getUint32(15, false);

  if (version !== PROTOCOL_VERSION) {
    throw new Error(`Unsupported protocol version: ${version}`);
  }
  if (reserved !== 0) {
    throw new Error("Non-zero reserved header byte");
  }
  if ((flags & ~VALID_FLAGS_MASK) !== 0) {
    throw new Error(`Unsupported header flags: ${flags}`);
  }

  const msgType = CODE_TO_TYPE[typeCode];
  if (!msgType) {
    throw new Error(`Unsupported binary message type: ${typeCode}`);
  }
  if (payloadLen > MAX_PAYLOAD_BYTES) {
    throw new Error("Payload exceeds maximum binary length");
  }

  let offset = HEADER_SIZE;
  const minNeeded = offset + senderLen + targetLen + msgIdLen + ((flags & FLAG_TS_STR) ? 1 : 0) + payloadLen;
  if (bytes.length < minNeeded) {
    throw new Error("Truncated binary frame");
  }

  const senderId = decoder.decode(bytes.subarray(offset, offset + senderLen));
  offset += senderLen;
  const targetId = decoder.decode(bytes.subarray(offset, offset + targetLen));
  offset += targetLen;
  const messageId = decoder.decode(bytes.subarray(offset, offset + msgIdLen));
  offset += msgIdLen;

  let timestamp = null;
  if (flags & FLAG_TS_STR) {
    const tsLen = bytes[offset];
    offset += 1;
    if (offset + tsLen + payloadLen !== bytes.length) {
      throw new Error("Binary frame length mismatch");
    }
    timestamp = decoder.decode(bytes.subarray(offset, offset + tsLen));
    offset += tsLen;
  } else {
    if (offset + payloadLen !== bytes.length) {
      throw new Error("Binary frame length mismatch");
    }
    if (flags & FLAG_HAS_TIMESTAMP) {
      timestamp = tsFloat;
    }
  }

  const rawPayload = bytes.subarray(offset, offset + payloadLen);
  const payload = (flags & FLAG_TEXT_PAYLOAD)
    ? { text: decoder.decode(rawPayload) }
    : JSON.parse(decoder.decode(rawPayload));

  const isGroup = Boolean(flags & FLAG_GROUP);
  const groupId = isGroup ? targetId : null;
  const recipientId = isGroup ? null : (targetId || null);

  if (msgType === "private_message" || msgType === "group_message") {
    return {
      message_id: messageId || null,
      sender_id: senderId,
      recipient_id: recipientId,
      group_id: groupId,
      content: payload.text,
      timestamp,
      message_type: msgType,
    };
  }

  return {
    type: msgType,
    from: senderId,
    to: recipientId,
    group: groupId,
    message_id: messageId || null,
    timestamp,
    ...payload,
  };
}
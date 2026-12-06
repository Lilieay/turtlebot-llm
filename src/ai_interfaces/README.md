# ai_interfaces

แพ็กเกจ Pure-Python ที่นิยาม schema ข้อความและ WebSocket transport bus (`WsHubServer`, `WsNode`, `SingleThreadedWsExecutor`, `tb3-ws` CLI) สำหรับเชื่อมต่อ Backend, `intent_node`, `subtitle_node`, `vlm_node`, Robot Bridge และ VR โดยไม่พึ่งพา ROS 2 หรือ Ubuntu

## โครงสร้างแพ็กเกจ

```text
ai_interfaces/
├── types.py     # Time, Duration, Header, Parameter, QoSProfile
├── msg.py       # UserRequest, IntentResult, IntentDispatch, NavigationState, SceneObservation, Subtitle, Image
├── srv.py       # Trigger
├── action.py    # GoalStatus, GoalResponse, CancelResponse, GuideToDestination
├── ws_hub.py    # WebSocket broker (tb3-ws-hub)
├── ws_node.py   # Single-threaded WsNode, SingleThreadedWsExecutor, WsActionClient, WsActionServer
└── cli.py       # tb3-ws (hub / echo / param / call)
```

## ช่องทาง WebSocket

| Schema | ผู้ส่ง -> ผู้รับ | Topic / Service / Action |
| --- | --- | --- |
| `UserRequest` | Backend -> `intent_node` | Topic `/guide/user_request` |
| `IntentResult` | `intent_node` -> Backend / `subtitle_node` | Topic `/guide/intent_result` |
| `IntentDispatch` | `intent_node` -> Backend Staff | Topic `/guide/intent_dispatch` |
| `NavigationState` | Robot -> `intent_node`, `subtitle_node`, Backend | Topic `/robot/navigation_state` (`retain: true`) |
| `Image` | Camera -> `vlm_node` | Topic `/camera/image_raw` |
| `SceneObservation` | `vlm_node` -> `subtitle_node` | Topic `/vlm/scene` |
| `Subtitle` | `subtitle_node` -> Backend / VR | Topic `/vr/subtitle` |
| `GuideToDestination` | `intent_node` -> Robot | Action `/guide/navigate` |
| `Trigger` | Probe / Recovery -> Robot | Service `/robot/navigation_outcome` |
| `Trigger` | Backend -> `intent_node` | Service `/guide/cancel_navigation`, `/guide/recover_navigation` |

## WebSocket JSON Wire Protocol

ทุก client เชื่อมต่อที่ `ws://<host>:<port>` แล้วส่ง `hello` ก่อนรับส่งข้อความอื่น:

```json
{"op": "hello", "client_id": "backend-1", "node_name": "backend"}
```

Hub จะตอบกลับ `hello_ack` พร้อม snapshot ของ `topics`, `services` และ `actions` ที่มีอยู่

### Pub/Sub Topics

- **Subscribe:** `{"op": "subscribe", "sub_id": "s1", "topic": "/vr/subtitle"}`
- **Publish:** `{"op": "publish", "topic": "/guide/user_request", "retain": false, "data": {"request_id": "req-001", "session_id": "s01", "text": "ไปจุด A"}}`
- **Delivered message:** `{"op": "message", "topic": "/vr/subtitle", "data": {"stamp": {"sec": 1792034402, "nanosec": 0}, "request_id": "req-001", "observation_id": "", "text": "กำลังพาไปจุด A (โซนกู้ภัย)ครับ", "ttl": {"sec": 3, "nanosec": 0}}}`

หากตั้ง `retain: true` (เช่น `/robot/navigation_state`) hub จะเก็บ message ล่าสุดและส่งให้ subscriber ใหม่ทันทีตอน `subscribe`

### RPC Services

- **Register (server):** `{"op": "register_service", "service": "/robot/navigation_outcome"}`
- **Call (client):** `{"op": "call_service", "call_id": "c1", "service": "/robot/navigation_outcome", "request": {}}`
- **Request to server:** `{"op": "service_request", "call_id": "c1", "service": "/robot/navigation_outcome", "request": {}}`
- **Response:** `{"op": "service_response", "call_id": "c1", "ok": true, "response": {"success": true, "message": "..."}}`

### Action (`/guide/navigate`)

1. Server ลงทะเบียน `{"op": "register_action", "action": "/guide/navigate"}`
2. Client ส่ง goal `{"op": "action_send_goal", "goal_id": "g1", "action": "/guide/navigate", "goal": {"request_id": "req-001", "destination_id": "A", "valid_until": {"sec": 1792034430, "nanosec": 0}}}`
3. Hub ส่ง `action_goal_request` ให้ server; server ตอบ `{"op": "action_goal_response", "goal_id": "g1", "accepted": true}`
4. ระหว่างทำงาน server ส่ง `{"op": "action_feedback", "goal_id": "g1", "feedback": {"distance_remaining_m": 1.5}}`
5. เมื่องานจบ server ส่ง `{"op": "action_result", "goal_id": "g1", "status": 4, "result": {"error_code": 0, "error_msg": ""}}` (`4=SUCCEEDED`, `5=CANCELED`, `6=ABORTED`)
6. กรณีขอยกเลิก client ส่ง `action_cancel_goal` และ server ตอบ `action_cancel_response` แล้วจบด้วย `action_result` (`status: 5`)

## ตัวอย่าง Schema หลัก

- `UserRequest`: `request_id`, `session_id`, `text`
- `IntentResult`: `stamp`, `request_id`, `session_id`, `status` (`1=NAVIGATE`, `2=CLARIFY`, `3=UNSUPPORTED`, `4=FAILED`), `destination_id`, `message`, `error_code`
- `IntentDispatch`: `stamp`, `request_id`, `session_id`, `destination_id`, `status` (`1=SENT`, `2=UNKNOWN`)
- `NavigationState`: `stamp`, `request_id`, `destination_id`, `phase`, `ready_for_goal`, `distance_remaining_m`, `error_code`, `error_msg`
- `SceneObservation`: `header` (`stamp`, `frame_id`), `observation_id`, `generated_at`, `description`
- `Subtitle`: `stamp`, `request_id`, `observation_id`, `text`, `ttl` (`text=""` และ `ttl=0` คือล้างทันที)
- `Image`: `header`, `height`, `width`, `encoding` (`jpeg`/`png`/`bgr8`), `data_b64`

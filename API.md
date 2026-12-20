# color_digital_life Web API 契约（前后端共同遵守）

所有接口以 `http://127.0.0.1:8765` 为根，JSON 收发（除 `GET /api/tts` 返回音频）。
除 `POST /api/login`、`GET /api/session`、`GET /api/health` 外，均需请求头 `X-Token: <token>`，
未登录返回 `401 {"ok":false,"error":"unauthorized"}`。
统一返回约定：成功 `{"ok":true, ...}`，失败 `{"ok":false,"error":"..."}`（HTTP 400/401/500）。

## 认证
- `POST /api/login` body `{"password":"..."}` → `{"ok":true,"token":"...","username":"admin"}`
- `GET /api/session` → `{"ok":true,"logged_in":bool,"username":"admin","version":"1.0.0","need_setup":bool}`
- `POST /api/logout` → `{"ok":true}`

## 总览 / 状态 / 日志
- `GET /api/overview` → `{"ok":true,"system":{"cpu":12.3,"mem":48.1,"mem_used":7.8,"mem_total":16,"gpu":null,"gpu_name":"","disk_free":123.4},"metrics":{"total_calls":3,"total_tokens":1234,"uptime":3600,"failures":0,"models":[{"id":"chat_main","name":"DeepSeek","kind":"chat","calls":2,"tokens":900,"latency":1.2,"fail":0}]},"state":{"energy":78.2,"hunger":31.5,"emotion":"平静","emotion_color":"#8fb8ff","sleeping":false},"version":"1.0.0","server_time":"2026-12-13 13:45:00"}`
- `GET /api/state` → `{"ok":true,"state":{...同 life_state.snapshot(): energy,hunger,valence,arousal,emotion,emotion_color,emotion_intensity,sleeping,sleep_kind,sleep_reason,sleep_started,sleep_until,last_interaction,last_dream,offline,stats},"clock":{"activity":{ "0":"low",...24 项 },"sleep_time":"23:30","wake_time":"07:00","jitter_minutes":45,"wake_today":"07:12","night":false},"config":{"sleep":{...},"dream":{...},"diary":{...},"nap_min_minutes":30,"nap_max_minutes":120},"foods":[{"name":"面包","value":12}]}`
- `GET /api/state/timeline?minutes=180` → `{"ok":true,"series":[{"t":1700000000,"energy":78,"hunger":31,"valence":0.18,"arousal":0.32,"emotion":"平静","sleeping":false}]}`
- `POST /api/state` body `{"action":"feed","food":"拉面"}` / `{"action":"sleep","kind":"night"}` / `{"action":"wake"}` / `{"action":"nap"}` / `{"action":"set","energy":80,"hunger":20,"valence":0.2,"arousal":0.3}` → `{"ok":true,"state":{...}}`
- `POST /api/state/config` body `{"patch":{"sleep":{"wake_time":"07:30"},"activity":{"0":"low"}}}` → `{"ok":true,"config":{...}}`
- `GET /api/logs?level=ALL&q=&limit=300&offset=0` → `{"ok":true,"lines":[{"ts":1700000000.1,"time":"13:45:00","level":"INFO","module":"color_digital_life","msg":"..."}]}`
- `GET /api/metrics/history?minutes=120` → `{"ok":true,"hourly":[{"t":1700000000,"calls":3,"tokens":900}],"system":[{"t":1700000000,"cpu":12.3,"mem":48.1}]}`

## 配置 / 模型 / 平台 / 插件
- `GET /api/config` → `{"ok":true,"config":{...settings.yaml 全部内容，api_key/token 已掩码为 "••••" 或原值 + "masked":true}}`
- `POST /api/config` body `{"patch":{...}}`（深合并保存）→ `{"ok":true,"config":{...}}`
- `GET /api/models` → `{"ok":true,"kinds":["chat","voice","image","semantic","embedding","rerank"],"groups":{"chat":[{...}],"voice":[],"image":[],"semantic":[],"embedding":[],"rerank":[]}}`，每个模型 `{id,name,base_url,api_key(masked),model,temperature,max_tokens,enabled}`；语音模型另带 `voice` 音色字段
- `POST /api/models` body `{"action":"add|update|delete|test","kind":"chat","id":"...","model":{...}}` → `{"ok":true,"groups":{...},"test":{"ok":true,"latency":0.4,"msg":"连接正常"}}`（test 时）
- `GET /api/platforms` → `{"ok":true,"platforms":{"onebot":{...},"wechat":{...},"douyin":{...},"bilibili":{...}},"onebot":{"state":"connected","connected":true,"self_id":"...","nickname":"...","ws_url":"ws://...","last_error":"","events":0,"reconnects":0,"token_set":true}}`
- `POST /api/platforms` body `{"platform":"onebot","patch":{"enabled":true,"ws_url":"ws://127.0.0.1:3001","token":"...","self_id":""},"test":true}` → `{"ok":true,"platforms":{...},"onebot":{...},"test":{"ok":true,"msg":"连接正常，已登录 QQ ...","self_id":"...","nickname":"..."}}`
- OneBot 连接：`platforms.onebot.ws_url` 为 OneBot v11 正向 WebSocket 节点地址（支持 `ws://`/`wss://`；`host:port` 自动补 `ws://`，`http(s)://` 自动换 `ws(s)://`），`token` 为 access token（同时走 `?access_token=` 与 `Authorization: Bearer`），`self_id` 可选用于核对登录 QQ。保存且 `enabled=true` 后自动连接并重连；`POST /api/platform/logout {"platform":"onebot"}` 断开并关闭启用；`POST /api/onebot/event` 仍保留为可选事件上报入口
- `GET /api/plugins` → `{"ok":true,"plugins":[{"name":"mood_echo","version":"1.0","description":"...","enabled":true,"hooks":["on_msg"],"loaded":true}]}`
- `POST /api/plugins` body `{"action":"enable|disable|reload","name":"mood_echo"}` → `{"ok":true,"plugins":[...]}`

## 角色
- `GET /api/character` → `{"ok":true,"personas":[{"id":"color","name":"Color","active":true}],"active":"color","content":"# 人格...","card":{"name":"Color","gender":"","age":"","job":"","style":"","past":""}}`
- `POST /api/character` body `{"action":"switch|save|create|delete","id":"color","content":"...","card":{...}}` → `{"ok":true,...}`
- `GET /api/character/relations` → `{"ok":true,"relations":[{"id":"...","platform":"qq","session":"private","user":"...","level":0.6,"tone":"...","note":"..."}]}`
- `POST /api/character/relations` body `{"action":"save|delete","relation":{...}}` → `{"ok":true,"relations":[...]}`

## 记忆 / 学习
- `GET /api/memories?q=&limit=100&category=` → `{"ok":true,"items":[{"id","text","category","priority","weight","valence","tags","isolation","recall_count","created_at","user_id"}],"stats":{"count":12,"core":2,"archived":0}}`
- `POST /api/memories` body `{"action":"add|update|delete","item":{...}}` → `{"ok":true,"items":[...]}`
- `GET /api/memories/star` → `{"ok":true,"points":[{"id","label","x","y","weight","size","valence","color","category","created_at","recall_count","isolation"}],"links":[{"a","b","sim"}],"stats":{...}}`
- `GET /api/memories/timeline` → `{"ok":true,"items":[{"id","text","category","weight","at","valence"}]}`
- `GET /api/memories/detail?id=` → `{"ok":true,"memory":{...},"neighbors":[...]}`
- `POST /api/memories/maintain` body `{"action":"sweep|consolidate|conflicts|link"}` → `{"ok":true,"result":{...}}`
- `GET /api/learning` → `{"ok":true,"items":[{"id","title","content","category","tags","mastery":0.4,"hits":3,"created_at"}],"stats":{"count":5,"avg_mastery":0.4}}`
- `POST /api/learning` body `{"action":"add|update|delete|import|test","item":{...},"text":"","title":""}` → `{"ok":true,"items":[...]}`

## 环境 / 决策思维 / 创作 / 产出 / 外部
- `GET /api/env` → `{"ok":true,"scenes":[{"id":"home","name":"家","desc":"..."}],"config":{"scene":"home","bind_state":true,"lock_daytime":false,"light":0.7,"temperature":0.5,"particles":0.4,"weather":"clear"},"state":{"scene":"home","weather":"clear","light":0.7,"tint":"#2a3350","synced":true,"events":[{"t":1700000,"text":"..."}]}}`
- `POST /api/env` body `{"action":"config","patch":{...}}` / `{"action":"scene","scene":"home"}` / `{"action":"snapshot"}` / `{"action":"inject","kind":"rain"}` / `{"action":"bind","enabled":true}` → `{"ok":true,"state":{...}}`
- `GET /api/think` → `{"ok":true,"records":[{"id","created_at","trigger":"idle","chain":[{"step":"感知","text":"..."},...],"decision":"...","duration_ms":120,"settings":{"depth":2,"subconscious":true,"mode":"auto"}}],"settings":{"depth":2,"subconscious":true,"mode":"auto"}}`
- `POST /api/think` body `{"action":"run","scenario":"..."}` / `{"action":"save_settings","settings":{...}}` / `{"action":"clear"}` → `{"ok":true,"records":[...],"settings":{...}}`
- `GET /api/creation` → `{"ok":true,"config":{...},"artworks":[{"id","prompt","url","model","status","created_at","style"}]}`
- `POST /api/creation` body `{"action":"config","patch":{...}}` / `{"action":"generate","prompt":"..."}` / `{"action":"delete","id":"..."}` → `{"ok":true,...}`
- `GET /api/output` → `{"ok":true,"config":{...output + tts...}}`
- `POST /api/output` body `{"action":"save","config":{...}}` / `{"action":"preview","text":"..."}` → `{"ok":true,"config":{...},"preview":{"chunks":["..."],"emoji":"😊","tts_url":"/api/tts?...","delay_ms":550}}`
- `GET /api/external` → `{"ok":true,"connections":[{"key":"weather","name":"和风天气","enabled":false,"status":"未启用","last":"","summary":""}]}`
- `POST /api/external` body `{"action":"save|test|refresh","key":"weather","patch":{...}}` → `{"ok":true,"connections":[...]}`

## 设置 / 维护
- `GET /api/settings` → `{"ok":true,"account":{"username":"admin"},"maintenance":{"backups":[{"name":"...","size":12345,"at":1700000}],"data_size":123456,"cache_size":2345,"db":{...}},"about":{"name":"color_digital_life","version":"1.0.0","stack":["Python 3","原生 Web","JSON 存储"],"changelog":["..."]}}`
- `POST /api/settings` body `{"action":"password","old":"","new":""}` / `{"action":"backup"}` / `{"action":"restore","name":""}` / `{"action":"clear_cache"}` / `{"action":"reset_logs"}` / `{"action":"restart"}` → `{"ok":true,...}`

## 对话 / TTS / 头像
- `POST /api/chat` body `{"text":"...","channel":"private","user_id":"owner"}` → `{"ok":true,"reply":"...","chunks":["..."],"emotion":{"name":"开心","valence":0.4,"arousal":0.5,"color":"#ffd479"},"state":{...},"thoughts":["..."],"memory_used":[{"id","text"}],"tts_url":"/api/tts?text=...","sleeping":false,"queued":false}`
- `GET /api/chat/history?limit=50` → `{"ok":true,"messages":[{"role":"user|assistant","text":"...","at":1700000,"emotion":""}]}`
- `GET /api/tts?text=...` → `audio/wav`（无 TTS 时返回 404 JSON）
- `GET /api/avatar.svg` → SVG 图像（角色形象）
- `GET /api/health` → `{"ok":true,"ts":1700000}`


## 平台接入（新增）

- `GET /api/platforms` → `{"ok":true,"platforms":{...},"auth":{...},"logged_in":{"douyin":false,...},"capabilities":{...},"browse":{"douyin":{...},"bilibili":{...}},"recent_actions":[...],"ffmpeg":{"available":true,"version":"..."}}`
- `POST /api/platforms` body `{"platform":"douyin","patch":{"enabled":true,"sign_service":"","browse":{...},"share":{...}},"test":false}` → 深合并保存
- `POST /api/platform/qr` body `{"platform":"bilibili|douyin|wechat"}` → `{"ok":true,"qr_url":"","image":"data:image/png;base64,...","key":"...","mode":"official-web","message":""}`（失败时返回 `{"ok":false,"mode":"cookie","message":"..."}`）
- `GET /api/platform/qr/status?platform=&key=` → `{"ok":true,"status":"waiting|scanned|success|expired|unsupported","message":"..."}`
- `POST /api/platform/cookie` body `{"platform":"bilibili|douyin","cookie":"SESSDATA=...; bili_jct=..."}` → 校验并保存
- `POST /api/platform/logout` body `{"platform":"..."}`
- `POST /api/platform/action` body `{"platform":"douyin","action":"run"}`（异步）/ `{"action":"run_sync","limit":2}`（同步，测试用）
- `GET /api/platform/actions?limit=40` → 最近动作记录（含 `simulated` 标记）
- `GET /api/platform/ffmpeg` → `{"ok":true,"available":true,"ffmpeg":"...","version":"..."}`

配置字段（`platforms.douyin` / `platforms.bilibili`）：

```
browse: windows[], per_session, daily_max, dwell_min, dwell_max,
        like_prob, comment_prob, comment_at_prob, coin_prob(B站),
        aggressiveness(积极|适中|少分享), action_interval_min, action_interval_max
share:  target(douyin_private|qq|wechat|both|all), owner_id, friend_ids,
        qq_number, wxid, send_video(bool)
sign_service(抖音): 第三方签名代理地址，空=演示模式
```

微信：`gateway(gewechat|wechatpadpro), base_url, token, app_id, wxid`

# 手动导入数据源

## 概述

此数据源从 JSON/CSV 文件导入消息, **无需解密**。

适用场景:
- 不愿/不能使用自动化数据源的用户
- 测试与演示
- 数据迁移

## 支持的文件格式

### NDJSON (推荐)

每行一个 JSON 对象:

```json
{"timestamp": 1700000000, "chat_id": "wxid_xxx", "chat_display": "张三", "is_group": false, "sender_id": "u1", "sender_display": "李四", "msg_type": "text", "text": "明天交报告"}
```

### JSON 数组

```json
[
  {"timestamp": 1700000000, "chat_id": "c1", "text": "...", ...},
  {"timestamp": 1700000001, "chat_id": "c1", "text": "...", ...}
]
```

### CSV

```csv
timestamp,chat_id,chat_display,is_group,sender_id,sender_display,msg_type,text
1700000000,wxid_xxx,张三,false,u1,李四,text,明天交报告
```

## 字段说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `timestamp` | int | 是 | Unix 时间戳 (秒) |
| `chat_id` | str | 是 | 会话唯一 ID |
| `chat_display` | str | 否 | 会话显示名 (默认用 chat_id) |
| `is_group` | bool | 否 | 是否群聊 (默认 false) |
| `sender_id` | str | 否 | 发送者 ID |
| `sender_display` | str | 否 | 发送者显示名 |
| `msg_type` | str | 否 | 消息类型 (text/file/image/..., 默认 text) |
| `text` | str | 是 | 消息文本 |
| `file_name` | str | 否 | 文件名 (msg_type=file 时) |
| `file_size` | int | 否 | 文件大小 (字节) |

## 配置

```toml
[[datasources]]
backend = "manual"
enabled = true
import_dir = "C:/path/to/exports"  # 扫描此目录所有 .json/.csv
# 或指定单个文件:
# import_file = "C:/path/to/data.json"
```

## 数据导出示例

### 从其他工具导出

如果你已有聊天记录(如从其他导出工具), 转成 NDJSON 即可。

Python 示例:

```python
import json

messages = [
    {"timestamp": 1700000000, "chat_id": "...", "text": "..."},
    # ...
]

with open("export.jsonl", "w", encoding="utf-8") as f:
    for m in messages:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")
```

## 优势

- ✅ **无解密风险** — 纯文件导入
- ✅ **完全可控** — 你决定导入什么
- ✅ **跨平台** — 不依赖特定客户端
- ✅ **适合测试** — 可构造任意测试数据

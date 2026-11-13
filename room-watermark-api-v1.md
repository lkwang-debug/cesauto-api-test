# 4.39.8 录制水印 `/api/v1` 接口文档

## 1. 变更说明

4.39.8 将录制水印配置从会议室录制设置接口中拆出，统一通过独立接口维护。

相关提交：

| 提交 | 说明 |
| --- | --- |
| `162ab1395` | 重构录制水印配置模型 |
| `d2acb1dcf` | 新增 `/api/v1/room/watermark` 统一接口，解耦录制设置 |
| `db828c734` | 全局录制设置支持播放水印配置返回和保存 |
| `05f48e196` | 更新水印初始化 SQL |
| `a6a9b5aeb` | 水印表初始化 |

## 2. 接口范围

接口 Controller：

`hst_fmapi_rest/src/main/java/com/hst/ces/fmapirest/controller/RoomWatermarkController.java`

接口前缀：

`/api/v1/room/watermark`

接口列表：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/v1/room/watermark/{roomId}` | `GET` | 查询录制水印配置 |
| `/api/v1/room/watermark/{roomId}` | `POST` | 保存录制水印配置，支持 JSON 请求体 |
| `/api/v1/room/watermark/{roomId}` | `POST` | 保存录制水印配置并上传图片，支持 `multipart/form-data` |
| `/api/v1/room/watermark/{roomId}/reset` | `POST` | 删除会议室级水印配置，使会议室回退全局配置 |

## 3. 作用范围

路径参数 `roomId` 决定配置范围：

| `roomId` | 含义 | 数据落库范围 |
| --- | --- | --- |
| `0` | 全局录制水印配置 | `watermark_target_type=GLOBAL`、`watermark_target_id=0` |
| `>0` | 指定会议室录制水印配置 | `watermark_target_type=ROOM`、`watermark_target_id=roomId` |

查询规则：

| 场景 | 返回规则 |
| --- | --- |
| 查询 `roomId=0` | 返回全局录制水印配置；如果没有记录，返回默认配置 |
| 查询 `roomId>0` 且会议室存在单独配置 | 返回会议室级配置 |
| 查询 `roomId>0` 且会议室没有单独配置 | 回退返回全局录制水印配置 |

保存规则：

| 场景 | 保存规则 |
| --- | --- |
| 保存 `roomId=0` | 覆盖保存全局录制水印配置 |
| 保存 `roomId>0` | 覆盖保存会议室级录制水印配置 |
| 重置 `roomId>0` | 删除会议室级配置，后续查询回退全局 |
| 重置 `roomId=0` 或空值 | 当前代码不删除全局配置，直接返回成功 |

## 4. 通用响应结构

接口返回 `Result<T>`。

成功示例：

```json
{
  "code": "0",
  "msg": "success",
  "data": []
}
```

失败示例：

```json
{
  "code": "57010",
  "msg": "水印类型不能为空",
  "data": null
}
```

说明：不同调用链中成功文案字段可能表现为 `msg` 或同等成功消息字段，以项目统一 `Result` 序列化为准。

## 5. 水印配置模型

模型类：

`com.hst.ces.meeting.domain.model.record.WatermarkSettingVO`

字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `scope` | `string` | 否 | 水印场景。录制接口保存时后端固定归一为 `RECORDING`；请求可不传 |
| `contentType` | `string` | 是 | 水印类型，支持 `TIME`、`RECORDER_IDENTITY`、`TEXT`、`IMAGE` |
| `contentMode` | `string` | 否 | 水印取值模式。后端会按类型归一，`TIME`/`RECORDER_IDENTITY` 为 `DEFAULT`，`TEXT`/`IMAGE` 为 `CUSTOM` |
| `enabled` | `boolean` | 否 | 是否启用；未传按 `false` 处理 |
| `contentValue` | `string` | 按类型 | 自定义内容。`TEXT` 为文字内容，`IMAGE` 为图片资源 ID，`TIME` 和 `RECORDER_IDENTITY` 不需要 |
| `style` | `object` | 否 | 样式配置；未传或非法值会使用默认值 |
| `sortOrder` | `number` | 否 | 展示顺序；未传按类型默认排序 |

### 5.1 `contentType` 取值

| 值 | 含义 | `contentMode` | `contentValue` |
| --- | --- | --- | --- |
| `TIME` | 时间水印 | 后端固定为 `DEFAULT` | 不需要，后端置空或忽略 |
| `RECORDER_IDENTITY` | 默认录制人身份文字水印 | 后端固定为 `DEFAULT` | 不需要，后端置空 |
| `TEXT` | 自定义文字水印 | 后端固定为 `CUSTOM` | 自定义文字 |
| `IMAGE` | 图片水印 | 后端固定为 `CUSTOM` | 图片资源 ID |

`RECORDER_IDENTITY` 说明：这是 fmweb/db 中用于表示“默认身份文字”的业务配置类型。底层录制服务渲染时仍应按文字水印处理，最终文本由调用方按会议室 ID、录制发起人昵称、发起人 USERID 后 4 位生成。

### 5.2 `scope` 取值

| 值 | 含义 | 当前接口是否支持 |
| --- | --- | --- |
| `RECORDING` | 录制水印 | 支持，`/api/v1/room/watermark` 保存时固定使用 |
| `PLAYBACK` | 播放水印 | 不通过该接口保存；全局播放水印由后台全局录制设置相关逻辑处理 |

## 6. 样式字段

### 6.1 位置 `location`

| 值 | 含义 |
| --- | --- |
| `LEFT_TOP` | 左上 |
| `LEFT_BOTTOM` | 左下 |
| `RIGHT_TOP` | 右上 |
| `RIGHT_BOTTOM` | 右下 |
| `RANDOM` | 随机位置，仅文字类水印支持 |

### 6.2 时间水印样式

适用 `contentType=TIME`。

| 字段 | 类型 | 规则 | 默认值 |
| --- | --- | --- | --- |
| `color` | `string` | 颜色字符串，非空时使用传入值 | `#169fD5` |
| `opacity` | `number` | 0 到 100 | `60` |
| `location` | `string` | `LEFT_TOP`、`LEFT_BOTTOM`、`RIGHT_TOP`、`RIGHT_BOTTOM` | `RIGHT_BOTTOM` |
| `fontSize` | `number` | 12 到 36 | `16` |

示例：

```json
{
  "color": "#169fD5",
  "opacity": 60,
  "location": "RIGHT_BOTTOM",
  "fontSize": 16
}
```

### 6.3 文字水印样式

适用 `contentType=RECORDER_IDENTITY` 和 `contentType=TEXT`。

| 字段 | 类型 | 规则 | 默认值 |
| --- | --- | --- | --- |
| `color` | `string` | 颜色字符串，非空时使用传入值 | `#169fD5` |
| `opacity` | `number` | 0 到 100 | `60` |
| `location` | `string` | `LEFT_TOP`、`LEFT_BOTTOM`、`RIGHT_TOP`、`RIGHT_BOTTOM`、`RANDOM` | `RANDOM` |
| `fontSize` | `number` | 12 到 36 | `16` |
| `randomInterval` | `number` | 1 到 60 秒 | `5` |

示例：

```json
{
  "color": "#169fD5",
  "opacity": 60,
  "location": "RANDOM",
  "fontSize": 16,
  "randomInterval": 5
}
```

### 6.4 图片水印样式

适用 `contentType=IMAGE`。

| 字段 | 类型 | 规则 | 默认值 |
| --- | --- | --- | --- |
| `opacity` | `number` | 0 到 100 | `50` |
| `location` | `string` | `LEFT_TOP`、`LEFT_BOTTOM`、`RIGHT_TOP`、`RIGHT_BOTTOM` | `LEFT_TOP` |

示例：

```json
{
  "opacity": 50,
  "location": "LEFT_TOP"
}
```

## 7. 默认配置

当数据库没有配置，或保存时某些类型未传入时，后端会按默认配置补齐。

录制水印默认项：

| `contentType` | `contentMode` | `enabled` | `contentValue` | `sortOrder` |
| --- | --- | --- | --- | --- |
| `TIME` | `DEFAULT` | `false` | `null` | `10` |
| `RECORDER_IDENTITY` | `DEFAULT` | `false` | `null` | `20` |
| `IMAGE` | `CUSTOM` | `false` | `null` | `30` |

注意：默认配置中没有 `TEXT` 自定义文字项；只有请求传入 `TEXT` 时才会保存并返回。

## 8. 接口 1：查询录制水印配置

### 8.1 请求

```http
GET /api/v1/room/watermark/{roomId}
```

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `roomId` | `number` | 是 | `0` 表示全局配置，`>0` 表示会议室级配置 |

请求示例：

```http
GET /api/v1/room/watermark/0
```

### 8.2 响应

`data` 类型：`WatermarkSettingVO[]`

响应示例：

```json
{
  "code": "0",
  "msg": "success",
  "data": [
    {
      "scope": "RECORDING",
      "contentType": "TIME",
      "contentMode": "DEFAULT",
      "enabled": true,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RIGHT_BOTTOM",
        "fontSize": 16
      },
      "sortOrder": 10
    },
    {
      "scope": "RECORDING",
      "contentType": "RECORDER_IDENTITY",
      "contentMode": "DEFAULT",
      "enabled": false,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RANDOM",
        "fontSize": 16,
        "randomInterval": 5
      },
      "sortOrder": 20
    },
    {
      "scope": "RECORDING",
      "contentType": "IMAGE",
      "contentMode": "CUSTOM",
      "enabled": false,
      "contentValue": null,
      "style": {
        "opacity": 50,
        "location": "LEFT_TOP"
      },
      "sortOrder": 30
    }
  ]
}
```

## 9. 接口 2：保存录制水印配置 JSON

### 9.1 请求

```http
POST /api/v1/room/watermark/{roomId}
Content-Type: application/json
```

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `roomId` | `number` | 是 | `0` 表示保存全局配置，`>0` 表示保存会议室级配置 |

请求体类型：`WatermarkSettingVO[]`

请求体说明：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `contentType` | `string` | 是 | 水印类型 |
| `enabled` | `boolean` | 否 | 是否启用，未传按 `false` |
| `contentValue` | `string` | 按类型 | `TEXT` 启用时必须为 1 到 32 个中文、数字、字母；`IMAGE` 为图片资源 ID |
| `style` | `object` | 否 | 样式配置 |
| `sortOrder` | `number` | 否 | 排序 |

请求示例：

```json
[
  {
    "contentType": "TIME",
    "enabled": true,
    "style": {
      "color": "#169fD5",
      "opacity": 60,
      "location": "RIGHT_BOTTOM",
      "fontSize": 16
    },
    "sortOrder": 10
  },
  {
    "contentType": "RECORDER_IDENTITY",
    "enabled": true,
    "style": {
      "color": "#169fD5",
      "opacity": 60,
      "location": "RANDOM",
      "fontSize": 16,
      "randomInterval": 5
    },
    "sortOrder": 20
  },
  {
    "contentType": "TEXT",
    "enabled": true,
    "contentValue": "内部会议",
    "style": {
      "color": "#169fD5",
      "opacity": 60,
      "location": "RANDOM",
      "fontSize": 16,
      "randomInterval": 5
    },
    "sortOrder": 25
  },
  {
    "contentType": "IMAGE",
    "enabled": true,
    "contentValue": "file-id-001",
    "style": {
      "opacity": 50,
      "location": "LEFT_TOP"
    },
    "sortOrder": 30
  }
]
```

### 9.2 响应

`data` 类型：`WatermarkSettingVO[]`

响应为后端归一化后的完整配置。后端会补齐默认项、修正 `scope`、`contentMode`、默认样式和默认排序。

响应示例：

```json
{
  "code": "0",
  "msg": "success",
  "data": [
    {
      "scope": "RECORDING",
      "contentType": "TIME",
      "contentMode": "DEFAULT",
      "enabled": true,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RIGHT_BOTTOM",
        "fontSize": 16
      },
      "sortOrder": 10
    },
    {
      "scope": "RECORDING",
      "contentType": "RECORDER_IDENTITY",
      "contentMode": "DEFAULT",
      "enabled": true,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RANDOM",
        "fontSize": 16,
        "randomInterval": 5
      },
      "sortOrder": 20
    },
    {
      "scope": "RECORDING",
      "contentType": "TEXT",
      "contentMode": "CUSTOM",
      "enabled": true,
      "contentValue": "内部会议",
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RANDOM",
        "fontSize": 16,
        "randomInterval": 5
      },
      "sortOrder": 25
    },
    {
      "scope": "RECORDING",
      "contentType": "IMAGE",
      "contentMode": "CUSTOM",
      "enabled": true,
      "contentValue": "file-id-001",
      "style": {
        "opacity": 50,
        "location": "LEFT_TOP"
      },
      "sortOrder": 30
    }
  ]
}
```

## 10. 接口 3：保存录制水印配置并上传图片

### 10.1 请求

```http
POST /api/v1/room/watermark/{roomId}
Content-Type: multipart/form-data
```

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `roomId` | `number` | 是 | `0` 表示保存全局配置，`>0` 表示保存会议室级配置 |

表单参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `settings` | `string` | 是 | `WatermarkSettingVO[]` 的 JSON 字符串 |
| `file` | `file` | 否 | 图片水印文件。传入后后端校验并上传，上传成功后自动把文件 ID 写入第一条 `contentType=IMAGE` 的 `contentValue` |

请求示例：

```bash
curl -X POST 'http://host/api/v1/room/watermark/0' \
  -F 'settings=[{"contentType":"TIME","enabled":true,"style":{"opacity":60,"location":"RIGHT_BOTTOM","fontSize":16},"sortOrder":10},{"contentType":"IMAGE","enabled":true,"style":{"opacity":50,"location":"LEFT_TOP"},"sortOrder":30}]' \
  -F 'file=@/path/logo.png'
```

### 10.2 处理规则

| 场景 | 处理 |
| --- | --- |
| `file` 为空 | 只按 `settings` 保存配置 |
| `file` 非空 | 调用 `WatermarkImageUtil.checkWatermarkImage(file)` 校验图片 |
| 图片校验失败 | 直接返回校验失败结果，不保存配置 |
| 图片校验成功 | 调用 `recordingService.uploadFile(file)` 上传图片，返回 `fileId` |
| 存在 `contentType=IMAGE` 配置 | 后端把 `fileId` 写入该配置的 `contentValue` |
| 不存在 `contentType=IMAGE` 配置 | 上传成功但不会回填图片配置；后续归一化仍会返回默认 `IMAGE` 项 |

### 10.3 响应

`data` 类型：`WatermarkSettingVO[]`

响应示例：

```json
{
  "code": "0",
  "msg": "success",
  "data": [
    {
      "scope": "RECORDING",
      "contentType": "TIME",
      "contentMode": "DEFAULT",
      "enabled": true,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RIGHT_BOTTOM",
        "fontSize": 16
      },
      "sortOrder": 10
    },
    {
      "scope": "RECORDING",
      "contentType": "RECORDER_IDENTITY",
      "contentMode": "DEFAULT",
      "enabled": false,
      "contentValue": null,
      "style": {
        "color": "#169fD5",
        "opacity": 60,
        "location": "RANDOM",
        "fontSize": 16,
        "randomInterval": 5
      },
      "sortOrder": 20
    },
    {
      "scope": "RECORDING",
      "contentType": "IMAGE",
      "contentMode": "CUSTOM",
      "enabled": true,
      "contentValue": "uploaded-file-id",
      "style": {
        "opacity": 50,
        "location": "LEFT_TOP"
      },
      "sortOrder": 30
    }
  ]
}
```

## 11. 接口 4：重置会议室水印配置

### 11.1 请求

```http
POST /api/v1/room/watermark/{roomId}/reset
```

路径参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `roomId` | `number` | 是 | 仅 `>0` 有实际删除效果 |

请求示例：

```http
POST /api/v1/room/watermark/10001/reset
```

### 11.2 响应

成功响应：

```json
{
  "code": "0",
  "msg": "success",
  "data": null
}
```

后续查询该会议室：

```http
GET /api/v1/room/watermark/10001
```

如果没有重新保存会议室级配置，将返回全局配置。

## 12. 校验和错误

### 12.1 水印类型校验

| 场景 | 错误码 | 错误信息 |
| --- | --- | --- |
| 配置项为空或 `contentType` 为空 | `57010` | `水印类型不能为空` |
| `contentType` 非支持类型 | `57010` | `不支持的水印类型` |

支持类型：

```text
TIME
RECORDER_IDENTITY
TEXT
IMAGE
```

### 12.2 自定义文字校验

触发条件：

| 场景 | 是否校验 `contentValue` |
| --- | --- |
| `contentType=TEXT` 且 `enabled=true` | 是 |
| `contentType=TEXT` 且 `contentValue` 非空 | 是 |
| `contentType=TEXT` 且 `enabled=false` 且 `contentValue` 为空 | 不校验 |

规则：

| 项 | 规则 |
| --- | --- |
| 长度 | 1 到 32 个字符 |
| 字符范围 | 中文、数字、大小写英文字母 |
| 正则 | `^[\u4e00-\u9fa5A-Za-z0-9]{1,32}$` |

错误：

| 错误码 | 错误信息 |
| --- | --- |
| `57010` | `水印文字仅支持1到32个中文、数字、字母` |

### 12.3 样式归一化

样式字段非法时，后端不报错，按默认值覆盖：

| 字段 | 非法处理 |
| --- | --- |
| `opacity` 超出范围或不是数字 | 使用默认透明度 |
| `fontSize` 超出范围或不是数字 | 使用默认字号 |
| `randomInterval` 超出范围或不是数字 | 使用默认随机切换间隔 |
| `location` 不在允许范围内 | 使用对应类型默认位置 |
| `style` 为空 | 使用对应类型默认样式 |

## 13. 数据库映射

表：`t_watermark_setting`

接口字段和数据库字段映射：

| 接口字段 | 数据库字段 | 说明 |
| --- | --- | --- |
| `scope` | `watermark_scope` | 水印场景，录制为 `RECORDING` |
| `contentType` | `watermark_type` | 水印类型 |
| `contentMode` | `watermark_value_mode` | 水印取值模式 |
| `enabled` | `enable_status` | `true` 存 `1`，`false` 存 `0` |
| `contentValue` | `watermark_value` | 自定义文字或图片资源 ID |
| `style` | `style_config` | JSON 字符串 |
| `sortOrder` | `sequence_no` | 展示顺序 |
| `roomId=0` | `watermark_target_type=GLOBAL`、`watermark_target_id=0` | 全局配置 |
| `roomId>0` | `watermark_target_type=ROOM`、`watermark_target_id=roomId` | 会议室级配置 |

唯一键：

```sql
UNIQUE KEY `uk_watermark_setting` (
  `watermark_scope`,
  `watermark_target_type`,
  `watermark_target_id`,
  `watermark_type`,
  `watermark_value_mode`
)
```

保存行为：先删除目标范围旧配置，再插入归一化后的配置列表。

## 14. 与录制设置接口的关系

4.39.8 后，会议室录制设置接口不再读写水印字段。

已移除耦合：

| 文件 | 改动 |
| --- | --- |
| `hst_fmapi_rest/src/main/java/com/hst/ces/fmapirest/model/RecordSettingVO.java` | 移除 `watermarkSettings` 字段 |
| `hst_fmapi_rest/src/main/java/com/hst/ces/fmapirest/service/impl/RoominfoServiceImpl.java` | `editRoomRecordSettings` 不再保存水印；`queryRoomRecordSettings` 不再返回水印 |

调用方需要调整为：

| 需求 | 调用接口 |
| --- | --- |
| 查询会议室录制设置 | 原会议室录制设置接口 |
| 保存会议室录制设置 | 原会议室录制设置接口 |
| 查询全局或会议室水印 | `GET /api/v1/room/watermark/{roomId}` |
| 保存全局或会议室水印 | `POST /api/v1/room/watermark/{roomId}` |
| 删除会议室级水印并回退全局 | `POST /api/v1/room/watermark/{roomId}/reset` |

## 15. 完整调用示例

### 15.1 查询全局水印

```bash
curl 'http://host/api/v1/room/watermark/0'
```

### 15.2 保存全局水印

```bash
curl -X POST 'http://host/api/v1/room/watermark/0' \
  -H 'Content-Type: application/json' \
  -d '[{"contentType":"TIME","enabled":true,"style":{"opacity":60,"location":"RIGHT_BOTTOM","fontSize":16},"sortOrder":10},{"contentType":"RECORDER_IDENTITY","enabled":true,"style":{"opacity":60,"location":"RANDOM","fontSize":16,"randomInterval":5},"sortOrder":20},{"contentType":"IMAGE","enabled":false,"style":{"opacity":50,"location":"LEFT_TOP"},"sortOrder":30}]'
```

### 15.3 查询会议室水印

```bash
curl 'http://host/api/v1/room/watermark/10001'
```

### 15.4 保存会议室水印并上传图片

```bash
curl -X POST 'http://host/api/v1/room/watermark/10001' \
  -F 'settings=[{"contentType":"TIME","enabled":true,"style":{"opacity":60,"location":"RIGHT_BOTTOM","fontSize":16},"sortOrder":10},{"contentType":"IMAGE","enabled":true,"style":{"opacity":50,"location":"LEFT_TOP"},"sortOrder":30}]' \
  -F 'file=@/path/logo.png'
```

### 15.5 重置会议室水印

```bash
curl -X POST 'http://host/api/v1/room/watermark/10001/reset'
```

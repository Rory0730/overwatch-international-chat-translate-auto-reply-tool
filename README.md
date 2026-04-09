# MyTranslator

一个面向《守望先锋》聊天框的本地 OCR 翻译与快捷回复工具。

它会截取聊天区域，识别韩文 / 英文聊天内容，调用 DeepSeek 翻译成中文，并支持语音朗读、快捷回复、剪贴板复制、手动 OCR 触发和提示语音。

## 功能概览

- 截取聊天框区域并进行 OCR 识别
- 支持英文 + 韩文识别，默认语言为 `eng+kor`
- 自动过滤日志、路径、系统通知、复活提示、切换英雄提示等无关内容
- 调用 DeepSeek 翻译聊天内容
- 本地语音朗读翻译结果
- 支持快捷回复，输出到剪贴板或填入聊天框
- 支持回复语言切换：英语 / 韩语
- 支持回复语气切换：友好 / 强势
- 支持 OCR 手动触发：键盘热键或鼠标侧键
- 支持提示语音，用于反馈“已抓取 / 已复制 / 已切换”

## 工作流程

1. 截取聊天框区域
2. OCR 识别文本
3. 清洗无关内容并去重
4. 调用 DeepSeek 翻译
5. 本地语音朗读中文翻译
6. 按热键生成回复，并复制到剪贴板或填入聊天框

## 安装

### 1. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

### 2. 安装 Tesseract OCR

请先安装 Tesseract OCR 引擎，并确保可执行文件路径可用。

Windows 常见路径：

```text
C:\Program Files\Tesseract-OCR\tesseract.exe
```

### 3. 准备语言包

项目内置了 `eng.traineddata` 和 `kor.traineddata`，默认会从 `TESSDATA_DIR` 读取。

### 4. 配置 `.env`

项目根目录下的 `.env` 会被自动读取。

## 配置说明

`.env` 中最常用的配置项如下：

- `DEEPSEEK_API_KEY`：DeepSeek API Key
- `DEEPSEEK_API_URL`：DeepSeek 接口地址
- `DEEPSEEK_TRANSPORT`：`auto` / `openai` / `requests`
- `DEEPSEEK_SELF_CHECK`：启动时是否先做连通性检查
- `MYTRANSLATOR_CHAT_REGION`：聊天框区域坐标，格式 `x1,y1,x2,y2`
- `MYTRANSLATOR_SRC_LANG`：OCR 识别语言，默认 `eng+kor`
- `MYTRANSLATOR_TARGET_LANG`：翻译目标语言，默认 `zh-cn`
- `MYTRANSLATOR_OCR_MODE`：`continuous` / `trigger` / `both`
- `MYTRANSLATOR_CAPTURE_INTERVAL`：持续识别时的截图间隔
- `MYTRANSLATOR_REPLY_MODE`：`clipboard` / `type`
- `MYTRANSLATOR_REPLY_LANGUAGE`：`en` / `ko`
- `MYTRANSLATOR_REPLY_TONE`：`friendly` / `aggressive`
- `MYTRANSLATOR_PROMPT_VOICE`：是否启用提示语音
- `MYTRANSLATOR_REPLY_HOTKEYS`：生成回复的热键
- `MYTRANSLATOR_REPLY_LANGUAGE_HOTKEYS`：切换回复语言的热键
- `MYTRANSLATOR_REPLY_TONE_HOTKEYS`：切换回复语气的热键
- `MYTRANSLATOR_OCR_TRIGGER_HOTKEYS`：手动触发 OCR 的键盘热键
- `MYTRANSLATOR_OCR_TRIGGER_MOUSE_BUTTONS`：手动触发 OCR 的鼠标按键
- `TESSERACT_CMD`：Tesseract 可执行文件路径
- `TESSDATA_DIR`：语言包目录

## 快捷键速查表

| 功能 | 默认按键 | 说明 |
| --- | --- | --- |
| 手动抓取聊天框 | `F5` | 触发一次 OCR 识别 |
| 生成回复 | `F6` | 生成回复并复制到剪贴板 |
| 切换回复语言 | `F7` | 英语 / 韩语 |
| 切换回复语气 | `F8` | 友好 / 强势 |
| 切换自动发送 | `Ctrl+Alt+S` | 开/关自动发送 |
| 退出程序 | `Ctrl+Alt+Q` | 立即退出 |

鼠标侧键也可以触发 OCR，默认读取 `x1` / `x2` / `x3` 这类按钮名，具体以你的鼠标驱动命名为准。

## 启动方式

### 启动程序

```bash
python main.py
```

### 指定聊天区域

```bash
python main.py --chat-region 100,800,500,900
```

### 运行校准器

```bash
python main.py --calibrate-region --save-region
```

然后在游戏窗口中依次点击聊天框左上角和右下角，程序会把坐标写回 `.env`。

## 回复模式说明

### 剪贴板模式

这是默认模式。按回复热键后，程序会把回复复制到剪贴板，你可以直接 `Ctrl+V` 粘贴到聊天框。

### 填框模式

如果把 `MYTRANSLATOR_REPLY_MODE=type`，程序会把回复填入聊天框，但不会自动发送。你仍然需要自己按回车确认。

## OCR 模式说明

- `continuous`：持续自动识别聊天框
- `trigger`：只在热键或鼠标侧键触发时识别一次
- `both`：持续识别 + 手动触发同时开启

如果你想在对局里更稳地控制识别时机，推荐使用 `trigger` 或 `both`。

## 回复语言与语气

- 回复语言支持英语和韩语
- 回复语气支持友好和强势两种风格
- 语气切换不会改变安全边界，程序不会主动生成辱骂、威胁或骚扰内容

## 提示语音

提示语音用于播放简短状态反馈，比如：

- 已抓取
- 已复制
- 已切换语言
- 已切换语气

如果你觉得提示太多，可以把 `MYTRANSLATOR_PROMPT_VOICE=false` 关掉。

## 常见问题

### 1. OCR 识别到系统提示、英雄切换或复活文字

这是正常情况，项目已经内置了过滤规则，会尽量把这类内容丢掉。如果你发现某些新类型提示还会混进来，可以继续补过滤词。

### 2. 翻译结果太长

建议切换到更短的回复风格，或者进一步缩小 OCR 区域，只保留聊天框文本部分。

### 3. 鼠标侧键没有反应

不同鼠标驱动对侧键的命名不同，常见是 `x1` / `x2` / `x3`。你可以先试几个名字，看看哪个能被 `pynput` 识别。

### 4. DeepSeek 请求失败

先检查：

- `DEEPSEEK_API_KEY` 是否正确
- 网络是否能访问 `api.deepseek.com`
- `DEEPSEEK_TRANSPORT` 是否合适
- 是否被代理、证书或防火墙影响

## 提示

- 程序默认不会自动发送，避免误触
- 你可以随时只使用“翻译 + 朗读”模式
- 如果只想用手动抓取 OCR，可以把 `MYTRANSLATOR_OCR_MODE` 调成 `trigger`
- 如果想让回复更像真人队友，可以把 `MYTRANSLATOR_REPLY_TONE` 改成 `aggressive`


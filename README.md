# 公众号 AI 排版器（独立 EXE）v1.4

这是 `gzh-design-skill` 的独立 Windows 桌面封装，不依赖 Codex。用户需要自己的模型 API Key。

## 功能

- 支持 OpenAI Responses API、OpenAI Chat Completions、DeepSeek Chat Completions 和通用 OpenAI 兼容协议。
- API 地址与模型名均可编辑，可连接其他 OpenAI 兼容服务。
- OpenAI 支持 `none / low / medium / high / xhigh` 推理强度。
- DeepSeek 支持关闭思考、`high` 和 `max`。
- 内置 Markdown 编辑器：载入 DOCX/PDF/Markdown、编辑、语法高亮、保存和 Token 估算。
- Markdown 双预览：右侧结构预览即时刷新；“完整预览”会打开支持真实图片、表格、脚注、代码块和响应式排版的浏览器页，并随编辑自动刷新。两种预览均不调用模型。
- Markdown 工具栏：H1/H2/H3、加粗、斜体、下划线、删除线、高亮、引用、列表、链接、行内代码、代码块、图片和表格。
- 支持撤销/重做、常用快捷键和未保存状态提醒；打开、新建、Word 转换或关闭前可先保存修改。
- 独立 Word 转 Markdown：除标题和常用格式外，增强保留字段链接、分页、脚注、尾注、批注、文本框与 Word 公式文字占位，并自动载入继续排版。
- 一键多主题对比：勾选多套主题后依次生成，并输出带并排预览的总览 HTML。
- 模型配置方案：可保存多套协议、API 地址、模型、推理模式和 token 上限；API Key 始终不写入方案。
- 友好错误回复：对 API Key、权限、模型不存在、限流、额度、超时、协议和文件错误给出对应解决建议及可复制诊断。
- 主题生态：导入时执行结构检查与 `component_lint`，支持导入、导出、删除和组件画廊预览。
- 侧边导航：文章编辑、生成与主题、AI 模型、主题生态和运行日志分区；AI 模型点击后以独立配置窗口打开。
- 支持精简提示词与完整 Skill 两种模式，精简模式默认减少请求输入。
- 最大输出 tokens 与请求超时可配置；网络请求可在进行中真正取消。
- 支持 Markdown、TXT、DOCX、PDF、HTML 输入。
- 内置六套 gzh-design 主题及自动主题选择。
- 自动执行公众号 HTML 合规校验，失败时最多自动修复两轮；最终 ERROR 或 WARNING 任一未清零都不会输出正式成品。
- 分主题精确估算首次输入与最坏修复用量；服务商返回 `usage` 时显示实际 Token 与请求次数。
- 带 API Key 的远程服务强制 HTTPS；仅 localhost/127.0.0.1 允许 HTTP。
- 输出干净正文 HTML 和带“一键复制到公众号”按钮的预览页。
- API Key 仅保存在当前进程内，不写入配置文件。

## 使用

1. 打开 `GzhDesignPublisher.exe`，在左侧进入“AI 模型”，填写或载入模型配置方案。
2. 进入“文章编辑”，打开文章或使用“Word 转 Markdown…”，查看右侧结构预览；需要真实图片和表格时点击“完整预览”。
3. 进入“生成与主题”，选择单主题，或勾选多套主题进行一键对比。
4. 生成完成后，在预览页点击“复制到公众号”，再粘贴到公众号编辑器。
5. 自定义主题可在“主题生态”中导入、导出和管理。

提供两种分发方式：

- `GzhDesignPublisher-Setup-1.4.0.exe`：推荐给普通用户，双击后按向导安装，带开始菜单、可选桌面快捷方式和卸载入口。
- `GzhDesignPublisher.exe`：便携版，不安装，适合放在 U 盘或临时使用。

DeepSeek 官方预设使用 `https://api.deepseek.com` 和 `deepseek-v4-flash`。OpenAI 默认使用
`gpt-5.4-mini`；所有模型名都可自行修改。

常用快捷键：`Ctrl+S` 保存、`Ctrl+O` 打开、`Ctrl+B` 加粗、`Ctrl+I` 斜体、
`Ctrl+U` 下划线、`Ctrl+K` 插入链接、`Ctrl+Shift+C` 插入代码块。

## 运行环境与注意事项

- 成品为 Windows 10/11 x64 单文件程序，不需要安装 Python、Codex 或本仓库。
- 单文件 EXE 首次启动会临时解包，遇到杀毒扫描时可能需要等待数秒。
- 当前 EXE 未做商业代码签名；发到其他电脑时 Windows SmartScreen 可能提示“未知发布者”。
- Word 转换支持 `.docx`，不支持旧版 `.doc`。本版本按要求未内置 OCR；扫描版或加密 PDF 需要先在外部 OCR/解密。
- API Key 只在当前程序进程中使用，不写入设置文件；请勿把自己的 Key 一起发送给别人。
- 多主题对比中的每套主题都会单独请求模型；确认窗口会分别计算主题上下文，并提示最多两轮修复的上限。
- 自定义主题保存在 `%APPDATA%\GzhDesignPublisher\themes`，导入时会检查 gzh-design 必需章节、HTML 代码块、平台红线和组件反模式。

## 构建

在 PowerShell 中运行：

```powershell
.\build.ps1
```

脚本会自动查找 `py -3` 或 `python.exe`、创建隔离构建环境，并在 `release` 中生成
EXE、许可证和对应源码压缩包。也可显式指定 Python 3.10+：

```powershell
.\build.ps1 -Python "C:\Python312\python.exe"
```

构建过程会运行单元测试、核心自检和打包后界面自检。PyInstaller 版本已锁定，便于复现。
如果系统已安装 Inno Setup 6，`build.ps1` 还会自动生成安装包；也可以在便携版构建完成后单独运行：

```powershell
.\build-installer.ps1
```

## 许可证

本项目及内置的 gzh-design-skill 按 AGPL-3.0 分发。详见 `LICENSE-AGPL-3.0.txt` 和
`THIRD_PARTY_NOTICES.md`。


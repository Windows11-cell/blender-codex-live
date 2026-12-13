# Codex Live for Blender

在 Blender 的三维视图里用中文描述动作、调整表情、检查关键帧。你可以在视图里手动改姿势，再让 Codex 读取当前状态继续做。整个过程无需打开 Codex 桌面窗口。

**[下载 v1.1.1 安装包](https://github.com/Windows11-cell/blender-codex-live/releases/download/v1.1.1/codex-live-v1.1.1.zip)** · [安装与排错](docs/quickstart.md) · [全部版本](https://github.com/Windows11-cell/blender-codex-live/releases) · [可选 MCP 接入](docs/mcp.md)

![Blender 侧栏中的真实对话。按用户指令为立方体添加跳跃动画，画面停在第 16 帧的最高点。](docs/sidebar.png)

## 五分钟试做一次跳跃

测试环境为 Windows 11、Blender 5.2.5 LTS 和 Codex CLI 0.175.0。侧栏使用 Blender 自带的 Python，无需另装 Python 包。

1. 安装 [Codex CLI](https://developers.openai.com/codex/cli/)，在 PowerShell 里运行 `codex login status`。首次使用请运行 `codex login` 完成登录。刚安装 CLI 后请重新打开 Blender。
2. 下载上面的安装包，无需解压。打开 Blender 的 **编辑 → 偏好设置 → 插件 → 右上角下拉菜单 → 从磁盘安装**，选择 `codex-live-v1.1.1.zip`。搜索 **Codex Live** 并勾选启用。GitHub 的 **Source code** 压缩包只用于开发。
3. 在新场景中选中默认立方体，把鼠标移到三维视图里，按 **N**，点右侧 **Codex**。先点 **查看场景**，确认它能读到选中项。
4. 在侧栏输入下面这句话，点 **发送**。也可以点 **对话窗口** 展开输入框，按回车发送。

> 让选中的立方体跳起来。第 1 帧起跳，第 16 帧升高 2 米，第 31 帧落回原位。停在最高点。

按空格播放，或继续发一句「给我看当前帧的视图预览」。如果觉得跳得太高，直接追问「把高度改成 1 米，起落时间保持不变」。截图里的圆台和倒角用于展示，默认场景只需一个立方体。

## 适合做什么

| 用途 | 可以这样说 |
| --- | --- |
| 看懂当前工程 | 先别修改。列出当前选中对象的形态键和已有动画通道。 |
| 调整已有表演 | 让头部控制骨在第 40 到 64 帧轻轻歪头，第 52 帧沿局部 Z 轴多转 8 度。两端接回原动作。 |
| 修改表情 | 把 Smile 形态键在第 50 帧调到 0.4，第 62 帧恢复到 0.8。 |
| 预览与版本管理 | 给我看第 52 帧的相机预览，然后保存一个独立工程副本。 |

动作和表情使用工程里已有的物体、姿态骨与形态键。插件也支持时间标记、简单几何体、部分 Principled BSDF 材质参数、跳帧和播放。它不会自动给角色绑定骨架。区间编辑按整数帧采样并写入关键帧，可能增加曲线密度。

## 编辑、保存和隐私

- **权限**　加载已有工程时默认只读。需要改动、跳帧或生成预览时，点 **允许编辑**。新建场景默认可编辑。编辑前暂停播放，使用物体或姿态模式。
- **撤销**　每批编辑进入 Blender 的撤销历史，按 **Ctrl + Z** 撤销一批。一条消息可能包含多批操作。**停止** 会中断回复，已执行的编辑仍然保留。
- **输出**　用 **Ctrl + S** 保存当前工程。预览和另存的副本放在 `%USERPROFILE%\CodexLive\blender-output`，可以点 **连接信息 → 打开输出目录**。插件不会自动覆盖原文件。
- **对话**　面板可回看最近 60 轮。点 **＋** 开始新对话。暂停连接、切换工程或退出 Blender 会清空面板记录。对话不写入工程文件。
- **联网**　插件通过本机已登录的 [Codex App Server](https://developers.openai.com/codex/app-server/) 使用在线模型，消耗账号用量。消息、按需查询的场景数据和预览可能发送给模型。只读模式仍允许查询。
- **本机接口**　插件在 Blender 主线程执行预设操作。同一系统用户下可访问通信目录的进程也能请求这些操作。可用 **暂停** 关闭连接。[通信方式和权限范围](docs/mcp.md)

## 构建和测试

开发时使用 Python 3.12 或更高版本。在仓库根目录运行，Blender 的路径按实际安装位置填写。

```powershell
python tools/build.py
$blender = 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe'
python tests/check_package.py --blender $blender dist/codex-live-v1.1.1.zip
```

构建会在 `dist` 生成可安装的 ZIP 和 SHA-256 校验文件。测试会在独立配置中安装 ZIP，启动临时 Blender 图形进程，检查 MCP 通信、区间动作、撤销、权限、预览与副本重载。需要可用的图形桌面。默认测试不调用在线模型，追加 `--chat` 可使用当前登录验证真实的侧栏对话。

这是独立的社区项目。发布包不包含 Blender、Codex CLI、账号凭据或示例工程。

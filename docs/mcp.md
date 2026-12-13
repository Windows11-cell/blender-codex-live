# 从终端或 MCP 客户端操作 Blender

日常使用 Blender 侧栏只需要插件与已登录的 Codex CLI。希望从外部客户端读写同一个场景时，可以使用仓库根目录的 [live.py](../live.py)。脚本只用 Python 标准库，已在 Python 3.12 上验证。

## 连接现有窗口

下载或克隆整个源码仓库。启动 Blender 并启用 Codex Live，保留一个三维视图。在仓库根目录的 PowerShell 里运行以下命令。

```powershell
python live.py sessions
python live.py scene
python live.py inspect
```

只有一个 Blender 进程在线时，命令行可以自动选中它。多个进程在线时，在 **连接信息** 查看 PID 和连接编号前八位，找到对应的完整 `session`。可以用以下命令选定目标。把 `12345` 换成实际的 Blender PID。

```powershell
$windows = (python live.py sessions | ConvertFrom-Json).sessions
$target = @($windows | Where-Object { $_.pid -eq 12345 })
if ($target.Count -ne 1) { throw 'Select exactly one Blender process.' }
$sid = $target[0].session
python live.py scene --session $sid
```

如果切换了文件或暂停后重连，请重新查询。每个进程对应一个连接，操作使用其中最大的三维视图。

## 注册到 Codex

从源码仓库根目录执行下面的命令。它会在本机 Codex 配置中添加一个使用标准输入输出的 [MCP 服务](https://developers.openai.com/codex/mcp/)。移动仓库后需要更新脚本路径。

```powershell
$python = (Get-Command python.exe).Source
$script = (Resolve-Path -LiteralPath .\live.py).Path
codex mcp add blender_live -- $python -E -s $script mcp
codex mcp get blender_live
```

新建 Codex 对话后，可以说「通过 blender_live 读取当前场景，先别修改」。移除外部接入时运行 `codex mcp remove blender_live`。Blender 侧栏可以继续独立使用。

## 工具和参数

| 工具 | 作用 |
| --- | --- |
| `blender_sessions` | 列出当前工作目录下的在线进程、会话、工程路径和读写状态。 |
| `blender_scene` | 读当前帧、选择、时间标记和视图层对象，支持 `filter`、`offset`、`limit`。 |
| `blender_inspect` | 读 `object` 的变换、材质、形态键和动画通道摘要。可传 `bone`。默认使用活动对象。 |
| `blender_navigate` | 用 `frame` 跳帧，用 `select` 指定对象名数组，用 `play` 播放或暂停。 |
| `blender_edit` | 传入一批 `ops`，可用 `expect_active` 核对活动对象名称。 |
| `blender_preview` | 生成 PNG，`source` 可选 `viewport` 或 `camera`，`size` 取 128 到 1280。 |
| `blender_save_copy` | 用独立文件名另存当前工程，保留原窗口和原工程路径。 |

在 MCP 调用中，后四项必须传入完整的 `session`。先读取场景再决定修改目标。只读模式只允许前三项。内置对话使用相同的场景操作，自动绑定当前进程。

下面的例子会修改选定的测试工程。先在新场景中选中名为 Cube 的默认立方体，保持物体模式，执行上面的 PID 选择命令。若对象实际名称不同，请替换 `Cube`。用 `-` 从标准输入接收 JSON，避免不同 PowerShell 版本的引号处理差异。

```powershell
'{"play":false,"frame":1}' | python live.py navigate - --session $sid
'{"expect_active":"Cube","ops":[{"op":"transform","object":"@active","range":[1,16,31],"location":[0,0,2]}]}' | python live.py edit - --session $sid
'{"frame":16}' | python live.py navigate - --session $sid
'{"source":"viewport","size":640}' | python live.py preview - --session $sid
```

### 动画的数值含义

- `transform` 可以传 `location`、`rotation_deg` 和 `scale`。旋转输入为局部 XYZ 欧拉角，单位为度。可传骨架对象名和 `bone` 来修改姿态骨。
- 指定 `frame` 会写入该帧关键帧。单帧变换默认使用绝对值，`relative` 为 true 时采用相对变换。不指定 `frame` 和 `range` 只改当前值，切帧后动画曲线可能重新计算该值。
- `range` 是三个递增的整数帧号，依次为起点、峰值和终点。插件先采样原动作，再逐帧叠加偏移，端点使用原采样值。位移和旋转是增量，缩放是倍率，`shape` 的 `value` 是形态键峰值目标。区间不能和 `frame`、`relative` 同时传入。
- 区间会更新同通道的关键帧，可能增加曲线密度。每批最多 120 项操作，区间合计最多 360 个采样点。未锁定的变换通道、已有形态键和部分未接线的 Principled BSDF 输入可以直接调整。共享材质的修改会影响所有使用它的物体。

字段定义见 [spec.py](../codex_live/spec.py)，实际校验和变换逻辑见 [scene.py](../codex_live/scene.py)。

## 工作目录和访问范围

- 默认工作目录为用户主目录下的 `CodexLive`。预览与副本写入其下的 `blender-output`。可在启动 Blender 和外部客户端之前，将两端的 `CODEX_LIVE_WORKSPACE` 设为同一个绝对路径。不要将该目录指向来源不明的项目。
- 本机通信按工作目录和随机会话编号区分，在 Windows 上使用 `%LOCALAPPDATA%\CodexBlenderLive`。插件不为场景控制打开网络监听端口。拥有该目录读写权限的本机进程也能提出请求，会话编号用于路由。需要完全关闭本机接口时，在面板中点 **暂停** 或停用插件。
- 插件只执行预定义的场景操作，不提供任意 Python 脚本执行入口。外部命令若因 Blender 正忙而在 5 秒内未开始，会过期。若已开始的命令等待超时，请先读取场景和检查输出再重试。

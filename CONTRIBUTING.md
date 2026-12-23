# 贡献与验证

请先阅读 [架构说明](desktop/ARCHITECTURE.md)。报告问题时写明版本、系统、显卡、世界法则、游戏年份、复现步骤、预期和实际结果。请勿附带密钥、玩家配置、可识别身份的信息或未经检查的完整存档。

在仓库根目录按 README 安装项目环境后，在 PowerShell 7 中运行以下命令。第一项覆盖模拟、存档、模型边界和时间线，后三项需要桌面和 OpenGL 3.3。

```powershell
$python = (Resolve-Path .venv/Scripts/python.exe).Path
Set-Location desktop
& $python -m unittest discover -v
& $python check_story.py
& $python check_ui.py
& $python check_heaven.py
```

在 desktop 目录构建 Windows 目录版，选择尚未使用的输出路径。打包会从种子生成独立的云泽洲体验数据。

```powershell
& ./build.ps1 -Python $python -Out (Join-Path $PWD '../dist') -Work (Join-Path $PWD '../build')
& $python check_home.py ../dist/StarSea/xianxia/saves
```

运行构建产物时请保留整个 StarSea 文件夹。入口为 StarSea.exe。发布新版本前请用全新存档验证主菜单、模型关闭、读档和回退。变更模拟器的提交请加上固定种子回归用例。不要把测试输出、个人路径或模型设置加入版本库。

如需重新生成生物网格，在仓库根目录用 Blender 4.5 分别运行 `blender -b --factory-startup --python blender/beasts.py` 和 `blender -b --factory-startup --python blender/herds.py`。一般游玩无需运行这两步。
